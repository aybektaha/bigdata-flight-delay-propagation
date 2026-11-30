"""Compare scheduled ground-time groups within incoming-delay strata."""
import argparse, json, platform
from pathlib import Path
import duckdb
from src.airport_zones import file_hash
from src.pair_review import checked_input

def run(pair_dir, review_dir, output_dir):
    if output_dir.exists(): raise FileExistsError('Choose a new output directory')
    pairs, _, pair_meta = checked_input(pair_dir)
    decisions, review, review_meta = checked_input(review_dir)
    if review['inputs']['pairs'] != pair_meta: raise ValueError('Input provenance does not match')
    with duckdb.connect(config={'memory_limit':'1GB'}) as c:
        c.read_parquet(str(pairs)).create_view('p'); c.read_parquet(str(decisions)).create_view('d')
        dup=c.execute('SELECT count(*)-count(DISTINCT source_row_number) FROM d').fetchone()[0]
        mis=c.execute('''SELECT count(*) FROM p FULL JOIN d USING(source_row_number)
          WHERE p.source_row_number IS NULL OR d.source_row_number IS NULL
          OR p.pair_status IS DISTINCT FROM d.pair_status
          OR p.next_source_row_number IS DISTINCT FROM d.next_source_row_number''').fetchone()[0]
        if dup or mis: raise ValueError('Pair decision alignment check failed')
        c.execute('''CREATE TEMP TABLE base AS SELECT p.*, d.alternative_status,
          CASE WHEN ArrDelay IS NULL THEN '[missing]' WHEN ArrDelay<=0 THEN '01: <=0'
          WHEN ArrDelay<=15 THEN '02: 1-15' WHEN ArrDelay<=30 THEN '03: 16-30'
          WHEN ArrDelay<=60 THEN '04: 31-60' WHEN ArrDelay<=120 THEN '05: 61-120' ELSE '06: >120' END AS delay_group,
          CASE WHEN scheduled_ground_minutes IS NULL THEN '[missing]'
          WHEN scheduled_ground_minutes<=0 THEN '01: <=0'
          WHEN scheduled_ground_minutes<15 THEN '02: 1-14' WHEN scheduled_ground_minutes<30 THEN '03: 15-29'
          WHEN scheduled_ground_minutes<45 THEN '04: 30-44' WHEN scheduled_ground_minutes<60 THEN '05: 45-59'
          WHEN scheduled_ground_minutes<120 THEN '06: 60-119' WHEN scheduled_ground_minutes<240 THEN '07: 120-239'
          WHEN scheduled_ground_minutes<480 THEN '08: 240-479' ELSE '09: 480+' END AS gap_group
          FROM p JOIN d USING(source_row_number) WHERE p.pair_status='linked' OR d.alternative_status='linked' ''')
        rows=[]
        for policy, cond in [('baseline',"pair_status='linked'"),('cross_date_guarded',"alternative_status='linked'")]:
          cur=c.execute(f'''SELECT delay_group,gap_group,count(*) pairs,
            count(*) FILTER(WHERE ArrDelay>0) late_incoming,
            count(*) FILTER(WHERE ArrDelay>0 AND next_dep_delay>0) next_late,
            avg(next_dep_delay) mean_next_dep,median(next_dep_delay) median_next_dep,
            avg(delay_change_minutes) mean_change,median(delay_change_minutes) median_change,
            avg(delay_change_minutes) FILTER(WHERE ArrDelay>0) mean_change_late
            FROM base WHERE {cond} GROUP BY ALL ORDER BY delay_group,gap_group''')
          for x in cur.fetchall():
            d=dict(zip([z[0] for z in cur.description],x));d['policy']=policy
            d['next_late_pct_late_incoming']=100*d['next_late']/d['late_incoming'] if d['late_incoming'] else None
            rows.append(d)
        totals=[dict(zip(['policy','pairs'],x)) for x in c.execute("SELECT 'baseline',count(*) FROM base WHERE pair_status='linked' UNION ALL SELECT 'cross_date_guarded',count(*) FROM base WHERE alternative_status='linked'").fetchall()]
        missing_gap = c.execute("SELECT count(*) FROM base WHERE gap_group='[missing]'").fetchone()[0]
        missing=c.execute("SELECT count(*) FROM base WHERE delay_group='[missing]'").fetchone()[0]
    output_dir.mkdir(parents=True)
    report={'inputs':{'pairs':pair_meta,'review':review_meta},'code_sha256':file_hash(Path(__file__)),
      'environment':{'python':platform.python_version(),'duckdb':duckdb.__version__},
      'definitions':{'late':'Signed delay > 0 minutes.','outcome':'next DepDelay; delay change = next DepDelay - ArrDelay.',
      'scheduled_gap':'next scheduled departure minus incoming scheduled arrival, minutes.','bounds':'Integer-minute bins; category labels state bounds.'},
      'checks':{'decision_row_mismatches':mis,'duplicate_decisions':dup,'missing_delay_pairs':missing,'missing_scheduled_gap_pairs':missing_gap},'policy_totals':totals,'results':rows,
      'limitations':['Scheduled ground time is not proven spare buffer or verified tail assignment.','Cell summaries are descriptive and not adjusted for other factors or dependence.','Both policies select clean records; no causal or operational recommendation is made.','Positive scheduled gaps are not minimum-turnaround estimates.']}
    (output_dir/'report.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    print(json.dumps({'checks':report['checks'],'policy_totals':totals,'cells':len(rows)}));return report
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--pair-dir',type=Path,required=True);p.add_argument('--review-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();run(a.pair_dir,a.review_dir,a.output_dir)
