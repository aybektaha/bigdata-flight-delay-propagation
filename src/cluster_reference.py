"""Save the DuckDB reference for cluster runs and derive the references for scaled data."""
import argparse
import hashlib
import json
import platform
from pathlib import Path

import duckdb
import pyarrow.parquet as pq

from src.cluster_benchmark import BUCKETS, SUMMARY, YEARS, differences, text_hash

QUERY = Path(__file__).with_name('multiyear_pairs.sql')
TOTALS = ('n', 'ids', 'next_ids', 'actual_minutes', 'scheduled_minutes')


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def measure(db, sql):
    cursor = db.execute(sql)
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def read_group(db, root, bucket):
    paths = sorted(root.glob(f'utc_*/parts/bucket={bucket}/*.parquet'))
    if {p.parents[2].name for p in paths} != {f'utc_{y}' for y in YEARS}:
        raise ValueError(f'Incomplete input: bucket {bucket}')
    db.read_parquet([str(p) for p in paths], hive_partitioning=False).create_view('flights', replace=True)
    return dict(bucket=bucket, files=len(paths), bytes=sum(p.stat().st_size for p in paths),
                rows=sum(pq.ParquetFile(p).metadata.num_rows for p in paths),
                groups=measure(db, SUMMARY.format(query=QUERY.read_text())))


def save(report, output):
    with output.open('x') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')


def scaled_reference(reference, scale, name, sha256):
    """Copies never link to each other, so every count and sum grows by the scale."""
    if 'scale' in reference or scale < 2:
        raise ValueError('Derive a scale of 2 or more from the original reference')
    return dict(scale=scale, derived_from=dict(name=name, sha256=sha256),
                rule=f"rows, {', '.join(TOTALS)} of the original reference times {scale}",
                query_sha256=reference['query_sha256'], code_sha256=text_hash(Path(__file__).read_bytes()),
                results=[dict(bucket=r['bucket'], rows=r['rows']*scale, groups=[
                    {k: v*scale if k in TOTALS and v is not None else v for k, v in group.items()}
                    for group in r['groups']]) for r in reference['results']])


def derive(base, scale, output):
    saved = base.read_bytes()
    reference = json.loads(saved)
    if text_hash(QUERY.read_bytes()) != reference['query_sha256']:
        raise ValueError('SQL differs from the reference')
    save(scaled_reference(reference, scale, base.name, text_hash(saved)), output)
    print(f'Derived scale {scale} from {base.name}')


def check(root, reference_path):
    """Run the real query on scaled data and compare it with the derived reference."""
    manifest = json.loads((root / 'manifest.json').read_text())
    reference = json.loads(reference_path.read_text())
    if manifest['scale'] != reference.get('scale') or text_hash(QUERY.read_bytes()) != reference['query_sha256']:
        raise ValueError('Data, SQL and reference do not belong together')
    with duckdb.connect(config={'memory_limit': '4GB'}) as db:
        results = [read_group(db, root, bucket) for bucket in range(manifest['buckets'])]
    problems = differences(results, reference['results'], manifest['scale'])
    if problems:
        raise SystemExit(f'Results differ from the derived reference: {problems}')
    print(f"Scale {manifest['scale']}: {len(results)} groups, {sum(r['rows'] for r in results)} rows and "
          f"{sum(len(r['groups']) for r in results)} result rows match")


def run(root, output):
    if output.exists():
        raise FileExistsError(output)
    for line in (root / 'SHA256SUMS').read_text().splitlines():
        expected, name = line.split(None, 1)
        if file_hash(root / name) != expected:
            raise ValueError(f'Input changed: {name}')
    results = []
    with duckdb.connect(config={'threads': '2', 'memory_limit': '1GB'}) as db:
        for bucket in range(BUCKETS):
            results.append(read_group(db, root, bucket))
            print(f"bucket {bucket}: {len(results[-1]['groups'])} groups", flush=True)
    report = dict(engine='duckdb', version=duckdb.__version__, platform=platform.platform(),
                  query_sha256=text_hash(QUERY.read_bytes()),
                  code_sha256=text_hash(Path(__file__).read_bytes()),
                  input_reports={y: file_hash(root / f'utc_{y}/report.json') for y in YEARS},
                  results=results)
    save(report, output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Directory holding utc_YYYY/ and SHA256SUMS')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--scale', type=int, help='Derive this scale from cluster_reference.json in root')
    parser.add_argument('--check', type=Path, metavar='REFERENCE',
                        help='Compare the scaled data in root with this derived reference')
    args = parser.parse_args()
    if args.check:
        check(args.root, args.check)
    elif args.scale:
        derive(args.root / 'cluster_reference.json', args.scale,
               args.output or args.root / f'cluster_reference_s{args.scale}.json')
    else:
        run(args.root, args.output or args.root / 'cluster_reference.json')
