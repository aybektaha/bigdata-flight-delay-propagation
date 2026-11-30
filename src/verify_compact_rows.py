"""Check the saved compact partitions against every source row, including exclusions."""
import json
from pathlib import Path

import duckdb

from src.airport_zones import file_hash
from src.multiyear_utc import ROOT


def main():
    output = ROOT/'compact_validation.json'
    if output.exists():
        raise FileExistsError(output)
    results = []
    for year in range(2018, 2023):
        stage = ROOT/f'utc_{year}'
        inputs = sorted((stage/'parts').glob('*/*.parquet'))
        report = json.loads((stage/'report.json').read_text())
        raw = Path('data/raw')/report['preparation']['input']['filename']
        if file_hash(raw) != report['preparation']['input']['sha256']:
            raise ValueError(f'{year}: source changed')
        with duckdb.connect(config={'threads':'2','memory_limit':'700MB'}) as db:
            db.read_parquet(str(raw), file_row_number=True).create_view('source')
            db.read_parquet([str(p) for p in inputs], hive_partitioning=True).create_view('compact')
            rows, errors = db.execute("""SELECT count(*), count(*) FILTER (WHERE
                r.file_row_number IS NULL OR c.id IS NULL OR c.yr IS DISTINCT FROM r.Year
                OR c.day IS DISTINCT FROM CAST(r.FlightDate AS DATE)
                OR c.tail IS DISTINCT FROM r.Tail_Number OR c.orig IS DISTINCT FROM r.Origin
                OR c.dest IS DISTINCT FROM r.Dest OR c.carrier IS DISTINCT FROM r.Operating_Airline
                OR c.bucket IS DISTINCT FROM hash(r.Tail_Number)%16
                OR c.local_hour IS DISTINCT FROM (r.CRSArrTime::INT // 100)%24
                OR c.in_delay IS DISTINCT FROM r.ArrDelay::BIGINT
                OR c.out_delay IS DISTINCT FROM r.DepDelay::BIGINT)
                FROM source r FULL JOIN compact c ON r.file_row_number=c.id""").fetchone()
            counts = dict(db.execute('SELECT status,count(*) FROM compact GROUP BY status').fetchall())
        if rows != report['compact_rows'] or errors or counts != report['validation']['status_counts']:
            raise ValueError(f'{year}: compact row validation failed')
        results.append(dict(year=year, rows=rows, errors=errors, report_sha256=file_hash(stage/'report.json'),
                            files={str(p.relative_to(stage)):file_hash(p) for p in inputs}))
    output.write_text(json.dumps(results, indent=2)+'\n')


if __name__ == '__main__':
    main()
