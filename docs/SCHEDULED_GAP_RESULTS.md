# Scheduled ground time and the next departure

We grouped consecutive flight candidates from January through July 2022 by incoming arrival delay and the scheduled time between flights. The same-date policy accepted 2,794,704 pairs. The guarded cross-date policy includes those pairs and accepts 3,644,327 in total. We used both populations in full, with no extra cut on actual waiting time.

## Interim report result

For arrivals 1–15 minutes late, the share of next departures leaving late fell across the four scheduled intervals shown below under both policies. Mean delay change also fell between the first and last intervals. These groups contain different flights. Airport, carrier and month can vary across groups, and each aircraft can contribute several pairs.

| Incoming delay (min) | Scheduled gap (min) | Same-date pairs | Next late (%) | Mean ΔD (min) | Cross-date policy pairs | Next late (%) | Mean ΔD (min) |
|---|---|---:|---:|---:|---:|---:|---:|
| 1-15 | 30-44 | 98,000 | 73.85 | +5.60 | 98,035 | 73.86 | +5.61 |
| 1-15 | 45-59 | 159,325 | 59.89 | +2.96 | 159,793 | 59.96 | +2.98 |
| 1-15 | 60-119 | 164,180 | 42.85 | -0.48 | 169,829 | 42.81 | -0.50 |
| 1-15 | 120-239 | 22,266 | 32.74 | -0.08 | 25,388 | 32.63 | -0.51 |

ΔD is next departure delay minus incoming arrival delay, in signed minutes. A positive mean means the next departure was further behind schedule on average. “Next late” divides pairs with both flights late by pairs with a late incoming flight in the same cell. Late means more than zero minutes. The percentage is undefined for early or on-time arrivals; their counts and mean changes are still available.

## Coverage and interpretation

Scheduled ground time runs from the first scheduled arrival to the next scheduled departure. The zero-or-negative group contains 33,045 same-date pairs and 33,565 guarded pairs. We show it separately to flag overlapping or touching schedules. Missing scheduled times have their own category. Both policies had zero missing scheduled times in this file.

Very long intervals can span a gap in the observed aircraft history. The link rules also exclude known disrupted aircraft/date groups. These choices limit the population we can describe. Estimating spare buffer would require a minimum turnaround estimate. Extending the schedule by a given number of minutes has not been evaluated as an intervention here.

## Reproduce the table

Build the candidates and decisions using the [pair review instructions](PAIR_REVIEW.md). From the repository root run the following command with a new output directory.

```bash
.venv/bin/python -m src.scheduled_gap_analysis --pair-dir data/processed/2022_pairs_v1 --review-dir data/processed/2022_pair_review_v1 --output-dir data/processed/2022_scheduled_gap_v2
```

The script checks that the input files match their recorded hashes and that decisions match the candidate IDs. The local report.json keeps input and code hashes, group counts, conditional counts, means and medians. All 108 observed cells matched the first run after we added the missing-time category. The regression test covers a missing interval and a 480-minute interval. All 33 tests passed.

<details>
<summary>All arrival-delay and scheduled-gap groups</summary>

