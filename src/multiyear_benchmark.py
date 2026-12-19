"""Time the same tail-window query on the same files in both engines."""
import argparse
import json
import platform
import resource
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import pyarrow.parquet as pq

from src.airport_zones import file_hash
from src.multiyear_utc import BUCKETS, ROOT

QUERY = Path(__file__).with_name('multiyear_pairs.sql')
SUMMARY = """SELECT yr, next_year, baseline, guarded, count(*) AS n,
    sum(id) AS ids, sum(next_id) AS next_ids, sum(actual_gap) AS actual_minutes,
    sum(scheduled_gap) AS scheduled_minutes
    FROM ({query}) p GROUP BY yr, next_year, baseline, guarded"""


def run_name(engine, threads, trial, shuffle_partitions=None):
    if shuffle_partitions is None:
        return f'{engine}_{threads}_{trial}'
    if engine != 'spark' or shuffle_partitions < 1:
        raise ValueError('Shuffle partitions must be positive and apply only to Spark')
    return f'{engine}_{threads}_p{shuffle_partitions}_{trial}'


def run(engine, threads, trial, keep, bucket_list, shuffle_partitions=None, directory=None):
    directory = directory or ROOT / 'runs'
    directory.mkdir(parents=True, exist_ok=True)
    name = run_name(engine, threads, trial, shuffle_partitions)
    report_path = directory / f'{name}.json'
    if report_path.exists():
        raise FileExistsError(report_path)
    sql = QUERY.read_text()
    events = TemporaryDirectory(dir=ROOT)
    if engine == 'spark':
        from pyspark.sql import SparkSession
        spark = (SparkSession.builder.appName(name).master(f'local[{threads}]')
                 .config('spark.ui.enabled', 'false').config('spark.sql.session.timeZone', 'UTC')
                 .config('spark.ui.showConsoleProgress', 'false').config('spark.sql.shuffle.partitions', str(shuffle_partitions or 16))
                 .config('spark.sql.adaptive.enabled', 'false')
                 .config('spark.eventLog.enabled', 'true').config('spark.eventLog.compress','false')
                 .config('spark.eventLog.dir', Path(events.name).resolve().as_uri()).getOrCreate())
        version = spark.version
    else:
        db = duckdb.connect(config={'threads': str(threads), 'memory_limit': '1GB'})
        version = duckdb.__version__

    def execute(paths, detail_path=None):
        if engine == 'spark':
            spark.read.parquet(*paths).createOrReplaceTempView('flights')
            if detail_path:
                spark.sql(sql).write.mode('error').parquet(str(detail_path))
            else:
                return [row.asDict() for row in spark.sql(SUMMARY.format(query=sql)).collect()]
        else:
            db.read_parquet(paths, hive_partitioning=False).create_view('flights', replace=True)
            if detail_path:
                db.execute(f'COPY ({sql}) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)', [str(detail_path)])
            else:
                cursor = db.execute(SUMMARY.format(query=sql))
                names = [column[0] for column in cursor.description]
                return [dict(zip(names, row)) for row in cursor.fetchall()]

    results = []
    try:
        for bucket in bucket_list:
            paths = sorted(ROOT.glob(f'utc_*/parts/bucket={bucket}/*.parquet'))
            if {p.parents[2].name for p in paths} != {f'utc_{y}' for y in range(2018, 2023)}:
                raise ValueError(f'Incomplete input: bucket {bucket}')
            inputs = [str(p) for p in paths]
            if not results:
                execute(inputs)
            if engine == 'spark':
                spark.sparkContext.setJobGroup('timed', 'Measure pair summaries')
            start = time.perf_counter()
            groups = execute(inputs)
            seconds = time.perf_counter() - start
            if engine == 'spark':
                spark.sparkContext.setJobGroup('untimed', 'Outside measurement')
            results.append(dict(bucket=bucket, files=len(paths), bytes=sum(p.stat().st_size for p in paths),
                                rows=sum(pq.ParquetFile(p).metadata.num_rows for p in paths),
                                seconds=seconds, groups=groups))
            if keep:
                detail_dir = ROOT / 'decisions'
                detail_dir.mkdir(exist_ok=True)
                execute(inputs, detail_dir / f'part-{bucket}.parquet')
            print(f'{name} bucket {bucket}: {seconds:.2f}s', flush=True)
    finally:
        if engine == 'spark':
            gateway = spark.sparkContext._gateway.proc
            spark.stop()
            if gateway is not None:
                gateway.stdin.close()
                gateway.wait(timeout=45)
        else:
            db.close()
    # macOS reports ru_maxrss in bytes. Spark's JVM runs as a child.
    rss = resource.getrusage(resource.RUSAGE_CHILDREN if engine == 'spark'
                             else resource.RUSAGE_SELF).ru_maxrss
    shuffle_bytes = None
    if engine == 'spark':
        stages = set()
        shuffle_bytes = 0
        for path in sorted(Path(events.name).rglob('events_*')):
            with path.open() as stream:
                for line in stream:
                    event = json.loads(line)
                    if event['Event'] == 'SparkListenerJobStart' and event.get('Properties', {}).get('spark.jobGroup.id') == 'timed':
                        stages.update(event['Stage IDs'])
                    if event['Event'] == 'SparkListenerTaskEnd' and event['Stage ID'] in stages:
                        metrics = event.get('Task Metrics', {}).get('Shuffle Write Metrics', {})
                        shuffle_bytes += metrics.get('Shuffle Bytes Written', 0)
        if not stages:
            raise RuntimeError('Missing timed Spark stage metrics')
    events.cleanup()
    report = dict(shuffle_bytes_written=shuffle_bytes,engine=engine, version=version, threads=threads, trial=trial,
                  shuffle_partitions=(shuffle_partitions or 16) if engine == 'spark' else None,
                  platform=platform.platform(), query_sha256=file_hash(QUERY),
                  code_sha256=file_hash(Path(__file__)), max_rss_os_units=rss,
                  input_reports={y:file_hash(ROOT/f'utc_{y}/report.json') for y in range(2018, 2023)},
                  results=results)
    with report_path.open('x') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('engine', choices=['spark', 'duckdb'])
    parser.add_argument('--threads', type=int, default=2)
    parser.add_argument('--trial', type=int, required=True)
    parser.add_argument('--keep', action='store_true')
    parser.add_argument('--buckets', type=int, default=BUCKETS)
    parser.add_argument('--shuffle-partitions', type=int)
    parser.add_argument('--output-dir', type=Path)
    args = parser.parse_args()
    run(args.engine, args.threads, args.trial, args.keep, range(args.buckets),
        args.shuffle_partitions, args.output_dir)
