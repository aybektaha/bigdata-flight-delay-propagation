"""Build input-specific airport maps and check coverage for each annual file."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from src.airport_zones import build_mapping, file_hash, load_mapping
from src.prepare_timestamps import INPUT_FIELDS
from src.timestamps import reconstruct
from src.timezones import load_zone


def run(raw_dir, output):
    if output.exists():
        raise FileExistsError('Choose a fresh output directory')
    pilot = Path('reference/airport_timezones.json')
    original = load_mapping(pilot)
    template = json.loads(pilot.read_text())
    source_path = Path('data/reference/airportsdata/airports.csv')
    if file_hash(source_path) != template['source']['files']['airports.csv']['sha256']:
        raise ValueError('Airport CSV differs from the pilot reference')
    with source_path.open(newline='', encoding='utf8') as stream:
        catalog = list(csv.DictReader(stream))
    rule = json.loads(Path('reference/isn_historical_zone.json').read_text())
    load_zone(rule['zone'])
    output.parent.mkdir(parents=True, exist_ok=True)
    summary = {}
    with TemporaryDirectory(dir=output.parent) as tmp, duckdb.connect() as db:
        stage = Path(tmp) / 'maps'
        stage.mkdir()
        for year in range(2018, 2023):
            path = raw_dir / f'Combined_Flights_{year}.parquet'
            db.read_parquet(str(path)).create_view('flights', replace=True)
            points = db.sql("""SELECT Origin, OriginAirportID FROM flights UNION
                               SELECT Dest, DestAirportID FROM flights""").fetchall()
            ids = defaultdict(set)
            for code, number in points:
                if not code or number is None:
                    raise ValueError('Missing airport identifier')
                ids[code].add(number)
                if code in original and number not in template['bts_airport_ids'][code]:
                    raise ValueError(f'Unexpected BTS ID for {code}')
            new = sorted(ids.keys() - original.keys())
            direct = {code: ids[code] for code in new if code != rule['iata']}
            zones, _ = build_mapping(direct, catalog, {})
            zones.update({code: original[code] for code in ids.keys() & original.keys()})
            if rule['iata'] in ids:
                first, last = db.execute("""SELECT min(FlightDate)::DATE, max(FlightDate)::DATE
                    FROM flights WHERE Origin=? OR Dest=?""", [rule['iata']]*2).fetchone()
                if (ids[rule['iata']] != {rule['bts_airport_id']}
                        or first < date.fromisoformat(rule['first_reviewed_date'])
                        or last >= date.fromisoformat(rule['closed_on'])):
                    raise ValueError('ISN identity or dates fall outside the review')
                zones[rule['iata']] = rule['zone']
            if set(zones) != set(ids):
                raise ValueError('Uncovered airport')
            digest = file_hash(path)
            if year == 2022 and (zones != original or digest != template['input']['sha256']):
                raise ValueError('2022 control changed')
            doc = dict(input={'filename': path.name, 'sha256': digest}, zones=zones,
                       timezone_data=template['timezone_data'], pilot_sha256=file_hash(pilot),
                       source=template['source'], bts_airport_ids={k: sorted(v) for k,v in ids.items()},
                       new_direct=sorted(direct), historical_rule=rule if 'ISN' in ids else None)
            mapping_path = stage / f'{year}.json'
            mapping_path.write_text(json.dumps(doc, indent=2, sort_keys=True)+'\n')
            mapped = load_mapping(mapping_path)
            checks = Counter()
            if new:
                result = db.execute('SELECT '+', '.join(INPUT_FIELDS)+
                                    ' FROM flights WHERE Origin IN (SELECT unnest(?))'
                                    ' OR Dest IN (SELECT unnest(?))', [new, new])
                for batch in iter(lambda: result.fetchmany(5000), []):
                    for values in batch:
                        checks[reconstruct(dict(zip(INPUT_FIELDS, values)), mapped)['status']] += 1
            summary[year] = dict(codes=len(ids), added=new, new_airport_flight_checks=checks,
                                 map_sha256=file_hash(mapping_path))
        (stage/'report.json').write_text(json.dumps(summary, indent=2)+'\n')
        stage.rename(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw-dir', type=Path, default=Path('data/raw'))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    run(args.raw_dir, args.output)
