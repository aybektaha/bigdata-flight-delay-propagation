"""Compare the annual Parquet inputs with the 2022 pilot schema."""
import argparse
import calendar
import json
from collections import Counter
from datetime import date
from pathlib import Path

import duckdb
import pyarrow
import pyarrow.parquet as pq

from src.airport_zones import file_hash

FIELDS = ('FlightDate', 'Tail_Number', 'Origin', 'Dest', 'Operating_Airline',
          'OriginAirportID', 'DestAirportID', 'Cancelled', 'Diverted', 'CRSDepTime',
          'CRSArrTime', 'DepTime', 'ArrTime', 'CRSElapsedTime', 'ActualElapsedTime',
          'DepDelay', 'ArrDelay')


def audit(path, year, reference, connection):
    schema = pq.read_schema(path)
    types = {field.name: str(field.type) for field in schema}
    flights = connection.read_parquet(str(path))
    flights.create_view('flights', replace=True)
    daily = dict(connection.execute("""
        SELECT CAST(FlightDate AS DATE), count(*) FROM flights GROUP BY 1
    """).fetchall())
    month_rows = Counter()
    for day, count in daily.items():
        if day is None or day.year != year:
            raise ValueError(f'Unexpected FlightDate in {path.name}: {day}')
        month_rows[day.month] += count

    monthly = []
    for month in range(1, 8 if year == 2022 else 13):
        missing = [n for n in range(1, calendar.monthrange(year, month)[1] + 1)
                   if date(year, month, n) not in daily]
        monthly.append(dict(month=month, rows=month_rows[month], missing_days=missing))
    if sum(m['rows'] for m in monthly) != pq.ParquetFile(path).metadata.num_rows:
        raise ValueError(f'Monthly rows do not reconcile in {path.name}')

    expressions = []
    for field in FIELDS:
        if field not in types:
            continue
        condition = f'"{field}" IS NULL'
        if field in ('Tail_Number', 'Origin', 'Dest', 'Operating_Airline'):
            condition += f""" OR trim("{field}") = ''"""
        expressions.append(f'count(*) FILTER (WHERE {condition}) AS "{field}"')
    missing_counts = connection.execute('SELECT ' + ', '.join(expressions) + ' FROM flights')
    missing_fields = dict(zip([c[0] for c in missing_counts.description], missing_counts.fetchone()))
    bad_partition = connection.execute("""
        SELECT count(*) FROM flights WHERE Year IS DISTINCT FROM year(FlightDate)
            OR Month IS DISTINCT FROM month(FlightDate)
    """).fetchone()[0]
    landing_values = connection.execute("""
        SELECT DivAirportLandings, count(*) FROM flights GROUP BY 1 ORDER BY 1
    """).fetchall()
    return dict(year=year, sha256=file_hash(path), schema=types,
                same_order=schema.names == reference.names,
                absent=sorted(set(reference.names) - set(schema.names)),
                extra=sorted(set(schema.names) - set(reference.names)),
                type_changes={f.name: [str(f.type), types[f.name]] for f in reference
                              if f.name in types and str(f.type) != types[f.name]},
                monthly=monthly, missing_fields=missing_fields,
                partition_key_mismatches=bad_partition, landing_value_counts=landing_values)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw-dir', type=Path, default=Path('data/raw'))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    reference = pq.read_schema(args.raw_dir / 'Combined_Flights_2022.parquet')
    with duckdb.connect() as connection:
        results = [audit(args.raw_dir / f'Combined_Flights_{year}.parquet', year,
                         reference, connection) for year in range(2018, 2023)]
    report = dict(reference_year=2022, code_sha256=file_hash(Path(__file__)),
                  duckdb=duckdb.__version__, pyarrow=pyarrow.__version__, files=results)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')


if __name__ == '__main__':
    main()
