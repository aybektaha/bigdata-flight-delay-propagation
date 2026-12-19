"""Reconcile measured runs and save the tables used in the project report."""
import json
from pathlib import Path
from statistics import median

import duckdb

from src.airport_zones import file_hash
from src.multiyear_utc import ROOT
from src.buffer_replay import records


def load(path):
    return json.loads(path.read_text())


def validate_runs(runs):
    reference = runs[0]
    for run in runs:
        if run['query_sha256'] != reference['query_sha256'] or run['input_reports'] != reference['input_reports']:
            raise ValueError('Benchmark inputs or queries differ')
        if len(run['results']) != len(reference['results']):
            raise ValueError('Different number of input groups')
        for a, b in zip(run['results'], reference['results']):
            if any(a[k] != b[k] for k in ['bucket','rows','bytes']):
                raise ValueError('Different workload')
            def normalized(rows):
                return sorted(json.dumps(row, sort_keys=True) for row in rows)
            if normalized(a['groups']) != normalized(b['groups']):
                raise ValueError('Engine aggregates differ')


def summaries(runs):
    validate_runs(runs)
    reference = runs[0]
    scales = []
    for n in [1, 3, 8, 16]:
        inputs = reference['results'][:n]
        if len(inputs) != n:
            raise ValueError('Incomplete full run')
        item = dict(groups=n, rows=sum(r['rows'] for r in inputs), bytes=sum(r['bytes'] for r in inputs))
        for engine in ['duckdb','spark']:
            times = [sum(r['seconds'] for r in run['results'][:n]) for run in runs if run['engine'] == engine]
            item[engine] = dict(seconds=times, median=median(times))
        item['time_ratio'] = item['spark']['median']/item['duckdb']['median']
        scales.append(item)
    return scales


def main():
    result = ROOT/'summary.json'
    if result.exists():
        raise FileExistsError(result)
    runs = [load(ROOT/f'runs/{engine}_2_{i}.json') for engine in ['duckdb','spark'] for i in [1,2]]
    verification = load(ROOT/'decisions/verification.json')
    sources = [load(ROOT/f'utc_{y}/report.json') for y in range(2018,2023)]
    clocks = load(ROOT/'clock_validation.json')
    for row, report in zip(clocks,sources):
        if row['accepted_checked'] != report['validation']['status_counts']['consistent_candidate'] or row['four_clock_errors']:
            raise ValueError('Clock verification differs from the UTC report')
    scales = summaries(runs)
    with duckdb.connect(config={'threads':'2','memory_limit':'600MB'}) as db:
        db.read_parquet(str(ROOT/'decisions/*.parquet')).create_view('pairs')
        annual = records(db.execute("""SELECT yr,count(*) AS candidates,
            count(*) FILTER (WHERE baseline='linked') AS same_date,
            count(*) FILTER (WHERE guarded='linked') AS guarded
            FROM pairs GROUP BY yr ORDER BY yr"""))
        db.read_parquet(str(ROOT/'utc_*/parts/*/*.parquet'),hive_partitioning=False).create_view('utc_rows')
        boundaries = records(db.execute("""WITH crossing AS (
            SELECT yr,id,next_year,next_id,actual_gap FROM pairs WHERE guarded='linked' AND yr<>next_year)
            SELECT p.yr,p.next_year,count(*) AS pairs,
                count(*) FILTER (WHERE p.next_year=p.yr+1 AND month(a.day)=12 AND day(a.day)=31
                    AND month(b.day)=1 AND day(b.day)=1) AS dec31_jan1,
                count(*) FILTER (WHERE p.actual_gap>0 AND p.actual_gap<=1440) AS within_day
            FROM crossing p JOIN utc_rows a ON p.yr=a.yr AND p.id=a.id
            JOIN utc_rows b ON p.next_year=b.yr AND p.next_id=b.id
            GROUP BY p.yr,p.next_year ORDER BY p.yr,p.next_year"""))
    if sum(r['candidates'] for r in annual) != sum(r['rows'] for r in verification['checks']):
        raise ValueError('Decision count changed')
    replay = load(ROOT/'buffer_replay.json')
    for row in verification['checks']:
        key = f"part-{row['bucket']}.parquet"
        if row['errors'] or replay['inputs'][key] != row['sha256']:
            raise ValueError('Replay input differs from verified decisions')
    metrics = [dict(engine=r['engine'], trial=r['trial'], max_rss_os_units=r['max_rss_os_units'],
                    shuffle_bytes_written=r['shuffle_bytes_written']) for r in runs]
    summary = dict(utc=[r['validation'] for r in sources], clocks=clocks, annual_pairs=annual,
                   boundaries=boundaries, benchmark=scales, metrics=metrics, replay=replay,
                   query_sha256=verification['query_sha256'], code_sha256=file_hash(Path(__file__)))
    result.write_text(json.dumps(summary, indent=2)+'\n')


if __name__ == '__main__':
    main()
