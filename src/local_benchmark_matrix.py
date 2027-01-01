"""Run five independent local trials for each engine configuration."""
import argparse
import csv
import platform
import random
import statistics
import subprocess
import sys
from pathlib import Path

from src.airport_zones import file_hash
from src.cluster_benchmark import differences
from src.multiyear_benchmark import QUERY, run_name
from src.multiyear_summary import load, validate_runs
from src.multiyear_utc import ROOT

DIRECTORY = ROOT / 'local_matrix'
THREADS = (1, 2, 4, 8)
PARTITIONS = (8, 16, 32, 64)
# The runner takes its input from this constant. Editing the runner would change the hash saved with every run.
SCALED_RUNNER = '''import sys
from pathlib import Path
from src import multiyear_benchmark as runner
root, engine, threads, trial, partitions, output = sys.argv[1:]
runner.ROOT = Path(root)
runner.run(engine, int(threads), int(trial), False, range(runner.BUCKETS), int(partitions) or None, Path(output))
'''


def save_csv(directory, name, rows):
    path = directory / name
    temp = path.with_suffix('.tmp')
    with temp.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)


def load_scaled(root, reference_path):
    manifest, reference = load(root / 'manifest.json'), load(reference_path)
    if manifest['scale'] != reference['scale'] or file_hash(QUERY) != reference['query_sha256']:
        raise ValueError('Data, SQL and reference do not belong together')
    for part in manifest['parts']:
        sizes = [p.stat().st_size for p in
                 (root / f"utc_{part['year']}/parts/bucket={part['bucket']}").glob('*.parquet')]
        if (len(sizes), sum(sizes)) != (part['files'], part['bytes']):
            raise ValueError(f"Input changed: {part['year']}, bucket {part['bucket']}")
    return reference


def load_original():
    baseline = load(ROOT / 'runs/duckdb_2_1.json')
    if file_hash(QUERY) != baseline['query_sha256']:
        raise ValueError('SQL differs from the baseline')
    for year in load(ROOT / 'compact_validation.json'):
        root = ROOT / f"utc_{year['year']}"
        for path, expected in year['files'].items():
            if file_hash(root / path) != expected:
                raise ValueError(f'Input changed: {root / path}')
    return baseline


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, help='Scaled data from src.scale_data. Default: the original data')
    parser.add_argument('--reference', type=Path, help='Derived reference for the scaled data')
    parser.add_argument('--threads', type=int, nargs='+', default=THREADS)
    parser.add_argument('--partitions', type=int, nargs='+', default=PARTITIONS)
    parser.add_argument('--trials', type=int, default=5)
    args = parser.parse_args()
    if bool(args.input) != bool(args.reference):
        parser.error('--input and --reference go together')
    directory = args.input / 'local_matrix' if args.input else DIRECTORY
    baseline = load_scaled(args.input, args.reference) if args.input else load_original()
    directory.mkdir(parents=True, exist_ok=True)
    configs = [('spark', t, p) for t in args.threads for p in args.partitions]
    configs.extend(('duckdb', t, None) for t in args.threads)
    total = args.trials*len(configs)
    rng = random.Random(411)
    rows = []
    for trial in range(1, args.trials + 1):
        order = configs.copy()
        rng.shuffle(order)
        for engine, threads, partitions in order:
            name = run_name(engine, threads, trial, partitions)
            path = directory / (name + '.json')
            if not path.exists():
                print(f'Running {len(rows)+1}/{total}: {name}', flush=True)
                command = [sys.executable, '-m', 'src.multiyear_benchmark', engine,
                           '--threads', str(threads), '--trial', str(trial), '--output-dir', str(directory)]
                if partitions:
                    command.extend(['--shuffle-partitions', str(partitions)])
                if args.input:
                    command = [sys.executable, '-c', SCALED_RUNNER, str(args.input), engine, str(threads),
                               str(trial), str(partitions or 0), str(directory)]
                with (directory / (name + '.log')).open('a') as log:
                    subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True)
            run = load(path)
            if ((run['engine'], run['threads'], run['trial'], run['shuffle_partitions'])
                    != (engine, threads, trial, partitions)
                    or run['code_sha256'] != file_hash(QUERY.with_name('multiyear_benchmark.py'))):
                raise ValueError(f'Wrong configuration or runner version: {name}')
            if args.input:
                if (run['query_sha256'] != baseline['query_sha256'] or len(run['results']) != len(baseline['results'])
                        or differences(run['results'], baseline['results'], baseline['scale'])):
                    raise ValueError(f'Results differ from the scaled reference: {name}')
            else:
                validate_runs([baseline, run])
            unit = 1 if platform.system() == 'Darwin' else 1024
            rows.append(dict(engine=engine, threads=threads, shuffle_partitions=partitions,
                             trial=trial, seconds=sum(r['seconds'] for r in run['results']),
                             peak_rss_mb=run['max_rss_os_units']*unit/1e6,
                             shuffle_written_bytes=run['shuffle_bytes_written']))
            save_csv(directory, 'trials.csv', rows)
            print(f'Validated {len(rows)}/{total}: {name}', flush=True)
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
    save_csv(directory, 'summary.csv', summary)


if __name__ == '__main__':
    main()
