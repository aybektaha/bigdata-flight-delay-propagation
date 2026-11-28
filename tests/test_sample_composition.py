"""Check category boundaries, dropped groups and count reconciliation."""

import unittest
import duckdb
from src.sample_composition import prepare, profile


class CompositionTests(unittest.TestCase):
    def setUp(self):
        self.c = duckdb.connect()
        self.c.execute('''CREATE TABLE p AS SELECT i AS source_row_number, 'linked' AS pair_status,
            10+i*10 AS actual_ground_minutes, 20 AS scheduled_ground_minutes,
            delay AS ArrDelay, 1 AS next_dep_delay,
            CASE WHEN i=0 THEN NULL ELSE 'AAA' END AS Dest,
            'XX' AS Operating_Airline, DATE '2022-01-01' AS FlightDate
            FROM (VALUES (0,0),(1,15),(2,30),(3,60),(4,120),(5,121)) t(i,delay)''')
        self.c.execute("CREATE TABLE d AS SELECT source_row_number, 'linked' AS alternative_status FROM p")
        prepare(self.c)

    def tearDown(self):
        self.c.close()

    def test_boundaries_and_zero_retained_category(self):
        result = profile(self.c, dict(policy='baseline', lower_minutes=20, upper_minutes=None,
            require_positive_scheduled=True, policy_pairs=6, pairs=5,
            late_incoming_pairs=5, late_incoming_next_late=5))
        bins = [r for r in result['groups'] if r['dimension']=='incoming_delay']
        self.assertEqual([r['reference_pairs'] for r in bins], [1]*6)
        self.assertEqual([r['selected_pairs'] for r in bins], [0,1,1,1,1,1])
        missing = next(r for r in result['groups'] if r['dimension']=='airport' and r['category']=='[missing]')
        self.assertEqual(missing['within_group_retention_pct'], 0)
        self.assertAlmostEqual(result['total_variation_pp']['incoming_delay'], 100/6)

    def test_empty_selection(self):
        result = profile(self.c, dict(policy='baseline', lower_minutes=999, upper_minutes=None,
            require_positive_scheduled=True, policy_pairs=6, pairs=0,
            late_incoming_pairs=0, late_incoming_next_late=0))
        self.assertIsNone(result['total_variation_pp']['airport'])
        self.assertTrue(all(r['selected_share_pct'] is None for r in result['groups']))

    def test_bad_reference_count_fails(self):
        with self.assertRaises(ValueError):
            profile(self.c, dict(policy='baseline', lower_minutes=1, upper_minutes=None,
                require_positive_scheduled=False, policy_pairs=7, pairs=6,
                late_incoming_pairs=5, late_incoming_next_late=5))
