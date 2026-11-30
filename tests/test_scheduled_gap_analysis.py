"""Keep missing planned times separate from long scheduled gaps."""
import json
from pathlib import Path
import tempfile
import unittest

import duckdb

from src.airport_zones import file_hash
from src.pair_review import checked_input
from src.scheduled_gap_analysis import run


class ScheduledGapTests(unittest.TestCase):
    def test_missing_and_long_gaps(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pairs = root / 'pairs'
            review = root / 'review'
            pairs.mkdir()
            review.mkdir()
            with duckdb.connect() as connection:
                connection.execute("""CREATE TABLE flights AS SELECT * FROM (VALUES
                    (1,2,'linked',NULL,10,12,2),
                    (2,3,'different_source_date',480,10,-1,-11)
                ) t(source_row_number,next_source_row_number,pair_status,
                    scheduled_ground_minutes,ArrDelay,next_dep_delay,delay_change_minutes)""")
                connection.table('flights').write_parquet(str(pairs / 'rows.parquet'))
                connection.sql("""SELECT source_row_number,next_source_row_number,pair_status,
                    'linked' AS alternative_status FROM flights""").write_parquet(str(review / 'rows.parquet'))
            for folder in [pairs, review]:
                meta = {'output': {'filename': 'rows.parquet', 'sha256': file_hash(folder / 'rows.parquet')}}
                if folder == review:
                    meta['inputs'] = {'pairs': checked_input(pairs)[2]}
                (folder / 'report.json').write_text(json.dumps(meta))
            report = run(pairs, review, root / 'output')
            groups = {(r['policy'], r['gap_group']): (r['pairs'], r['next_late'])
                      for r in report['results']}
            self.assertEqual(groups, {('baseline', '[missing]'): (1, 1),
                                      ('cross_date_guarded', '[missing]'): (1, 1),
                                      ('cross_date_guarded', '09: 480+'): (1, 0)})
            self.assertEqual(report['checks']['missing_scheduled_gap_pairs'], 1)
