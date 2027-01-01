"""Time the tail-window query on a Dataproc cluster and check it against the local reference."""
import argparse
import hashlib
import json
import os
import platform
import shutil
import socket
import subprocess
import time
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory

# Same text as src.multiyear_benchmark.SUMMARY. Dataproc receives this file alone.
SUMMARY = """SELECT yr, next_year, baseline, guarded, count(*) AS n,
    sum(id) AS ids, sum(next_id) AS next_ids, sum(actual_gap) AS actual_minutes,
    sum(scheduled_gap) AS scheduled_minutes
    FROM ({query}) p GROUP BY yr, next_year, baseline, guarded"""
BUCKETS = 16
YEARS = range(2018, 2023)
METADATA = 'http://metadata.google.internal/computeMetadata/v1/instance/'
CORE_SETTINGS = ['spark.master', 'spark.submit.deployMode', 'spark.executor.instances',
                 'spark.executor.cores', 'spark.executor.memory', 'spark.executor.memoryOverhead',
                 'spark.driver.memory', 'spark.dynamicAllocation.enabled',
                 'spark.shuffle.service.enabled', 'spark.default.parallelism']
SQL_SETTINGS = ['spark.sql.shuffle.partitions', 'spark.sql.adaptive.enabled',
                'spark.sql.files.maxPartitionBytes', 'spark.sql.ansi.enabled',
                'spark.sql.session.timeZone']
METRIC_SETTINGS = ['spark.eventLog.logStageExecutorMetrics', 'spark.executor.processTreeMetrics.enabled',
                   'spark.executor.metrics.pollingInterval']
# Task metrics in the event log, with the factor that turns them into seconds or bytes.
TASK_METRICS = dict(
    executor_run_seconds=(1e3, 'Executor Run Time'), executor_cpu_seconds=(1e9, 'Executor CPU Time'),
    gc_seconds=(1e3, 'JVM GC Time'),
    shuffle_write_seconds=(1e9, 'Shuffle Write Metrics', 'Shuffle Write Time'),
    fetch_wait_seconds=(1e3, 'Shuffle Read Metrics', 'Fetch Wait Time'),
    shuffle_bytes_written=(1, 'Shuffle Write Metrics', 'Shuffle Bytes Written'),
    shuffle_local_bytes_read=(1, 'Shuffle Read Metrics', 'Local Bytes Read'),
    shuffle_remote_bytes_read=(1, 'Shuffle Read Metrics', 'Remote Bytes Read'),
    memory_bytes_spilled=(1, 'Memory Bytes Spilled'), disk_bytes_spilled=(1, 'Disk Bytes Spilled'),
    input_bytes_read=(1, 'Input Metrics', 'Bytes Read'))
EXECUTOR_PEAKS = dict(peak_executor_heap_bytes='JVMHeapMemory',
                      peak_executor_rss_bytes='ProcessTreeJVMRSSMemory')
PEAKS = ['peak_execution_memory_bytes', *EXECUTOR_PEAKS]


def run_name(cluster, shuffle_partitions, cache, trial, scale=None):
    # Reports from before the scaling runs have no scale in their name.
    size = '' if scale is None else f'_s{scale}'
    return f"{cluster}{size}_p{shuffle_partitions}_{'cache' if cache else 'nocache'}_{trial}"


def text_hash(data):
    # Git on Windows checks text files out with CRLF.
    return hashlib.sha256(data.replace(b'\r\n', b'\n')).hexdigest()


def normalized(rows):
    return sorted(json.dumps(row, sort_keys=True) for row in rows)


def differences(results, reference, scale=1):
    # A derived reference has no file count or bytes. They depend on the machine that wrote the copies.
    workload = ['files', 'rows', 'bytes'] if scale == 1 else ['rows']
    expected = {r['bucket']: r for r in reference}
    found = []
    for result in results:
        other = expected.get(result['bucket'])
        if other is None or any(result[k] != other[k] for k in workload):
            found.append(dict(bucket=result['bucket'], reason='workload'))
        elif normalized(result['groups']) != normalized(other['groups']):
            found.append(dict(bucket=result['bucket'], reason='aggregates'))
    return found


def shuffle_written(directory):
    stages = set()
    written = 0
    # Hadoop's local file system leaves hidden checksum files next to the log.
    for path in sorted(p for p in Path(directory).rglob('*') if p.is_file() and not p.name.startswith('.')):
        with path.open() as stream:
            for line in stream:
                event = json.loads(line)
                if event['Event'] == 'SparkListenerJobStart' and event.get('Properties', {}).get('spark.jobGroup.id') == 'timed':
                    stages.update(event['Stage IDs'])
                if event['Event'] == 'SparkListenerTaskEnd' and event['Stage ID'] in stages:
                    metrics = event.get('Task Metrics', {}).get('Shuffle Write Metrics', {})
                    written += metrics.get('Shuffle Bytes Written', 0)
    if not stages:
        raise RuntimeError('Missing timed Spark stage metrics')
    return written


def combine(values, how):
    values = [v for v in values if v is not None]
    return how(values) if values else None


