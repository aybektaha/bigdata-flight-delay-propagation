"""Measure coverage and delay summaries under alternative gap screens."""

import argparse
import json
import platform
import tempfile
from pathlib import Path

import duckdb

from src.airport_zones import file_hash
from src.pair_review import checked_input

LOWER_LIMITS = [1, 15, 30, 45]
UPPER_LIMITS = [240, 480, 1440, None]


def measure(connection, policy, lower, upper, positive_scheduled):
    condition = "pair_status = 'linked'" if policy == 'baseline' else "alternative_status = 'linked'"
    total = connection.execute(f'SELECT count(*) FROM joined WHERE {condition}').fetchone()[0]
    cursor = connection.execute(f'''
        SELECT count(*) AS pairs,
            count(*) FILTER (WHERE scheduled_ground_minutes <= 0) AS nonpositive_scheduled,
            avg(ArrDelay) AS mean_arrival_delay,
            avg(next_dep_delay) AS mean_next_departure_delay,
            median(delay_change_minutes) AS median_delay_change,
            avg(delay_change_minutes) AS mean_delay_change,
            count(*) FILTER (WHERE ArrDelay > 0) AS late_incoming_pairs,
            count(*) FILTER (WHERE ArrDelay > 0 AND next_dep_delay > 0) AS late_incoming_next_late,
            avg(delay_change_minutes) FILTER (WHERE ArrDelay > 0) AS mean_change_given_late_incoming
        FROM joined WHERE {condition} AND actual_ground_minutes >= ?
            AND (? IS NULL OR actual_ground_minutes <= ?)
            AND (NOT ? OR scheduled_ground_minutes > 0)
    ''', [lower, upper, upper, positive_scheduled])
    result = dict(zip([column[0] for column in cursor.description], cursor.fetchone()))
    result.update(policy=policy, lower_minutes=lower, upper_minutes=upper,
                  require_positive_scheduled=positive_scheduled, policy_pairs=total,
                  coverage_pct=100 * result['pairs'] / total if total else None,
                  next_late_pct_given_late_incoming=(
                      100 * result['late_incoming_next_late'] / result['late_incoming_pairs']
                      if result['late_incoming_pairs'] else None))
    return result


def run(pair_dir, review_dir, output_dir):
    if output_dir.exists():
        raise FileExistsError('Choose a new output directory')
    pairs, _, pair_meta = checked_input(pair_dir)
    decisions, review_report, review_meta = checked_input(review_dir)
    if review_report['inputs']['pairs'] != pair_meta:
        raise ValueError('Review and pair inputs do not match')
    output_dir.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=output_dir) as temp:
        with duckdb.connect(config={'memory_limit': '1GB', 'temp_directory': temp}) as connection:
            connection.read_parquet(str(pairs)).create_view('p')
            connection.read_parquet(str(decisions)).create_view('d')
            errors = connection.execute('''
                SELECT count(*) FROM p FULL JOIN d USING(source_row_number)
                WHERE p.source_row_number IS NULL OR d.source_row_number IS NULL
                    OR p.next_source_row_number IS DISTINCT FROM d.next_source_row_number
                    OR p.pair_status IS DISTINCT FROM d.pair_status
            ''').fetchone()[0]
            unique = connection.execute('SELECT count(*)=count(DISTINCT source_row_number) FROM d').fetchone()[0]
            if errors or not unique:
                raise ValueError('Decision row coverage or copied fields differ')
            connection.execute('''CREATE TEMP TABLE joined AS
                SELECT p.pair_status, d.alternative_status, actual_ground_minutes,
                    scheduled_ground_minutes, ArrDelay, next_dep_delay, delay_change_minutes
                FROM p JOIN d USING(source_row_number)''')
            invalid = connection.execute('''SELECT count(*) FROM joined
                WHERE (pair_status='linked' OR alternative_status='linked') AND
                    (actual_ground_minutes IS NULL OR scheduled_ground_minutes IS NULL
                     OR ArrDelay IS NULL OR next_dep_delay IS NULL OR delay_change_minutes IS NULL
                     OR abs(actual_ground_minutes-scheduled_ground_minutes-delay_change_minutes)>0.000001)
            ''').fetchone()[0]
            if invalid:
                raise ValueError('Missing measures or inconsistent gap identity')
            results = [measure(connection, policy, lower, upper, positive)
                       for policy in ['baseline', 'cross_date_guarded']
                       for lower in LOWER_LIMITS for upper in UPPER_LIMITS
                       for positive in [False, True]]
    report = {
        'inputs': {'pairs': pair_meta, 'review': review_meta},
        'code_sha256': file_hash(Path(__file__)),
        'environment': {'python': platform.python_version(), 'duckdb': duckdb.__version__},
        'bounds': 'Both bounds are inclusive; null upper means no upper limit.',
        'late_definition': 'Signed delay strictly greater than zero minutes.',
        'coverage_denominator': 'All linked pairs for that policy before either screen.',
        'checks': {'copy_errors': errors, 'unique_decision_ids': unique, 'invalid_measures': invalid},
        'results': results,
        'limitations': [
            'Thresholds are sensitivity scenarios, not operational turnaround standards.',
            'Actual gap equals scheduled gap plus delay change; filtering actual gap selects on the outcome.',
            'Positive scheduled gap does not prove a planned tail assignment or a spare buffer.',
            'Both policies select clean records; these descriptive results are not causal effects.',
            'Pairs share flights and aircraft; no independent-observation inference is claimed.'
        ]
    }
    (output_dir / 'report.json').write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    print(json.dumps({'scenarios': len(results), 'checks': report['checks']}, indent=2))
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pair-dir', type=Path, required=True)
    parser.add_argument('--review-dir', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    run(args.pair_dir, args.review_dir, args.output_dir)
