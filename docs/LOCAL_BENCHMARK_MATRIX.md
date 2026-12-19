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

## Export the report tables

After the pairing, replay and observation steps in the setup guide, run

```sh
.venv/bin/python -m src.export_table_iii output/team_handoff
```

The three CSVs cover flights that arrived 1–15 minutes late. Use `table_iii_by_year.csv` for all available months, `table_iii_jan_jul.csv` to compare January–July across years, and `airport_ground_time.csv` for the airport chart.
