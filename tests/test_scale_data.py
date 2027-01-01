"""Check the scaling rule and the derived reference with the real query on a small sample."""

import unittest

import duckdb

from src.cluster_benchmark import SUMMARY, differences
from src.cluster_reference import QUERY, measure, scaled_reference
from src.scale_data import copy_tail

COLUMNS = ('yr BIGINT, id BIGINT, day DATE, tail VARCHAR, orig VARCHAR, dest VARCHAR, carrier VARCHAR, '
           'has_tail BOOLEAN, status VARCHAR, sd BIGINT, sa BIGINT, dep BIGINT, arr BIGINT, in_delay BIGINT, '
           'out_delay BIGINT, local_hour INTEGER')


def flight(i, tail, day, route, dep, arr, yr=2018, status='consistent_candidate'):
    return (yr, i, day, tail, *route.split('-'), 'AA', tail is not None, status, dep - 5, arr - 5, dep, arr, 5, 5, 9)


# Two aircraft with linked, tied, blocked and cross-year flights, and rows without a tail.
FLIGHTS = [
    flight(1, 'N1', '2018-01-01', 'JFK-LAX', 100, 400), flight(2, 'N1', '2018-01-01', 'LAX-SFO', 460, 540),
    flight(3, 'N1', '2018-01-02', 'SFO-JFK', 1600, 1900), flight(4, 'N1', '2018-01-02', 'BOS-JFK', 2000, 2060),
    flight(5, 'N1', '2018-01-04', 'JFK-BOS', 4500, 4560, status='excluded'),
    flight(6, 'N1', '2018-01-05', 'BOS-JFK', 6000, 6060),
    flight(1, 'N1', '2019-01-01', 'JFK-LAX', 530000, 530300, yr=2019),
    flight(7, 'N2', '2018-01-01', 'JFK-LAX', 100, 400), flight(8, 'N2', '2018-01-01', 'JFK-BOS', 100, 160),
    flight(9, 'N2', '2018-01-01', 'BOS-LAX', 150, 500), flight(10, 'N2', '2018-01-01', 'LAX-SFO', 560, 640),
    flight(11, None, '2018-01-01', 'JFK-LAX', 100, 400), flight(12, None, '2018-01-01', 'LAX-SFO', 460, 540),
]


class ScaleDataTests(unittest.TestCase):
    def setUp(self):
        self.db = duckdb.connect()
        self.addCleanup(self.db.close)
        self.db.execute(f'CREATE TABLE source ({COLUMNS})')
        self.db.executemany(f"INSERT INTO source VALUES ({', '.join('?'*16)})", FLIGHTS)

    def groups(self, scale, tail=copy_tail):
        self.db.execute('CREATE OR REPLACE VIEW flights AS ' + ' UNION ALL '.join(
            f'SELECT * REPLACE ({tail(copy)} AS tail) FROM source' for copy in range(scale)))
        return measure(self.db, SUMMARY.format(query=QUERY.read_text()))

    def original(self):
        self.db.execute('CREATE OR REPLACE VIEW flights AS SELECT * FROM source')
        return dict(query_sha256='q', results=[dict(bucket=0, files=1, bytes=9, rows=len(FLIGHTS), groups=measure(
            self.db, SUMMARY.format(query=QUERY.read_text())))])

    def test_the_sample_covers_several_outcomes(self):
        found = {g['guarded'] for g in self.original()['results'][0]['groups']}
        self.assertGreaterEqual(found, {'linked', 'no_next_flight', 'tied_departure', 'airport_mismatch',
                                        'blocked_date_interval'})

    def test_copies_give_exactly_the_scaled_reference(self):
        original = self.original()
        for scale in (2, 3):
            derived = scaled_reference(original, scale, 'cluster_reference.json', 'hash')
            result = dict(bucket=0, files=1, bytes=1, rows=scale*len(FLIGHTS), groups=self.groups(scale))
            self.assertEqual(differences([result], derived['results'], scale), [])

    def test_copies_that_keep_their_tail_do_not_match(self):
        derived = scaled_reference(self.original(), 2, 'cluster_reference.json', 'hash')
        result = dict(bucket=0, files=1, bytes=1, rows=2*len(FLIGHTS), groups=self.groups(2, lambda copy: 'tail'))
        self.assertEqual(differences([result], derived['results'], 2), [dict(bucket=0, reason='aggregates')])

    def test_rows_without_a_tail_stay_as_they_are(self):
        found = self.db.execute(f'SELECT DISTINCT {copy_tail(3)} FROM source ORDER BY 1').fetchall()
        self.assertEqual(found, [('N1#3',), ('N2#3',), (None,)])

    def test_derived_reference_names_its_source_and_has_no_file_sizes(self):
        original = self.original()
        derived = scaled_reference(original, 4, 'cluster_reference.json', 'hash')
        self.assertEqual((derived['scale'], derived['query_sha256']), (4, 'q'))
        self.assertEqual(derived['derived_from'], dict(name='cluster_reference.json', sha256='hash'))
        self.assertEqual(set(derived['results'][0]), {'bucket', 'rows', 'groups'})
        self.assertEqual(derived['results'][0]['rows'], 4*len(FLIGHTS))

    def test_a_derived_reference_cannot_be_scaled_again(self):
        derived = scaled_reference(self.original(), 2, 'cluster_reference.json', 'hash')
        with self.assertRaises(ValueError):
            scaled_reference(derived, 2, 'cluster_reference_s2.json', 'hash')


if __name__ == '__main__':
    unittest.main()
