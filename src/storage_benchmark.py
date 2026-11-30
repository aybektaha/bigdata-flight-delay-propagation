"""Compare local CSV and Parquet scans month by month with the same query."""
import csv
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
from pyspark.sql import SparkSession
from pyspark.sql.types import StructType

from src.airport_zones import file_hash
from src.multiyear_utc import ROOT

AGG = """SELECT count(*) AS rows, sum(CAST(ArrDelay AS BIGINT)) AS arrivals,
    sum(CAST(DepDelay AS BIGINT)) AS departures, count(DISTINCT Tail_Number) AS tails
    FROM flights"""


def run():
    target = ROOT/'storage.json'
    if target.exists():
        raise FileExistsError(target)
    base = Path('data/processed/annual_partitions_v1/flights')
    monthly = sorted(base.glob('Year=*/Month=*'), key=lambda p: tuple(
        int(k.split('=')[1]) for k in p.parts[-2:]))
    spark = (SparkSession.builder.master('local[2]').appName('Monthly storage scans')
             .config('spark.ui.enabled','false').config('spark.sql.session.timeZone','UTC')
             .config('spark.ui.showConsoleProgress','false').config('spark.sql.shuffle.partitions','16')
             .getOrCreate())
    rows = []
    try:
        with duckdb.connect(config={'threads':'2','memory_limit':'700MB'}) as db:
            for index, month in enumerate(monthly):
                with TemporaryDirectory(dir=ROOT) as temp:
                    csv_path = str(Path(temp)/'flights.csv')
                    paths = sorted(str(p) for p in month.glob('*.parquet'))
                    source = db.read_parquet(paths, hive_partitioning=True)
                    source.create_view('source', replace=True)
                    db.execute("""COPY source TO ? (FORMAT CSV, HEADER true, NULLSTR 'NA_NULL')""", [csv_path])
                    with open(csv_path, newline='') as stream:
                        columns = next(csv.reader(stream))
                    types = {n:str(t) for n,t in zip(source.columns,source.types)}
                    schema = spark.read.option('basePath',str(base)).parquet(*paths).schema
                    csv_schema = StructType([schema[n] for n in columns])

                    def measure(engine, fmt):
                        start = time.perf_counter()
                        if engine == 'spark':
                            frame = (spark.read.option('basePath',str(base)).parquet(*paths) if fmt=='parquet'
                                     else spark.read.schema(csv_schema).option('header',True)
                                     .option('nullValue','NA_NULL').option('mode','FAILFAST').csv(csv_path))
                            frame.createOrReplaceTempView('flights')
                            result = tuple(spark.sql(AGG).first())
                        else:
                            frame = (db.read_parquet(paths,hive_partitioning=True) if fmt=='parquet'
                                     else db.read_csv(csv_path,columns=types,header=True,na_values='NA_NULL'))
                            frame.create_view('flights',replace=True)
                            result = db.execute(AGG).fetchone()
                        return time.perf_counter()-start, result

                    order = [('duckdb','parquet'),('spark','csv'),('spark','parquet'),('duckdb','csv')]
                    if index % 2:
                        order.reverse()
                    if index == 0:
                        for engine, fmt in order:
                            measure(engine,fmt)
                    times, results = {}, []
                    for engine, fmt in order:
                        seconds, values = measure(engine, fmt)
                        times[f'{engine}_{fmt}'] = seconds
                        results.append(values)
                    if len(set(results)) != 1:
                        raise ValueError(f'{month}: different scan aggregates: {results}')
                    rows.append(dict(month=str(month.relative_to(base)), rows=results[0][0],
                                     csv_bytes=Path(csv_path).stat().st_size,
                                     parquet_bytes=sum(Path(p).stat().st_size for p in paths),
                                     seconds=times, aggregates=results[0]))
                    print(f'{month.name} {index+1}/{len(monthly)}', flush=True)
    finally:
        spark.stop()
    target.write_text(json.dumps(dict(months=rows, sql=AGG, code_sha256=file_hash(Path(__file__)),
                                      spark=spark.version, duckdb=duckdb.__version__,
                                      input_report_sha256=file_hash(base.parent/'report.json')), indent=2)+'\n')


if __name__ == '__main__':
    run()
