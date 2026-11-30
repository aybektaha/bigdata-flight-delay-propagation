"""Round-trip compact UTC minutes to the four source airport clocks."""
import json
from datetime import datetime, timezone

import duckdb

from src.airport_zones import file_hash, load_mapping
from src.multiyear_utc import ROOT
from src.timezones import load_zone
from pathlib import Path


def offset_case(field, zone_field, zones, first, last):
    clauses = []
    for name in sorted(set(zones.values())):
        zone = load_zone(name)

        def offset(minute):
            instant = datetime.fromtimestamp(minute * 60, tz=timezone.utc)
            return int(instant.astimezone(zone).utcoffset().total_seconds() / 60)

        previous = offset(first)
        changes = []
        for hour in range(first + 60, last + 61, 60):
            current = offset(hour)
            if current != previous:
                boundary = next(m for m in range(hour-59, hour+1) if offset(m) != previous)
                changes.append(f'WHEN {field} < {boundary} THEN {previous}')
                previous = current
        value = f"CASE {' '.join(changes)} ELSE {previous} END" if changes else str(previous)
        clauses.append(f"WHEN '{name}' THEN {value}")
    return f"CASE {zone_field} {' '.join(clauses)} END"


def validate(year):
    mapping = Path(f'data/processed/annual_zone_maps_v1/{year}.json')
    zones = load_mapping(mapping)
    year_dir = ROOT / f'utc_{year}'
    prep = json.loads((year_dir/'report.json').read_text())['preparation']
    raw = Path(f'data/raw/Combined_Flights_{year}.parquet')
    if file_hash(raw) != prep['input']['sha256']:
        raise ValueError('Unexpected source file')
    with duckdb.connect(config={'threads':'2','memory_limit':'800MB'}) as db:
        db.read_parquet(str(raw), file_row_number=True).create_view('raw')
        db.read_parquet(str(year_dir/'parts/*/*.parquet')).create_view('compact')
        db.execute('CREATE TEMP TABLE airport(code VARCHAR, zone VARCHAR)')
        db.executemany('INSERT INTO airport VALUES (?,?)', zones.items())
        first,last = db.execute('SELECT min(least(sd,sa,dep,arr)),max(greatest(sd,sa,dep,arr)) FROM compact').fetchone()
        start, end = first//60*60, (last//60+1)*60
        checks = []
        for field, clock, zone in [('sd','CRSDepTime','o.zone'),('sa','CRSArrTime','d.zone'),
                                   ('dep','DepTime','o.zone'),('arr','ArrTime','d.zone')]:
            offset = offset_case(field,zone,zones,start,end)
            expected = f'({clock}::BIGINT // 100 * 60 + {clock}::BIGINT % 100)'
            if field == 'sd':
                expected += " + date_diff('day', DATE '1970-01-01', FlightDate::DATE)*1440"
                observed = f'({field} + ({offset}))'
            else:
                expected = f'({expected}) % 1440'
                observed = f'({field} + ({offset})) % 1440'
            checks.append(f'{observed} IS DISTINCT FROM ({expected})')
        verified, errors = db.execute(f"""SELECT count(*),count(*) FILTER (WHERE {' OR '.join(checks)})
            FROM raw JOIN compact ON file_row_number=id
            LEFT JOIN airport o ON raw.Origin=o.code LEFT JOIN airport d ON raw.Dest=d.code
            WHERE status='consistent_candidate'""").fetchone()
        if errors or verified != prep['status_counts']['consistent_candidate']:
            raise ValueError(f'{year}: checked {verified}, errors {errors}')
        return dict(year=year, accepted_checked=verified, four_clock_errors=errors)


if __name__ == '__main__':
    output = ROOT/'clock_validation.json'
    results = [validate(year) for year in range(2018,2023)]
    with output.open('x') as stream:
        json.dump(results, stream, indent=2)
        stream.write('\n')
