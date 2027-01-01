# Cluster scaling with more data

On the original data, eight executors were only 2.19 times as fast as two, an efficiency of 0.55. Each measured job handles about 1.8 million rows, which is little work for 16 cores. Here we repeat the benchmark on 1, 4 and 16 times the data and measure how speedup and efficiency change. We also record where the executor time goes.

**The larger data is replicated. It holds no new flights.** The copies have the same distributions as the original, so these runs say how the job behaves with more rows of the same kind. They say nothing new about flight delays.

Status on 1 January 2027: the data for scale 4 is in the bucket and one check run has passed. The full matrix has not run yet, so there are no speedup results below.

## Local results on the Mac

We ran the same pairing query on an Apple M4 with 16 GB of RAM. Both engines used eight threads. Spark used eight shuffle partitions. Each cell shows the mean and sample standard deviation in seconds over five runs. All 20 runs matched the scaled reference across all 16 groups.

| Input | Rows | Spark 4.0.1 | DuckDB 1.4.5 | Files |
|---|---:|---:|---:|---|
| 4x | 116,775,128 | 64.28 ± 3.51 | 53.73 ± 5.29 | [Trials](local_scaling/s4/trials.csv), [summary](local_scaling/s4/summary.csv) |
| 16x | 467,100,512 | 373.23 ± 65.88 | 307.68 ± 22.83 | [Trials](local_scaling/s16/trials.csv), [summary](local_scaling/s16/summary.csv) |

With four times as many rows, DuckDB took 5.73 times as long and Spark took 5.81 times as long. Spark varied more at 16x, from 307.65 to 447.99 seconds. We also changed its memory setting at 16x, so the Spark ratio includes both changes.

DuckDB ran out of memory twice at 4x with the original 1 GB limit. We restarted the matrix with an 8 GB limit for both sizes. Spark used an 8g driver at both sizes. At 16x we ran out of temporary disk space, then hit a Java heap error during sorting after freeing space. We set `spark.memory.fraction=0.4` for all five successful 16x runs. We finished the DuckDB runs separately and repeated one interrupted Spark trial. The CSV follows the matrix order. The shuffle columns apply only to Spark.

### Repeat the Mac settings

Prepare the scaled inputs and references using the [local instructions](LOCAL_BENCHMARK_MATRIX.md). Use fresh output directories because the runner reuses existing trials. We used a separate source copy to keep the original runner hash for the 1x runs. From the project root, with the Python environment and Spark ready, run the following in a new shell.

```sh
project_root="$PWD"
work=$(mktemp -d)
cp -R src "$work/src"
cd "$work" || exit 1
git apply "$project_root/docs/local_scaling/duckdb_8gb.patch"
run_scale() {
    "$project_root/.venv/bin/python" -m src.local_benchmark_matrix \
        --input "$project_root/data/processed/scaled_v1/s$1" \
        --reference "$project_root/data/processed/multiyear_v1/cluster_reference_s$1.json" \
        --threads 8 --partitions 8
}
export PYSPARK_SUBMIT_ARGS='--driver-memory 8g pyspark-shell'
run_scale 4
export PYSPARK_SUBMIT_ARGS='--driver-memory 8g --conf spark.memory.fraction=0.4 pyspark-shell'
run_scale 16
```

## How the data is scaled

`src/scale_data.py` reads the files of each year and aircraft group and writes K copies of the rows. In copy `c`, from 0 to K-1, the tail number gets the suffix `#c`, so `N102NN` becomes `N102NN#0`, `N102NN#1` and so on. Rows without a tail stay as they are. All other columns, their order and their types are unchanged.

The query links flights only within one tail number. Two copies of an aircraft have different tail numbers, so they never link to each other, and each copy gives the same pairs as the original.

- The directory layout is the same as in the original data. A copy stays in the group of its original aircraft, although its new tail number would hash to another group. Each of the 16 measured jobs therefore grows by exactly K.
- There is one file per copy, year and group, with the zstd compression of the source. Spark writes these files and DuckDB wrote the original ones. At scale 4 the bytes grew 4.28 times.
- `manifest.json` records the scale, the source, the code hash and the rows, files and bytes of every year and group. It is written last. The script refuses an output directory that is not empty.
- Scale 1 is the original data, untouched.

| Scale | Rows | Files | Bytes |
|---:|---:|---:|---:|
| 1 | 29,193,782 | 80 | 489,574,759 |
| 4 | 116,775,128 | 320 | 2,097,616,518 |
| 16 | 467,100,512 | 1,280 | not built yet |

## The reference for scaled data

With independent copies, the rows of each group and the count and sums of every result row must be exactly K times their values at scale 1. `python -m src.cluster_reference ..\yzv411e-data --scale 4` derives the reference this way and records in the file which reference it comes from.

