"""Check the cluster runner's comparison and event-log helpers without Spark."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from src.cluster_benchmark import SUMMARY, differences, run_name, shuffle_written, text_hash

SOURCE = Path(__file__).resolve().parents[1] / 'src'


def group(n):
    return dict(yr=2018, next_year=2018, baseline='linked', guarded='linked', n=n)


def result(bucket, groups, rows=10):
    return dict(bucket=bucket, files=5, rows=rows, bytes=100, groups=groups)


class ClusterBenchmarkTests(unittest.TestCase):
    def test_summary_matches_the_local_runner(self):
        local = (SOURCE / 'multiyear_benchmark.py').read_text().replace('\r\n', '\n')
        self.assertIn(f'SUMMARY = """{SUMMARY}"""', local)

    def test_hash_ignores_windows_line_endings(self):
        self.assertEqual(text_hash(b'SELECT 1\r\nFROM t\r\n'), text_hash(b'SELECT 1\nFROM t\n'))

    def test_run_name_separates_cache_settings(self):
        self.assertEqual(run_name('bench-n2-w2', 32, True, 3), 'bench-n2-w2_p32_cache_3')
        self.assertEqual(run_name('bench-n2-w2', 32, False, 3), 'bench-n2-w2_p32_nocache_3')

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


if __name__ == '__main__':
    unittest.main()
