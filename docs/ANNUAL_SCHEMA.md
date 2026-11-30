# Annual schema and calendar coverage

We compared the five annual Parquet files with the 2022 reference before combining them. The input hashes and annual counts matched the [file inventory](ANNUAL_INPUTS.md). All 29,193,782 rows have a source date in the expected period. Every one of the 1,673 calendar days from January 2018 to July 2022 has at least one record. The stored Year and Month match FlightDate on every row. This calendar check alone cannot establish whether each day contains every flight or explain the difference from the proposal estimate.

## Schema decision

All five files have the same 62 Arrow field names in the same order, including the stored index column. We found one field type difference. DivAirportLandings is double in 2018, 2020 and 2021 and int64 in 2019 and 2022. Its observed values were 0, 1, 2, 3 and 9, plus nulls (1 in 2018, 87 in 2020 and 2 in 2021). For the partitioned copy, we plan to cast this field to nullable int64 after checking for fractional values and preserving these 90 nulls. This audit only reads the annual files.

## Monthly source rows

| Month | 2018 | 2019 | 2020 | 2021 | 2022 |
|---|---:|---:|---:|---:|---:|
| January | 457,688 | 638,649 | 660,556 | 379,384 | 563,737 |
| February | 268,105 | 582,966 | 623,103 | 350,170 | 519,952 |
| March | 346,132 | 689,221 | 701,274 | 467,126 | 590,542 |
| April | 482,983 | 668,259 | 331,238 | 473,936 | 580,290 |
| May | 350,044 | 694,311 | 192,412 | 520,059 | 602,950 |
| June | 317,713 | 694,469 | 237,264 | 573,779 | 602,057 |
| July | 367,221 | 717,684 | 370,859 | 615,703 | 618,790 |
| August | 503,612 | 717,456 | 398,470 | 611,494 | outside scope |
| September | 637,614 | 660,712 | 345,294 | 567,916 | outside scope |
| October | 670,090 | 692,944 | 374,538 | 595,373 | outside scope |
| November | 638,985 | 655,072 | 389,587 | 576,693 | outside scope |
| December | 649,325 | 679,941 | 397,802 | 580,238 | outside scope |

| Linking or time field | Missing in 2018 | 2019 | 2020 | 2021 | 2022 |
|---|---:|---:|---:|---:|---:|
| FlightDate | 0 | 0 | 0 | 0 | 0 |
| Tail_Number | 20,548 | 28,514 | 168,453 | 23,303 | 26,795 |
| Origin | 0 | 0 | 0 | 0 | 0 |
| Dest | 0 | 0 | 0 | 0 | 0 |
| Operating_Airline | 0 | 0 | 0 | 0 | 0 |
| OriginAirportID | 0 | 0 | 0 | 0 | 0 |
| DestAirportID | 0 | 0 | 0 | 0 | 0 |
| Cancelled | 0 | 0 | 0 | 0 | 0 |
| Diverted | 0 | 0 | 0 | 0 | 0 |
| CRSDepTime | 0 | 0 | 0 | 0 | 0 |
| CRSArrTime | 0 | 0 | 0 | 0 | 0 |
| DepTime | 85,380 | 147,894 | 299,620 | 108,325 | 120,433 |
| ArrTime | 90,615 | 156,916 | 301,999 | 112,408 | 124,239 |
| CRSElapsedTime | 6 | 10 | 5 | 1 | 0 |
| ActualElapsedTime | 102,347 | 174,420 | 309,467 | 126,001 | 133,402 |
| DepDelay | 86,575 | 147,918 | 299,683 | 108,413 | 120,495 |
| ArrDelay | 102,893 | 174,420 | 309,467 | 126,001 | 133,402 |

Counts include cancelled and diverted flights. For tail, route and operating carrier we counted nulls and blank strings. Other fields use SQL null counts. A row can appear in several columns' missing counts. In 2020, 168,453 of 5,022,397 rows (3.35%) lack a tail identifier. We will need to report that coverage when we extend the aircraft analysis.

## Reproduce the audit

From the repository root with the five files in data/raw, choose a fresh output path:

```sh
.venv/bin/python -m src.annual_schema --output data/processed/audits/annual_schema_v1.json
```

The report includes each source hash, the complete ordered name/type mapping, differences from 2022, counts for each month and linking field, missing calendar days and the observed DivAirportLandings values. Each annual sum is checked against its Parquet metadata. The 2022 delay results still describe the pilot period. The [partitioned copy](ANNUAL_PARTITIONS.md) has been checked against these monthly counts.