We checked the rule with real data instead of assuming it.

- We built scale 2 for three groups and ran the real query on it in DuckDB. All 203 result rows over 10,805,964 input rows were exactly twice the original ones.
- We then built scale 2 for all 16 groups, 58,387,564 rows. DuckDB and local Spark both matched the derived reference.
- A test runs the real query on a small sample with linked, tied, blocked and cross-year flights. It also confirms that copies which keep their tail number do not match.

To repeat the check on any scaled directory, run `python -m src.cluster_reference SCALED_DIRECTORY --check REFERENCE`.

File counts and bytes depend on the machine that wrote the copies. Scaled runs compare rows and result rows only. They still record files and bytes.

## Matrix

Cache off, three runs each, executors of 2 cores and 4 GB, adaptive execution off.

| Cluster | Nodes | vCPUs | Executors | Scales | Shuffle partitions |
|---|---|---:|---:|---|---|
| `bench-n2-single` | single node | 4 | 2 | 1, 4, 16 | 8 |
| `bench-n2-w2` | 1 master, 2 workers | 12 | 4 | 1, 4, 16 | 8 |
| `bench-n2-w4` | 1 master, 4 workers | 20 | 8 | 1, 4, 16 | 8, and 64 at scale 16 |
| `bench-n2-w6` | 1 master, 6 workers | 28 | 12 | 1, 4, 16 | 8 |

Scale 1 runs again with the new job, so every scale has the same code hash and the same metrics. The reports go to `cluster_benchmark/runs_scale/`. The older reports stay where they are.

## Boot disks

Spark keeps its shuffle files on the boot disk, and they stay there until the run ends. In the check run, the free space fell by as much as the run wrote.

- **Space.** A fresh single node with a 50 GB disk had 32.7 GB free. A scale-16 run writes about 18.8 GB of shuffle data including the warm-up, so 50 GB would leave about 12 GB with room for spilled data.
- **Speed.** Google lists 0.12 MiB/s per GiB for `pd-standard`, which is 6 MiB/s for 50 GB. The single node would have to write 11.5 MB/s on average at scale 16 for the shuffle alone. With 8 partitions the sorts also spill. Locally, one group at scale 16 spilled 1.9 GB to disk.

A slow disk would also distort the comparison. The single node has one disk and the largest cluster has six worker disks, so a limit at the disk would make the larger clusters look better than they are. We plan to use 60 GB `pd-balanced` disks for every cluster and every scale, including scale 1. Google lists a baseline of 140 MiB/s for that type plus 0.28 MiB/s per GiB. Eight nodes take 480 of the 500 GB SSD quota.

## Run the matrix

Upload the job files and the references. Repeat the first line after any change to the scripts.

```powershell
$Work = 'gs://yzv411e-osmancan-data/cluster_benchmark'
gcloud storage cp src/cluster_benchmark.py src/scale_data.py src/multiyear_pairs.sql "$Work/code_scale/"
foreach ($k in 4, 16) {
    python -m src.cluster_reference ..\yzv411e-data --scale $k
    gcloud storage cp "..\yzv411e-data\cluster_reference_s$k.json" "$Work/reference_s$k.json"
}
```

