"""Export the observed 1–15 minute arrival-delay group for the report and dashboard."""
import argparse
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from src.airport_zones import file_hash
from src.multiyear_utc import BUCKETS, ROOT


def export(output):
    observations = json.loads((ROOT / 'observations.json').read_text())
    replay = ROOT / 'buffer_replay.json'
    if file_hash(replay) != observations['replay_sha256']:
        raise ValueError('Observations and replay inputs differ')
    pair_hashes = json.loads(replay.read_text())['inputs']
    flight_hashes = json.loads((ROOT / 'compact_validation.json').read_text())
    with duckdb.connect(config={'threads': '2', 'memory_limit': '700MB'}) as db:
        for bucket in range(BUCKETS):
            pair_file = ROOT / 'decisions' / f'part-{bucket}.parquet'
            if file_hash(pair_file) != pair_hashes[pair_file.name]:
                raise ValueError(f'Unexpected pair file: {pair_file}')
            flights = []
            for year in flight_hashes:
                for path, checksum in year['files'].items():
                    if Path(path).parent.name == f'bucket={bucket}':
                        file = ROOT / f"utc_{year['year']}" / path
                        if file_hash(file) != checksum:
                            raise ValueError(f'Unexpected UTC file: {file}')
                        flights.append(str(file))
            db.read_parquet(flights, hive_partitioning=False).create_view('flights', replace=True)
            db.read_parquet(str(pair_file)).create_view('pairs', replace=True)
            query = """
                SELECT p.yr AS year, month(f.day)<=7 AS jan_jul, dest AS airport,
                    CASE WHEN scheduled_gap<30 THEN '1-29' WHEN scheduled_gap<45 THEN '30-44'
                         WHEN scheduled_gap<60 THEN '45-59' WHEN scheduled_gap<120 THEN '60-119'
                         ELSE '120-240' END AS ground_time_band_min,
                    count(*) AS pairs, count(*) FILTER (WHERE next_delay>0) AS late,
                    sum(next_delay-p.in_delay) AS change_sum
                FROM pairs p JOIN (SELECT yr,id,day FROM flights) f USING(yr,id)
                WHERE guarded='linked' AND p.yr=next_year AND carrier=next_carrier
                  AND dest IS NOT NULL AND scheduled_gap BETWEEN 1 AND 240
                  AND local_hour BETWEEN 0 AND 23 AND p.in_delay BETWEEN 1 AND 15
                  AND next_delay IS NOT NULL
                GROUP BY ALL
            """
            prefix = 'CREATE TEMP TABLE counts AS ' if bucket == 0 else 'INSERT INTO counts '
            db.execute(prefix + query)
        output.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=output) as tmp:
            for filename, dimension, condition in [
                ('table_iii_by_year', 'year', 'true'),
                ('table_iii_jan_jul', 'year', 'jan_jul'),
                ('airport_ground_time', 'airport', 'true'),
            ]:
                cursor = db.execute(f"""SELECT {dimension}, ground_time_band_min,
                    sum(pairs)::BIGINT AS pairs, sum(late)::BIGINT AS next_late_pairs,
                    100.0*sum(late)/sum(pairs) AS next_late_pct,
                    sum(change_sum)/sum(pairs) AS mean_delay_change_min
                    FROM counts WHERE {condition} GROUP BY 1,2
                    ORDER BY 1,split_part(ground_time_band_min,'-',1)::INT""")
                rows = cursor.fetchall()
                with (Path(tmp) / (filename+'.csv')).open('w', newline='') as stream:
                    writer = csv.writer(stream)
                    writer.writerow([col[0] for col in cursor.description])
                    writer.writerows(rows)
                if filename == 'table_iii_by_year':
                    expected = {(r['yr'], r['gap_band']): r for r in observations['groups']
                                if r['yr'] and r['delay_band'] == '1-15'}
                    if len(rows) != len(expected):
                        raise ValueError('Unexpected annual groups')
                    for year, band, pairs, late, _, change in rows:
                        ref = expected[year, band]
                        if (pairs != ref['pairs'] or late != round(pairs*ref['next_late_fraction'])
                                or abs(change-ref['signed_change']) > 1e-9):
                            raise ValueError(f'Annual result differs: {year}, {band}')
            for file in Path(tmp).glob('*.csv'):
                file.replace(output / file.name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    export(parser.parse_args().output)