def timed_metrics(directory):
    """Add up the task metrics of the timed jobs for each group. A field the log never holds stays None."""
    stages, tasks, peaks = {}, {}, {}
    for path in sorted(p for p in Path(directory).rglob('*') if p.is_file() and not p.name.startswith('.')):
        with path.open() as stream:
            for line in stream:
                event = json.loads(line)
                if event['Event'] == 'SparkListenerJobStart':
                    properties = event.get('Properties', {})
                    if properties.get('spark.jobGroup.id') == 'timed':
                        stages.update(dict.fromkeys(event['Stage IDs'], int(properties['benchmark.bucket'])))
                elif event.get('Stage ID') not in stages:
                    continue
                elif event['Event'] == 'SparkListenerTaskEnd':
                    tasks.setdefault(stages[event['Stage ID']], []).append(event)
                elif event['Event'] == 'SparkListenerStageExecutorMetrics' and event['Executor ID'] != 'driver':
                    peaks.setdefault(stages[event['Stage ID']], []).append(event['Executor Metrics'])

    def values(events, fields):
        for event in events:
            value = event.get('Task Metrics') or {}
            for field in fields:
                value = value.get(field, {})
            yield None if value == {} else value

    found = {}
    for bucket, events in tasks.items():
        row = dict(tasks=len(events), failed_tasks=sum(e['Task Info']['Failed'] for e in events))
        for name, (unit, *fields) in TASK_METRICS.items():
            total = combine(values(events, fields), sum)
            row[name] = total if total is None or unit == 1 else total/unit
        row['peak_execution_memory_bytes'] = combine(values(events, ['Peak Execution Memory']), max)
        for name, field in EXECUTOR_PEAKS.items():
            # Spark writes 0 for a metric it did not collect.
            row[name] = combine((p.get(field) or None for p in peaks.get(bucket, [])), max)
        found[bucket] = row
    return found


def total_metrics(rows):
    rows = list(rows)
    return {k: combine((r[k] for r in rows), max if k in PEAKS else sum) for k in rows[0]}


def metadata(key):
    request = urllib.request.Request(METADATA + key, headers={'Metadata-Flavor': 'Google'})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.read().decode().rsplit('/', 1)[-1]
    except OSError:
        return None


def node(_=None):
    return [(socket.gethostname(), metadata('machine-type'))]


def disk(_=None):
    # Executors start in YARN's local directory, which also holds their shuffle files.
    usage = shutil.disk_usage(os.getcwd())
    return [(socket.gethostname(), (usage.total, usage.free))]


