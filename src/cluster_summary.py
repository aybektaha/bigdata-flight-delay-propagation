"""Summarize the checked cluster runs next to the local benchmark matrix."""
import argparse
import csv
import json
import math
import statistics
from pathlib import Path

from src.cluster_benchmark import BUCKETS, run_name

RUNS = Path('data/processed/multiyear_v1/cluster_runs')
LOCAL = Path('data/processed/multiyear_v1/local_matrix')
LOCAL_MACHINE = 'Apple M4'
# The reports do not record the boot disk. The cluster name carries it.
STANDARD, SSD = ('pd-standard', 50), ('pd-ssd', 100)
CONFIG = ('source', 'engine', 'machine', 'disk_type', 'disk_gb', 'executors', 'cores', 'shuffle_partitions',
          'cache')
SAME = ('version', 'java', 'query_sha256', 'code_sha256', 'reference_sha256')


def cluster_trials(directory):
    rows, first = [], None
    for path in sorted(directory.glob('*.json')):
        run = json.loads(path.read_text())
        if run['trial'] < 1:
            continue
        cluster, executors, settings = run['cluster'], run['executors'], run['spark_settings']
        name = run_name(cluster['name'], run['shuffle_partitions'], run['cache'], run['trial'])
        machines = {cluster['driver_machine_type'], *cluster['executor_nodes'].values()}
        disk_type, disk_gb = SSD if cluster['name'].endswith('-ssd') else STANDARD
        first = first or run
        if (path.stem != name or run['matches_reference'] is not True or len(run['results']) != BUCKETS
                or len(machines) != 1 or settings['spark.sql.adaptive.enabled'] != 'false'
                or not executors['requested'] == executors['registered'] == executors['registered_at_end']
                or any(run[k] != first[k] for k in SAME)):
            raise ValueError(f'Unchecked or unexpected run: {path.name}')
        rows.append(dict(source=cluster['name'], engine=run['engine'], machine=machines.pop(),
                         disk_type=disk_type, disk_gb=disk_gb, executors=executors['registered'],
                         cores=executors['registered']*int(settings['spark.executor.cores']),
                         shuffle_partitions=run['shuffle_partitions'], cache='on' if run['cache'] else 'off',
                         trial=run['trial'], seconds=run['seconds'],
                         cache_fill_seconds=run['cache_fill_seconds'],
                         shuffle_written_bytes=run['shuffle_bytes_written']))
    return rows


def local_trials(directory):
    rows = []
    with (directory / 'trials.csv').open(newline='') as stream:
        for r in csv.DictReader(stream):
            spark = r['engine'] == 'spark'
            rows.append(dict(source='local', engine=r['engine'], machine=LOCAL_MACHINE, disk_type=None,
                             disk_gb=None, executors=None, cores=int(r['threads']),
                             shuffle_partitions=int(r['shuffle_partitions']) if spark else None,
                             cache='off' if spark else None, trial=int(r['trial']),
                             seconds=float(r['seconds']), cache_fill_seconds=None,
                             shuffle_written_bytes=int(r['shuffle_written_bytes']) if spark else None))
    return rows


def mean(values):
    return None if values[0] is None else statistics.mean(values)


def summarize(rows):
    groups, expected, summary = {}, {}, []
    for row in rows:
        groups.setdefault(tuple(row[k] for k in CONFIG), []).append(row)
    for key, trials in groups.items():
        numbers = sorted(r['trial'] for r in trials)
        if expected.setdefault(key[0], numbers) != numbers or len(set(numbers)) != len(numbers):
            raise ValueError(f'Missing or repeated trials: {key}')
        seconds = [r['seconds'] for r in trials]
        summary.append(dict(zip(CONFIG, key), trials=len(trials), mean_seconds=statistics.mean(seconds),
                            sd_seconds=statistics.stdev(seconds),
                            mean_cache_fill_seconds=mean([r['cache_fill_seconds'] for r in trials]),
                            mean_shuffle_written_bytes=mean([r['shuffle_written_bytes'] for r in trials])))
    return sorted(summary, key=lambda r: (r['source'] == 'local', r['engine'] != 'spark', r['cores'],
                                          r['source'], r['shuffle_partitions'] or 0, r['cache'] or ''))


def check_local(summary, directory):
    with (directory / 'summary.csv').open(newline='') as stream:
        saved = {(r['engine'], int(r['threads']), int(r['shuffle_partitions'] or 0)): r
                 for r in csv.DictReader(stream)}
    rows = [r for r in summary if r['source'] == 'local']
    if len(rows) != len(saved):
        raise ValueError('Local trials and summary list different settings')
    for row in rows:
        r = saved[row['engine'], row['cores'], row['shuffle_partitions'] or 0]
        if (int(r['trials']) != row['trials']
                or not math.isclose(float(r['mean_seconds']), row['mean_seconds'], rel_tol=1e-9)
                or not math.isclose(float(r['sd_seconds']), row['sd_seconds'], rel_tol=1e-9)
                or float(r['mean_shuffle_written_bytes'] or 0) != (row['mean_shuffle_written_bytes'] or 0)):
            raise ValueError(f"Local summary differs from its trials: {row['engine']} {row['cores']}")


def scaling(summary):
    groups, table = {}, []
    for row in summary:
        if row['disk_type'] != SSD[0]:
            key = row['engine'], row['machine'], row['shuffle_partitions'], row['cache']
            groups.setdefault(key, []).append(row)
    for sizes in groups.values():
        sizes = sorted(sizes, key=lambda r: r['cores'])
        if len(sizes) < 2:
            continue
        base = sizes[0]
        for previous, row in zip([None] + sizes, sizes):
            speedup = base['mean_seconds']/row['mean_seconds']
            table.append(dict({k: row[k] for k in CONFIG}, mean_seconds=row['mean_seconds'], speedup=speedup,
                              efficiency=speedup*base['cores']/row['cores'],
                              step_speedup=previous and previous['mean_seconds']/row['mean_seconds']))
    return table


def save_csv(path, rows):
    temp = path.with_suffix('.tmp')
    with temp.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--runs', type=Path, default=RUNS)
    parser.add_argument('--local', type=Path, default=LOCAL)
    args = parser.parse_args()
    rows = cluster_trials(args.runs) + local_trials(args.local)
    summary = summarize(rows)
    check_local(summary, args.local)
    save_csv(args.runs / 'trials.csv', rows)
    save_csv(args.runs / 'summary.csv', summary)
    save_csv(args.runs / 'scaling.csv', scaling(summary))
    print(f'Summarized {len(rows)} trials in {len(summary)} settings')


if __name__ == '__main__':
    main()
