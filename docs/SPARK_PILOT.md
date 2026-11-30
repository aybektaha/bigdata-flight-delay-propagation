# Rebuilding the 2022 flight pairs in Spark

This job checks whether Spark and DuckDB find the same next flight for each usable 2022 record and assign the same outcomes under both linking policies.

## Run locally

Install Java 17 and set JAVA_HOME to its installation directory. In the project environment, run:

```sh
.venv/bin/python -m pip install -r requirements-spark.txt
SPARK_LOCAL_IP=127.0.0.1 .venv/bin/python -m src.spark_pilot --output data/processed/audits/spark_pilot_v1.json
```

Use a new output file. The job expects the [monthly partitions](ANNUAL_PARTITIONS.md), the [checked timestamps](FULL_DATA_TIMESTAMPS.md), and the [reference decisions](PAIR_REVIEW.md) in their documented directories. It runs with two local worker threads, a UTC SQL session and 32 configured shuffle partitions.

Spark reads the Hive dataset and compares counts for all 55 source months with the partition report. It then filters Year to 2022 for the pairing comparison. For linking, it takes the tail, source date and airports from the partitions and joins the previously prepared timestamp status and actual UTC times by annual source row number. The input reports must trace back to the same 2022 file. Both engines therefore share the timestamp reconstruction.

For each tail and source day, a window finds the earliest flagged day on or after that date. This lets the cross-date policy check the interval between two endpoints even if their source dates run in reverse order. Spark then orders the usable legs by actual departure and source row number, checks overlaps and ties, and finds the next leg. The code applies the same rejection priority used in the [baseline](FLIGHT_LINKING.md) and the cross-date comparison.

The DuckDB decisions enter the job after Spark has computed its own decisions. A full join checks anchor coverage, the next source row ID (including terminal flights), and both policy outcomes. We also compare all status transition counts. The report is written only when these checks and the monthly source counts agree.

## Measured results

| Check | Result |
|---|---:|
| Monthly partitions matched | 55 |
| Rows across all years | 29,193,782 |
| January–July 2022 rows | 4,078,318 |
| Candidate rows compared | 3,944,622 |
| Same-date links | 2,794,704 |
| Guarded cross-date links | 3,644,327 |
| Rows with a missing anchor, different next ID or different decision | 0 |

Local PySpark 4.0.1 reproduced the DuckDB pair decisions on the 2022 pilot with Java 17. The candidate count includes the last usable flight for each tail. Both policy totals include shared pairs. These checks cover engine agreement for the stated rules. Runtime and memory comparisons require separate controlled runs.

The later [multi-year comparison](MULTIYEAR_RESULTS.md) covers cross-year linking, controlled timings and a held-out buffer replay.
