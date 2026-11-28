"""Check cross-date guards against small known sequences."""

import unittest

import duckdb
import pyarrow as pa

from src.pair_review import build_review, summarize
from src.sequence import build_candidates
from test_sequence import leg


def review(rows):
    with duckdb.connect() as connection:
        connection.register('flights', pa.Table.from_pylist(rows))
        build_candidates(connection)
        build_review(connection)
        decisions = connection.execute('''
            SELECT source_row_number, alternative_status FROM review ORDER BY source_row_number
        ''').fetchall()
        return dict(decisions), summarize(connection)


class PairReviewTests(unittest.TestCase):
    def test_cross_date_pair_and_wrong_airport(self):
        for origin, expected in [('BBB', 'linked'), ('XXX', 'airport_mismatch')]:
            with self.subTest(origin=origin):
                decisions, _ = review([leg(0, 'A', 0),
                                       leg(1, 'A', 1500, origin, 'CCC', source_day=2)])
                self.assertEqual(decisions[0], expected)

    def test_intervening_bad_day_in_both_date_directions(self):
        for first, last in [(1, 3), (3, 1)]:
            with self.subTest(first=first):
                decisions, _ = review([
                    leg(0, 'A', 0, source_day=first),
                    leg(1, 'A', 1500, source_day=2, status='excluded'),
                    leg(2, 'A', 3000, 'BBB', 'CCC', source_day=last)])
                self.assertEqual(decisions[0], 'blocked_date_interval')

    def test_other_tail_bad_day_does_not_block(self):
        decisions, _ = review([leg(0, 'A', 0),
                               leg(1, 'B', 1500, source_day=2, status='excluded'),
                               leg(2, 'A', 3000, 'BBB', 'CCC', source_day=3)])
        self.assertEqual(decisions[0], 'linked')

    def test_gap_boundaries_and_scheduled_eligibility(self):
        gaps = [1, 5, 6, 14, 15, 29, 30, 59, 60, 119, 120, 240, 241, 479, 480, 1439, 1440]
        rows = []
        for index, gap in enumerate(gaps):
            rows.extend([leg(index * 2, str(index), 0),
                         leg(index * 2 + 1, str(index), 60 + gap, 'BBB', 'CCC', scheduled_shift=-gap)])
        _, summary = review(rows)
        bins = [row['pairs'] for row in summary['gap_bins'] if row['cohort'] == 'baseline']
        self.assertEqual(bins, [2, 2, 2, 2, 2, 2, 2, 2, 1])
        baseline = next(row for row in summary['cohorts'] if row['cohort'] == 'baseline')
        self.assertEqual(baseline['nonpositive_scheduled'], 17)


if __name__ == '__main__':
    unittest.main()
