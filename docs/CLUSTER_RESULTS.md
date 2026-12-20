# Dataproc cluster results

We ran the flight-pairing benchmark on six Dataproc clusters and compared it with the local runs. Four clusters with standard boot disks each ran 24 measured jobs: 8, 16, 32 and 64 shuffle partitions, with and without the cache, three times each. Two clusters with SSD boot disks each ran the 12 jobs with 8 and 16 partitions. All 120 runs returned the same grouped counts and sums as the DuckDB reference. The [cluster benchmark guide](CLUSTER_BENCHMARK.md) describes the job and the commands.

| Cluster | Nodes | Machine type | Boot disks | Executors | Executor cores |
|---|---|---|---|---:|---:|
| `bench-n2-single` | single node | n2-standard-4 | pd-standard, 50 GB | 2 | 4 |
| `bench-n2-w2` | 1 master, 2 workers | n2-standard-4 | pd-standard, 50 GB | 4 | 8 |
| `bench-n2-w4` | 1 master, 4 workers | n2-standard-4 | pd-standard, 50 GB | 8 | 16 |
| `bench-e2-w4` | 1 master, 4 workers | e2-standard-4 | pd-standard, 50 GB | 8 | 16 |
| `bench-n2-single-ssd` | single node | n2-standard-4 | pd-ssd, 100 GB | 2 | 4 |
| `bench-n2-w4-ssd` | 1 master, 4 workers | n2-standard-4 | pd-ssd, 100 GB | 8 | 16 |

