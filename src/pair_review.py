"""Compare the baseline with a guarded cross-date linking policy."""

import argparse
import json
import platform
import tempfile
from pathlib import Path

import duckdb

from src.airport_zones import file_hash
from src.quality import query_rows


def build_review(connection):
    connection.execute('''
        CREATE TEMP TABLE review AS
        WITH guarded AS (
            SELECT c.*, EXISTS (
                SELECT 1 FROM flights f
                WHERE f.has_tail_number AND f.Tail_Number = c.Tail_Number
                    AND f.timestamp_status <> 'consistent_candidate'
                    AND f.FlightDate BETWEEN least(c.FlightDate, c.next_flight_date)
                                         AND greatest(c.FlightDate, c.next_flight_date)
            ) AS blocked_date_interval
            FROM candidates c
        )
        SELECT *, CASE
            WHEN next_source_row_number IS NULL THEN 'no_next_flight'
            WHEN touches_blocked_day THEN 'blocked_tail_day'
            WHEN blocked_date_interval THEN 'blocked_date_interval'
            WHEN tied_departure THEN 'tied_departure'
            WHEN touches_overlap THEN 'overlapping_flights'
            WHEN NOT spatial_continuity THEN 'airport_mismatch'
            WHEN actual_ground_minutes <= 0 THEN 'nonpositive_ground_time'
            ELSE 'linked'
        END AS alternative_status
        FROM guarded
    ''')
    connection.execute('''
        CREATE TEMP VIEW cohorts AS
        SELECT 'baseline' AS cohort, * FROM review WHERE pair_status = 'linked'
        UNION ALL
        SELECT 'cross_date_guarded', * FROM review WHERE alternative_status = 'linked'
        UNION ALL
        SELECT 'added_only', * FROM review
        WHERE alternative_status = 'linked' AND pair_status <> 'linked'
    ''')


def summarize(connection):
    return {
        'transitions': query_rows(connection, '''
            SELECT pair_status, alternative_status, count(*) AS pairs
            FROM review GROUP BY ALL ORDER BY 1, 2
        '''),
        'cohorts': query_rows(connection, '''
            SELECT cohort, count(*) AS pairs,
                min(actual_ground_minutes) AS min_actual_minutes,
                median(actual_ground_minutes) AS median_actual_minutes,
                max(actual_ground_minutes) AS max_actual_minutes,
                count(*) FILTER (WHERE actual_ground_minutes < 30) AS under_30_minutes,
                count(*) FILTER (WHERE actual_ground_minutes >= 1440) AS at_least_1440_minutes,
                count(*) FILTER (WHERE scheduled_ground_minutes <= 0) AS nonpositive_scheduled,
                median(ArrDelay) AS median_arrival_delay,
                median(next_dep_delay) AS median_next_departure_delay
            FROM cohorts GROUP BY cohort ORDER BY cohort
        '''),
        'gap_bins': query_rows(connection, '''
            SELECT cohort, CASE
                WHEN actual_ground_minutes <= 5 THEN '01: 1-5'
                WHEN actual_ground_minutes < 15 THEN '02: 6-14'
                WHEN actual_ground_minutes < 30 THEN '03: 15-29'
                WHEN actual_ground_minutes < 60 THEN '04: 30-59'
                WHEN actual_ground_minutes < 120 THEN '05: 60-119'
                WHEN actual_ground_minutes <= 240 THEN '06: 120-240'
                WHEN actual_ground_minutes < 480 THEN '07: 241-479'
                WHEN actual_ground_minutes < 1440 THEN '08: 480-1439'
                ELSE '09: 1440+' END AS actual_gap_bin, count(*) AS pairs
            FROM cohorts GROUP BY ALL ORDER BY 1, 2
        '''),
        'review_airports': query_rows(connection, '''
            SELECT cohort, Dest AS airport, count(*) AS pairs,
                count(*) FILTER (WHERE actual_ground_minutes < 30) AS under_30_minutes,
                count(*) FILTER (WHERE scheduled_ground_minutes <= 0) AS nonpositive_scheduled
            FROM cohorts GROUP BY cohort, Dest
            QUALIFY row_number() OVER (
                PARTITION BY cohort ORDER BY under_30_minutes DESC, Dest
            ) <= 10 ORDER BY cohort, under_30_minutes DESC, airport
        '''),
        'examples': [json.loads(row[0]) for row in connection.execute('''
            WITH tagged AS (
                SELECT *, CASE WHEN actual_ground_minutes < 30 THEN 'short'
                               WHEN actual_ground_minutes >= 1440 THEN 'long'
                               WHEN scheduled_ground_minutes <= 0 THEN 'nonpositive_scheduled'
                               ELSE 'other' END AS review_reason
                FROM cohorts
            )
            SELECT to_json(t) FROM tagged t WHERE review_reason <> 'other'
            QUALIFY row_number() OVER (
                PARTITION BY cohort, review_reason ORDER BY actual_ground_minutes, source_row_number
            ) <= 3 ORDER BY cohort, review_reason, actual_ground_minutes, source_row_number
        ''').fetchall()]
    }