def run(args):
    from pyspark.sql import SparkSession
    root = args.input.rstrip('/')
    cache = args.cache == 'on'
    cluster = metadata('attributes/dataproc-cluster-name') or socket.gethostname()
    name = run_name(cluster, args.shuffle_partitions, cache, args.trial, args.scale)
    target = f"{args.output.rstrip('/')}/{name}.json"
    events = TemporaryDirectory()
    spark = (SparkSession.builder.appName(name)
             .config('spark.sql.session.timeZone', 'UTC').config('spark.ui.showConsoleProgress', 'false')
             .config('spark.sql.shuffle.partitions', str(args.shuffle_partitions))
             .config('spark.sql.adaptive.enabled', 'false')
             .config('spark.eventLog.enabled', 'true').config('spark.eventLog.compress', 'false')
             .config('spark.eventLog.rolling.enabled', 'false')
             .config('spark.eventLog.logStageExecutorMetrics', 'true')
             .config('spark.executor.processTreeMetrics.enabled', 'true')
             .config('spark.executor.metrics.pollingInterval', '1s')
             .config('spark.eventLog.dir', Path(events.name).resolve().as_uri()).getOrCreate())
    sc = spark.sparkContext
    hadoop = sc._jvm.org.apache.hadoop.fs
    tracker = sc._jsc.sc().statusTracker()

    def listing(pattern):
        path = hadoop.Path(pattern)
        return path.getFileSystem(sc._jsc.hadoopConfiguration()).globStatus(path) or []

    def read(uri):
        return bytes(spark.read.format('binaryFile').load(uri).head().content)

    def execute(paths, frame=None):
        if frame is None:
            frame = spark.read.parquet(*paths)
        frame.createOrReplaceTempView('flights')
        return [row.asDict() for row in spark.sql(sql).collect()]

    results = []
    try:
        if listing(target):
            raise FileExistsError(target)
        query = read(args.query)
        saved = read(args.reference)
        reference = json.loads(saved)
        if text_hash(query) != reference['query_sha256']:
            raise ValueError('SQL differs from the reference')
        if reference.get('scale', 1) != args.scale:
            raise ValueError(f"The reference is for scale {reference.get('scale', 1)}")
        sql = SUMMARY.format(query=query.decode())

        # The tracker also lists the driver.
        wanted = int(sc.getConf().get('spark.executor.instances', '0'))
        deadline = time.monotonic() + 120
        while len(tracker.getExecutorInfos()) - 1 < wanted and time.monotonic() < deadline:
            time.sleep(1)
        registered = len(tracker.getExecutorInfos()) - 1
        if registered < wanted:
            raise RuntimeError(f'Only {registered} of {wanted} executors registered')
        slices = 8 * max(registered, 1)
        disks = dict(sc.parallelize(range(slices), slices).mapPartitions(disk).collect())
        workers = metadata('attributes/dataproc-worker-count')
        system = sc._jvm.java.lang.System
        environment = dict(
            version=spark.version, java=system.getProperty('java.version'),
            java_vendor=system.getProperty('java.vendor'),
            scala=sc._jvm.scala.util.Properties.versionNumberString(),
            python=platform.python_version(), platform=platform.platform(),
            cluster=dict(name=cluster, image=metadata('image'), zone=metadata('zone'),
                         driver_machine_type=metadata('machine-type'),
                         worker_count=None if workers is None else int(workers),
                         executor_nodes=dict(sc.parallelize(range(slices), slices)
                                             .mapPartitions(node).distinct().collect())),
            executors=dict(requested=wanted, registered=registered,
                           default_parallelism=sc.defaultParallelism),
            spark_settings={**{k: sc.getConf().get(k, None) for k in CORE_SETTINGS + METRIC_SETTINGS},
                            **{k: spark.conf.get(k) for k in SQL_SETTINGS}})

        for bucket in range(args.buckets):
            found = sorted((s.getPath().toString(), s.getLen())
                           for s in listing(f'{root}/utc_*/parts/bucket={bucket}/*.parquet'))
            paths = [path for path, _ in found]
            if {p.split('/')[-4] for p in paths} != {f'utc_{y}' for y in YEARS}:
                raise ValueError(f'Incomplete input: bucket {bucket}')
            frame = fill = None
            if cache:
                start = time.perf_counter()
                frame = spark.read.parquet(*paths).cache()
                rows = frame.count()
                fill = time.perf_counter() - start
                environment['cache_storage_level'] = str(frame.storageLevel)
            if not results:
                execute(paths, frame)
            sc.setLocalProperty('benchmark.bucket', str(bucket))
            sc.setJobGroup('timed', 'Measure pair summaries')
            start = time.perf_counter()
            groups = execute(paths, frame)
            seconds = time.perf_counter() - start
            sc.setJobGroup('untimed', 'Outside measurement')
            if cache:
                frame.unpersist(blocking=True)
            else:
                rows = spark.read.parquet(*paths).count()
            results.append(dict(bucket=bucket, files=len(paths), bytes=sum(size for _, size in found),
                                rows=rows, seconds=seconds, cache_fill_seconds=fill, groups=groups))
            print(f'{name} bucket {bucket}: {seconds:.2f}s', flush=True)
        environment['executors']['registered_at_end'] = len(tracker.getExecutorInfos()) - 1
        after = dict(sc.parallelize(range(slices), slices).mapPartitions(disk).collect())
        environment['node_disks'] = {
            host: dict(total_bytes=total, free_bytes_before=free, free_bytes_after=after.get(host, (0, None))[1])
            for host, (total, free) in disks.items()}
    finally:
        spark.stop()
    shuffle_bytes = shuffle_written(events.name)
    metrics = timed_metrics(events.name)
    for result in results:
        result['metrics'] = metrics[result['bucket']]
    events.cleanup()
    problems = differences(results, reference['results'], args.scale)
    report = dict(shuffle_bytes_written=shuffle_bytes, engine='spark', scale=args.scale, trial=args.trial,
                  shuffle_partitions=args.shuffle_partitions, cache=cache,
                  timed_interval='plan, windows, aggregation and collection over cached input' if cache
                  else 'GCS Parquet scan, plan, windows, aggregation and collection',
                  seconds=sum(r['seconds'] for r in results),
                  cache_fill_seconds=sum(r['cache_fill_seconds'] for r in results) if cache else None,
                  metrics=total_metrics(metrics.values()), **environment, input=root, query_sha256=text_hash(query),
                  code_sha256=text_hash(Path(__file__).read_bytes()),
                  reference_sha256=text_hash(saved),
                  matches_reference=not problems, differences=problems, results=results)
    with TemporaryDirectory() as folder:
        local = Path(folder) / f'{name}.json'
        local.write_text(json.dumps(report, indent=2) + '\n')
        try:
            subprocess.run(['hadoop', 'fs', '-mkdir', '-p', target.rsplit('/', 1)[0]], check=True)
            subprocess.run(['hadoop', 'fs', '-put', str(local), target], check=True)
        except (OSError, subprocess.CalledProcessError):
            # Keep the measurement in the job output if the upload fails.
            print(local.read_text())
            raise
    if problems:
        raise SystemExit(f'Results differ from the reference: {problems}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True, help='Directory holding utc_YYYY/')
    parser.add_argument('--query', required=True)
    parser.add_argument('--reference', required=True)
    parser.add_argument('--output', required=True, help='GCS directory for the run report')
    parser.add_argument('--scale', type=int, default=1, help='Scale of the input and the reference')
    parser.add_argument('--shuffle-partitions', type=int, default=16)
    parser.add_argument('--cache', choices=['on', 'off'], default='off')
    parser.add_argument('--trial', type=int, required=True)
    parser.add_argument('--buckets', type=int, default=BUCKETS)
    run(parser.parse_args())
