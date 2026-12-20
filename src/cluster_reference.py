"""Run the pair summaries once in DuckDB and save the reference for cluster runs."""
import argparse
import hashlib
import json
import platform
from pathlib import Path

import duckdb
import pyarrow.parquet as pq

from src.cluster_benchmark import BUCKETS, SUMMARY, YEARS, text_hash

QUERY = Path(__file__).with_name('multiyear_pairs.sql')


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(root, output):
    if output.exists():
        raise FileExistsError(output)
    for line in (root / 'SHA256SUMS').read_text().splitlines():
        expected, name = line.split(None, 1)
        if file_hash(root / name) != expected:
            raise ValueError(f'Input changed: {name}')
    sql = SUMMARY.format(query=QUERY.read_text())
    results = []
    with duckdb.connect(config={'threads': '2', 'memory_limit': '1GB'}) as db:
        for bucket in range(BUCKETS):
            paths = sorted(root.glob(f'utc_*/parts/bucket={bucket}/*.parquet'))
            if {p.parents[2].name for p in paths} != {f'utc_{y}' for y in YEARS}:
                raise ValueError(f'Incomplete input: bucket {bucket}')
            db.read_parquet([str(p) for p in paths], hive_partitioning=False).create_view('flights', replace=True)
            cursor = db.execute(sql)
            names = [column[0] for column in cursor.description]
            groups = [dict(zip(names, row)) for row in cursor.fetchall()]
            results.append(dict(bucket=bucket, files=len(paths), bytes=sum(p.stat().st_size for p in paths),
                                rows=sum(pq.ParquetFile(p).metadata.num_rows for p in paths), groups=groups))
            print(f'bucket {bucket}: {len(groups)} groups', flush=True)
    report = dict(engine='duckdb', version=duckdb.__version__, platform=platform.platform(),
                  query_sha256=text_hash(QUERY.read_bytes()),
                  code_sha256=text_hash(Path(__file__).read_bytes()),
                  input_reports={y: file_hash(root / f'utc_{y}/report.json') for y in YEARS},
                  results=results)
    with output.open('x') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Directory holding utc_YYYY/ and SHA256SUMS')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    run(args.root, args.output or args.root / 'cluster_reference.json')