Start one command in each of two windows.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_cluster_pipeline.ps1 -Terminal scale-A -Clusters bench-n2-w4,bench-n2-w6 -Scales 1,4,16 -Partitions 8 -Cache off -Extra bench-n2-w4:16:64 -DiskType pd-balanced -DiskSize 60
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_cluster_pipeline.ps1 -Terminal scale-B -Clusters bench-n2-w2,bench-n2-single -Scales 1,4,16 -Partitions 8 -Cache off -DiskType pd-balanced -DiskSize 60
```

- Each cluster finishes a scale before it starts the next larger one. Every scale starts with a one-group check run, which is trial 0 and stays out of the tables.
- Missing scaled data is built once, by whichever cluster needs it first. The other cluster waits for that job. If a build fails, the pipeline stops that cluster. Remove the unfinished directory under `scaled_v1/` before the next start.
- `bench-n2-w6` needs 28 of the 32 vCPUs. Its window waits until the other clusters leave enough quota. Nothing is billed for it while it waits.
- A job may take 45 minutes at scale 1, 69 at scale 4 and 165 at scale 16. A build may take 50 minutes, less than the 60 idle minutes after which Dataproc deletes a cluster.
- The maximum age of a cluster is the sum of the time limits of its remaining jobs. A job starts only if it could run into its time limit before the cluster is deleted.
- The same command resumes an interrupted night.

`-CheckOnly` stops after the check run, and `-CheckBuckets 2` gives it two groups.

## What the reports record

The job reads its own event log and adds up the tasks of the timed jobs, for the run in `metrics` and for each group in `results`. We checked the field names against an event log of Spark 4.1.2.

- `executor_run_seconds` is the time tasks spent running, added over all tasks. `executor_cpu_seconds`, `gc_seconds`, `shuffle_write_seconds` and `fetch_wait_seconds` are compared with it. These shares overlap and do not add up to one. Writing shuffle data uses the processor too, and a garbage collection counts for both tasks of an executor.
- `shuffle_local_bytes_read` and `shuffle_remote_bytes_read` separate shuffle data read on the same executor from data read from others.
- `memory_bytes_spilled` and `disk_bytes_spilled` are the size of spilled data in memory and on disk.
- `peak_execution_memory_bytes` is the largest value of a single task. Spark counts the memory of sorts and aggregations here, not the whole executor.
- `peak_executor_heap_bytes` and `peak_executor_rss_bytes` are the largest Java heap and resident memory of one executor during the timed stages. Spark logs them only with `spark.eventLog.logStageExecutorMetrics`, and the resident memory only with `spark.executor.processTreeMetrics.enabled`. Both are on, and executors are sampled every second. A shorter peak can be missed. The older cluster runs did not have these settings.
- `input_bytes_read` works for Cloud Storage. For local files Spark 4.1.2 counted only about 40 KB of a 29 MB group, so do not use it for local runs.
- `node_disks` gives the size and free space of the disk under each executor before and after the run.

## Check run

One run on `bench-n2-single` on 1 January 2027, at scale 4, with two of the 16 groups, 16 shuffle partitions and a 50 GB `pd-standard` disk. It matched the derived reference. It is not part of the matrix.

| Measure | Value |
|---|---:|
| Rows | 14,388,936 |
| Measured time | 47.48 s |
| Seconds per million rows | 3.30 |
| Tasks, failed tasks | 74, 0 |
| Executor run time | 169.6 s |
| CPU time | 125.0 s, 73.7% |
| GC time | 3.7 s, 2.2% |
| Shuffle write time | 2.5 s, 1.5% |
| Fetch wait time | 0.08 s, 0.04% |
| Shuffle bytes written | 554,769,641 |
| Input bytes read | 222,647,575 of 260,811,031 in the files |
| Spilled to disk | 0 |
| Peak execution memory of a task | 369 MB |
| Peak executor heap | 1.32 GB |
| Peak executor resident memory | 1.82 GB |
| Free disk before and after | 32.7 GB, 31.9 GB |

About a quarter of the executor run time is neither CPU, GC, shuffle writing nor fetch wait. The event log does not say what it is. Waiting for Cloud Storage and for a free processor on a node shared with the driver are both possible.

## Results

Not measured yet. After the matrix, copy the reports and build the tables and figures.

```powershell
New-Item -ItemType Directory -Force data\processed\multiyear_v1\cluster_runs_scale | Out-Null
gcloud storage cp "gs://yzv411e-osmancan-data/cluster_benchmark/runs_scale/*.json" data\processed\multiyear_v1\cluster_runs_scale\
python -m src.cluster_scaling
python -m src.cluster_scaling_figures
```

`summary.csv` has one row per scale, cluster and partition setting, with the mean and standard deviation, speedup and efficiency against two executors at the same scale, seconds per million rows, the shares of executor time and the metrics above. If a night stopped early, `--scales 1 4` limits the summary to complete scales. The figures are `cluster_scaling_efficiency.png` and `cluster_scaling_time.png` in `docs/figures/`.

## How to read these numbers

- The data is replicated. Real growth would bring new aircraft, airports and delays, and perhaps groups of uneven size. Replication keeps every group exactly as uneven as it was.
- Copies multiply the number of aircraft, not the flights per aircraft. The windows per tail number stay as long as before, and there are more of them to spread over the tasks.
- With 8 shuffle partitions, at most 8 tasks run at the same time after the shuffle. The clusters with 8 and 12 executors have 16 and 24 cores, so part of them has no work in those stages at any scale. This limits the speedup whatever the data size. The runs with 64 partitions on `bench-n2-w4` show how much it matters at scale 16.
- The 2-executor baseline is the single node, where the executors share four vCPUs with the driver and the cluster services. This probably makes the baseline slower and the speedups larger than they would be against two executors on a worker of their own.
- The files at scale 1 were written by DuckDB and the others by Spark. They are of similar size but not organised the same way inside, which can change the scan time a little between scale 1 and 4.
- Above 32 input files, Spark lists them in a small job of its own. This happens from scale 16 on and counts as part of the measured time.
- Scale 1 uses other disks and a job with more logging than the 120 earlier runs. Compare the scales with each other, not with the older tables.