def checked_input(directory):
    report_path = directory / 'report.json'
    report = json.loads(report_path.read_text())
    path = directory / report['output']['filename']
    digest = file_hash(path)
    if digest != report['output']['sha256']:
        raise ValueError('Input file differs from its report')
    return path, report, {'sha256': digest, 'report_sha256': file_hash(report_path)}


def run(input_dir, pair_dir, output_dir):
    if output_dir.exists():
        raise FileExistsError('Choose a new output directory')
    flights, _, flight_provenance = checked_input(input_dir)
    pairs, pair_report, pair_provenance = checked_input(pair_dir)
    if pair_report['input']['sha256'] != flight_provenance['sha256']:
        raise ValueError('Pairs were built from a different timestamp file')
    output_dir.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=output_dir) as temp:
        with duckdb.connect(config={'memory_limit': '1GB', 'temp_directory': temp}) as connection:
            connection.execute("SET TimeZone = 'UTC'")
            connection.read_parquet(str(flights)).create_view('flights')
            connection.read_parquet(str(pairs)).create_view('candidates')
            build_review(connection)
            lost = connection.execute("SELECT count(*) FROM review WHERE pair_status = 'linked' AND alternative_status <> 'linked'").fetchone()[0]
            counts = dict(connection.execute('SELECT pair_status, count(*) FROM review GROUP BY pair_status').fetchall())
            if lost or counts != pair_report['status_counts']:
                raise ValueError('Baseline preservation check failed')
            summary = summarize(connection)
            output = output_dir / 'decisions.parquet'
            connection.execute('''COPY (
                SELECT source_row_number, next_source_row_number, pair_status,
                    blocked_date_interval, alternative_status FROM review ORDER BY source_row_number
            ) TO ? (FORMAT PARQUET, COMPRESSION SNAPPY)''', [str(output)])
    report = {
        'policy': 'cross_date_clean_source_date_interval_v1',
        'inputs': {'timestamps': flight_provenance, 'pairs': pair_provenance},
        'code_sha256': file_hash(Path(__file__)),
        'environment': {'python': platform.python_version(), 'duckdb': duckdb.__version__},
        'baseline_links_lost': lost, **summary,
        'output': {'filename': output.name, 'sha256': file_hash(output), 'bytes': output.stat().st_size},
        'limitations': [
            'Source dates are not event dates; the interval guard cannot catch every spillover.',
            'Unknown-tail and unreported flights remain unresolved.',
            'Gap bins are review categories, not validated turnaround limits.',
            'Both policies select clean records and do not establish complete rotations or causal effects.',
            'Example categories are exclusive: short takes precedence over long, then nonpositive scheduled.'
        ]
    }
    (output_dir / 'report.json').write_text(json.dumps(report, indent=2, default=str) + '\n')
    print(json.dumps({key: report[key] for key in ['baseline_links_lost', 'transitions', 'cohorts']}, indent=2))
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-dir', type=Path, required=True)
    parser.add_argument('--pair-dir', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    run(args.input_dir, args.pair_dir, args.output_dir)
