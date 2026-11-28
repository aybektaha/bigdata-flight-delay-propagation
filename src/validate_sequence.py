"""Check pair lineage, adjacency, and baseline acceptance rules."""

import argparse
import json
import tempfile
from pathlib import Path

import duckdb

from src.airport_zones import file_hash


def validate(input_dir, pair_dir):
    source_report = json.loads((input_dir / 'report.json').read_text())
    report = json.loads((pair_dir / 'report.json').read_text())
    source_path = input_dir / source_report['output']['filename']
    pair_path = pair_dir / report['output']['filename']
    if file_hash(source_path) != report['input']['sha256']:
        raise ValueError('Prepared input hash does not match')
    if file_hash(input_dir / 'report.json') != report['input']['report_sha256']:
        raise ValueError('Timestamp report changed')
    if file_hash(pair_path) != report['output']['sha256']:
        raise ValueError('Pair output hash does not match')
    with tempfile.TemporaryDirectory(prefix='validate-pairs-') as temp:
        with duckdb.connect(config={'memory_limit': '1GB', 'temp_directory': temp}) as connection:
            connection.execute("SET TimeZone = 'UTC'")
            connection.read_parquet(str(source_path)).create_view('f')
            connection.read_parquet(str(pair_path)).create_view('c')
            connection.execute('''CREATE TEMP TABLE expected AS
                SELECT source_row_number, lead(source_row_number) OVER (
                    PARTITION BY Tail_Number ORDER BY actual_departure_utc, source_row_number
                ) AS next_id
                FROM f WHERE timestamp_status = 'consistent_candidate' AND has_tail_number''')
            counts = connection.execute('SELECT count(*), count(DISTINCT source_row_number) FROM c').fetchone()
            expected_count = connection.execute('SELECT count(*) FROM expected').fetchone()[0]
            if counts != (expected_count, expected_count):
                raise ValueError('Missing or repeated candidate anchors')
            adjacency_errors = connection.execute('''
                SELECT count(*) FROM expected e FULL JOIN c USING (source_row_number)
                WHERE e.source_row_number IS NULL OR c.source_row_number IS NULL
                   OR e.next_id IS DISTINCT FROM c.next_source_row_number
            ''').fetchone()[0]
            lineage_errors = connection.execute('''
                SELECT count(*) FROM c JOIN f a ON c.source_row_number = a.source_row_number
                LEFT JOIN f b ON c.next_source_row_number = b.source_row_number
                WHERE c.Tail_Number IS DISTINCT FROM a.Tail_Number
                   OR c.FlightDate IS DISTINCT FROM a.FlightDate
                   OR c.next_flight_date IS DISTINCT FROM b.FlightDate
                   OR c.Origin IS DISTINCT FROM a.Origin OR c.Dest IS DISTINCT FROM a.Dest
                   OR c.next_origin IS DISTINCT FROM b.Origin OR c.next_dest IS DISTINCT FROM b.Dest
                   OR c.actual_departure_utc IS DISTINCT FROM a.actual_departure_utc
                   OR c.actual_arrival_utc IS DISTINCT FROM a.actual_arrival_utc
                   OR c.next_actual_departure_utc IS DISTINCT FROM b.actual_departure_utc
                   OR c.actual_ground_minutes IS DISTINCT FROM
                       date_diff('minute', a.actual_arrival_utc, b.actual_departure_utc)
                   OR c.scheduled_ground_minutes IS DISTINCT FROM
                       date_diff('minute', a.scheduled_arrival_utc, b.scheduled_departure_utc)
                   OR c.delay_change_minutes IS DISTINCT FROM b.DepDelay - a.ArrDelay
            ''').fetchone()[0]
            connection.execute('''CREATE TEMP TABLE blocked AS
                SELECT Tail_Number, FlightDate FROM f WHERE has_tail_number
                GROUP BY Tail_Number, FlightDate
                HAVING count(*) FILTER (WHERE timestamp_status <> 'consistent_candidate') > 0''')
            accepted_errors = connection.execute('''
                SELECT count(*) FROM c
                JOIN f a ON c.source_row_number = a.source_row_number
                JOIN f b ON c.next_source_row_number = b.source_row_number
                LEFT JOIN blocked bad ON a.Tail_Number = bad.Tail_Number AND a.FlightDate = bad.FlightDate
                WHERE c.pair_status = 'linked' AND (
                    bad.Tail_Number IS NOT NULL OR a.Tail_Number IS DISTINCT FROM b.Tail_Number
                    OR a.FlightDate IS DISTINCT FROM b.FlightDate
                    OR a.Dest IS NULL OR b.Origin IS NULL OR a.Dest <> b.Origin
                    OR b.actual_departure_utc <= a.actual_arrival_utc
                    OR c.tied_departure OR c.touches_overlap
                    OR c.scheduled_gap_candidate IS DISTINCT FROM (c.scheduled_ground_minutes > 0))
            ''').fetchone()[0]
            statuses = dict(connection.execute('SELECT pair_status, count(*) FROM c GROUP BY pair_status').fetchall())
            if statuses != report['status_counts']:
                raise ValueError('Reported status counts do not match')
            errors = {'adjacency_errors': adjacency_errors, 'lineage_or_arithmetic_errors': lineage_errors,
                      'accepted_rule_errors': accepted_errors}
            if any(errors.values()):
                raise ValueError(f'Pair validation failed: {errors}')
    return {'candidate_rows': expected_count, **errors, 'status_counts': statuses}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-dir', type=Path, required=True)
    parser.add_argument('--pair-dir', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(validate(args.input_dir, args.pair_dir), indent=2))


if __name__ == '__main__':
    main()
