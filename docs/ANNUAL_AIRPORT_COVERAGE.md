# Airport coverage before multi-year UTC preparation

We checked both airport endpoints of every source row against the January–July 2022 lookup. An endpoint passes when its airport code has a loadable zone and its BTS airport ID is listed for that code. We included cancelled and diverted flights and also counted the rows with both flags false. A flight with two uncovered endpoints counts once in the affected-flight columns.

| Year | Source flights | Distinct codes | Uncovered codes | Affected flights | Affected completed flights |
|---|---:|---:|---:|---:|---:|
| 2018 | 5,689,512 | 370 | 11 | 17,493 | 16,223 |
| 2019 | 8,091,684 | 373 | 10 | 20,111 | 18,803 |
| 2020 | 5,022,397 | 379 | 9 | 7,408 | 6,756 |
| 2021 | 6,311,871 | 380 | 5 | 1,238 | 1,181 |
| 2022 | 4,078,318 | 375 | 0 | 0 | 0 |

Across 2018–2021, 46,250 flight records have at least one code absent from the pilot lookup. Of these, 42,963 have both cancellation and diversion flags false. Every observed endpoint with a code already in the map passed the ID check. The 2022 control matched the original input hash and all 375 codes. This checks lookup coverage. Historical identity and zone assignment still need supporting evidence for new entries.

## Codes to review

Year columns below count airport endpoints (arrivals plus departures). In 2018, 69 flights had two uncovered endpoints. The final column gives the zone returned by an exact IATA match in our pinned airportsdata CSV. These are candidates for review.

| Code | BTS ID | 2018 | 2019 | 2020 | 2021 | Candidate zone |
|---|---:|---:|---:|---:|---:|---|
| BFM | 10562 | 0 | 316 | 93 | 0 | America/Chicago |
| CDB | 10917 | 0 | 0 | 264 | 260 | America/Nome |
| DUT | 11445 | 1309 | 1474 | 0 | 0 | America/Nome |
| HVN | 12244 | 858 | 2165 | 766 | 438 | America/New_York |
| IPT | 12365 | 658 | 1547 | 636 | 428 | America/New_York |
| ISN | 12389 | 2779 | 3377 | 0 | 0 | No exact match |
| JHM | 12492 | 2699 | 2811 | 696 | 0 | Pacific/Honolulu |
| LNY | 13034 | 3729 | 3824 | 2264 | 56 | Pacific/Honolulu |
| MKK | 13347 | 2454 | 2198 | 2130 | 56 | Pacific/Honolulu |
| MMH | 13388 | 896 | 1136 | 540 | 0 | America/Los_Angeles |
| ROP | 14582 | 302 | 0 | 0 | 0 | Pacific/Saipan |
| UIN | 15454 | 1874 | 1263 | 19 | 0 | America/Chicago |
| YNG | 16133 | 4 | 0 | 0 | 0 | America/New_York |

ISN (BTS ID 12389) accounts for 6,156 endpoints in 2018 and 2019. We need a dated source for this airport before assigning a zone. Each of the other 12 codes has one candidate in the pinned CSV. The next step is to review those entries and create a versioned lookup for the annual inputs with the evidence for any historical exceptions.

## Reproduce the check

Install the audit requirements, place the [five annual files](ANNUAL_INPUTS.md) in data/raw and use the airports.csv specified in [the airport source manifest](../reference/airports_source.json) at data/reference/airportsdata/airports.csv. From the repository root, choose a fresh output path:

```sh
.venv/bin/python -m src.annual_airport_coverage --output data/processed/audits/annual_airport_coverage_v1.json
```

The report records the code, lookup, reference CSV and input file hashes. It includes origin and destination counts separately for each exception, the BTS IDs, and candidate names and zones. The 2022 timestamp preparation still uses its original lookup and input hash.

## Annual lookup decision

We built one map per annual file so that UTC preparation can keep its input hash check. Across the five files all observed origin and destination code/ID combinations now have a zone. The 12 direct additions use the unique exact codes in the pinned source CSV listed above. Their local clock checks provide a second consistency check within the data.

ISN (BTS 12389) appears from January 1, 2018 through October 9, 2019. The FAA records the closure of Sloulin Field on October 10 and the opening of the separate XWA airport. The US IFR supplement lists UTC−6 standard and UTC−5 daylight at Sloulin Field. We chose America/Chicago to implement these offsets and seasonal transitions for those dates. The builder checks the BTS ID and date range before applying this exception. [FAA closure notice](https://www.govinfo.gov/content/pkg/FR-2019-08-29/pdf/2019-18577.pdf) and [US IFR supplement, KISN entry](https://www.cnatra.navy.mil/tw4/vt27/assets/docs/flight-planning/USIFR-SUP.pdf).

Run the builder with a fresh directory:

```sh
.venv/bin/python -m src.annual_zone_maps --output data/processed/annual_zone_maps_v1
```

The five JSON maps record their source file hashes, airport IDs and IANA zones. The report counts clock checks on all 46,250 previously uncovered flight rows. Of those, 3,287 were cancelled or diverted, 42,945 passed reconstruction, 15 had invalid input, and 3 failed the duration/delay identity. The 18 flagged rows stay in the quality accounting. This run checked only flights touching the new codes. The [multi-year results](MULTIYEAR_RESULTS.md) cover the later full annual UTC reconstruction and cross-year pairing runs.
