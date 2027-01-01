# Dataproc cluster benchmark

We run the local flight-pairing benchmark on Google Cloud Dataproc. The cluster job uses the same SQL, reads the same 16 groups of aircraft in order, warms up on the first group and collects the same grouped counts and sums. Every run is checked against a DuckDB reference built from the local copy of the data.

The commands below are for PowerShell on Windows. Creating a cluster and submitting a job cost money. Delete each cluster as soon as its runs finish.

This guide describes the 120 runs on the original data in `cluster_benchmark/runs/`. The job and the pipeline have since gained a data scale. They now read their code from `cluster_benchmark/code_scale/`, write to `cluster_benchmark/runs_scale/` and put the scale in the run name, also at scale 1. See [cluster scaling](CLUSTER_SCALING.md). To repeat the runs below exactly, use commit `a07bfce`.

## What differs from the local runs

| | Local | Cluster |
|---|---|---|
| Spark | 4.0.1 | 4.1.2 on image `3.0-debian13` |
| Java | 17 | 21 |
| Master | `local[N]` | YARN |
| Input | Local Parquet | Parquet in Cloud Storage |
| Parallelism | 1, 2, 4 or 8 threads | 2, 4 or 8 executors with 2 cores each |

No Dataproc image ships Spark 4.0.x. On 19 December 2026 the release pages listed Spark 3.5.3 with Java 11 for images 2.2 and 2.3, Spark 4.1.2 with Java 21 for image 3.0, and Spark 4.2.0 with Java 25 for image 4.0. We pin image 3.0 because it is the closest to the local version. Each report records the Spark, Java and Scala versions the job actually ran on.

Adaptive execution is off in both places, so the shuffle partition setting means the same thing. Shuffle bytes come from the event log of the measured jobs, as they do locally. The job writes its event log to the driver's disk, so these runs do not appear in the cluster's Spark history server.

We keep the executor shape fixed at 2 cores and 4 GB and change only the number of executors. Dynamic allocation is off. The job waits until every requested executor has registered and stops if they do not all arrive within two minutes.

## Timing with and without the cache

Without the cache, the measured interval covers the Parquet scan from Cloud Storage, planning, windows, aggregation and collection. This matches the local runs.

With `--cache on`, the job reads each group into executor memory before timing it. The measured interval then covers planning, windows, aggregation and collection over the cached rows. The time to read and cache each group is saved separately as `cache_fill_seconds`. Each group is released before the next one is read. Compare cached runs with each other. Their `seconds` leave out the scan that uncached and local runs include.

## Build the reference once

Install DuckDB if it is missing. The repository pins 1.4.5.

```powershell
python -m pip install duckdb==1.4.5
```

From the repository root, point `$Data` at the directory holding `utc_2018` to `utc_2022` and `SHA256SUMS`.

```powershell
$Data = '..\yzv411e-data'
python -m src.cluster_reference $Data
```

The script checks every file against `SHA256SUMS`, runs the summary query for the 16 groups and writes `cluster_reference.json` next to the data. It refuses to overwrite an existing reference.

## Set up the session

```powershell
$Project = 'yzv411e-osmancan-2026'
$Region  = 'europe-west1'
$Bucket  = 'gs://yzv411e-osmancan-data'
$Work    = "$Bucket/cluster_benchmark"
$Image   = '3.0-debian13'

function Submit-Bench($Cluster, $Executors, $Partitions, $Cache, $Trial, $Buckets = 16) {
    $properties = "spark.executor.instances=$Executors,spark.executor.cores=2," +
        'spark.executor.memory=4g,spark.dynamicAllocation.enabled=false'
    $job = @('dataproc', 'jobs', 'submit', 'pyspark', "$Work/code/cluster_benchmark.py",
        "--project=$Project", "--region=$Region", "--cluster=$Cluster", "--properties=$properties",
        '--', '--input', $Bucket, '--query', "$Work/code/multiyear_pairs.sql",
        '--reference', "$Work/reference.json", '--output', "$Work/runs",
        '--shuffle-partitions', $Partitions, '--cache', $Cache, '--trial', $Trial, '--buckets', $Buckets)
    gcloud @job
}

function Start-BenchMatrix($Cluster, $Executors, $Trials = 3) {
    $settings = foreach ($p in 8, 16, 32, 64) { foreach ($c in 'off', 'on') { "$p $c" } }
    foreach ($trial in 1..$Trials) {
        foreach ($setting in ($settings | Get-Random -Count $settings.Count -SetSeed (411 + $trial))) {
            $p, $c = $setting -split ' '
            $name = '{0}_p{1}_{2}_{3}' -f $Cluster, $p, $(if ($c -eq 'on') { 'cache' } else { 'nocache' }), $trial
            gcloud storage ls "$Work/runs/$name.json" 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) { continue }
            Submit-Bench $Cluster $Executors $p $c $trial
            if ($LASTEXITCODE -ne 0) { Write-Warning "Stopped at $name"; return }
        }
    }
}
```

