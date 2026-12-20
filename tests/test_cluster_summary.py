"""Check the cluster summary's report filter, statistics and scaling table."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from src.cluster_benchmark import BUCKETS, run_name
from src.cluster_summary import cluster_trials, scaling, summarize


def report(folder, trial, seconds, cluster='bench-n2-w2', executors=4, cache=False, matches=True):
    run = dict(engine='spark', trial=trial, shuffle_partitions=8, cache=cache, seconds=seconds,
               cache_fill_seconds=5.0 if cache else None, shuffle_bytes_written=100, matches_reference=matches,
               version='4.1.2', java='21', query_sha256='q', code_sha256='c', reference_sha256='r',
               cluster=dict(name=cluster, driver_machine_type='n2-standard-4',
                            executor_nodes={'w-0': 'n2-standard-4'}),
               executors=dict(requested=executors, registered=executors, registered_at_end=executors),
               spark_settings={'spark.executor.cores': '2', 'spark.sql.adaptive.enabled': 'false'},
               results=[{}]*BUCKETS)
    Path(folder, run_name(cluster, 8, cache, trial) + '.json').write_text(json.dumps(run))


class ClusterSummaryTests(unittest.TestCase):
    def test_trial_zero_is_left_out(self):
        with TemporaryDirectory() as folder:
            for trial, seconds in enumerate([99.0, 10.0, 14.0]):
                report(folder, trial, seconds)
            rows = cluster_trials(Path(folder))
        self.assertEqual([r['trial'] for r in rows], [1, 2])
        row, = summarize(rows)
        self.assertEqual((row['cores'], row['trials'], row['mean_seconds']), (8, 2, 12.0))
        self.assertAlmostEqual(row['sd_seconds'], 8**0.5)
        self.assertIsNone(row['mean_cache_fill_seconds'])

    def test_a_run_that_differs_from_the_reference_stops_the_summary(self):
        with TemporaryDirectory() as folder:
            report(folder, 1, 10.0, matches=False)
            with self.assertRaises(ValueError):
                cluster_trials(Path(folder))

    def test_settings_need_the_same_trials(self):
        with TemporaryDirectory() as folder:
            for trial in (1, 2):
                report(folder, trial, 10.0)
            report(folder, 1, 8.0, cache=True)
            with self.assertRaises(ValueError):
                summarize(cluster_trials(Path(folder)))

    def test_speedup_and_efficiency_use_the_smallest_size(self):
        with TemporaryDirectory() as folder:
            for cluster, executors, seconds in [('a', 2, 100.0), ('b', 4, 60.0), ('c', 8, 40.0)]:
                for trial in (1, 2):
                    report(folder, trial, seconds, cluster, executors)
            table = scaling(summarize(cluster_trials(Path(folder))))
        self.assertEqual([r['speedup'] for r in table], [1.0, 100/60, 2.5])
        self.assertEqual([r['efficiency'] for r in table], [1.0, 100/120, 0.625])
        self.assertEqual([r['step_speedup'] for r in table], [None, 100/60, 1.5])

    def test_ssd_clusters_carry_their_disk_and_stay_out_of_scaling(self):
        with TemporaryDirectory() as folder:
            for cluster, executors, seconds in [('a', 2, 100.0), ('a-ssd', 2, 90.0), ('b', 4, 60.0)]:
                for trial in (1, 2):
                    report(folder, trial, seconds, cluster, executors)
            summary = summarize(cluster_trials(Path(folder)))
        self.assertEqual({r['source']: (r['disk_type'], r['disk_gb']) for r in summary},
                         {'a': ('pd-standard', 50), 'a-ssd': ('pd-ssd', 100), 'b': ('pd-standard', 50)})
        self.assertEqual([(r['source'], r['speedup']) for r in scaling(summary)], [('a', 1.0), ('b', 100/60)])


if __name__ == '__main__':
    unittest.main()
