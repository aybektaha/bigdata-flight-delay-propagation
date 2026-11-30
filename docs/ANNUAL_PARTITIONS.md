# Year and month Parquet partitions

We grouped the five annual files by the year and month of the source FlightDate. A reader can now open one month without scanning every annual file. The partition keys come from the original Year and Month columns, which the [annual schema audit](ANNUAL_SCHEMA.md) checked against FlightDate.

## Rebuild the dataset

From the repository root, install the packages in requirements-audit.txt and follow the [annual input inventory](ANNUAL_INPUTS.md). Use the five files with the listed hashes. Generate the annual schema audit first. Then run:

```sh
.venv/bin/python -m src.partition_flights \
  --audit data/processed/audits/annual_schema_v1.json \
  --output data/processed/annual_partitions_v1
```

The script checks each source hash against the audit. It writes Snappy Parquet into a temporary directory and publishes the output directory after validation. Choose a new output path for a new run. Allow disk space for the output and DuckDB temporary files.

The flights directory uses Hive-style paths such as `Year=2022/Month=1/`. Year and Month are stored in the directory names. Enable Hive partition discovery when reading all 62 source fields. The added source_row_number is the zero-based position in the annual input. Use (Year, source_row_number) to trace a row back to its source. The stored index column from the original files is also preserved. Partition filenames may differ between runs.

DivAirportLandings is stored as a nullable BIGINT throughout. Before writing, the script checks the audited landing values for fractional counts. After writing, it joins each month to its source by row position and compares all 62 fields, including nulls, the partition keys and the landing count. It also checks the monthly row total against the earlier audit. A missing or extra source row, a changed value or a monthly count mismatch stops publication.

For example, this query reads January 2022 in DuckDB:

```sql
SELECT count(*) AS flights
FROM read_parquet('data/processed/annual_partitions_v1/flights/Year=*/Month=*/*.parquet',
                  hive_partitioning = true)
WHERE Year = 2022 AND Month = 1;
```

## Measured output

All 55 monthly totals matched the source audit. The output contains 29,193,782 rows in 55 files (1,207,147,324 Parquet bytes). All 90 missing landing counts were preserved. The row comparisons found zero mismatches. The query above returned 563,737 rows. The adjacent report.json records the counts, nulls, comparison errors, file sizes and source hashes for this run.

These figures describe the storage step. The interim flight-pair results still cover January–July 2022. The [Spark pilot](SPARK_PILOT.md) reproduced the monthly counts and the 2022 pair decisions.
