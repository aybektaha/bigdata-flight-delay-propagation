"""Check inclusive screens and conditional delay denominators."""

import unittest

import duckdb

from src.gap_sensitivity import measure


class GapSensitivityTests(unittest.TestCase):
    def setUp(self):
        self.connection = duckdb.connect()
        self.connection.execute('''CREATE TABLE joined AS SELECT * FROM (VALUES
            ('linked','linked',15,10,10,15,5),
            ('linked','linked',30,0,0,30,30),
            ('different_source_date','linked',45,50,20,15,-5),
            ('linked','linked',46,60,-10,-24,-14)
        ) t(pair_status,alternative_status,actual_ground_minutes,scheduled_ground_minutes,
            ArrDelay,next_dep_delay,delay_change_minutes)''')

    def tearDown(self):
        self.connection.close()

    def test_inclusive_bounds_and_conditional_denominator(self):
        row = measure(self.connection, 'cross_date_guarded', 15, 45, False)
        self.assertEqual(row['pairs'], 3)
        self.assertEqual(row['coverage_pct'], 75)
        self.assertEqual(row['late_incoming_pairs'], 2)
        self.assertEqual(row['next_late_pct_given_late_incoming'], 100)
        self.assertEqual(row['mean_change_given_late_incoming'], 0)

    def test_policy_and_positive_scheduled_screen(self):
        row = measure(self.connection, 'baseline', 1, None, True)
        self.assertEqual(row['pairs'], 2)
        self.assertEqual(row['policy_pairs'], 3)
        self.assertEqual(row['nonpositive_scheduled'], 0)

    def test_empty_selection(self):
        row = measure(self.connection, 'baseline', 50, 60, True)
        self.assertEqual(row['pairs'], 0)
        self.assertIsNone(row['mean_delay_change'])
        self.assertIsNone(row['next_late_pct_given_late_incoming'])
