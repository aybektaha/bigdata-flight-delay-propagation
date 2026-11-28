"""Check saved review decisions and list the shortest and longest pairs."""

import argparse
import json
from pathlib import Path

import duckdb

from src.pair_review import checked_input
from src.quality import query_rows


def validate(input_dir, pair_dir, review_dir):
    flights, _, flight_meta = checked_input(input_dir)
    pairs, pair_report, pair_meta = checked_input(pair_dir)
    decisions, report, _ = checked_input(review_dir)
    if report['inputs'] != {'timestamps': flight_meta, 'pairs': pair_meta}:
        raise ValueError('Review input provenance does not match')
    with duckdb.connect(config={'memory_limit': '1GB'}) as connection:
        connection.execute("SET TimeZone = 'UTC'")
        for name, path in [('f', flights), ('p', pairs), ('d', decisions)]:
            connection.read_parquet(str(path)).create_view(name)
        checks = query_rows(connection, '''
            SELECT count(*) AS rows, count(DISTINCT d.source_row_number) AS unique_rows,
                count(*) FILTER (WHERE d.source_row_number IS NULL OR p.source_row_number IS NULL
                    OR d.next_source_row_number IS DISTINCT FROM p.next_source_row_number
                    OR d.pair_status IS DISTINCT FROM p.pair_status) AS copy_errors,
                count(*) FILTER (WHERE alternative_status = 'linked' AND
                    (NOT spatial_continuity OR touches_overlap OR tied_departure
                     OR actual_ground_minutes <= 0 OR touches_blocked_day OR blocked_date_interval))
                    AS acceptance_errors
            FROM d FULL JOIN p USING (source_row_number)
        ''')[0]
        interval_errors = connection.execute('''
            WITH contacts AS (
                SELECT DISTINCT p.source_row_number FROM p JOIN f
                    ON f.Tail_Number = p.Tail_Number
                    AND f.FlightDate BETWEEN least(p.FlightDate, p.next_flight_date)
                                         AND greatest(p.FlightDate, p.next_flight_date)
                WHERE f.has_tail_number AND f.timestamp_status <> 'consistent_candidate'
            )
            SELECT count(*) FROM d LEFT JOIN contacts c USING (source_row_number)
            WHERE d.blocked_date_interval IS DISTINCT FROM (c.source_row_number IS NOT NULL)
        ''').fetchone()[0]
        checks['interval_flag_errors'] = interval_errors
        transitions = query_rows(connection, '''
            SELECT pair_status, alternative_status, count(*) AS pairs
            FROM d GROUP BY ALL ORDER BY 1, 2
        ''')
        expected = sum(pair_report['status_counts'].values())
        if (checks['rows'] != expected or checks['unique_rows'] != expected
                or any(checks[key] for key in ['copy_errors', 'acceptance_errors', 'interval_flag_errors'])
                or transitions != report['transitions']):
            raise ValueError(f'Review checks failed: {checks}')
        extremes = {}
        for label, order in [('shortest', 'ASC'), ('longest', 'DESC')]:
            extremes[label] = [json.loads(row[0]) for row in connection.execute('''
                SELECT to_json(x) FROM (
                    SELECT p.source_row_number, p.next_source_row_number, Tail_Number,
                        FlightDate, next_flight_date, Origin, Dest, next_dest,
                        actual_arrival_utc, next_actual_departure_utc,
                        actual_ground_minutes, scheduled_ground_minutes
                    FROM p JOIN d USING (source_row_number) WHERE alternative_status = 'linked'
                    ORDER BY actual_ground_minutes ''' + order + ''', source_row_number LIMIT 3
                ) x
            ''').fetchall()]
    return {'checks': checks, 'extremes': extremes}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-dir', type=Path, required=True)
    parser.add_argument('--pair-dir', type=Path, required=True)
    parser.add_argument('--review-dir', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(validate(args.input_dir, args.pair_dir, args.review_dir), indent=2))
