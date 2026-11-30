"""Check how an explicit tail repartition changes the local Spark window job."""
import argparse
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread

from pyspark.sql import SparkSession

from src.airport_zones import file_hash
from src.multiyear_benchmark import QUERY, SUMMARY
from src.multiyear_utc import ROOT


def read_metrics(directory):
    stages = set()
    shuffle = 0
    for path in sorted(directory.rglob('events_*')):
        with path.open() as stream:
            for line in stream:
                event = json.loads(line)
                kind = event['Event']
                if kind == 'SparkListenerJobStart' and event.get('Properties', {}).get('spark.jobGroup.id') == 'measured':
                    stages.update(event['Stage IDs'])
                if event.get('Stage ID') not in stages:
                    continue
                if kind == 'SparkListenerTaskEnd':
                    shuffle += event.get('Task Metrics', {}).get('Shuffle Write Metrics', {}).get('Shuffle Bytes Written', 0)
    if not stages:
        raise ValueError(f'Missing measured stages in {directory}')
    return dict(shuffle_written_bytes=shuffle)


def run(layout, trial):
    reference = ROOT/'runs/spark_2_1.json'
    baseline = json.loads(reference.read_text())
    output = ROOT/f'runs/layout_{layout}_{trial}.json'
    if output.exists():
        raise FileExistsError(output)
    if file_hash(QUERY) != baseline['query_sha256']:
        raise ValueError('The pairing query has changed')
    sql = SUMMARY.format(query=QUERY.read_text())
    with TemporaryDirectory(dir=ROOT) as temp:
        spark = (SparkSession.builder.master('local[2]').appName(f'tail-{layout}')
                 .config('spark.ui.enabled', 'false').config('spark.ui.showConsoleProgress', 'false')
                 .config('spark.sql.shuffle.partitions', '16').config('spark.sql.adaptive.enabled', 'false')
                 .config('spark.eventLog.enabled', 'true').config('spark.eventLog.compress', 'false')
                 .config('spark.eventLog.dir', Path(temp).resolve().as_uri()).getOrCreate())
        timings = []
        measured, finished = Event(), Event()
        heap = spark._jvm.java.lang.management.ManagementFactory.getMemoryMXBean()
        samples = []

        def sample_heap():
            while not finished.wait(0.2):
                if measured.is_set():
                    samples.append(heap.getHeapMemoryUsage().getUsed())

        sampler = Thread(target=sample_heap)
        sampler.start()
        try:
            def execute(paths):
                frame = spark.read.parquet(*paths)
                if layout == 'tail':
                    frame = frame.repartition(16, 'tail')
                frame.createOrReplaceTempView('flights')
                return [r.asDict() for r in spark.sql(sql).collect()]

            for group in baseline['results']:
                paths = sorted(str(p) for p in ROOT.glob(f"utc_*/parts/bucket={group['bucket']}/*.parquet"))
                if not timings:
                    execute(paths)
                spark.sparkContext.setJobGroup('measured', 'Tail window')
                measured.set()
                start = time.perf_counter()
                values = execute(paths)
                timings.append(time.perf_counter()-start)
                measured.clear()
                spark.sparkContext.setJobGroup('outside', 'Checks')
                if sorted(json.dumps(v, sort_keys=True) for v in values) != sorted(
                        json.dumps(v, sort_keys=True) for v in group['groups']):
                    raise ValueError('Layout changed the result')
        finally:
            finished.set()
            sampler.join()
            spark.stop()
        result = read_metrics(Path(temp))
    result.update(sampled_peak_heap_bytes=max(samples), heap_samples=len(samples),
                  layout=layout, trial=trial, seconds=timings, spark=spark.version,
                  reference_sha256=file_hash(reference), code_sha256=file_hash(Path(__file__)))
    output.write_text(json.dumps(result, indent=2)+'\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('layout', choices=['default', 'tail'])
    parser.add_argument('--trial', required=True, type=int)
    args = parser.parse_args()
    run(args.layout, args.trial)
