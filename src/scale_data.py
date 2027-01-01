"""Write K independent copies of the compact flight data for the scaling benchmark."""
import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from functools import reduce
from pathlib import Path

# Dataproc receives this file alone.
BUCKETS = 16
YEARS = range(2018, 2023)
MANIFEST, CLAIM = 'manifest.json', '_building'
# Groups written at the same time. Most of the wait is for storage, not for the processor.
WRITERS = 8


def copy_tail(copy):
    """SQL for the tail in one copy. The suffix keeps copies of an aircraft from linking to each other."""
    return f"CASE WHEN has_tail THEN tail || '#{copy}' ELSE tail END"


def run(args):
    from pyspark.sql import SparkSession
    from pyspark.sql.functions import expr
    if args.scale < 2:
        raise ValueError('Scale 1 is the original data')
    builder = SparkSession.builder.appName(f'scale-data-{args.scale}')
    if args.master:
        builder = builder.master(args.master)
    spark = (builder.config('spark.sql.session.timeZone', 'UTC').config('spark.ui.showConsoleProgress', 'false')
             # Read every year and group as one partition, so each copy becomes one file.
             .config('spark.sql.files.minPartitionNum', '1').config('spark.sql.files.maxPartitionBytes', '1g')
             .config('spark.hadoop.mapreduce.fileoutputcommitter.marksuccessfuljobs', 'false').getOrCreate())
    sc = spark.sparkContext
    jvm, conf = sc._jvm, sc._jsc.hadoopConfiguration()
    source, output = (jvm.org.apache.hadoop.fs.Path(p).getFileSystem(conf).makeQualified(
        jvm.org.apache.hadoop.fs.Path(p)).toString().rstrip('/') for p in (args.input, args.output))
    fs = jvm.org.apache.hadoop.fs.Path(output).getFileSystem(conf)

    def path(uri):
        return jvm.org.apache.hadoop.fs.Path(uri)

    def listing(pattern):
        return sorted((s.getPath().toString(), s.getLen())
                      for s in path(pattern).getFileSystem(conf).globStatus(path(pattern)) or [])

    def write(uri, data):
        # Creation fails if the file exists, so two builds cannot fill the same output.
        stream = fs.create(path(uri), False)
        stream.write(bytearray(data))
        stream.close()

    def footer(uri):
        reader = jvm.org.apache.parquet.hadoop.ParquetFileReader.open(
            jvm.org.apache.parquet.hadoop.util.HadoopInputFile.fromPath(path(uri), conf))
        try:
            blocks = reader.getFooter().getBlocks()
            return reader.getRecordCount(), blocks.get(0).getColumns().get(0).getCodec().name().lower()
        finally:
            reader.close()

    def copy_group(part):
        year, bucket = part
        folder = f'utc_{year}/parts/bucket={bucket}'
        paths = [p for p, _ in listing(f'{source}/{folder}/*.parquet')]
        if not paths:
            raise ValueError(f'Incomplete input: {folder}')
        footers = [footer(p) for p in paths]
        codec, = {c for _, c in footers}
        rows = spark.read.parquet(*paths)
        copies = reduce(lambda a, b: a.unionAll(b), [
            rows.withColumn('tail', expr(copy_tail(c))) for c in range(args.scale)])
        copies.write.mode('append').option('compression', codec).parquet(f'{output}/{folder}')
        if spark.read.parquet(f'{output}/{folder}').dtypes != rows.dtypes:
            raise ValueError(f'Columns changed: {folder}')
        written = listing(f'{output}/{folder}/*.parquet')
        expected = sum(n for n, _ in footers)
        if [footer(p) for p, _ in written] != [(expected, codec)]*args.scale:
            raise ValueError(f'Unexpected files or rows: {folder}')
        print(f'{folder}: {len(written)} files', flush=True)
        return dict(year=year, bucket=bucket, codec=codec, rows=expected*args.scale, files=len(written),
                    bytes=sum(size for _, size in written))

    try:
        if listing(f'{output}/*'):
            raise FileExistsError(f'Output is not empty: {output}')
        write(f'{output}/{CLAIM}', b'')
        for year in YEARS:
            # The runs name their source data by the hash of this report.
            for report, _ in listing(f'{source}/utc_{year}/report.json'):
                write(f'{output}/utc_{year}/report.json',
                      bytes(spark.read.format('binaryFile').load(report).head().content))
        with ThreadPoolExecutor(WRITERS) as pool:
            parts = list(pool.map(copy_group, [(y, b) for y in YEARS for b in range(args.buckets)]))
        code = Path(__file__).read_bytes().replace(b'\r\n', b'\n')
        manifest = dict(scale=args.scale, buckets=args.buckets, source=source, version=spark.version,
                        code_sha256=hashlib.sha256(code).hexdigest(),
                        **{k: sum(p[k] for p in parts) for k in ('rows', 'files', 'bytes')}, parts=parts)
        write(f'{output}/{MANIFEST}', (json.dumps(manifest, indent=2) + '\n').encode())
        fs.delete(path(f'{output}/{CLAIM}'), False)
        print(json.dumps({k: v for k, v in manifest.items() if k != 'parts'}), flush=True)
    finally:
        spark.stop()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', help='Directory holding utc_YYYY/')
    parser.add_argument('output', help='New directory for the copies')
    parser.add_argument('--scale', type=int, required=True)
    parser.add_argument('--buckets', type=int, default=BUCKETS)
    parser.add_argument('--master', help='For example local[8]. Leave out on Dataproc')
    run(parser.parse_args())