PowerShell splits comma-separated values and drops the `--` separator when `gcloud` gets them as plain words. The functions pass an argument array to avoid both problems.

Upload the job, the SQL and the reference. Repeat the first line after any change to the script.

```powershell
gcloud storage cp src/cluster_benchmark.py src/multiyear_pairs.sql "$Work/code/"
gcloud storage cp "$Data\cluster_reference.json" "$Work/reference.json"
```

## Create one cluster at a time

The project quota is 32 vCPUs in total, 24 for E2, 8 external addresses and 500 GB of SSD persistent disk. The largest cluster uses 20 vCPUs and 5 addresses, so two clusters do not fit side by side.

| Cluster | Nodes | Machine type | Boot disks | vCPUs | Executors |
|---|---|---|---|---:|---:|
| `bench-n2-single` | single node | n2-standard-4 | pd-standard, 50 GB | 4 | 2 |
| `bench-n2-w2` | 1 master, 2 workers | n2-standard-4 | pd-standard, 50 GB | 12 | 4 |
| `bench-n2-w4` | 1 master, 4 workers | n2-standard-4 | pd-standard, 50 GB | 20 | 8 |
| `bench-e2-w4` | 1 master, 4 workers | e2-standard-4 | pd-standard, 50 GB | 20 | 8 |
| `bench-n2-single-ssd` | single node | n2-standard-4 | pd-ssd, 100 GB | 4 | 2 |
| `bench-n2-w4-ssd` | 1 master, 4 workers | n2-standard-4 | pd-ssd, 100 GB | 20 | 8 |

On the single node, the two executors share four vCPUs with the driver and the cluster services.

```powershell
gcloud dataproc clusters create bench-n2-single --project=$Project --region=$Region `
    --image-version=$Image --single-node --master-machine-type=n2-standard-4 `
    --master-boot-disk-type=pd-standard --master-boot-disk-size=50GB `
    --public-ip-address --delete-max-idle=60m --delete-max-age=6h

gcloud dataproc clusters create bench-n2-w2 --project=$Project --region=$Region `
    --image-version=$Image --num-workers=2 `
    --master-machine-type=n2-standard-4 --worker-machine-type=n2-standard-4 `
    --master-boot-disk-type=pd-standard --master-boot-disk-size=50GB `
    --worker-boot-disk-type=pd-standard --worker-boot-disk-size=50GB `
    --public-ip-address --delete-max-idle=60m --delete-max-age=6h

gcloud dataproc clusters create bench-n2-w4 --project=$Project --region=$Region `
    --image-version=$Image --num-workers=4 `
    --master-machine-type=n2-standard-4 --worker-machine-type=n2-standard-4 `
    --master-boot-disk-type=pd-standard --master-boot-disk-size=50GB `
    --worker-boot-disk-type=pd-standard --worker-boot-disk-size=50GB `
    --public-ip-address --delete-max-idle=60m --delete-max-age=6h

gcloud dataproc clusters create bench-e2-w4 --project=$Project --region=$Region `
    --image-version=$Image --num-workers=4 `
    --master-machine-type=e2-standard-4 --worker-machine-type=e2-standard-4 `
    --master-boot-disk-type=pd-standard --master-boot-disk-size=50GB `
    --worker-boot-disk-type=pd-standard --worker-boot-disk-size=50GB `
    --public-ip-address --delete-max-idle=60m --delete-max-age=6h
```

`--delete-max-idle=60m` deletes a cluster 60 minutes after its last job, and `--delete-max-age=6h` deletes it six hours after creation whatever it is doing. Older `gcloud` releases call these flags `--max-idle` and `--max-age`. Treat both as a safety net and delete the cluster yourself.

For the two SSD clusters, use the single-node and the four-worker command with the new name, `pd-ssd` and `100GB`.

## Run the benchmark

Start each new cluster with one aircraft group as trial 0, once without and once with the cache. This checks the upload, the executor count and the reference comparison before the full matrix.

```powershell
Submit-Bench bench-n2-w2 4 16 off 0 1
Submit-Bench bench-n2-w2 4 16 on 0 1
```

Then run the matrix. It runs three rounds, against five in the local matrix. Each round tries the four shuffle partition settings with and without the cache, in a shuffled order with a fixed seed. Every job is a new Spark application. Pass a third argument to change the number of rounds.

```powershell
Start-BenchMatrix bench-n2-w2 4
```

The loop skips runs whose report already exists and stops at the first failed job, so the same command resumes an interrupted matrix. Use the cluster name and executor count from the table for the other clusters.

Delete the cluster when its matrix is done.

