"""Write and check one Parquet partition per source year and month."""
import argparse
import json
import tempfile
from pathlib import Path

import duckdb

from src.airport_zones import file_hash


def write_year(db, raw_dir, dataset, audit):
    year = audit['year']
    source = raw_dir / f'Combined_Flights_{year}.parquet'
    if file_hash(source) != audit['sha256'] or audit['partition_key_mismatches']:
        raise ValueError(f'{year}: source or partition keys differ from the audit')
    if any(value is not None and int(value) != value for value, _ in audit['landing_value_counts']):
        raise ValueError(f'{year}: fractional landing count')
    incoming = db.read_parquet(str(source), file_row_number=True)
    incoming.create_view('annual', replace=True)
    db.execute('''COPY (SELECT * EXCLUDE (file_row_number)
                   REPLACE (CAST(DivAirportLandings AS BIGINT) AS DivAirportLandings),
                   file_row_number AS source_row_number FROM annual)
                   TO ? (FORMAT PARQUET, PARTITION_BY (Year, Month), COMPRESSION SNAPPY,
                   APPEND)''', [str(dataset)])
    rows = []
    for month in audit['monthly']:
        partition = dataset / f'Year={year}' / f"Month={month['month']}"
        paths = sorted(partition.glob('*.parquet'))
        if not paths:
            raise ValueError(f'Missing partition: {partition}')
        saved = db.read_parquet([str(p) for p in paths], hive_partitioning=True)
        saved.create_view('saved', replace=True)
        if dict(zip(saved.columns, map(str, saved.types)))['DivAirportLandings'] != 'BIGINT':
            raise ValueError('Unexpected landing count type')
        # Compare all values with the source row identified by its file offset.
        fields = audit['schema']
        comparisons = ' OR '.join(f's."{name}" IS DISTINCT FROM a."{name}"' for name in fields)
        original = db.sql('SELECT * FROM annual WHERE Month = ?', params=[month['month']])
        original.create_view('original', replace=True)
        result = db.execute(f'''SELECT count(*), count(*) FILTER (WHERE
            a.file_row_number IS NULL OR s.source_row_number IS NULL OR {comparisons}),
            count(*) FILTER (WHERE s.DivAirportLandings IS NULL)
            FROM original a FULL JOIN saved s ON a.file_row_number = s.source_row_number''').fetchone()
        if result[0] != month['rows'] or result[1]:
            raise ValueError(f'{partition}: expected {month["rows"]} rows, got {result}')
        rows.append(dict(year=year, month=month['month'], rows=result[0],
                         landing_nulls=result[2], errors=result[1],
                         bytes=sum(p.stat().st_size for p in paths), files=len(paths)))
    return rows


def run(raw_dir, audit_path, output):
    if output.exists():
        raise FileExistsError('Choose a new output directory')
    audit = json.loads(audit_path.read_text())
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / 'run'
        dataset = stage / 'flights'
        dataset.mkdir(parents=True)
        rows = []
        with duckdb.connect(config={'threads': '1', 'memory_limit': '1GB',
                                    'temp_directory': str(Path(temp) / 'spill')}) as db:
            for entry in audit['files']:
                rows.extend(write_year(db, raw_dir, dataset, entry))
                print(f"Checked {entry['year']}", flush=True)
        if len(list(dataset.rglob('*.parquet'))) != sum(r['files'] for r in rows):
            raise ValueError('Unexpected output files')
        report = dict(audit_sha256=file_hash(audit_path), code_sha256=file_hash(Path(__file__)),
                      duckdb=duckdb.__version__, partitions=rows,
                      source_hashes={f['year']: f['sha256'] for f in audit['files']})
        (stage / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
        stage.rename(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw-dir', type=Path, default=Path('data/raw'))
    parser.add_argument('--audit', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    run(args.raw_dir, args.audit, args.output)
