# Repeated local benchmarks

We run the same flight-pairing query with 1, 2, 4 and 8 threads in DuckDB and Spark. For Spark, we also try 8, 16, 32 and 64 shuffle partitions. Every run reads the same 16 groups of aircraft.

## Run the benchmarks

First follow the [setup and data checks](MULTIYEAR_RESULTS.md#run-from-the-repository-root). The benchmark needs the five UTC directories, the compact file checksums and the original DuckDB reference run. From the project root, run

```sh
.venv/bin/python -m src.local_benchmark_matrix
```

Each round tries all 20 settings in a shuffled order. We use a fixed seed so teammates can repeat the order. Each trial starts a fresh process, warms up on the first aircraft group, then times all 16 groups, including the time to collect the results. Spark runs locally with adaptive execution off. The script does not cache Spark inputs, though the operating system can keep files in memory. DuckDB has a 1 GB memory limit.

The script checks the UTC files before the first trial. After each trial, it compares the counts and sums for all 16 groups with the reference run. If the script stops, run the same command again. It checks saved results and resumes with the next missing trial. Run one copy at a time.

## Read the results

Results are in `data/processed/multiyear_v1/local_matrix/`.

- Each JSON file holds the measurements for one trial.
- `trials.csv` lists the total time for each checked trial, peak memory use in decimal MB and Spark shuffle writes in bytes.
- After all 100 trials pass, `summary.csv` gives the mean time and sample standard deviation for each setting. It also gives the highest peak memory use across its five trials and the mean number of bytes Spark wrote during shuffle.

Our Mac has an Apple M4 with 10 physical and 10 logical cores, 16 GiB of unified memory and macOS 26.5.1. Peak memory is the highest resident memory (RSS) recorded for the DuckDB Python process or the Spark JVM, including warm-up. Query times exclude startup and warm-up.

## Run on replicated data

The [cluster scaling runs](CLUSTER_SCALING.md) use the same flights copied 4 and 16 times. Build the copies and their references from the project root. Scale 16 takes about 8 GB of disk.

```sh
.venv/bin/python -m src.scale_data data/processed/multiyear_v1 data/processed/scaled_v1/s4 --scale 4 --master 'local[8]'
.venv/bin/python -m src.cluster_reference data/processed/multiyear_v1 --scale 4
```

The second command reads `cluster_reference.json` from the same directory and writes `cluster_reference_s4.json` next to it. Copy `cluster_reference.json` from the shared data folder first if it is missing. Then run Spark and DuckDB with 8 threads, five times each.

```sh
export PYSPARK_SUBMIT_ARGS='--driver-memory 8g pyspark-shell'
.venv/bin/python -m src.local_benchmark_matrix --input data/processed/scaled_v1/s4 --reference data/processed/multiyear_v1/cluster_reference_s4.json --threads 8 --partitions 8
```

Use `s16`, `--scale 16` and `cluster_reference_s16.json` for the larger size. Results go to `local_matrix/` inside the scaled directory. Without `--input`, the script behaves as described above.

Local Spark gets 1 GB of memory by default, which is what the runs on the original data used. On a Linux machine with Spark 4.1.2, one aircraft group at scale 16 ran out of memory with 8 threads at 1 GB and at 4 GB, and finished at 8 GB with a peak resident memory of 8.9 GB. Use the same setting for both scales and name it next to the results. DuckDB keeps its 1 GB limit and finished the same group by writing to disk. It needs free space in the working directory.

## Export the report tables

After the pairing, replay and observation steps in the setup guide, run

```sh
.venv/bin/python -m src.export_table_iii output/team_handoff
```

The three CSVs cover flights that arrived 1–15 minutes late. Use `table_iii_by_year.csv` for all available months, `table_iii_jan_jul.csv` to compare January–July across years, and `airport_ground_time.csv` for the airport chart.
