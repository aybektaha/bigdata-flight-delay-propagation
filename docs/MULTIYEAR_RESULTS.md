# Cross-year pairing, local engine comparison and buffer replay

We applied the 2022 timestamp method to the four earlier annual files. We then used the same UTC input to compare Spark and DuckDB and to replay three scheduling rules. All estimates below describe the five downloaded files, January 2018 through July 2022.

## Results for the interim report

![Pairing runtime by input size and modeled delay versus added ground time on 2022 flights](figures/multiyear_results.svg)

### Flight coverage and year boundaries

| Source year | Source rows | Accepted UTC | Cancelled or diverted | Other flagged | Same-date links | Guarded links |
|---|---:|---:|---:|---:|---:|---:|
| 2018 | 5,689,512 | 5,585,114 | 102,326 | 2,072 | 4,127,231 | 5,288,298 |
| 2019 | 8,091,684 | 7,916,856 | 174,420 | 408 | 5,809,419 | 7,424,478 |
| 2020 | 5,022,397 | 4,712,782 | 309,466 | 149 | 3,289,663 | 4,451,763 |
| 2021 | 6,311,871 | 6,185,656 | 126,000 | 215 | 4,416,601 | 5,869,543 |
| 2022 (Jan–Jul) | 4,078,318 | 3,944,622 | 133,402 | 294 | 2,794,704 | 3,644,327 |
| **Total** | **29,193,782** | **28,345,030** | **845,614** | **3,138** | **20,437,618** | **26,678,409** |

All source rows and original fields passed the annual comparison. Every accepted row passed the four local-clock and duration checks. In 2018, the 2,072 flagged rows comprised 1,644 invalid inputs, 274 duration/delay disagreements, 91 clock mismatches and 63 invalid durations. The compact table keeps their row IDs and status categories. The annual report also includes example records for each failure reason.

Spark and DuckDB agreed on all 14 output fields for all 28,345,030 candidate rows. The guarded links include **18,220** whose source years differ. Of these, **14,416** link flights dated December 31 and January 1 in consecutive years. The four boundaries contributed 4,314, 4,440, 2,895 and 2,767 such links in chronological order. Annual totals use the incoming flight's source year. The full set includes 32 links that skip a source year and 15 with source years in reverse order when sorted by actual UTC departure. A gap in the observed history can hide other aircraft movements. The same-year replay below excludes all 18,220 cross-year links.

### Time to link flights and summarize the pairs

| Source rows processed | Compressed input (decimal MB) | DuckDB median (s) | Spark median (s) | Spark time / DuckDB time |
|---:|---:|---:|---:|---:|
| 1,712,049 | 28.99 | 1.23 | 2.27 | 1.84 |
| 5,402,982 | 91.21 | 3.96 | 6.69 | 1.69 |
| 14,415,951 | 243.18 | 10.55 | 17.67 | 1.67 |
| 29,193,782 | 489.57 | 21.26 | 35.35 | 1.66 |

DuckDB 1.4.5 finished first at every measured scale on this arm64 macOS machine. The full runs took 21.29 and 21.24 seconds in DuckDB and 34.95 and 35.75 seconds in Spark 4.0.1. The data give us no crossover within this two-thread local experiment. Peak resident sizes were 679 and 614 MB for DuckDB and 1,010 and 1,008 MB for the Spark JVM. Spark wrote 1,114,927,004 shuffle bytes in each full run.

As a thread-count check, we repeated the full query once per engine with one execution thread. DuckDB took 37.92 seconds and Spark 57.46 seconds. Both returned the same grouped results as the two-thread runs. Two threads reduced elapsed time in both engines on this workload.

We also ran a separate Spark layout check with heap sampling enabled. Both layouts read the same 16 groups, and all result groups matched the two-engine benchmark. In the default run Spark chose the partition exchange for its window. In the second run we added `repartition(16, 'tail')` before the query. The disk grouping by tail stayed the same.

| Spark layout, one full pass each | Seconds | Shuffle written (MB) | Highest sampled JVM heap in use (MB) |
|---|---:|---:|---:|
| Default window exchange | 33.46 | 1,114.93 | 479.21 |
| Explicit tail repartition | 35.21 | 1,025.19 | 557.27 |

The explicit repartition wrote 8.0% fewer shuffle bytes and took 1.76 seconds longer in these runs. The heap probe sampled every 0.2 seconds during measured jobs and can miss peaks between samples. Garbage collection and run order can also affect these values. We ran one trial per layout, in the order shown.

