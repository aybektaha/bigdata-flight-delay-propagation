"""Build a conservative same-source-date baseline of aircraft flight pairs."""

import argparse
import json
import platform
import tempfile
import time
from pathlib import Path

import duckdb

from src.airport_zones import file_hash
from src.quality import query_rows


def build_candidates(connection):
    connection.execute('''
        CREATE TEMP VIEW tail_days AS
        SELECT Tail_Number, FlightDate, count(*) AS flights,
            count(*) FILTER (WHERE timestamp_status <> 'consistent_candidate') AS flagged_flights
        FROM flights WHERE has_tail_number GROUP BY Tail_Number, FlightDate
    ''')
    # Order all usable timestamps before applying day or route restrictions.
    connection.execute('''
        CREATE TEMP TABLE candidates AS
        WITH valid AS (
            SELECT f.source_row_number, f.Tail_Number, f.FlightDate,
                f.Origin, f.Dest, f.Operating_Airline, f.DepDelay, f.ArrDelay,
                f.scheduled_departure_utc, f.scheduled_arrival_utc,
                f.actual_departure_utc, f.actual_arrival_utc,
                d.flagged_flights > 0 AS blocked_day,
                count(*) OVER (PARTITION BY f.Tail_Number, f.actual_departure_utc) AS departure_ties
            FROM flights f JOIN tail_days d USING (Tail_Number, FlightDate)
            WHERE f.timestamp_status = 'consistent_candidate' AND f.has_tail_number
        ), timed AS (
            SELECT *,
                max(actual_arrival_utc) OVER (
                    PARTITION BY Tail_Number ORDER BY actual_departure_utc, source_row_number
                    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
                ) > actual_departure_utc AS overlaps_earlier,
                actual_arrival_utc > lead(actual_departure_utc) OVER w AS overlaps_next
            FROM valid WINDOW w AS (
                PARTITION BY Tail_Number ORDER BY actual_departure_utc, source_row_number
            )
        ), paired AS (
            SELECT *, lead(struct_pack(
                row_id := source_row_number, flight_date := FlightDate,
                origin := Origin, dest := Dest, carrier := Operating_Airline,
                dep_delay := DepDelay, arr_delay := ArrDelay,
                scheduled_departure := scheduled_departure_utc,
                scheduled_arrival := scheduled_arrival_utc,
                actual_departure := actual_departure_utc, actual_arrival := actual_arrival_utc,
                blocked_day := blocked_day, departure_ties := departure_ties,
                overlaps_earlier := overlaps_earlier, overlaps_next := overlaps_next
            )) OVER (PARTITION BY Tail_Number ORDER BY actual_departure_utc, source_row_number) AS next
            FROM timed
        ), measured AS (
            SELECT source_row_number, next.row_id AS next_source_row_number,
                Tail_Number, FlightDate, next.flight_date AS next_flight_date,
                Origin, Dest, next.origin AS next_origin, next.dest AS next_dest,
                Operating_Airline, next.carrier AS next_operating_airline,
                DepDelay, ArrDelay, next.dep_delay AS next_dep_delay, next.arr_delay AS next_arr_delay,
                scheduled_departure_utc, scheduled_arrival_utc,
                actual_departure_utc, actual_arrival_utc,
                next.scheduled_departure AS next_scheduled_departure_utc,
                next.scheduled_arrival AS next_scheduled_arrival_utc,
                next.actual_departure AS next_actual_departure_utc,
                next.actual_arrival AS next_actual_arrival_utc,
                blocked_day OR coalesce(next.blocked_day, false) AS touches_blocked_day,
                departure_ties > 1 OR coalesce(next.departure_ties > 1, false) AS tied_departure,
                coalesce(overlaps_earlier, false) OR coalesce(overlaps_next, false)
                    OR coalesce(next.overlaps_earlier, false) OR coalesce(next.overlaps_next, false)
                    AS touches_overlap,
                FlightDate IS NOT DISTINCT FROM next.flight_date AS same_source_date,
                Dest IS NOT NULL AND next.origin IS NOT NULL AND Dest = next.origin AS spatial_continuity,
                date_diff('minute', actual_arrival_utc, next.actual_departure) AS actual_ground_minutes,
                date_diff('minute', scheduled_arrival_utc, next.scheduled_departure) AS scheduled_ground_minutes,
                next.dep_delay - ArrDelay AS delay_change_minutes
            FROM paired
        ), classified AS (
            SELECT *, CASE
                WHEN next_source_row_number IS NULL THEN 'no_next_flight'
                WHEN touches_blocked_day THEN 'blocked_tail_day'
                WHEN NOT same_source_date THEN 'different_source_date'
                WHEN tied_departure THEN 'tied_departure'
                WHEN touches_overlap THEN 'overlapping_flights'
                WHEN NOT spatial_continuity THEN 'airport_mismatch'
                WHEN actual_ground_minutes <= 0 THEN 'nonpositive_ground_time'
                ELSE 'linked'
            END AS pair_status
            FROM measured
        )
        SELECT *, pair_status = 'linked' AND scheduled_ground_minutes > 0 AS scheduled_gap_candidate,
            CASE WHEN pair_status <> 'linked' THEN NULL
                 WHEN actual_ground_minutes <= 240 THEN 'up_to_240_minutes'
                 WHEN actual_ground_minutes < 480 THEN 'over_240_under_480_minutes'
                 ELSE 'at_least_480_minutes' END AS ground_time_band
        FROM classified
    ''')


