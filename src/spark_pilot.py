"""Rebuild 2022 flight links in local Spark using the checked UTC timestamps."""
import argparse
import json
from pathlib import Path

from pyspark.sql import SparkSession

from src.airport_zones import file_hash


def read_report(folder):
    return json.loads((folder / 'report.json').read_text())


def checked_file(folder, report):
    path = folder / report['output']['filename']
    if file_hash(path) != report['output']['sha256']:
        raise ValueError(f'File differs from its report: {path}')
    return str(path)


def build_links(spark):
    return spark.sql("""
        WITH guarded AS (
            SELECT f.source_row_number AS id, Tail_Number AS tail, Origin, Dest,
                CAST(FlightDate AS DATE) AS day, timestamp_status, actual_departure_utc AS dep,
                actual_arrival_utc AS arr,
                min(CASE WHEN timestamp_status <> 'consistent_candidate' THEN CAST(FlightDate AS DATE) END)
                    OVER (PARTITION BY Tail_Number ORDER BY CAST(FlightDate AS DATE) DESC
                          RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS next_bad_day
            FROM flights f JOIN times USING (source_row_number)
            WHERE Tail_Number IS NOT NULL AND trim(Tail_Number) <> ''
        ), timed AS (
            SELECT *, count(*) OVER (PARTITION BY tail, dep) > 1 AS tied,
                coalesce(max(arr) OVER (PARTITION BY tail ORDER BY dep,id ROWS BETWEEN
                    UNBOUNDED PRECEDING AND 1 PRECEDING) > dep, false)
                OR coalesce(arr > lead(dep) OVER (PARTITION BY tail ORDER BY dep,id), false) AS overlap
            FROM guarded WHERE timestamp_status = 'consistent_candidate'
        ), paired AS (
            SELECT *, lead(named_struct('id',id,'day',day,'bad',next_bad_day,'origin',Origin,
                'dep',dep,'tied',tied,'overlap',overlap)) OVER (PARTITION BY tail ORDER BY dep,id) AS n
            FROM timed
        ), checks AS (
            SELECT *, CASE WHEN n.id IS NULL THEN 'no_next_flight'
                WHEN day = next_bad_day OR n.day = n.bad THEN 'blocked_tail_day' END AS first_reason,
                CASE WHEN tied OR n.tied THEN 'tied_departure'
                     WHEN overlap OR n.overlap THEN 'overlapping_flights'
                     WHEN Dest IS NULL OR n.origin IS NULL OR Dest <> n.origin THEN 'airport_mismatch'
                     WHEN n.dep <= arr THEN 'nonpositive_ground_time' ELSE 'linked' END AS other_reason
            FROM paired
        )
        SELECT id, n.id AS next_id,
            coalesce(first_reason, CASE WHEN day <> n.day THEN 'different_source_date' END,
                     other_reason) AS baseline,
            coalesce(first_reason, CASE WHEN least(next_bad_day,n.bad) <= greatest(day,n.day)
                     THEN 'blocked_date_interval' END, other_reason) AS guarded
        FROM checks
    """)


def run(spark, data, output):
    if output.exists():
        raise FileExistsError('Choose a new report path')
    partitions = data / 'annual_partitions_v1'
    timestamps = data / '2022_timestamps_v1'
    review = data / '2022_pair_review_v1'
    partition_report = read_report(partitions)
    time_report = read_report(timestamps)
    reference = read_report(review)
    if (partition_report['source_hashes']['2022'] != time_report['input']['sha256']
            or time_report['output']['sha256'] != reference['inputs']['timestamps']['sha256']):
        raise ValueError('Inputs refer to different source data')
    all_flights = spark.read.parquet(str(partitions / 'flights'))
    counts = {(r.Year, r.Month): r['count'] for r in all_flights.groupBy('Year', 'Month').count().collect()}
    expected = {(r['year'], r['month']): r['rows'] for r in partition_report['partitions']}
    if counts != expected:
        raise ValueError('Spark monthly counts differ from the partition report')
    flights = all_flights.where('Year = 2022')
    monthly = {month: count for (year, month), count in counts.items() if year == 2022}
    flights.createOrReplaceTempView('flights')
    times = spark.read.parquet(checked_file(timestamps, time_report))
    times.select('source_row_number', 'timestamp_status', 'actual_departure_utc',
                 'actual_arrival_utc').createOrReplaceTempView('times')
    build_links(spark).createOrReplaceTempView('computed')
    spark.read.parquet(checked_file(review, reference)).createOrReplaceTempView('reference')
    groups = spark.sql("""
        SELECT baseline, guarded, count(*) AS pairs, count_if(id IS NULL OR source_row_number IS NULL
            OR NOT (next_id <=> next_source_row_number) OR NOT (baseline <=> pair_status)
            OR NOT (guarded <=> alternative_status)) AS errors
        FROM computed FULL JOIN reference ON id = source_row_number GROUP BY baseline, guarded
        ORDER BY baseline, guarded
    """).collect()
    actual = {(r.baseline, r.guarded): r.pairs for r in groups}
    expected = {(r['pair_status'], r['alternative_status']): r['pairs'] for r in reference['transitions']}
    if actual != expected or any(r.errors for r in groups):
        raise ValueError(f'Pair comparison failed: {groups}')
    report = dict(spark=spark.version, master=spark.sparkContext.master, monthly=monthly,
                  matched_months=len(counts), all_year_rows=sum(counts.values()),
                  candidates=sum(actual.values()), baseline_links=sum(r.pairs for r in groups if r.baseline == 'linked'),
                  guarded_links=sum(r.pairs for r in groups if r.guarded == 'linked'),
                  comparison=[r.asDict() for r in groups], code_sha256=file_hash(Path(__file__)),
                  input_reports={d.name: file_hash(d / 'report.json') for d in (partitions,timestamps,review)})
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=Path('data/processed'))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    spark = (SparkSession.builder.appName('Flight pairing pilot').master('local[2]')
             .config('spark.sql.session.timeZone', 'UTC').config('spark.ui.enabled', 'false')
             .config('spark.sql.shuffle.partitions', '32').config('spark.ui.showConsoleProgress', 'false')
             .getOrCreate())
    try:
        run(spark, args.data, args.output)
    finally:
        spark.stop()