### Reading the same monthly data in CSV and Parquet

We also tested the 62 original fields plus the source row ID, using the verified monthly partitions. For each month we exported an uncompressed CSV, gave both engines an explicit CSV schema, and ran one query to count flights and distinct tails and sum arrival and departure delay. All four engine/format combinations agreed in each of the 55 months. Each month ran separately with alternating order and a warm-up on the first month. We timed reading, planning and collecting the result. Export time is outside the measurement. The operating system could cache files, including each newly written CSV.

| Months accumulated | Rows | Exported CSV (GB) | Parquet (GB) | DuckDB CSV (s) | DuckDB Parquet (s) | Spark CSV (s) | Spark Parquet (s) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4 | 1,554,908 | 0.579 | 0.072 | 1.10 | 0.017 | 1.29 | 0.42 |
| 12 | 5,689,512 | 2.126 | 0.254 | 3.77 | 0.058 | 4.22 | 1.12 |
| 24 | 13,781,196 | 5.157 | 0.583 | 8.69 | 0.130 | 9.70 | 2.17 |
| 55 | 29,193,782 | 10.937 | 1.207 | 18.91 | 0.290 | 20.55 | 4.65 |

The first three rows end at the first whole month crossing the proposal's 0.5, 2 and 5 decimal GB marks. The last uses our entire export. Parquet used 89.0% less disk space than this CSV representation. The query reads only a few columns, which favors columnar storage. Each cell sums one pass over the listed months, so these are local warm-cache observations with no repeat-based uncertainty estimate. The downloaded source files were Parquet. CSV size varies with the export conventions and the added source row ID.

### Recorded delays across the five input files

For the same population used in the replay, we also measured the signed change in reported delay, `next DepDelay - incoming ArrDelay`. The table picks the flights that arrived 1–15 minutes late. It pools all five files. A negative change means the next flight left closer to schedule on average.

| Scheduled ground minutes | Pairs | Next departure late (%) | Mean signed change (min) |
|---|---:|---:|---:|
| 1–29 | 82,535 | 78.67 | +11.09 |
| 30–44 | 836,389 | 67.54 | +3.56 |
| 45–59 | 1,029,725 | 53.41 | +0.69 |
| 60–119 | 1,051,506 | 32.86 | −3.10 |
| 120–240 | 165,488 | 24.96 | −3.32 |

Longer scheduled turns had a lower share of late next departures in this arrival-delay band. Airport, operator and year can differ across the groups. The local results also contain all four arrival-delay bands by year and breakdowns for ATL, CLT, DEN, DFW and ORD, the five busiest stations by eligible pair count.

Across **all** 26,678,409 guarded links, the actual ground interval was at most 240 minutes for 20,167,342, over 240 and under 480 for 1,950,343, and at least 480 for 4,560,724. These are observed elapsed intervals. Our replay eligibility uses the scheduled interval so that a policy can be defined before the flight arrives.

### Ground time and downstream delay

The training years supplied 12,897,370 eligible pairs. We used 4,300,834 pairs from 2021 to set the budget and **2,719,283** from January through July 2022 to evaluate it. The training delay percentiles gave global buffers of 3 and 25 minutes. Each row below uses the same 2022 flights. Time columns show minutes per pair.

| Training percentile | Rule | Modeled positive departure delay | Extra scheduled ground | Modeled unused ground | Modeled departures late (%) |
|---|---|---:|---:|---:|---:|
| — | Unchanged schedule | 6.767 | 0.000 | 27.366 | 19.32 |
| 75th | Fixed | 6.407 | 0.815 | 27.821 | 17.72 |
| 75th | Airport | 6.409 | 0.813 | 27.820 | 17.88 |
| 75th | Airport and hour | 6.362 | 0.855 | 27.816 | 17.78 |
| 90th | Fixed | 4.595 | 11.195 | 36.389 | 10.57 |
| 90th | Airport | 4.555 | 11.610 | 36.764 | 10.86 |
| 90th | Airport and hour | 4.354 | 11.725 | 36.678 | 10.68 |

At the 75th percentile, the airport-and-hour rule reduced mean modeled delay by 0.045 minutes more than the fixed rule and used 0.040 extra scheduled minutes more per pair. The fixed rule had a slightly smaller share of modeled late departures. Larger buffers reduced mean modeled delay further and required about 11–12 extra scheduled minutes per pair. The rules had equal budgets in 2021, but their 2022 costs differ. The test data therefore support a delay–ground-time trade-off, with no equal-cost winner established.