Every run used Spark 4.1.2 and Java 21.0.13 on image `3.0-debian13` in zone `europe-west1-b`, with executors of 2 cores and 4 GB. All requested executors had registered before timing started and were still registered at the end. Times below are seconds for the 16 aircraft groups, shown as mean ± sample standard deviation. One-group trial 0 runs are left out. The sections before [Disk type](#disk-type) use the four clusters with standard disks.

## Results

### Run time by number of executors

![Run time on 2, 4 and 8 executors without the cache, with the fastest local Spark and DuckDB times as dashed lines](figures/cluster_executors.png)

Without the cache, the measured time covers the Parquet scan from Cloud Storage, planning, windows, aggregation and collection.

| Cluster | Executors | 8 partitions | 16 partitions | 32 partitions | 64 partitions |
|---|---:|---:|---:|---:|---:|
| `bench-n2-single` | 2 | 108.53 ± 1.09 | 110.77 ± 1.12 | 118.01 ± 1.71 | 129.85 ± 0.65 |
| `bench-n2-w2` | 4 | 67.20 ± 1.49 | 70.23 ± 2.29 | 72.73 ± 0.82 | 76.56 ± 0.77 |
| `bench-n2-w4` | 8 | 49.57 ± 0.75 | 50.93 ± 2.47 | 52.35 ± 1.36 | 57.83 ± 3.71 |
| `bench-e2-w4` | 8 | 55.40 ± 0.80 | 54.56 ± 0.87 | 56.75 ± 0.81 | 61.26 ± 0.64 |

The fastest setting in this table took **49.57 seconds**, on eight n2 executors with 8 shuffle partitions. The fastest local settings took **15.76 seconds** in Spark and **9.56 seconds** in DuckDB, both with eight threads. The cluster time is 3.1 times the local Spark time.

### Speedup and efficiency

Speedup is the time on 2 executors divided by the time on 4 or 8. Efficiency is the speedup divided by the growth in executors, so 2 for four executors and 4 for eight. The last column is the gain from the second doubling alone. The three n2 clusters supply the times.

| Cache | Shuffle partitions | 2 executors (s) | 4 executors (s) | 8 executors (s) | Speedup at 4 | Speedup at 8 | Efficiency at 4 | Efficiency at 8 | Speedup from 4 to 8 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| off | 8 | 108.53 | 67.20 | 49.57 | 1.61 | 2.19 | 0.81 | 0.55 | 1.36 |
| off | 16 | 110.77 | 70.23 | 50.93 | 1.58 | 2.17 | 0.79 | 0.54 | 1.38 |
| off | 32 | 118.01 | 72.73 | 52.35 | 1.62 | 2.25 | 0.81 | 0.56 | 1.39 |
| off | 64 | 129.85 | 76.56 | 57.83 | 1.70 | 2.25 | 0.85 | 0.56 | 1.32 |
| on | 8 | 97.09 | 59.14 | 40.66 | 1.64 | 2.39 | 0.82 | 0.60 | 1.45 |
| on | 16 | 100.77 | 59.64 | 39.95 | 1.69 | 2.52 | 0.84 | 0.63 | 1.49 |
| on | 32 | 108.71 | 61.00 | 40.58 | 1.78 | 2.68 | 0.89 | 0.67 | 1.50 |
| on | 64 | 120.63 | 66.97 | 43.34 | 1.80 | 2.78 | 0.90 | 0.70 | 1.55 |

With 8 partitions and no cache, going from 2 to 4 executors cut the time by 38%, and going from 4 to 8 cut it by a further 26%. Four times the executors gave about 2.2 times the speed. Each measured job handles one aircraft group of about 1.8 million rows, so there is little work to spread over 16 cores. The cached runs scaled somewhat better, with an efficiency of 0.60–0.70 at eight executors.

The 2-executor baseline is the single node, where both executors share four vCPUs with the driver and the cluster services. The larger clusters keep the driver on a separate master. This probably makes the baseline slower than two executors on their own worker would be, and the speedups correspondingly larger. We did not run a one-worker cluster to measure the difference.

### Shuffle partitions

![Run time by shuffle partitions for the four clusters and local Spark with eight threads](figures/cluster_shuffle_partitions.png)

Either 8 or 16 partitions was fastest on every cluster, with and without the cache. The two settings differed by 0.5–3.7 seconds, which is close to the spread between runs. 64 partitions was the slowest setting everywhere. Without the cache it took 11–20% longer than 8 partitions. Local Spark moved the same way, with 64 partitions 12–23% slower than 8 across the four thread counts.

### Cache

![Measured time without the cache next to measured time plus cache fill with the cache, at 16 shuffle partitions](figures/cluster_cache.png)

With the cache on, each group is read into executor memory first, and the measured time starts afterwards.

| Cluster | Executors | 8 partitions | 16 partitions | 32 partitions | 64 partitions |
|---|---:|---:|---:|---:|---:|
| `bench-n2-single` | 2 | 97.09 ± 0.24 | 100.77 ± 1.21 | 108.71 ± 0.87 | 120.63 ± 0.89 |
| `bench-n2-w2` | 4 | 59.14 ± 0.98 | 59.64 ± 0.92 | 61.00 ± 1.14 | 66.97 ± 1.05 |
| `bench-n2-w4` | 8 | 40.66 ± 0.53 | 39.95 ± 0.74 | 40.58 ± 1.00 | 43.34 ± 0.24 |
| `bench-e2-w4` | 8 | 45.11 ± 0.48 | 43.08 ± 0.39 | 44.69 ± 0.43 | 49.01 ± 1.49 |

The time to read and cache the 16 groups is outside the measured time. Its mean over the three runs was

| Cluster | Executors | 8 partitions | 16 partitions | 32 partitions | 64 partitions |
|---|---:|---:|---:|---:|---:|
| `bench-n2-single` | 2 | 108.60 | 108.41 | 109.90 | 107.37 |
| `bench-n2-w2` | 4 | 69.55 | 68.87 | 68.58 | 67.78 |
| `bench-n2-w4` | 8 | 53.48 | 51.38 | 53.67 | 52.14 |
| `bench-e2-w4` | 8 | 58.85 | 57.14 | 56.01 | 56.74 |

Across the 16 cluster and partition settings, the cache shortened the measured time by 8.1–14.5 seconds, or 7–25%. Filling it took 51–110 seconds, about as long as the whole uncached run on the same cluster. Fill and measured time together came to 1.65–1.92 times the uncached run. The job reads each group once, so the cache did not pay for itself here. If every later pass saved the same amount, the same cached input would have to be queried 4–12 times before the fill time was recovered.

The reports record the storage level as `Disk Memory Deserialized 1x Replicated`. We did not measure why the fill takes this long.

### n2 and e2 machine types

![Run time on n2-standard-4 and e2-standard-4 with eight executors, by shuffle partitions, cache off and cache on](figures/cluster_machine_types.png)

Both clusters have one master and four workers with 4 vCPUs each, and both ran eight executors.

| Cache | Shuffle partitions | n2-standard-4 (s) | e2-standard-4 (s) | Difference (s) | e2 time over n2 time |
|---|---:|---:|---:|---:|---:|
| off | 8 | 49.57 ± 0.75 | 55.40 ± 0.80 | 5.83 | +11.8% |
| off | 16 | 50.93 ± 2.47 | 54.56 ± 0.87 | 3.63 | +7.1% |
| off | 32 | 52.35 ± 1.36 | 56.75 ± 0.81 | 4.39 | +8.4% |
| off | 64 | 57.83 ± 3.71 | 61.26 ± 0.64 | 3.42 | +5.9% |
| on | 8 | 40.66 ± 0.53 | 45.11 ± 0.48 | 4.45 | +10.9% |
| on | 16 | 39.95 ± 0.74 | 43.08 ± 0.39 | 3.13 | +7.8% |
| on | 32 | 40.58 ± 1.00 | 44.69 ± 0.43 | 4.11 | +10.1% |
| on | 64 | 43.34 ± 0.24 | 49.01 ± 1.49 | 5.67 | +13.1% |

The e2 cluster was slower in all eight settings, by 6–13%. Its cache fill was also about 9% longer on average. At 64 partitions without the cache, the difference of 3.42 seconds is smaller than the n2 standard deviation of 3.71 seconds, so three runs do not settle that cell. We did not record prices. This is a comparison of time only.

### Disk type

![Run time on pd-standard and pd-ssd boot disks with 2 and 8 executors, at 8 and 16 shuffle partitions, cache off and cache on](figures/cluster_disk_types.png)

`bench-n2-single-ssd` and `bench-n2-w4-ssd` repeat `bench-n2-single` and `bench-n2-w4` with 100 GB `pd-ssd` boot disks in place of 50 GB `pd-standard` ones. The machine type, image, zone, executors and job files are the same. The clusters have no local SSDs, so the boot disks also hold Spark's shuffle files. The SSD clusters ran 8 and 16 shuffle partitions only.

| Nodes | Executors | Cache | Shuffle partitions | pd-standard, 50 GB (s) | pd-ssd, 100 GB (s) | Difference (s) | pd-ssd time over pd-standard time |
|---|---:|---|---:|---:|---:|---:|---:|
| single node | 2 | off | 8 | 108.53 ± 1.09 | 107.15 ± 1.12 | -1.37 | -1.3% |
| single node | 2 | off | 16 | 110.77 ± 1.12 | 110.84 ± 0.43 | +0.07 | +0.1% |
| single node | 2 | on | 8 | 97.09 ± 0.24 | 98.11 ± 0.70 | +1.02 | +1.0% |
| single node | 2 | on | 16 | 100.77 ± 1.21 | 100.77 ± 0.48 | 0.00 | 0.0% |
| 1 master, 4 workers | 8 | off | 8 | 49.57 ± 0.75 | 47.12 ± 0.56 | -2.45 | -4.9% |
| 1 master, 4 workers | 8 | off | 16 | 50.93 ± 2.47 | 47.60 ± 0.83 | -3.33 | -6.5% |
| 1 master, 4 workers | 8 | on | 8 | 40.66 ± 0.53 | 37.48 ± 0.38 | -3.19 | -7.8% |
| 1 master, 4 workers | 8 | on | 16 | 39.95 ± 0.74 | 35.64 ± 0.17 | -4.32 | -10.8% |

On the single node the disk made no difference. The four settings ended between 1.37 seconds faster and 1.02 seconds slower on SSD, about 1% in either direction. On four workers the SSD cluster was faster in all four settings, by 2.45–4.32 seconds, or 5–11%. In each of these settings every SSD run was faster than every standard-disk run.

The disk is not the main bottleneck of this job. The larger and faster disk changed nothing on the single node, where the job is slowest. Its largest gain of 11% is small next to the factor of 2.2 from four times the executors. The fastest uncached SSD setting took 47.12 seconds, still 3.0 times the fastest local Spark time. A run writes about 1.1 GB of shuffle data over its 16 groups, and the SSD clusters wrote exactly as many shuffle bytes as their standard-disk counterparts.

We cannot say how much of the gain on four workers comes from the disk.

- Each disk type ran on one cluster. We did not create two clusters of the same shape to see how much their times differ, and the reports do not record the CPU platform of the nodes.
- The cache fill was also shorter on the SSD cluster with four workers, 49.33 against 53.48 seconds at 8 partitions and 47.95 against 51.38 at 16. That is a gain of 7–8%, about as large as the gain in the measured time. The fill reads the groups from Cloud Storage, and we do not know whether it touches the disk. A cluster that was faster as a whole would give the same picture.
- The disks differ in type and in size. These runs cannot separate the two.
- The reports hold shuffle bytes but no disk read or write rates and no shuffle write or fetch times. They do not show whether cached blocks went to disk.
- We did not run 32 or 64 partitions, two workers, e2 machines or local SSDs in this comparison, and we did not record prices.

The speedup and efficiency table above uses the standard-disk clusters only. Between the two SSD clusters, the speedup from 2 to 8 executors without the cache was 2.27 at 8 partitions and 2.33 at 16, against 2.19 and 2.17 on standard disks.

### Local runs in the same format

![Local run time on 1, 2, 4 and 8 threads for Spark with 8 shuffle partitions and for DuckDB](figures/local_scaling.png)

Local runs used Spark 4.0.1 and DuckDB 1.4.5 on an Apple M4 with five runs per setting, as described in the [local benchmark notes](LOCAL_BENCHMARK_MATRIX.md). Local Spark did not cache its input.

| Local Spark threads | 8 partitions | 16 partitions | 32 partitions | 64 partitions |
|---:|---:|---:|---:|---:|
| 1 | 46.03 ± 0.67 | 46.93 ± 0.81 | 49.75 ± 0.19 | 56.15 ± 0.72 |
| 2 | 27.57 ± 1.20 | 27.95 ± 0.87 | 29.79 ± 0.60 | 33.98 ± 0.60 |
| 4 | 19.79 ± 1.30 | 19.29 ± 1.06 | 21.32 ± 1.29 | 22.12 ± 0.72 |
| 8 | 16.20 ± 0.64 | 16.51 ± 1.63 | 15.76 ± 1.16 | 19.55 ± 2.17 |

| DuckDB threads | 1 | 2 | 4 | 8 |
|---|---:|---:|---:|---:|
| Seconds | 37.31 ± 0.29 | 22.64 ± 1.37 | 14.86 ± 1.97 | 9.56 ± 0.52 |

At equal core counts and without the cache, the single node took 5.5–5.9 times as long as local Spark with four threads, and `bench-n2-w2` took 3.9–4.6 times as long as local Spark with eight threads. Scaling flattened locally as well. At 8 partitions, local Spark's speedups over one thread were 1.67, 2.33 and 2.84 for two, four and eight threads. DuckDB reached 1.65, 2.51 and 3.90.

The two environments differ in processor, input location, Spark and Java versions and in how executors are started. These runs cannot separate those effects. One part can be bounded. The cached runs skip the Cloud Storage scan and were only 8.1–14.5 seconds faster, so reading from Cloud Storage explains only part of the gap to the local machine.

### Shuffle bytes

Spark wrote the same number of shuffle bytes in every run of a setting, with and without the cache.

| Shuffle partitions | 4 cores | 8 cores | 16 cores |
|---:|---:|---:|---:|
| 8 | 1,103,627,663 | 1,103,640,485 | 1,103,669,799 |
| 16 | 1,114,957,942 | 1,114,976,705 | 1,115,054,633 |
| 32 | 1,124,725,894 | 1,124,764,189 | 1,124,918,979 |
| 64 | 1,133,360,056 | 1,133,449,584 | 1,133,765,327 |

The 4-core and 8-core columns hold for both the cluster and the local runs with four and eight threads. The byte counts are identical, although the Spark versions differ. The n2 and e2 clusters with 16 cores also wrote identical amounts. Going from 8 to 64 partitions added 2.7% to the shuffle volume, far less than it added to the run time.

## How to read these numbers

Each setting has three runs on one cluster, created once. The standard deviations stayed below 3.8 seconds, or 6.5% of the mean, but three runs estimate the spread only roughly. A second cluster of the same shape could give a different mean.

The first measured group was slower per row than the other 15 on every cluster, by a factor of 1.3–2.0 on average, even though the job warms up on that group before timing. It holds 5.9% of the rows and took 7–11% of the measured time. The factor was largest on the eight-executor clusters. Leaving the first group out changes the speedups only slightly. For 8 partitions without the cache they become 1.65 and 2.25.

Cached and uncached times measure different intervals. Compare cached runs with each other, and compare the local runs with the uncached cluster runs. The executor shape, the zone and the image were the same in all runs, and we did not vary them. The boot disks changed only in the disk type runs. The cluster reports do not include peak memory.

## Rebuild the tables and figures

Copy the reports and build the tables. `--local` names the directory with `trials.csv` and `summary.csv` from the local matrix. Leave it out when they are in `data/processed/multiyear_v1/local_matrix/`.

```powershell
New-Item -ItemType Directory -Force data\processed\multiyear_v1\cluster_runs | Out-Null
gcloud storage cp "gs://yzv411e-osmancan-data/cluster_benchmark/runs/*.json" data\processed\multiyear_v1\cluster_runs\
python -m src.cluster_summary --local ..\yzv411e-data
```

The script stops if a report does not match the reference, lacks executors or uses another SQL, job or reference file than the rest. It skips trial 0, recomputes the local means from `trials.csv` and checks them against the local `summary.csv`. It writes three files next to the reports.

- `trials.csv` has one row per run, cluster and local, with the same columns. `disk_type` and `disk_gb` come from the cluster name, because the reports do not record the boot disk.
- `summary.csv` gives the number of runs, mean and standard deviation of the measured time, mean cache fill time and mean shuffle bytes for each setting.
- `scaling.csv` gives the speedup and efficiency of each size against the smallest one, for the n2 clusters with standard disks and for the local thread counts.

To redraw the figures, install the optional plotting package and run the figure script.

```powershell
python -m pip install matplotlib==3.10.3
python -m src.cluster_figures
```
