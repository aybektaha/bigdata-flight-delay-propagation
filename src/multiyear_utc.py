"""Validate annual preparations, then keep a compact projection for both engines."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from src.airport_zones import file_hash
from src.prepare_timestamps import prepare
from src.validate_timestamps import validate

ROOT = Path('data/processed/multiyear_v1')
BUCKETS = 16


def run(year):
    output = ROOT / f'utc_{year}'
    if output.exists():
        raise FileExistsError(output)
    raw = Path(f'data/raw/Combined_Flights_{year}.parquet')
    mapping = Path(f'data/processed/annual_zone_maps_v1/{year}.json')
    with TemporaryDirectory(dir=ROOT) as tmp:
        stage = Path(tmp) / 'stage'
        stage.mkdir()
        if year == 2022:
            full = Path('data/processed/2022_timestamps_v1')
        else:
            full = Path(tmp) / 'full'
            prepare(raw, mapping, full)
        checks = validate(raw, full)
        prepared = json.loads((full / 'report.json').read_text())
        with duckdb.connect(config={'threads': '2'}) as db:
            db.read_parquet(str(full/'flights.parquet')).create_view('f')
            db.execute("""COPY (SELECT Year AS yr, source_row_number AS id, FlightDate::DATE AS day,
                Tail_Number AS tail, Origin AS orig, Dest AS dest, Operating_Airline AS carrier,
                has_tail_number AS has_tail, timestamp_status AS status,
                epoch(scheduled_departure_utc)::BIGINT // 60 AS sd,
                epoch(scheduled_arrival_utc)::BIGINT // 60 AS sa,
                epoch(actual_departure_utc)::BIGINT // 60 AS dep,
                epoch(actual_arrival_utc)::BIGINT // 60 AS arr,
                ArrDelay::BIGINT AS in_delay, DepDelay::BIGINT AS out_delay,
                (CRSArrTime::INT // 100) % 24 AS local_hour,
                (hash(Tail_Number) % 16)::INT AS bucket FROM f)
                TO ? (FORMAT PARQUET, PARTITION_BY(bucket), COMPRESSION ZSTD)""", [str(stage/'parts')])
            n = db.read_parquet(str(stage/'parts/*/*.parquet')).count('*').fetchone()[0]
            if n != checks['validated_rows']:
                raise ValueError('Compact row count differs')
        report = dict(validation=checks, preparation=prepared, compact_rows=n,
                      projection_code=file_hash(Path(__file__)))
        (stage/'report.json').write_text(json.dumps(report, indent=2)+'\n')
        stage.rename(output)


if __name__ == '__main__':
    ROOT.mkdir(parents=True, exist_ok=True)
    for y in range(2018, 2023):
        if not (ROOT/f'utc_{y}'/'report.json').is_file():
            run(y)
