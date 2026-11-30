"""Summarize observed delay changes for the population used in the buffer replay."""
import json
from pathlib import Path

import duckdb

from src.airport_zones import file_hash
from src.buffer_replay import records
from src.multiyear_utc import ROOT


def main():
    output = ROOT/'observations.json'
    if output.exists():
        raise FileExistsError(output)
    replay_path = ROOT/'buffer_replay.json'
    replay = json.loads(replay_path.read_text())
    files = [ROOT/'decisions'/name for name in replay['inputs']]
    if any(file_hash(p) != replay['inputs'][p.name] for p in files):
        raise ValueError('Pair files changed after the replay')
    with duckdb.connect(config={'threads':'2', 'memory_limit':'700MB'}) as db:
        db.read_parquet([str(p) for p in files]).create_view('pairs')
        intervals = records(db.execute("""SELECT CASE WHEN actual_gap<=240 THEN 'standard'
            WHEN actual_gap<480 THEN 'extended' ELSE 'overnight_or_longer' END AS ground_class,
            count(*) AS pairs FROM pairs WHERE guarded='linked' GROUP BY ALL ORDER BY 1"""))
        db.execute("""CREATE TEMP VIEW eligible AS SELECT * FROM pairs WHERE guarded='linked'
            AND yr=next_year AND carrier=next_carrier AND dest IS NOT NULL
            AND scheduled_gap BETWEEN 1 AND 240 AND local_hour BETWEEN 0 AND 23
            AND in_delay IS NOT NULL AND next_delay IS NOT NULL""")
        annual = records(db.execute('SELECT yr,count(*) AS pairs FROM eligible GROUP BY yr ORDER BY yr'))
        if annual != replay['eligible']:
            raise ValueError('Replay and observational populations differ')
        db.execute("""CREATE TEMP VIEW grouped AS SELECT *, CASE
            WHEN scheduled_gap<30 THEN '1-29' WHEN scheduled_gap<45 THEN '30-44'
            WHEN scheduled_gap<60 THEN '45-59' WHEN scheduled_gap<120 THEN '60-119'
            ELSE '120-240' END AS gap_band, CASE WHEN in_delay<=0 THEN 'early_or_on_time'
            WHEN in_delay<=15 THEN '1-15' WHEN in_delay<=60 THEN '16-60' ELSE '61+' END AS delay_band
            FROM eligible""")
        metrics = """count(*) AS pairs, avg(next_delay-in_delay) AS signed_change,
            avg((next_delay>0)::INT) AS next_late_fraction"""
        groups = records(db.execute(f"""SELECT yr, gap_band, delay_band, {metrics} FROM grouped
            GROUP BY GROUPING SETS ((yr,gap_band,delay_band), (gap_band,delay_band))
            ORDER BY yr,gap_band,delay_band"""))
        hubs = records(db.execute(f"""WITH busiest AS (SELECT dest FROM grouped GROUP BY dest
            ORDER BY count(*) DESC,dest LIMIT 5) SELECT dest,gap_band,delay_band,{metrics}
            FROM grouped JOIN busiest USING(dest) GROUP BY ALL ORDER BY dest,gap_band,delay_band"""))
    if sum(r['pairs'] for r in groups if r['yr'] is None) != sum(r['pairs'] for r in annual):
        raise ValueError('Incomplete delay groups')
    output.write_text(json.dumps(dict(ground_classes=intervals, annual=annual, groups=groups,
        busiest_stations=hubs, replay_sha256=file_hash(replay_path), code_sha256=file_hash(Path(__file__))),
        indent=2)+'\n')


if __name__ == '__main__':
    main()