```powershell
gcloud dataproc clusters delete bench-n2-w2 --project=$Project --region=$Region --quiet
gcloud dataproc clusters list --project=$Project --region=$Region
```

The list should be empty before you create the next cluster or stop for the day.

## Run the whole matrix unattended

`scripts/run_cluster_pipeline.ps1` does the steps above for a list of clusters, one after another. For each cluster it creates the cluster, runs the one-group check, runs the matrix and deletes the cluster. Open two PowerShell windows in the repository root and start one command in each.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_cluster_pipeline.ps1 -Terminal A -Clusters bench-n2-single,bench-n2-w2
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_cluster_pipeline.ps1 -Terminal B -Clusters bench-n2-w4,bench-e2-w4
```

Terminal A holds at most 12 vCPUs and 3 addresses, and terminal B 20 vCPUs and 5 addresses. Together they reach the quota of 32 vCPUs and 8 addresses without passing it. Only terminal B uses E2, with 20 of 24 vCPUs. Before it creates a cluster, the script also adds up the clusters that already exist and waits if the new one would not fit.

- A cluster that is already running is reused. One found in an error state is deleted and created again. A quota or address error on creation is retried three times, two minutes apart.
- A run counts as done only when its report is in the bucket and `matches_reference` is true. Done runs are skipped, so the same command resumes an interrupted night.
- Jobs are submitted without waiting and their state is read every 30 seconds. A cluster never gets a job while an earlier one may still be active. A job with no result after 45 minutes is cancelled.
- A failed job is tried once more. After three failed jobs in a row the script gives up on that cluster and moves to the next one.
- A report with `matches_reference` false stops that cluster, with a warning in capitals on the screen and in the log.
- Every cluster is deleted when its work ends, whatever the outcome, and the script checks that it has left the cluster list. It also stops working on a cluster six hours after starting on it.

The screen shows one line per run. Every `gcloud` call and its exit code go to `logs/A.log` and `logs/B.log`. The script exits with 0 only if every cluster finished its matrix and was deleted.

The script can only delete a cluster while it is running. If the window is closed or the computer goes to sleep, the idle and age limits delete the cluster instead.

Check progress from a third window at any time.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\cluster_status.ps1
```

It copies new reports to `data\processed\multiyear_v1\cluster_runs`, counts the verified runs of each cluster against the 24 expected, or 12 for the SSD clusters, and lists the clusters that still exist.

### Disk type experiment

The two SSD clusters repeat `bench-n2-single` and `bench-n2-w4` with `pd-ssd` boot disks of 100 GB. They run 8 and 16 shuffle partitions only, with and without the cache, three times each. That is 12 runs per cluster after the one-group check.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_cluster_pipeline.ps1 -Terminal SSD -Clusters bench-n2-w4-ssd,bench-n2-single-ssd -Partitions 8,16
```

`bench-n2-w4-ssd` takes the whole SSD quota of 500 GB, so the two clusters run one after the other in one window. The quota check counts SSD disks along with vCPUs and addresses.

- `-Partitions` lists the shuffle partition settings of the matrix. The default is 8, 16, 32 and 64.
- `-DiskType` and `-DiskSize` set the boot disks of clusters that have no disk of their own in the script's table. The defaults are `pd-standard` and 50. The two SSD clusters always get `pd-ssd` and 100 GB, and the script refuses to start if these parameters ask for something else.
- The reports do not record the disk type. The cluster name carries it.

The measured times are in the [disk type results](CLUSTER_RESULTS.md#disk-type).

## Read the results

The measured times, tables and figures are in the [cluster results](CLUSTER_RESULTS.md).

Each job writes one report to `gs://yzv411e-osmancan-data/cluster_benchmark/runs/`, named after the cluster, shuffle partitions, cache setting and trial. Copy them next to the local results.

```powershell
New-Item -ItemType Directory -Force data\processed\multiyear_v1\cluster_runs | Out-Null
gcloud storage cp "$Work/runs/*.json" data\processed\multiyear_v1\cluster_runs\
```

- `seconds` is the total measured time for the 16 groups. `results` holds the time, file count, bytes, rows and grouped aggregates for each group.
- `cache`, `timed_interval`, `cache_fill_seconds` and `cache_storage_level` say what the measured interval covers.
- `shuffle_partitions` and `shuffle_bytes_written` match the fields of the local reports.
- `version`, `java`, `scala` and `python` give the software versions.
- `cluster` gives the image, zone, driver machine type, worker count and the machine type of every node that ran an executor.
- `executors` and `spark_settings` give the requested and registered executors and the executor, memory and SQL settings in effect.
- `matches_reference` is true when the file count, bytes, rows and grouped aggregates of every measured group equal the DuckDB reference. A job that differs still writes its report, lists the groups in `differences` and ends as failed.
