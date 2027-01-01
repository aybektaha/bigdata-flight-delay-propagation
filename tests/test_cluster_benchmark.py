"""Check the cluster runner's comparison and event-log helpers without Spark."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from src.cluster_benchmark import (SUMMARY, differences, run_name, shuffle_written, text_hash, timed_metrics,
                                   total_metrics)

SOURCE = Path(__file__).resolve().parents[1] / 'src'


def group(n):
    return dict(yr=2018, next_year=2018, baseline='linked', guarded='linked', n=n)


def result(bucket, groups, rows=10):
    return dict(bucket=bucket, files=5, rows=rows, bytes=100, groups=groups)


def job(stages, name, bucket=None):
    properties = {'spark.jobGroup.id': name}
    if bucket is not None:
        properties['benchmark.bucket'] = str(bucket)
    return {'Event': 'SparkListenerJobStart', 'Stage IDs': stages, 'Properties': properties}


def task(stage, run_ms, peak=0, failed=False):
    metrics = {'Executor Run Time': run_ms, 'Executor CPU Time': run_ms*500_000, 'JVM GC Time': 10,
               'Peak Execution Memory': peak, 'Memory Bytes Spilled': 7, 'Disk Bytes Spilled': 3,
               'Shuffle Read Metrics': {'Fetch Wait Time': 20, 'Remote Bytes Read': 100, 'Local Bytes Read': 50},
               'Shuffle Write Metrics': {'Shuffle Bytes Written': 30, 'Shuffle Write Time': 2_000_000},
               'Input Metrics': {'Bytes Read': 1000}}
    return {'Event': 'SparkListenerTaskEnd', 'Stage ID': stage, 'Task Info': {'Failed': failed},
            'Task Metrics': metrics}


def stage_peak(stage, executor, heap, rss=0):
    return {'Event': 'SparkListenerStageExecutorMetrics', 'Stage ID': stage, 'Executor ID': executor,
            'Executor Metrics': {'JVMHeapMemory': heap, 'ProcessTreeJVMRSSMemory': rss}}


def parsed(events):
    with TemporaryDirectory() as folder:
        Path(folder, 'application_1').write_text('\n'.join(json.dumps(e) for e in events) + '\n')
        return timed_metrics(folder)


class ClusterBenchmarkTests(unittest.TestCase):
    def test_summary_matches_the_local_runner(self):
        local = (SOURCE / 'multiyear_benchmark.py').read_text().replace('\r\n', '\n')
        self.assertIn(f'SUMMARY = """{SUMMARY}"""', local)

    def test_hash_ignores_windows_line_endings(self):
        self.assertEqual(text_hash(b'SELECT 1\r\nFROM t\r\n'), text_hash(b'SELECT 1\nFROM t\n'))

    def test_run_name_separates_cache_settings(self):
        self.assertEqual(run_name('bench-n2-w2', 32, True, 3), 'bench-n2-w2_p32_cache_3')
        self.assertEqual(run_name('bench-n2-w2', 32, False, 3), 'bench-n2-w2_p32_nocache_3')

    def test_run_name_carries_the_scale(self):
        self.assertEqual(run_name('bench-n2-w4', 8, False, 1, 16), 'bench-n2-w4_s16_p8_nocache_1')

    def test_scaled_runs_compare_rows_and_groups_only(self):
        reference = [dict(bucket=0, rows=40, groups=[group(4)]), dict(bucket=1, rows=40, groups=[group(4)])]
        found = differences([result(0, [group(4)], rows=40), result(1, [group(4)], rows=41)], reference, scale=4)
        self.assertEqual(found, [dict(bucket=1, reason='workload')])

    def test_group_order_does_not_matter(self):
        reference = [result(0, [group(1), group(2)])]
        self.assertEqual(differences([result(0, [group(2), group(1)])], reference), [])

    def test_changed_aggregates_and_workload_are_reported(self):
        reference = [result(0, [group(1)]), result(1, [group(2)])]
        found = differences([result(0, [group(9)]), result(1, [group(2)], rows=11)], reference)
        self.assertEqual(found, [dict(bucket=0, reason='aggregates'), dict(bucket=1, reason='workload')])

    def test_shuffle_bytes_count_only_timed_jobs(self):
        def job(stages, name):
            return {'Event': 'SparkListenerJobStart', 'Stage IDs': stages,
                    'Properties': {'spark.jobGroup.id': name}}

        def task(stage, written):
            return {'Event': 'SparkListenerTaskEnd', 'Stage ID': stage,
                    'Task Metrics': {'Shuffle Write Metrics': {'Shuffle Bytes Written': written}}}

        events = [job([0], 'untimed'), task(0, 1000), job([1, 2], 'timed'), task(1, 30), task(2, 12)]
        with TemporaryDirectory() as folder:
            Path(folder, 'application_1').write_text('\n'.join(json.dumps(e) for e in events) + '\n')
            Path(folder, '.application_1.crc').write_bytes(b'\x00\xff\x00')
            self.assertEqual(shuffle_written(folder), 42)

    def test_metrics_are_added_up_per_timed_group(self):
        found = parsed([job([0], 'timed', 0), job([1], 'untimed', 0), job([2, 3], 'timed', 1),
                        task(0, 1000, peak=5), task(1, 9000, peak=99), task(2, 2000, peak=8), task(3, 4000, peak=6)])
        self.assertEqual(sorted(found), [0, 1])
        self.assertEqual(found[0]['executor_run_seconds'], 1.0)
        self.assertEqual(found[1], dict(
            tasks=2, failed_tasks=0, executor_run_seconds=6.0, executor_cpu_seconds=3.0, gc_seconds=0.02,
            shuffle_write_seconds=0.004, fetch_wait_seconds=0.04, shuffle_bytes_written=60,
            shuffle_local_bytes_read=100, shuffle_remote_bytes_read=200, memory_bytes_spilled=14,
            disk_bytes_spilled=6, input_bytes_read=2000, peak_execution_memory_bytes=8,
            peak_executor_heap_bytes=None, peak_executor_rss_bytes=None))

    def test_totals_add_work_and_keep_the_largest_peak(self):
        found = total_metrics(parsed([job([0], 'timed', 0), job([1], 'timed', 1), task(0, 1000, peak=5),
                                      task(1, 2000, peak=8), stage_peak(0, '1', 70), stage_peak(1, '1', 60)]).values())
        self.assertEqual((found['tasks'], found['executor_run_seconds']), (2, 3.0))
        self.assertEqual((found['peak_execution_memory_bytes'], found['peak_executor_heap_bytes']), (8, 70))

    def test_executor_peaks_leave_out_the_driver_and_untimed_stages(self):
        found = parsed([job([0], 'timed', 0), job([1], 'untimed', 0), task(0, 1000), stage_peak(0, 'driver', 900, 900),
                        stage_peak(1, '1', 800, 800), stage_peak(0, '1', 70, 90), stage_peak(0, '2', 75, 85)])
        self.assertEqual((found[0]['peak_executor_heap_bytes'], found[0]['peak_executor_rss_bytes']), (75, 90))

    def test_a_field_missing_from_the_log_is_reported_as_missing(self):
        event = task(0, 1000)
        del event['Task Metrics']['Input Metrics']
        self.assertIsNone(parsed([job([0], 'timed', 0), event])[0]['input_bytes_read'])

    def test_failed_tasks_without_metrics_are_counted(self):
        lost = dict(task(0, 0, failed=True), **{'Task Metrics': None})
        found = parsed([job([0], 'timed', 0), lost, task(0, 1000)])[0]
        self.assertEqual((found['tasks'], found['failed_tasks'], found['executor_run_seconds']), (2, 1, 1.0))


if __name__ == '__main__':
    unittest.main()
