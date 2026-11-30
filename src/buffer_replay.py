"""Replay three scheduling rules on a later period with frozen estimates."""
import json
from decimal import Decimal
from pathlib import Path

import duckdb

from src.airport_zones import file_hash
from src.multiyear_utc import ROOT, BUCKETS


def records(cursor):
    names = [c[0] for c in cursor.description]
    return [{name: float(value) if isinstance(value, Decimal) else value
             for name, value in zip(names, row)} for row in cursor.fetchall()]


def evaluate(db, percentile):
    db.execute("""CREATE OR REPLACE TEMP TABLE turns AS
        SELECT dest, carrier, quantile_disc(actual_gap, 0.10) AS turn
        FROM eligible WHERE yr <= 2020 AND abs(in_delay) <= 15 AND actual_gap BETWEEN 1 AND 240
        GROUP BY GROUPING SETS ((dest, carrier), (dest), ())
        HAVING count(*) >= 100""")
    db.execute(f"""CREATE OR REPLACE TEMP TABLE buffers AS
        SELECT dest, local_hour, quantile_disc(greatest(in_delay,0), {percentile}) AS buffer
        FROM eligible WHERE yr <= 2020 GROUP BY GROUPING SETS ((dest,local_hour), (dest), ())
        HAVING count(*) >= 100""")
    db.execute("""CREATE OR REPLACE TEMP TABLE scoring AS
        SELECT e.*, coalesce(t.turn,a.turn,g.turn) AS turn, f.buffer AS fixed,
            coalesce(b.buffer,f.buffer) AS airport, coalesce(h.buffer,b.buffer,f.buffer) AS airport_hour,
            t.turn IS NULL AS turn_fallback, b.buffer IS NULL AS airport_fallback,
            h.buffer IS NULL AS hour_fallback
        FROM eligible e
        CROSS JOIN (SELECT turn FROM turns WHERE dest IS NULL) g
        CROSS JOIN (SELECT buffer FROM buffers WHERE dest IS NULL) f
        LEFT JOIN turns t ON e.dest=t.dest AND e.carrier=t.carrier
        LEFT JOIN turns a ON e.dest=a.dest AND a.carrier IS NULL
        LEFT JOIN buffers b ON e.dest=b.dest AND b.local_hour IS NULL
        LEFT JOIN buffers h ON e.dest=h.dest AND e.local_hour=h.local_hour
        WHERE yr >= 2021""")
    # Calibrate extra scheduled minutes on 2021, without using 2022 outcomes.
    calibration = {}
    for name in ('fixed', 'airport', 'airport_hour'):
        histogram = db.execute(f"""SELECT {name}, scheduled_gap-turn, count(*)
            FROM scoring WHERE yr=2021 GROUP BY ALL""").fetchall()

        def added(scale):
            return sum(max(0, turn_buffer * scale - spare) * count
                       for turn_buffer, spare, count in histogram)

        scale = 1.
        if name == 'fixed':
            target = added(1.)
        else:
            lo, hi = 0., 1.
            while added(hi) < target and hi < 1024:
                hi *= 2
            if not added(lo) <= target <= added(hi):
                raise ValueError('Cannot match the fixed policy calibration budget')
            for _ in range(45):
                mid = (lo + hi) / 2
                if added(mid) < target:
                    lo = mid
                else:
                    hi = mid
            scale = (lo + hi) / 2
        calibration[name] = dict(scale=scale, validation_added_minutes=added(scale))
    output = []
    for name in ('unchanged', *calibration):
        buffer = ('scheduled_gap' if name == 'unchanged' else
                  f'greatest(scheduled_gap,turn+{name}*{calibration[name]["scale"]})')
        result = records(db.execute(f"""WITH replay AS (
            SELECT *, {buffer} AS planned FROM scoring WHERE yr=2022)
            SELECT count(*) AS pairs, avg(planned-scheduled_gap) AS mean_extra_ground,
                sum(planned-scheduled_gap) AS total_extra_ground,
                avg(greatest(0,in_delay+turn-planned)) AS mean_modeled_departure_delay,
                avg((in_delay+turn>planned)::INT) AS modeled_late_fraction,
                avg(greatest(0,planned-turn-in_delay)) AS mean_modeled_unused_ground,
                avg(greatest(next_delay,0)) AS observed_positive_departure_delay,
                avg(abs(greatest(next_delay,0)-greatest(0,in_delay+turn-scheduled_gap))) AS unchanged_model_mae,
                sum(turn_fallback::INT) AS turn_fallback_pairs, sum(hour_fallback::INT) AS hour_fallback_pairs,
                sum(airport_fallback::INT) AS airport_fallback_pairs
            FROM replay"""))[0]
        output.append(dict(policy=name, **result))
    return dict(training_percentile=percentile, fixed_buffer_minutes=db.execute(
        'SELECT buffer FROM buffers WHERE dest IS NULL').fetchone()[0],
        calibration=calibration, policies=output)


def main():
    files = sorted((ROOT/'decisions').glob('part-*.parquet'))
    if len(files) != BUCKETS:
        raise ValueError('Complete the verified pairing run first')
    output = ROOT/'buffer_replay.json'
    if output.exists():
        raise FileExistsError(output)
    with duckdb.connect(config={'threads':'2','memory_limit':'1GB'}) as db:
        db.read_parquet([str(p) for p in files]).create_view('pairs')
        db.execute("""CREATE TEMP VIEW eligible AS SELECT * FROM pairs WHERE guarded='linked'
            AND yr=next_year AND carrier=next_carrier AND carrier IS NOT NULL AND dest IS NOT NULL
            AND local_hour BETWEEN 0 AND 23 AND scheduled_gap BETWEEN 1 AND 240
            AND in_delay IS NOT NULL AND next_delay IS NOT NULL""")
        eligible = records(db.execute('SELECT yr,count(*) AS pairs FROM eligible GROUP BY yr ORDER BY yr'))
        report = dict(eligible=eligible, scenarios=[evaluate(db,q) for q in (0.75,0.90)],
                      code_sha256=file_hash(Path(__file__)), inputs={p.name:file_hash(p) for p in files})
    output.write_text(json.dumps(report, indent=2)+'\n')


if __name__ == '__main__':
    main()
