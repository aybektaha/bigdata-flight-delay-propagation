"""Compare group representation across the saved gap scenarios."""

import argparse
import json
import platform
from pathlib import Path

import duckdb

from src.airport_zones import file_hash
from src.pair_review import checked_input


def prepare(connection):
    connection.execute('''CREATE TEMP TABLE dimensions AS
        SELECT p.source_row_number, p.pair_status, d.alternative_status,
            actual_ground_minutes, scheduled_ground_minutes, ArrDelay, next_dep_delay,
            unnest(['airport', 'carrier', 'month', 'incoming_delay']) AS dimension,
            unnest([coalesce(Dest, '[missing]'), coalesce(Operating_Airline, '[missing]'),
                coalesce(strftime(FlightDate, '%Y-%m'), '[missing]'),
                CASE WHEN ArrDelay IS NULL THEN '[missing]'
                     WHEN ArrDelay <= 0 THEN '01: early_or_on_time'
                     WHEN ArrDelay <= 15 THEN '02: 1-15'
                     WHEN ArrDelay <= 30 THEN '03: 16-30'
                     WHEN ArrDelay <= 60 THEN '04: 31-60'
                     WHEN ArrDelay <= 120 THEN '05: 61-120'
                     ELSE '06: over_120' END]) AS category
        FROM p JOIN d USING(source_row_number)
        WHERE p.pair_status='linked' OR d.alternative_status='linked'
    ''')


def profile(connection, scenario):
    condition = "pair_status='linked'" if scenario['policy'] == 'baseline' else "alternative_status='linked'"
    cursor = connection.execute(f'''
        WITH marked AS (
            SELECT *, actual_ground_minutes >= ? AND (? IS NULL OR actual_ground_minutes <= ?)
                AND (NOT ? OR scheduled_ground_minutes > 0) AS selected
            FROM dimensions WHERE {condition}
        )
        SELECT dimension, category, count(*) AS reference_pairs,
            count(*) FILTER (WHERE selected) AS selected_pairs,
            count(*) FILTER (WHERE selected AND ArrDelay>0) AS late_incoming_pairs,
            count(*) FILTER (WHERE selected AND ArrDelay>0 AND next_dep_delay>0) AS next_late_pairs
        FROM marked GROUP BY dimension, category ORDER BY dimension, category
    ''', [scenario['lower_minutes'], scenario['upper_minutes'], scenario['upper_minutes'],
          scenario['require_positive_scheduled']])
    rows = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]
    for row in rows:
        row['reference_share_pct'] = 100 * row['reference_pairs'] / scenario['policy_pairs']
        row['selected_share_pct'] = (100 * row['selected_pairs'] / scenario['pairs']
                                     if scenario['pairs'] else None)
        row['share_change_pp'] = (row['selected_share_pct'] - row['reference_share_pct']
                                  if scenario['pairs'] else None)
        row['within_group_retention_pct'] = 100 * row['selected_pairs'] / row['reference_pairs']
        row['next_late_pct_given_late_incoming'] = (
            100 * row['next_late_pairs'] / row['late_incoming_pairs'] if row['late_incoming_pairs'] else None)
    shifts = {}
    for dimension in ['airport', 'carrier', 'month', 'incoming_delay']:
        group = [row for row in rows if row['dimension'] == dimension]
        for key, expected in [('reference_pairs', scenario['policy_pairs']), ('selected_pairs', scenario['pairs']),
                              ('late_incoming_pairs', scenario['late_incoming_pairs']),
                              ('next_late_pairs', scenario['late_incoming_next_late'])]:
            if sum(row[key] for row in group) != expected:
                raise ValueError(f'Group counts differ from sensitivity report: {dimension}/{key}')
        shifts[dimension] = sum(abs(row['share_change_pp']) for row in group) / 2 if scenario['pairs'] else None
    return {'scenario': scenario, 'total_variation_pp': shifts, 'groups': rows}


def run(pair_dir, review_dir, sensitivity_dir, output_dir):
    if output_dir.exists():
        raise FileExistsError('Choose a new output directory')
    pairs, _, pair_meta = checked_input(pair_dir)
    decisions, review, review_meta = checked_input(review_dir)
    sensitivity_path = sensitivity_dir / 'report.json'
    sensitivity = json.loads(sensitivity_path.read_text())
    inputs = {'pairs': pair_meta, 'review': review_meta}
    if sensitivity['inputs'] != inputs or review['inputs']['pairs'] != pair_meta:
        raise ValueError('Input provenance does not match')
    with duckdb.connect(config={'memory_limit': '1GB'}) as connection:
        connection.read_parquet(str(pairs)).create_view('p')
        connection.read_parquet(str(decisions)).create_view('d')
        for name in ['p', 'd']:
            if not connection.execute(f'SELECT count(*)=count(DISTINCT source_row_number) FROM {name}').fetchone()[0]:
                raise ValueError('Duplicate source row IDs')
        mismatches = connection.execute('''SELECT count(*) FROM p FULL JOIN d USING(source_row_number)
            WHERE p.source_row_number IS NULL OR d.source_row_number IS NULL
                OR p.next_source_row_number IS DISTINCT FROM d.next_source_row_number
                OR p.pair_status IS DISTINCT FROM d.pair_status''').fetchone()[0]
        if mismatches:
            raise ValueError('Candidate and decision rows differ')
        prepare(connection)
        profiles = [profile(connection, scenario) for scenario in sensitivity['results']]
    report = {'inputs': inputs, 'sensitivity_report_sha256': file_hash(sensitivity_path),
              'code_sha256': file_hash(Path(__file__)),
              'environment': {'python': platform.python_version(), 'duckdb': duckdb.__version__},
              'reference': 'All linked pairs in the same policy before gap or scheduled screens.',
              'definitions': {'airport': 'Incoming Dest (shared airport)',
                              'carrier': 'Incoming Operating_Airline', 'month': 'Incoming FlightDate month',
                              'total_variation_pp': 'Half the sum of absolute category share changes in percentage points.'},
              'checks': {'copy_errors': mismatches, 'scenario_dimension_count_checks': len(profiles)*4*4},
              'profiles': profiles,
              'limitations': ['Marginal profiles do not adjust jointly for airport, carrier, month and delay.',
                              'Actual gap filtering selects on delay change; no causal interpretation.',
                              'References are selected linked pairs, not all flights or verified rotations.',
                              'Category counts are pairs, not unique aircraft or flights.']}
    output_dir.mkdir(parents=True)
    (output_dir / 'report.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n')
    print(json.dumps({'scenarios': len(profiles), 'checks': report['checks']}))
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ['pair', 'review', 'sensitivity', 'output']:
        parser.add_argument('--'+name+'-dir', type=Path, required=True)
    args = parser.parse_args()
    run(args.pair_dir, args.review_dir, args.sensitivity_dir, args.output_dir)
