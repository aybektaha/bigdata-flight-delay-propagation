"""Compare every Spark pair decision with DuckDB and keep the DuckDB result."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
from pyspark.sql import SparkSession

from src.airport_zones import file_hash
from src.multiyear_benchmark import QUERY
from src.multiyear_utc import BUCKETS, ROOT


def verify():
    target = ROOT/'decisions'
    if target.exists():
        raise FileExistsError(target)
    sql = QUERY.read_text()
    spark = (SparkSession.builder.master('local[2]').appName('Cross-year decisions')
             .config('spark.ui.enabled','false').config('spark.ui.showConsoleProgress','false')
             .config('spark.sql.shuffle.partitions','16').getOrCreate())
    try:
        with TemporaryDirectory(dir=ROOT) as tmp, duckdb.connect(config={'threads':'2','memory_limit':'700MB'}) as db:
            stage = Path(tmp)/'verified'
            stage.mkdir()
            checks = []
            for bucket in range(BUCKETS):
                paths = sorted(str(p) for p in ROOT.glob(f'utc_*/parts/bucket={bucket}/*.parquet'))
                spark.read.parquet(*paths).createOrReplaceTempView('flights')
                db.read_parquet(paths,hive_partitioning=False).create_view('flights',replace=True)
                result = stage/f'part-{bucket}.parquet'
                db.execute(f'COPY ({sql}) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)', [str(result)])
                with TemporaryDirectory(dir=tmp) as scratch:
                    spark.sql(sql).write.parquet(str(Path(scratch)/'pairs'))
                    left = db.read_parquet(str(result))
                    left.create_view('l', replace=True)
                    db.read_parquet(str(Path(scratch)/'pairs/*.parquet')).create_view('r',replace=True)
                    differences = ' OR '.join(f'l.{n} IS DISTINCT FROM r.{n}' for n in left.columns)
                    n, errors = db.execute(f'''SELECT count(*),count(*) FILTER (WHERE {differences}
                        OR l.id IS NULL OR r.id IS NULL) FROM l FULL JOIN r USING(yr,id)''').fetchone()
                expected = db.execute("SELECT count(*) FROM flights WHERE has_tail AND status='consistent_candidate'").fetchone()[0]
                if errors or n != expected:
                    raise ValueError(f'Bucket {bucket}: rows {n}/{expected}, errors {errors}')
                checks.append(dict(bucket=bucket, rows=n, errors=errors, sha256=file_hash(result)))
                print(f'Verified bucket {bucket}: {n}', flush=True)
            (stage/'verification.json').write_text(json.dumps(dict(
                checks=checks, query_sha256=file_hash(QUERY), spark=spark.version,
                duckdb=duckdb.__version__), indent=2)+'\n')
            stage.rename(target)
    finally:
        spark.stop()


if __name__ == '__main__':
    verify()
