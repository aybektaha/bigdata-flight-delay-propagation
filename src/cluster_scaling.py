"""Summarize the cluster runs on replicated data: speedup, efficiency and executor time per scale."""
import argparse
import json
import statistics
from pathlib import Path

from src.cluster_benchmark import BUCKETS, PEAKS, TASK_METRICS, run_name
from src.cluster_summary import SAME, save_csv

RUNS = Path('data/processed/multiyear_v1/cluster_runs_scale')
CONFIG = ('scale', 'source', 'executors', 'cores', 'shuffle_partitions', 'cache')
SHARES = dict(cpu_share='executor_cpu_seconds', gc_share='gc_seconds',
              shuffle_write_share='shuffle_write_seconds', fetch_wait_share='fetch_wait_seconds')


def trials(directory, scales=None):
    rows, first, references = [], None, {}
    for path in sorted(directory.glob('*.json')):
        run = json.loads(path.read_text())
        if run['trial'] < 1 or scales and run['scale'] not in scales:
            continue
        cluster, executors, settings = run['cluster'], run['executors'], run['spark_settings']
        name = run_name(cluster['name'], run['shuffle_partitions'], run['cache'], run['trial'], run['scale'])
        disks = {d['total_bytes'] for d in run['node_disks'].values()}
        first = first or (run, disks)
        # Each scale has its own reference. Everything else is shared.
        reference = references.setdefault(run['scale'], run['reference_sha256'])
        if (path.stem != name or run['matches_reference'] is not True or len(run['results']) != BUCKETS
                or settings['spark.sql.adaptive.enabled'] != 'false' or len(disks) != 1 or disks != first[1]
                or {cluster['driver_machine_type'], *cluster['executor_nodes'].values()}
                != {first[0]['cluster']['driver_machine_type']}
                or not executors['requested'] == executors['registered'] == executors['registered_at_end']
                or run['reference_sha256'] != reference
                or any(run[k] != first[0][k] for k in SAME if k != 'reference_sha256')):
            raise ValueError(f'Unchecked or unexpected run: {path.name}')
        rows.append(dict(scale=run['scale'], source=cluster['name'], executors=executors['registered'],
                         cores=executors['registered']*int(settings['spark.executor.cores']),
                         shuffle_partitions=run['shuffle_partitions'], cache='on' if run['cache'] else 'off',
                         trial=run['trial'], seconds=run['seconds'], rows=sum(r['rows'] for r in run['results']),
                         input_file_bytes=sum(r['bytes'] for r in run['results']),
                         lowest_free_disk_bytes=min(d['free_bytes_after'] for d in run['node_disks'].values()),
                         **run['metrics']))
    return rows


def average(values):
    return None if None in values else statistics.mean(values)


def summarize(rows):
    groups, expected, summary = {}, {}, []
    for row in rows:
        groups.setdefault(tuple(row[k] for k in CONFIG), []).append(row)
    for key, runs in groups.items():
        numbers = sorted(r['trial'] for r in runs)
        if numbers != list(range(1, len(runs) + 1)) or len(runs) < 2 or expected.setdefault(0, numbers) != numbers:
            raise ValueError(f'Missing or repeated trials: {key}')
        seconds = [r['seconds'] for r in runs]
        row = dict(zip(CONFIG, key), trials=len(runs), rows=runs[0]['rows'],
                   input_file_bytes=runs[0]['input_file_bytes'], mean_seconds=statistics.mean(seconds),
                   sd_seconds=statistics.stdev(seconds), speedup=None, efficiency=None)
        row['seconds_per_million_rows'] = row['mean_seconds']/row['rows']*1e6
        means = {k: average([r[k] for r in runs]) for k in ('tasks', 'failed_tasks', *TASK_METRICS)}
        row.update({share: None if means[k] is None else means[k]/means['executor_run_seconds']
                    for share, k in SHARES.items()})
        row.update(means)
        row.update({k: None if None in (v := [r[k] for r in runs]) else max(v) for k in PEAKS})
        row['lowest_free_disk_bytes'] = min(r['lowest_free_disk_bytes'] for r in runs)
        summary.append(row)
    for row in summary:
        for base in summary:
            if base['executors'] == 2 and all(base[k] == row[k] for k in ('scale', 'shuffle_partitions', 'cache')):
                row['speedup'] = base['mean_seconds']/row['mean_seconds']
                row['efficiency'] = row['speedup']*base['executors']/row['executors']
    return sorted(summary, key=lambda r: (r['scale'], r['shuffle_partitions'], r['cache'], r['executors']))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runs', type=Path, default=RUNS)
    parser.add_argument('--scales', type=int, nargs='+', help='Leave out scales whose runs are not complete')
    args = parser.parse_args()
    rows = trials(args.runs, args.scales)
    summary = summarize(rows)
    save_csv(args.runs / 'trials.csv', rows)
    save_csv(args.runs / 'summary.csv', summary)
    print(f'Summarized {len(rows)} trials in {len(summary)} settings')


if __name__ == '__main__':
    main()