def summarize(connection):
    statuses = dict(connection.execute('SELECT pair_status, count(*) FROM candidates GROUP BY pair_status').fetchall())
    days = query_rows(connection, '''
        SELECT count(*) AS known_tail_days,
            count(*) FILTER (WHERE flagged_flights = 0) AS clean_tail_days,
            sum(flights) FILTER (WHERE flagged_flights = 0) AS flights_in_clean_tail_days
        FROM tail_days
    ''')[0]
    linked = query_rows(connection, '''
        SELECT count(*) AS linked_pairs,
            count(*) FILTER (WHERE scheduled_gap_candidate) AS positive_scheduled_gap_pairs,
            count(*) FILTER (WHERE scheduled_ground_minutes <= 0) AS nonpositive_scheduled_gap_pairs,
            count(*) FILTER (WHERE actual_ground_minutes < 30) AS actual_ground_under_30_minutes,
            min(actual_ground_minutes) AS min_actual_ground_minutes,
            max(actual_ground_minutes) AS max_actual_ground_minutes,
            median(actual_ground_minutes) AS median_actual_ground_minutes
        FROM candidates WHERE pair_status = 'linked'
    ''')[0]
    flags = query_rows(connection, '''
        SELECT count(*) FILTER (WHERE touches_blocked_day) AS touches_blocked_day,
            count(*) FILTER (WHERE NOT same_source_date) AS different_source_date,
            count(*) FILTER (WHERE tied_departure) AS tied_departure,
            count(*) FILTER (WHERE touches_overlap) AS touches_overlap,
            count(*) FILTER (WHERE NOT spatial_continuity) AS airport_mismatch
        FROM candidates WHERE next_source_row_number IS NOT NULL
    ''')[0]
    return {'status_counts': statuses, 'tail_days': days, 'linked_summary': linked,
            'overlapping_flag_counts': flags,
            'ground_time_bands': dict(connection.execute('''
                SELECT ground_time_band, count(*) FROM candidates
                WHERE pair_status = 'linked' GROUP BY ground_time_band
            ''').fetchall())}


def run(input_dir, output_dir):
    if output_dir.exists():
        raise FileExistsError('Choose a new output directory')
    source_report_path = input_dir / 'report.json'
    source_report = json.loads(source_report_path.read_text())
    source = input_dir / source_report['output']['filename']
    input_hash = file_hash(source)
    if input_hash != source_report['output']['sha256']:
        raise ValueError('Prepared flight file differs from its report')
    started = time.monotonic()
    output_dir.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix='sequence-', dir=output_dir) as temp:
        with duckdb.connect(config={'memory_limit': '1GB', 'temp_directory': temp}) as connection:
            connection.execute("SET TimeZone = 'UTC'")
            connection.read_parquet(str(source)).create_view('flights')
            input_counts = query_rows(connection, '''
                SELECT count(*) AS rows, count(DISTINCT source_row_number) AS unique_source_rows,
                    count(*) FILTER (WHERE timestamp_status = 'consistent_candidate' AND has_tail_number)
                        AS usable_timestamp_rows
                FROM flights
            ''')[0]
            if input_counts['rows'] != source_report['output']['rows'] or input_counts['rows'] != input_counts['unique_source_rows']:
                raise ValueError('Prepared row count or source row IDs are invalid')
            build_candidates(connection)
            summary = summarize(connection)
            if sum(summary['status_counts'].values()) != input_counts['usable_timestamp_rows']:
                raise RuntimeError('Candidate count does not match usable timestamp rows')
            examples = [json.loads(row[0]) for row in connection.execute('''
                SELECT to_json(c) FROM candidates c QUALIFY row_number() OVER (
                    PARTITION BY pair_status ORDER BY Tail_Number, actual_departure_utc, source_row_number
                ) <= 3 ORDER BY pair_status, source_row_number
            ''').fetchall()]
            output = output_dir / 'candidates.parquet'
            connection.execute('COPY candidates TO ? (FORMAT PARQUET, COMPRESSION SNAPPY)', [str(output)])
    report = {
        'policy': 'same_source_date_clean_tail_day_v1',
        'input': {'sha256': input_hash, 'report_sha256': file_hash(source_report_path), **input_counts},
        'code_sha256': file_hash(Path(__file__)),
        'environment': {'python': platform.python_version(), 'duckdb': duckdb.__version__},
        **summary, 'examples': examples,
        'output': {'filename': output.name, 'sha256': file_hash(output), 'bytes': output.stat().st_size},
        'elapsed_seconds': round(time.monotonic() - started, 3),
        'limitations': [
            'Only same FlightDate links are accepted; FlightDate is not the UTC event date.',
            'A known-tail flagged or excluded record blocks its entire tail/FlightDate group.',
            'Unknown-tail records cannot be assigned to a group; unreported flights remain unobserved.',
            'A problematic flight from another source date could spill into this day. This policy does not prove complete rotations.',
            'Positive scheduled gaps are candidates only; minimum turnaround requirements are not estimated.',
            'This is a selected baseline and is not representative of all disrupted operations.'
        ]
    }
    (output_dir / 'report.json').write_text(json.dumps(report, indent=2, default=str) + '\n')
    print(json.dumps({key: report[key] for key in ['status_counts', 'tail_days', 'linked_summary', 'ground_time_bands']}, indent=2))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-dir', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    run(args.input_dir, args.output_dir)


if __name__ == '__main__':
    main()