| Incoming delay (min) | Scheduled gap (min) | Same-date pairs | Next late (%) | Mean ΔD (min) | Cross-date policy pairs | Next late (%) | Mean ΔD (min) |
|---|---|---:|---:|---:|---:|---:|---:|
| <=0 | <=0 | 22,231 | — | +136.73 | 22,589 | — | +145.75 |
| <=0 | 1-14 | 5,289 | — | +52.57 | 5,327 | — | +52.73 |
| <=0 | 15-29 | 28,283 | — | +18.47 | 28,338 | — | +18.54 |
| <=0 | 30-44 | 361,856 | — | +13.05 | 361,992 | — | +13.06 |
| <=0 | 45-59 | 597,125 | — | +13.61 | 598,493 | — | +13.62 |
| <=0 | 60-119 | 667,371 | — | +15.53 | 686,279 | — | +15.56 |
| <=0 | 120-239 | 92,682 | — | +17.91 | 102,932 | — | +17.87 |
| <=0 | 240-479 | 30,081 | — | +26.68 | 149,537 | — | +17.34 |
| <=0 | 480+ | 28,528 | — | +30.25 | 347,853 | — | +18.87 |
| 1-15 | <=0 | 5,095 | 100.00 | +147.80 | 5,179 | 100.00 | +156.71 |
| 1-15 | 1-14 | 1,098 | 100.00 | +53.93 | 1,104 | 100.00 | +54.03 |
| 1-15 | 15-29 | 6,874 | 84.16 | +14.01 | 6,896 | 84.21 | +14.12 |
| 1-15 | 30-44 | 98,000 | 73.85 | +5.60 | 98,035 | 73.86 | +5.61 |
| 1-15 | 45-59 | 159,325 | 59.89 | +2.96 | 159,793 | 59.96 | +2.98 |
| 1-15 | 60-119 | 164,180 | 42.85 | -0.48 | 169,829 | 42.81 | -0.50 |
| 1-15 | 120-239 | 22,266 | 32.74 | -0.08 | 25,388 | 32.63 | -0.51 |
| 1-15 | 240-479 | 6,768 | 41.64 | +8.89 | 47,425 | 24.68 | -2.50 |
| 1-15 | 480+ | 6,022 | 55.45 | +13.55 | 101,679 | 28.64 | -0.04 |
| 16-30 | <=0 | 2,224 | 100.00 | +159.20 | 2,251 | 100.00 | +166.37 |
| 16-30 | 1-14 | 430 | 100.00 | +55.62 | 434 | 100.00 | +56.03 |
| 16-30 | 15-29 | 2,253 | 99.96 | +16.06 | 2,259 | 99.96 | +16.28 |
| 16-30 | 30-44 | 39,803 | 98.97 | +6.71 | 39,820 | 98.97 | +6.72 |
| 16-30 | 45-59 | 65,078 | 93.23 | +2.13 | 65,290 | 93.25 | +2.16 |
| 16-30 | 60-119 | 64,609 | 67.61 | -7.34 | 67,052 | 67.57 | -7.37 |
| 16-30 | 120-239 | 9,472 | 37.57 | -14.24 | 10,942 | 37.44 | -14.31 |
| 16-30 | 240-479 | 2,664 | 43.62 | -6.96 | 25,123 | 26.31 | -17.61 |
| 16-30 | 480+ | 1,995 | 57.69 | -0.12 | 48,749 | 30.54 | -14.70 |
| 31-60 | <=0 | 1,925 | 100.00 | +162.60 | 1,948 | 100.00 | +167.41 |
| 31-60 | 1-14 | 377 | 100.00 | +60.69 | 380 | 100.00 | +60.78 |
| 31-60 | 15-29 | 1,512 | 100.00 | +20.55 | 1,517 | 100.00 | +20.62 |
| 31-60 | 30-44 | 31,316 | 100.00 | +7.56 | 31,325 | 100.00 | +7.57 |
| 31-60 | 45-59 | 53,194 | 99.88 | +3.51 | 53,389 | 99.88 | +3.53 |
| 31-60 | 60-119 | 52,099 | 85.84 | -11.98 | 53,942 | 85.86 | -12.04 |
| 31-60 | 120-239 | 9,969 | 39.70 | -33.78 | 11,274 | 39.47 | -33.90 |
| 31-60 | 240-479 | 2,645 | 48.73 | -23.49 | 25,724 | 27.95 | -37.90 |
| 31-60 | 480+ | 1,467 | 63.46 | -13.57 | 46,614 | 32.39 | -34.46 |
| 61-120 | <=0 | 1,134 | 100.00 | +175.69 | 1,148 | 100.00 | +180.90 |
| 61-120 | 1-14 | 212 | 100.00 | +69.46 | 215 | 100.00 | +69.29 |
| 61-120 | 15-29 | 888 | 100.00 | +21.68 | 894 | 100.00 | +22.09 |
| 61-120 | 30-44 | 16,877 | 100.00 | +7.51 | 16,886 | 100.00 | +7.53 |
| 61-120 | 45-59 | 32,069 | 100.00 | +5.03 | 32,170 | 100.00 | +5.12 |
| 61-120 | 60-119 | 30,977 | 98.50 | -15.19 | 31,896 | 98.54 | -15.09 |
| 61-120 | 120-239 | 10,716 | 55.26 | -69.78 | 11,670 | 55.60 | -69.52 |
| 61-120 | 240-479 | 2,955 | 48.53 | -68.96 | 19,343 | 30.98 | -77.17 |
| 61-120 | 480+ | 1,053 | 63.44 | -54.15 | 36,314 | 34.84 | -73.58 |
| >120 | <=0 | 436 | 100.00 | +232.37 | 450 | 100.00 | +245.88 |
| >120 | 1-14 | 74 | 100.00 | +64.92 | 77 | 100.00 | +64.29 |
| >120 | 15-29 | 377 | 100.00 | +30.55 | 378 | 100.00 | +30.52 |
| >120 | 30-44 | 6,830 | 100.00 | +11.69 | 6,834 | 100.00 | +11.71 |
| >120 | 45-59 | 14,050 | 100.00 | +13.39 | 14,085 | 100.00 | +13.42 |
| >120 | 60-119 | 13,271 | 100.00 | -7.49 | 13,520 | 100.00 | -7.45 |
| >120 | 120-239 | 7,347 | 87.70 | -105.27 | 7,688 | 87.72 | -104.98 |
| >120 | 240-479 | 7,046 | 58.06 | -208.86 | 14,107 | 48.04 | -192.81 |
| >120 | 480+ | 2,286 | 53.59 | -322.20 | 29,951 | 40.74 | -271.71 |

</details>
