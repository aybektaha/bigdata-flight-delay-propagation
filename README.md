# Flight Delay Propagation and Turnaround Buffers

YZV411E Big Data Analytics project by Aybek Taha Atılgan, Osmancan Sarı, and Yavuz Burak Yalçın.

We are studying how delays relate across consecutive flights operated by the same aircraft. We also compare local Spark with DuckDB and test how different scheduled ground times relate to downstream delays. The [project proposal](proposal/proposal.pdf) describes the research plan.

## Current stage

We processed 29,193,782 source rows from January 2018 through July 2022. The UTC checks accepted 28,345,030 flights. Spark and DuckDB agreed on every candidate pair, including the cross-year decisions. We measured local runtime in both engines and tested three buffer rules on 2,719,283 pairs held out from 2022. The team's [multi-year results and run instructions](docs/MULTIYEAR_RESULTS.md) contain the tables for the interim report.

## Where we stopped

The [annual inventory](docs/ANNUAL_INPUTS.md), [schema audit](docs/ANNUAL_SCHEMA.md), [monthly partition checks](docs/ANNUAL_PARTITIONS.md) and [annual airport maps](docs/ANNUAL_AIRPORT_COVERAGE.md) cover all five files. For the earlier January–July 2022 analysis, see the [observed scheduled-gap results](docs/SCHEDULED_GAP_RESULTS.md) and the [Spark pilot](docs/SPARK_PILOT.md). The interim report can now use the [runtime and buffer figure](docs/figures/multiyear_results.svg) alongside the measured tables. The next step is to write the interpretation and limitations.

## Continue from the multi-year results

For report writing, use the [measured tables and figure](docs/MULTIYEAR_RESULTS.md). To work on the data, start from the same Git revision and follow the [fresh-clone instructions](docs/MULTIYEAR_RESULTS.md#run-from-the-repository-root). After the pairing check, you can use the local decision files in `data/processed/multiyear_v1/decisions/`. Each pair identifies its two flights by source year and row number. New analyses can read these files and write their own outputs.

## Run the original 2022 pilot

Put `Combined_Flights_2022.parquet` in `data/raw/`. The dataset referenced by the proposal is [Flight Delay Dataset 2018–2022](https://www.kaggle.com/datasets/robikscube/flight-delay-dataset-20182022). Compare your file's hash with the one in the audit notes before comparing results.

From the repository root, create an environment if needed and install the packages:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-audit.txt
```

The audit was tested with Python 3.9.6. On Windows, replace `.venv/bin/python` with `.venv\Scripts\python.exe`.

Run the detailed data check:

```bash
.venv/bin/python -m src.quality data/raw/Combined_Flights_2022.parquet --output data/processed/audits/2022_quality.json
```

Run a timestamp sample using the shared airport lookup:

```bash
.venv/bin/python -m src.time_audit data/raw/Combined_Flights_2022.parquet --tail N102NN --date 2022-01-04 --airport-map reference/airport_timezones.json --output data/processed/audits/2022_time_sample.json
```

Run the tests:

```bash
.venv/bin/python -m unittest discover -s tests -v
```

For full-file preparation and output validation, follow [the full-data instructions](docs/FULL_DATA_TIMESTAMPS.md). That run produced 3,944,622 consistent timestamp candidates, 133,402 excluded flights, and 294 flagged records, with all source rows preserved.

The scripts read source files and write separate outputs. The timestamp table preserves every source row; the pair table contains candidates and rejection reasons. Audit commands replace a JSON report when given the same output path. Timestamp preparation and flight linking instead require a new output directory and refuse to overwrite an existing run. Raw data and generated outputs under `data/` stay outside Git.

## Notes for the team

- [First data checks](docs/DATA_AUDIT.md): setup, audit code, results, and limitations.
- [Checking flight timestamps](docs/TIME_MODEL.md): UTC reconstruction, DST cases, and sample results.
- [Airport time zones](docs/AIRPORT_TIMEZONES.md): the 375-code lookup, source version, historical-code override, and rebuild commands.
- [Full-file timestamp preparation](docs/FULL_DATA_TIMESTAMPS.md): batch processing, output fields, result counts, validation, and the handoff to flight linking.
- [First flight-linking baseline](docs/FLIGHT_LINKING.md): same-source-date rules, pair outputs, coverage, rejection counts, and limitations.
- [Pair review and cross-date comparison](docs/PAIR_REVIEW.md): guarded date boundaries, short and long gaps, measured coverage, and reproducible checks.
- [Ground-time sensitivity](docs/GAP_SENSITIVITY.md): 64 threshold scenarios, retained coverage, delay summaries, and selection limits.
- [Sample composition](docs/SAMPLE_COMPOSITION.md): airport, carrier, month and incoming-delay representation across all 64 screens.

## What we have learned

There are no exact duplicates across the 61 data fields in the checked file. However, 429 groups share the same tail, date, and scheduled departure clock. Those groups contain different flights, so we do not remove them as duplicates.

Local clock values cannot be used directly as a global flight order. We now check candidate UTC timestamps against reported clocks and elapsed times. The airport lookup covers all 375 codes in this file, with one documented historical-code override. Time-zone rules are pinned to `tzdata==2025.2`.

An actual flight sequence can have overlapping scheduled times. Our JFK–LAX–JFK example has a 46-minute actual ground interval but a negative scheduled interval. Actual links and feasible scheduled turnaround pairs therefore need separate rules.

For a valid linked pair, we use the following quantities.

```text
scheduled ground time = next scheduled departure UTC - previous scheduled arrival UTC
actual ground time    = next actual departure UTC - previous actual arrival UTC
delay change          = next DepDelay - previous ArrDelay
```

Timestamp differences must be converted to minutes; subtracting raw HHMM numbers does not give a duration. Scheduled ground time is also not automatically spare buffer above the minimum time needed to turn an aircraft around. Delay changes alone do not establish a causal effect.

The checked schema has no `PrimaryDelay` or `LateAircraftDelay` column. We cannot currently calculate a primary-delay multiplier directly from these fields. The multi-year benchmark reports elapsed time and memory for both local engines.

## Roadmap

- [x] Project proposal
- [x] Reproducible audit of the local 2022 file
- [x] Duplicate, clock-format, and duration checks
- [x] Sourced airport lookup with complete code coverage for this file
- [x] Pinned time-zone rules and tested sample timestamp reconstruction
- [x] Full-file timestamp reconstruction with status counts and preserved source rows
- [x] Define how flagged records block aircraft/date groups in linking
- [x] First same-source-date flight-linking baseline with explicit rejection reasons
- [x] First gap review and guarded cross-date policy comparison
- [x] First sensitivity grid for actual ground-time limits and positive scheduled gaps
- [x] Compare marginal sample composition across 64 screens
- [x] Examine scheduled-gap groups and document buffer replay eligibility
- [x] Five annual schemas checked and 55 monthly Parquet partitions verified
- [ ] Complete source and license review
- [x] Reproduce 2022 pair decisions with local Spark
- [x] Extend timestamp preparation and Spark linking across years
- [x] Controlled local DuckDB and Spark benchmarks
- [x] Evaluate fixed, airport and airport-by-hour buffer scenarios on held-out flights
- [ ] Prepare report figures and final write-up

The airport lookup is derived from airportsdata; its [license and attribution](reference/airportsdata-LICENSE.txt) are included. It is a current reference with an explicit historical-code exception, not a complete historical airport register.