The recorded positive next-departure delay averaged **14.172 minutes** on these same flights, counting early departures as zero. Under the unchanged schedule our model predicted **6.767 minutes**, with a mean absolute error of **7.840 minutes**. The historical gap between modeled and observed delay matters when interpreting policy differences measured in seconds. The airport-and-hour estimate used a fallback on 30,235 test pairs, the airport buffer on 1,740, and the airport/carrier turn estimate on 70,368.

## How we kept the rows traceable

For each year we checked the raw file hash against its airport map, reconstructed the four UTC timestamps and compared every original field and source row position with the prepared file. Accepted timestamps had to match signed departure/arrival delays, both elapsed times, and the four reported local clocks. We also converted compact UTC minutes back to airport clocks in a separate check using the pinned IANA rules. Scheduled departure includes the source date and the 2400 rollover. [Timestamp rules](FULL_DATA_TIMESTAMPS.md).

During this run we kept the full validated annual table only long enough to write the fields needed downstream. The original files, annual source row IDs, preparation and validation reports and the compact UTC projections make the run reproducible. The saved 2022 timestamp file went through the same validation before projection. All decisions can be joined to the unchanged source by (year, source row number). A full outer join also checked the saved compact files against every source row, including exclusions. All 29,193,782 keys and their checked source fields matched. The compact validation report records the hash of each partition file.

## Pairing rule

We hashed the tail number into 16 groups with DuckDB before either engine ran. Every year uses the same hash and engine version. A tail stays in one group for its whole observed history. Inside each group both engines sort by actual UTC departure, breaking ties by year and source row. The window never restarts on January 1. Both engines keep terminal candidates, airport breaks, tied departures and overlaps with a preceding or following flight. A known-tail record excluded from timestamp preparation blocks its source day. The same-date policy checks the endpoint days; the guarded policy also checks for a blocked day anywhere between the two source dates. The two policies share many links. [Pairing definitions](PAIR_REVIEW.md).

## Benchmark design

The measured job reads compact Parquet, orders the flights, classifies the next leg, and collects counts and sums grouped by the two source years and policy outcomes. Spark and DuckDB receive exactly the same files and SQL. Each run uses a new process, two local execution threads, and one untimed run on the first tail group before measuring. Both process the 16 groups sequentially. The measured interval includes scan, planning, windows, aggregation and collection. It excludes JVM startup, UTC reconstruction, the independent row comparison and report writing. OS file cache stays enabled. Trial order is Spark, DuckDB, DuckDB, Spark.

Cumulative volumes below describe the cost of processing a growing number of whole-tail groups with this bounded-memory design. The compressed bytes refer to the actual projected inputs. The proposal's 500 MB, 2 GB, 5 GB and 9.8 GB raw CSV sizes refer to a different representation. This experiment measures a two-thread local workload. A cluster, an unpartitioned global sort or a raw CSV scan can have different costs. Our speed ratio is Spark time divided by DuckDB time. A value above one means DuckDB finished sooner.

Spark shuffle bytes come from shuffle writes in the measured jobs' event logs. Peak RSS is an operating-system measurement over the whole trial, including warm-up. We recorded the JVM child for Spark and the Python process containing DuckDB for DuckDB. Neither metric is peak Java heap. Spark's Python driver is outside the reported JVM peak.

## Buffer replay assumptions

We use guarded same-operator pairs within a source year with a positive scheduled gap of at most 240 minutes. The airport is the shared arrival/departure station. The hour is the incoming flight's scheduled local arrival hour, so it is available when planning. We keep early arrivals in the data and use signed delay in the replay.

1. Fit on 2018–2020. For each airport and operating carrier, take the 10th percentile of actual ground minutes for near-on-time arrivals (within 15 minutes) and actual turns of 1–240 minutes. This estimates a short observed turn. It is a proxy for required service time. Sparse cells (fewer than 100 pairs) fall back to the airport and then the full training sample.
2. Estimate the 75th percentile of nonnegative incoming delay as the proposed buffer, globally, by airport, or by airport and hour. Use the same 100-pair support rule and fallbacks. Repeat with the 90th percentile as a sensitivity check.
3. Keep the fixed rule's scale at one. On 2021 schedules, scale the two adaptive buffers until each rule adds the same total planned ground minutes as the fixed rule. Freeze these scales for January–July 2022. Calibration uses scheduled gaps and fitted requirements; it does not use the test outcomes. Amounts are continuous minutes.
4. Replay the held-out flights with their reported incoming delays. A policy can extend the existing ground interval. It cannot shorten it. The unchanged schedule gives a common modeled reference.

