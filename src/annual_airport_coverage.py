"""Check annual flight endpoints against the reviewed 2022 airport lookup."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from src.airport_zones import file_hash, load_mapping
from src.timezones import load_zone


def audit_year(connection, path, zones, reference_ids, source):
    routes = connection.read_parquet(str(path))
    routes.create_view('flights', replace=True)
    totals = Counter()
    endpoints = defaultdict(Counter)
    for origin, oid, dest, did, rows, completed in connection.execute("""
        SELECT Origin, OriginAirportID, Dest, DestAirportID, count(*),
            count(*) FILTER (WHERE NOT Cancelled AND NOT Diverted)
        FROM flights GROUP BY ALL
    """).fetchall():
        misses = 0
        for role, code, airport_id in [('origin', origin, oid), ('destination', dest, did)]:
            if not code or airport_id is None:
                status = 'missing_identifier'
            elif code not in zones:
                status = 'absent_code'
            elif airport_id not in reference_ids[code]:
                status = 'different_id'
            else:
                status = 'matched'
            endpoint = endpoints[(code, airport_id, status)]
            endpoint[role] += rows
            misses += status != 'matched'
        totals['rows'] += rows
        totals['completed'] += completed
        totals['affected'] += rows if misses else 0
        totals['affected_completed'] += completed if misses else 0
        totals['both_endpoints_affected'] += rows if misses == 2 else 0

    exceptions = []
    for (code, airport_id, status), counts in endpoints.items():
        if status == 'matched':
            continue
        candidates = source.get(code, [])
        for row in candidates:
            load_zone(row['tz'])
        exceptions.append(dict(code=code, airport_id=airport_id, status=status,
                               origin=counts['origin'], destination=counts['destination'],
                               reference_ids=reference_ids.get(code, []),
                               source_candidates=[{'name': r['name'], 'zone': r['tz']} for r in candidates]))
    return dict(rows=dict(totals), codes=len({key[0] for key in endpoints}),
                exceptions=sorted(exceptions, key=lambda r: (str(r['code']), str(r['airport_id']))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw-dir', type=Path, default=Path('data/raw'))
    parser.add_argument('--map', type=Path, default=Path('reference/airport_timezones.json'))
    parser.add_argument('--source', type=Path, default=Path('data/reference/airportsdata/airports.csv'))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError('Choose a new output path')
    zones = load_mapping(args.map)
    reference = json.loads(args.map.read_text())
    if file_hash(args.source) != reference['source']['files']['airports.csv']['sha256']:
        raise ValueError('Airport source hash mismatch')
    source = defaultdict(list)
    with args.source.open(newline='', encoding='utf8') as stream:
        for row in csv.DictReader(stream):
            source[row['iata']].append(row)
    results = {}
    with duckdb.connect() as connection:
        for year in range(2018, 2023):
            path = args.raw_dir / f'Combined_Flights_{year}.parquet'
            entry = audit_year(connection, path, zones, reference['bts_airport_ids'], source)
            entry['sha256'] = file_hash(path)
            results[year] = entry
    if results[2022]['sha256'] != reference['input']['sha256'] or results[2022]['rows']['affected']:
        raise ValueError('2022 control differs from the reference')
    report = dict(years=results, map_sha256=file_hash(args.map), source_sha256=file_hash(args.source),
                  code_sha256=file_hash(Path(__file__)), duckdb=duckdb.__version__,
                  timezone_data=reference['timezone_data'])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')


if __name__ == '__main__':
    main()
