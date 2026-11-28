"""Check linking rules with small aircraft sequences."""

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from pathlib import Path

from src.sequence import build_candidates, summarize, run
from src.airport_zones import file_hash
from src.validate_sequence import validate


def leg(row_id, tail, departure, origin='AAA', dest='BBB', duration=60,
        source_day=1, status='consistent_candidate', scheduled_shift=0):
    dep = datetime(2022, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=departure)
    arr = dep + timedelta(minutes=duration)
    usable = status == 'consistent_candidate'
    return {'source_row_number': row_id, 'Tail_Number': tail,
            'FlightDate': datetime(2022, 1, source_day),
            'Origin': origin, 'Dest': dest, 'Operating_Airline': 'XX',
            'DepDelay': -scheduled_shift, 'ArrDelay': -scheduled_shift,
            'has_tail_number': bool(tail), 'timestamp_status': status,
            'scheduled_departure_utc': dep + timedelta(minutes=scheduled_shift) if usable else None,
            'scheduled_arrival_utc': arr + timedelta(minutes=scheduled_shift) if usable else None,
            'actual_departure_utc': dep if usable else None,
            'actual_arrival_utc': arr if usable else None}


def classify(rows):
    with duckdb.connect() as connection:
        connection.execute("SET TimeZone = 'UTC'")
        connection.register('flights', pa.Table.from_pylist(rows))
        build_candidates(connection)
        result = connection.execute('SELECT to_json(c) FROM candidates c ORDER BY source_row_number')
        pairs = [json.loads(row[0]) for row in result.fetchall()]
        return pairs, summarize(connection)


class SequenceTests(unittest.TestCase):
    def test_valid_pair_and_short_turn(self):
        pairs, summary = classify([leg(0, 'A', 0), leg(1, 'A', 65, 'BBB', 'CCC')])
        self.assertEqual(pairs[0]['pair_status'], 'linked')
        self.assertEqual(pairs[0]['actual_ground_minutes'], 5)
        self.assertTrue(pairs[0]['scheduled_gap_candidate'])
        self.assertEqual(pairs[1]['pair_status'], 'no_next_flight')
        self.assertEqual(summary['linked_summary']['actual_ground_under_30_minutes'], 1)

    def test_problem_record_blocks_whole_tail_day(self):
        for status in ['excluded', 'clock_mismatch']:
            with self.subTest(status=status):
                rows = [leg(0, 'A', 0), leg(1, 'A', 70, status=status),
                        leg(2, 'A', 120, 'BBB', 'CCC')]
                pairs, _ = classify(rows)
                self.assertEqual(len(pairs), 2)
                self.assertEqual(pairs[0]['pair_status'], 'blocked_tail_day')

    def test_order_before_filtering_dates(self):
        rows = [leg(0, 'A', 0), leg(1, 'A', 120, 'BBB', 'CCC', source_day=2),
                leg(2, 'A', 240, 'CCC', 'DDD')]
        pairs, _ = classify(rows)
        self.assertEqual(pairs[0]['next_source_row_number'], 1)
        self.assertEqual(pairs[0]['pair_status'], 'different_source_date')
        self.assertEqual(pairs[1]['pair_status'], 'different_source_date')

    def test_route_ties_overlap_and_zero_ground(self):
        cases = [
            ([leg(0, 'A', 0), leg(1, 'A', 120, 'XXX', 'CCC')], 'airport_mismatch'),
            ([leg(0, 'A', 0), leg(1, 'A', 0, 'BBB', 'CCC')], 'tied_departure'),
            ([leg(0, 'A', 0), leg(1, 'A', 30, 'BBB', 'CCC')], 'overlapping_flights'),
            ([leg(0, 'A', 0), leg(1, 'A', 60, 'BBB', 'CCC')], 'nonpositive_ground_time')
        ]
        for rows, status in cases:
            with self.subTest(status=status):
                pairs, _ = classify(rows)
                self.assertEqual(pairs[0]['pair_status'], status)

    def test_overlapping_third_flight_blocks_pair(self):
        rows = [leg(0, 'A', 0, duration=500), leg(1, 'A', 120, 'BBB', 'CCC'),
                leg(2, 'A', 240, 'CCC', 'DDD')]
        pairs, _ = classify(rows)
        self.assertEqual(pairs[1]['actual_ground_minutes'], 60)
        self.assertEqual(pairs[1]['pair_status'], 'overlapping_flights')

    def test_actual_link_does_not_imply_scheduled_buffer(self):
        pairs, summary = classify([leg(0, 'A', 0),
                                   leg(1, 'A', 120, 'BBB', 'CCC', scheduled_shift=-100)])
        self.assertEqual(pairs[0]['pair_status'], 'linked')
        self.assertEqual(pairs[0]['scheduled_ground_minutes'], -40)
        self.assertFalse(pairs[0]['scheduled_gap_candidate'])
        self.assertEqual(pairs[0]['delay_change_minutes'], 100)
        self.assertEqual(summary['linked_summary']['nonpositive_scheduled_gap_pairs'], 1)

    def test_no_cross_tail_link_and_day_boundary(self):
        pairs, _ = classify([leg(0, 'A', 1380, duration=30),
                             leg(1, 'A', 1450, 'BBB', 'CCC'), leg(2, 'B', 1480)])
        self.assertEqual(pairs[0]['pair_status'], 'linked')
        self.assertEqual(pairs[0]['actual_ground_minutes'], 40)
        self.assertEqual(pairs[1]['pair_status'], 'no_next_flight')

    def test_saved_run_and_validation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / 'input'
            source.mkdir()
            path = source / 'flights.parquet'
            pq.write_table(pa.Table.from_pylist([leg(0, 'A', 0), leg(1, 'A', 120, 'BBB', 'CCC')]), path)
            (source / 'report.json').write_text(json.dumps({
                'output': {'filename': path.name, 'sha256': file_hash(path), 'rows': 2}
            }))
            report = run(source, root / 'pairs')
            self.assertEqual(report['status_counts']['linked'], 1)
            self.assertEqual(validate(source, root / 'pairs')['adjacency_errors'], 0)
            with self.assertRaises(FileExistsError):
                run(source, root / 'pairs')
            (root / 'pairs' / 'candidates.parquet').write_bytes(b'changed')
            with self.assertRaises(ValueError):
                validate(source, root / 'pairs')


if __name__ == '__main__':
    unittest.main()
