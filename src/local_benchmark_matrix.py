"""Run five independent local trials for each engine configuration."""
import csv
import platform
import random
import statistics
import subprocess
import sys
from pathlib import Path

from src.airport_zones import file_hash
from src.multiyear_benchmark import QUERY, run_name
from src.multiyear_summary import load, validate_runs
from src.multiyear_utc import ROOT

DIRECTORY = ROOT / 'local_matrix'
THREADS = (1, 2, 4, 8)
PARTITIONS = (8, 16, 32, 64)


def save_csv(name, rows):
    path = DIRECTORY / name
    temp = path.with_suffix('.tmp')
    with temp.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)


def main():
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    baseline = load(ROOT / 'runs/duckdb_2_1.json')
    if file_hash(QUERY) != baseline['query_sha256']:
        raise ValueError('SQL differs from the baseline')
    for year in load(ROOT / 'compact_validation.json'):
        root = ROOT / f"utc_{year['year']}"
        for path, expected in year['files'].items():
            if file_hash(root / path) != expected:
                raise ValueError(f'Input changed: {root / path}')
    configs = [('spark', t, p) for t in THREADS for p in PARTITIONS]
    configs.extend(('duckdb', t, None) for t in THREADS)
    rng = random.Random(411)
    rows = []
    for trial in range(1, 6):
        order = configs.copy()
        rng.shuffle(order)
        for engine, threads, partitions in order:
            name = run_name(engine, threads, trial, partitions)
            path = DIRECTORY / (name + '.json')
            if not path.exists():
                print(f'Running {len(rows)+1}/100: {name}', flush=True)
                args = [sys.executable, '-m', 'src.multiyear_benchmark', engine,
                        '--threads', str(threads), '--trial', str(trial), '--output-dir', str(DIRECTORY)]
                if partitions:
                    args.extend(['--shuffle-partitions', str(partitions)])
                with (DIRECTORY / (name + '.log')).open('a') as log:
                    subprocess.run(args, stdout=log, stderr=subprocess.STDOUT, check=True)
            run = load(path)
            if ((run['engine'], run['threads'], run['trial'], run['shuffle_partitions'])
                    != (engine, threads, trial, partitions)
                    or run['code_sha256'] != file_hash(QUERY.with_name('multiyear_benchmark.py'))):
                raise ValueError(f'Wrong configuration or runner version: {name}')
            validate_runs([baseline, run])
            unit = 1 if platform.system() == 'Darwin' else 1024
            rows.append(dict(engine=engine, threads=threads, shuffle_partitions=partitions,
                             trial=trial, seconds=sum(r['seconds'] for r in run['results']),
                             peak_rss_mb=run['max_rss_os_units']*unit/1e6,
                             shuffle_written_bytes=run['shuffle_bytes_written']))
            save_csv('trials.csv', rows)
            print(f'Validated {len(rows)}/100: {name}', flush=True)
    summary = []
    for engine, threads, partitions in configs:
        trials = [r for r in rows if (r['engine'], r['threads'], r['shuffle_partitions'])
                  == (engine, threads, partitions)]
        seconds = [r['seconds'] for r in trials]
        summary.append(dict(engine=engine, threads=threads, shuffle_partitions=partitions,
                            trials=len(trials), mean_seconds=statistics.mean(seconds),
                            sd_seconds=statistics.stdev(seconds),
                            max_peak_rss_mb=max(r['peak_rss_mb'] for r in trials),
                            mean_shuffle_written_bytes=statistics.mean(
                                r['shuffle_written_bytes'] for r in trials) if partitions else None))
    save_csv('summary.csv', summary)


if __name__ == '__main__':
    main()
