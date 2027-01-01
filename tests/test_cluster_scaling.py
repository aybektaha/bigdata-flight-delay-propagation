"""Check the scaling summary: speedup per scale, cost per row and the shares of executor time."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from src.cluster_benchmark import BUCKETS, run_name
from src.cluster_scaling import summarize, trials

METRICS = dict(tasks=10, failed_tasks=0, executor_run_seconds=200.0, executor_cpu_seconds=150.0, gc_seconds=10.0,
               shuffle_write_seconds=20.0, fetch_wait_seconds=4.0, shuffle_bytes_written=100,
               shuffle_local_bytes_read=40, shuffle_remote_bytes_read=60, memory_bytes_spilled=0,
               disk_bytes_spilled=5, input_bytes_read=None, peak_execution_memory_bytes=7,
               peak_executor_heap_bytes=8, peak_executor_rss_bytes=9)


def report(folder, trial, seconds, scale=1, cluster='bench-n2-single', executors=2, partitions=8, disk=50, **changes):
    name = run_name(cluster, partitions, False, trial, scale)
    run = dict(engine='spark', scale=scale, trial=trial, shuffle_partitions=partitions, cache=False, seconds=seconds,
               matches_reference=True, version='4.1.2', java='21', query_sha256='q', code_sha256='c',
               reference_sha256=f'r{scale}', metrics=METRICS,
               cluster=dict(name=cluster, driver_machine_type='n2-standard-4', executor_nodes={'w-0': 'n2-standard-4'}),
               executors=dict(requested=executors, registered=executors, registered_at_end=executors),
               node_disks={'w-0': dict(total_bytes=disk, free_bytes_before=40, free_bytes_after=30)},
               spark_settings={'spark.executor.cores': '2', 'spark.sql.adaptive.enabled': 'false'},
               results=[dict(rows=scale*1_000_000, bytes=scale*10)]*BUCKETS)
    Path(folder, f'{name}.json').write_text(json.dumps(dict(run, **changes)))


class ClusterScalingTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def fill(self, seconds, **where):
        for trial, value in enumerate(seconds, 1):
            report(self.folder, trial, value, **where)

    def test_each_scale_has_its_own_baseline(self):
        for scale, single, large in ((1, 100.0, 50.0), (16, 1600.0, 500.0)):
            self.fill([single, single], scale=scale)
            self.fill([large, large], scale=scale, cluster='bench-n2-w4', executors=8)
        found = {(r['scale'], r['executors']): (r['speedup'], r['efficiency'])
                 for r in summarize(trials(self.folder))}
        self.assertEqual(found, {(1, 2): (1.0, 1.0), (1, 8): (2.0, 0.5), (16, 2): (1.0, 1.0), (16, 8): (3.2, 0.8)})

    def test_cost_per_row_and_shares_of_executor_time(self):
        self.fill([31.0, 33.0], scale=4)
        row, = summarize(trials(self.folder))
        self.assertEqual((row['rows'], row['mean_seconds'], row['seconds_per_million_rows']), (64_000_000, 32.0, 0.5))
        self.assertAlmostEqual(row['sd_seconds'], 2**0.5)
        self.assertEqual([row[k] for k in ('cpu_share', 'gc_share', 'shuffle_write_share', 'fetch_wait_share')],
                         [0.75, 0.05, 0.1, 0.02])
        self.assertIsNone(row['input_bytes_read'])

    def test_a_setting_without_two_executors_has_no_speedup(self):
        self.fill([100.0, 100.0], scale=16)
        self.fill([50.0, 50.0], scale=16, cluster='bench-n2-w4', executors=8, partitions=64)
        found = {r['shuffle_partitions']: r['speedup'] for r in summarize(trials(self.folder))}
        self.assertEqual(found, {8: 1.0, 64: None})

    def test_check_runs_are_left_out_and_scales_can_be_picked(self):
        report(self.folder, 0, 1.0, results=[{}])
        self.fill([10.0, 10.0])
        self.fill([40.0], scale=4)
        self.assertEqual([r['scale'] for r in summarize(trials(self.folder, [1]))], [1])
        with self.assertRaises(ValueError):
            summarize(trials(self.folder))

    def test_unlike_runs_stop_the_summary(self):
        for change in (dict(code_sha256='other'), dict(matches_reference=False), dict(disk=100),
                       dict(reference_sha256='other')):
            with self.subTest(change):
                self.fill([10.0, 10.0])
                report(self.folder, 2, 10.0, **change)
                with self.assertRaises(ValueError):
                    trials(self.folder)


if __name__ == '__main__':
    unittest.main()