```text
new scheduled gap = max(original scheduled gap, estimated turn + scaled buffer)
extra ground      = new scheduled gap - original scheduled gap
modeled delay     = max(0, incoming delay + estimated turn - new scheduled gap)
unused ground     = max(0, new scheduled gap - incoming delay - estimated turn)
```

Extra ground measures the incremental scheduled idle-time cost. Unused ground also includes time gained when an incoming flight arrives early. Modeled delay is measured against the revised departure schedule. A flight can therefore appear more punctual by moving its scheduled departure later. Crew, gate, weather, demand, downstream schedule shifts and network feedback are outside this one-turn replay. We report observed positive departure delay and the unchanged model's prediction error alongside the modeled results. They qualify how the scenario estimates can be interpreted.

## Run from the repository root

On a fresh clone, install Java 17 and point `JAVA_HOME` to it. Download the five Parquet files into `data/raw/` and check their SHA-256 hashes against the [annual inventory](ANNUAL_INPUTS.md). Run these commands from the repository root to prepare the local inputs.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-spark.txt
.venv/bin/python -m src.airport_zones data/raw/Combined_Flights_2022.parquet --download --output data/reference/airport_timezones.json
.venv/bin/python -m src.annual_schema --output data/processed/audits/annual_schema_v1.json
.venv/bin/python -m src.partition_flights --audit data/processed/audits/annual_schema_v1.json --output data/processed/annual_partitions_v1
.venv/bin/python -m src.annual_zone_maps --output data/processed/annual_zone_maps_v1
.venv/bin/python -m src.prepare_timestamps data/raw/Combined_Flights_2022.parquet --airport-map reference/airport_timezones.json --output-dir data/processed/2022_timestamps_v1
```

If you already have these checked outputs for the same raw files, continue below. For work on flight pairs, run through `src.multiyear_verify`. It writes the verified pairs in `data/processed/multiyear_v1/decisions/part-*.parquet`. For the policy comparison, continue with `src.buffer_replay`. The remaining commands reproduce the measurements and report tables.

```sh
export SPARK_LOCAL_IP=127.0.0.1
.venv/bin/python -m src.multiyear_utc
.venv/bin/python -m src.verify_compact_rows
.venv/bin/python -m src.verify_annual_clocks
.venv/bin/python -m src.multiyear_verify
.venv/bin/python -m src.buffer_replay
.venv/bin/python -m src.multiyear_benchmark spark --trial 1
.venv/bin/python -m src.multiyear_benchmark duckdb --trial 1
.venv/bin/python -m src.multiyear_benchmark duckdb --trial 2
.venv/bin/python -m src.multiyear_benchmark spark --trial 2
.venv/bin/python -m src.multiyear_summary
.venv/bin/python -m src.storage_benchmark
.venv/bin/python -m src.spark_layout default --trial 1
.venv/bin/python -m src.spark_layout tail --trial 1
.venv/bin/python -m src.multiyear_benchmark duckdb --threads 1 --trial 1
.venv/bin/python -m src.multiyear_benchmark spark --threads 1 --trial 1
.venv/bin/python -m src.multiyear_observations
```

Outputs are under `data/processed/multiyear_v1/`. `summary.json` contains the annual counts, boundary checks, pairing timings and replay results. `storage.json` keeps the four scan results for each month. The files in `runs/` keep individual trials, and `observations.json` holds signed delay changes for the observed flights. UTC preparation resumes at the first year without a completed report. Run the later commands against fresh output paths. Exact annual source file and code hashes, annual status counts and flagged examples are in the UTC reports. The verified decisions and benchmark reports retain separate row counts and provenance. All timings are specific to the run environment.

### What to compare on a teammate's machine

Use the raw file hashes in the [annual inventory](ANNUAL_INPUTS.md) and the package versions in `requirements-spark.txt` and `requirements-audit.txt`. The five annual row counts, accepted counts, zero verification errors, 14,416 December 31 to January 1 links and 2,719,283 test pairs should match the tables above. Compare policy means at the precision shown here. File layout, floating-point summation order, memory and elapsed time can vary between machines.

The figure uses the verified summary. To redraw it, install the optional plotting package with `.venv/bin/python -m pip install reportlab==4.4.9` and run `.venv/bin/python -m src.multiyear_figure`.
