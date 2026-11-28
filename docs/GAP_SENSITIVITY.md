# Ground-time sensitivity check

We tested 64 scenarios on the existing January–July 2022 pairs. No flight or pair file was changed. The thresholds below are analysis choices for comparison, not validated operational turnaround limits.

## Run it

Complete the [pair review](PAIR_REVIEW.md), then run:

```bash
.venv/bin/python -m src.gap_sensitivity \
  --pair-dir data/processed/2022_pairs_v1 \
  --review-dir data/processed/2022_pair_review_v1 \
  --output-dir data/processed/2022_gap_sensitivity_v1

.venv/bin/python -m unittest discover -s tests -v
```

Use a new output directory. `report.json` contains all scenario results, input/report hashes, code hash, environment, checks, and limitations. It stays under `data/`, outside Git. Teammates can reproduce it with matching input files and code.

[`src/gap_sensitivity.py`](../src/gap_sensitivity.py) verifies the pair/review hashes and provenance, joins decisions by source row ID, and checks copied IDs/statuses. It then checks that accepted pairs have the required measures and satisfy the gap identity below. `measure()` applies one screen and calculates its coverage and delay summaries. `run()` evaluates the full grid and saves the report.

## Scenarios and definitions

We use lower actual-gap limits of 1, 15, 30, and 45 minutes, and upper limits of 240, 480, 1,440 minutes or no upper limit. Both bounds are inclusive: a 480-minute gap belongs in the 480-minute scenario. These values test short intervals and several broader windows without claiming an aircraft-specific minimum.

Each combination runs under the same-source-date baseline and guarded cross-date policy, both with and without a strictly positive scheduled-gap screen. That gives 4 × 4 × 2 × 2 = 64 scenarios. A positive scheduled gap is only a first screen; it does not establish the planned aircraft assignment or spare buffer.

Coverage always divides retained pairs by **all linked pairs for that policy before either screen**: 2,794,704 for baseline, 3,644,327 for guarded cross-date. The groups overlap and should not be added together.

Delay measures use signed minutes. We define late as `delay > 0` for this check, not a 15-minute reporting standard. Conditional next-late percentage is:

```text
100 × count(ArrDelay > 0 AND next DepDelay > 0) / count(ArrDelay > 0)
```

The denominator is the retained pairs with a late incoming flight. It is not every retained pair. Empty groups produce null means and conditional percentages. The report also keeps incoming and outgoing means, mean/median delay change, both conditional counts, and mean delay change among late incoming flights.

## Main comparison

All rows in this table require a positive scheduled gap. The complete grid follows below.

| Policy | Actual minutes | Pairs | Coverage % | Next late given incoming late % | Mean delay change, min |
|---|---|---:|---:|---:|---:|
| baseline | 1–unbounded | 2,761,659 | 98.82 | 71.86 | 8.65 |
| baseline | 15–480 | 2,716,566 | 97.20 | 71.92 | 7.59 |
| baseline | 30–240 | 2,593,773 | 92.81 | 72.35 | 7.57 |
| baseline | 30–480 | 2,646,850 | 94.71 | 72.05 | 8.11 |
| baseline | 30–1440 | 2,691,592 | 96.31 | 71.98 | 9.15 |
| baseline | 45–480 | 2,217,436 | 79.34 | 72.18 | 10.61 |
| cross_date_guarded | 1–unbounded | 3,610,762 | 99.08 | 59.98 | 4.22 |
| cross_date_guarded | 15–480 | 3,018,679 | 82.83 | 65.26 | 4.09 |
| cross_date_guarded | 30–240 | 2,652,071 | 72.77 | 71.63 | 6.45 |
| cross_date_guarded | 30–480 | 2,948,588 | 80.91 | 65.01 | 4.55 |
| cross_date_guarded | 30–1440 | 3,475,771 | 95.37 | 59.84 | 4.54 |
| cross_date_guarded | 45–480 | 2,518,139 | 69.10 | 62.94 | 6.33 |

For guarded cross-date pairs, expanding 30–240 minutes to 30–1,440 retains 823,700 more pairs. Coverage changes from 72.77% to 95.37%, and conditional next-late percentage changes from 71.63% to 59.84%. These are different selected groups, not the effect of making an aircraft wait longer.

At 30–480 minutes, baseline retains 2,646,850 pairs and guarded cross-date retains 2,948,588. Their conditional next-late percentages are 72.05% and 65.01%. The policy choice matters even with the same gap screen.

Without an actual upper limit or extra lower cut, the positive-scheduled screen removes 33,045 baseline pairs and 33,565 guarded pairs. These removals must not be silently combined with the actual-gap screen.

## Interpretation and checks

There is an algebraic link between the screen and the delay outcome:

```text
actual ground time = scheduled ground time + (next DepDelay - ArrDelay)
```

This identity passed for all accepted input pairs. Filtering actual ground time therefore selects partly on delay change itself. Neither lower mean delay change nor lower next-late percentage identifies a better buffer policy. Mean delay change can also be positive for all pairs while negative among late incoming pairs; the denominators and incoming-delay mix differ.

All 29 tests passed. New tests use hand-built rows to check inclusive bounds, conditional denominators, policy separation, the positive-scheduled screen, and empty selections. Input checks found zero copied-field or invalid-measure errors and unique decision IDs. A follow-up report check passed 594 assertions covering nested-screen counts, conditional count bounds, mean-delay arithmetic, scheduled-screen accounting, policy inclusion, and unscreened counts. These checks verify consistency, not actual aircraft movements. No significance tests or independent-pair confidence intervals are claimed; pairs can share flights and aircraft.

We have not chosen a final threshold. Next, compare the incoming-delay and airport/carrier/month composition of these screens, and examine scheduled-gap groups separately. Keep actual-gap filtering as a stated sensitivity analysis. A minimum-turnaround estimate and any buffer scenario need their own assumptions and validation; they cannot be obtained by selecting the row with the lowest delay percentage here.

## Complete scenario grid

“Positive scheduled” means `scheduled_ground_minutes > 0`. Percentages are rounded here; counts and unrounded metrics are in the local JSON report. The table was generated from that report.

| Policy | Min | Max | Positive scheduled | Pairs | Coverage % | Next late given incoming late % | Mean change, min |
|---|---:|---:|---|---:|---:|---:|---:|
| baseline | 1 | 240 | false | 2,696,276 | 96.48 | 72.51 | 8.58 |
| baseline | 1 | 240 | true | 2,663,743 | 95.31 | 72.20 | 7.04 |
| baseline | 1 | 480 | false | 2,749,528 | 98.38 | 72.23 | 9.11 |
| baseline | 1 | 480 | true | 2,716,820 | 97.21 | 71.92 | 7.58 |
| baseline | 1 | 1440 | false | 2,794,607 | 100.00 | 72.17 | 10.21 |
| baseline | 1 | 1440 | true | 2,761,562 | 98.81 | 71.85 | 8.61 |
| baseline | 1 | none | false | 2,794,704 | 100.00 | 72.17 | 10.25 |
| baseline | 1 | none | true | 2,761,659 | 98.82 | 71.86 | 8.65 |
| baseline | 15 | 240 | false | 2,696,021 | 96.47 | 72.52 | 8.58 |
| baseline | 15 | 240 | true | 2,663,489 | 95.30 | 72.20 | 7.05 |
| baseline | 15 | 480 | false | 2,749,273 | 98.37 | 72.23 | 9.12 |
| baseline | 15 | 480 | true | 2,716,566 | 97.20 | 71.92 | 7.59 |
| baseline | 15 | 1440 | false | 2,794,352 | 99.99 | 72.17 | 10.21 |
| baseline | 15 | 1440 | true | 2,761,308 | 98.81 | 71.86 | 8.61 |
| baseline | 15 | none | false | 2,794,449 | 99.99 | 72.17 | 10.26 |
| baseline | 15 | none | true | 2,761,405 | 98.81 | 71.86 | 8.66 |
| baseline | 30 | 240 | false | 2,625,227 | 93.94 | 72.67 | 9.09 |
| baseline | 30 | 240 | true | 2,593,773 | 92.81 | 72.35 | 7.57 |
| baseline | 30 | 480 | false | 2,678,479 | 95.84 | 72.37 | 9.63 |
| baseline | 30 | 480 | true | 2,646,850 | 94.71 | 72.05 | 8.11 |
| baseline | 30 | 1440 | false | 2,723,558 | 97.45 | 72.30 | 10.74 |
| baseline | 30 | 1440 | true | 2,691,592 | 96.31 | 71.98 | 9.15 |
| baseline | 30 | none | false | 2,723,655 | 97.46 | 72.30 | 10.79 |
| baseline | 30 | none | true | 2,691,689 | 96.31 | 71.98 | 9.20 |
| baseline | 45 | 240 | false | 2,188,521 | 78.31 | 72.95 | 11.49 |
| baseline | 45 | 240 | true | 2,164,359 | 77.45 | 72.61 | 10.02 |
| baseline | 45 | 480 | false | 2,241,773 | 80.22 | 72.53 | 12.07 |
| baseline | 45 | 480 | true | 2,217,436 | 79.34 | 72.18 | 10.61 |
| baseline | 45 | 1440 | false | 2,286,852 | 81.83 | 72.43 | 13.35 |
| baseline | 45 | 1440 | true | 2,262,178 | 80.95 | 72.08 | 11.80 |
| baseline | 45 | none | false | 2,286,949 | 81.83 | 72.44 | 13.41 |
| baseline | 45 | none | true | 2,262,275 | 80.95 | 72.09 | 11.86 |
| cross_date_guarded | 1 | 240 | false | 2,755,452 | 75.61 | 71.85 | 7.52 |
| cross_date_guarded | 1 | 240 | true | 2,722,418 | 74.70 | 71.54 | 5.88 |
| cross_date_guarded | 1 | 480 | false | 3,052,161 | 83.75 | 65.60 | 5.62 |
| cross_date_guarded | 1 | 480 | true | 3,018,935 | 82.84 | 65.26 | 4.09 |
| cross_date_guarded | 1 | 1440 | false | 3,579,683 | 98.23 | 60.60 | 5.53 |
| cross_date_guarded | 1 | 1440 | true | 3,546,118 | 97.31 | 60.27 | 4.14 |
| cross_date_guarded | 1 | none | false | 3,644,327 | 100.00 | 60.31 | 5.59 |
| cross_date_guarded | 1 | none | true | 3,610,762 | 99.08 | 59.98 | 4.22 |
| cross_date_guarded | 15 | 240 | false | 2,755,195 | 75.60 | 71.85 | 7.53 |
| cross_date_guarded | 15 | 240 | true | 2,722,162 | 74.70 | 71.54 | 5.89 |
| cross_date_guarded | 15 | 480 | false | 3,051,904 | 83.74 | 65.60 | 5.62 |
| cross_date_guarded | 15 | 480 | true | 3,018,679 | 82.83 | 65.26 | 4.09 |
| cross_date_guarded | 15 | 1440 | false | 3,579,426 | 98.22 | 60.60 | 5.53 |
| cross_date_guarded | 15 | 1440 | true | 3,545,862 | 97.30 | 60.27 | 4.14 |
| cross_date_guarded | 15 | none | false | 3,644,070 | 99.99 | 60.31 | 5.59 |
| cross_date_guarded | 15 | none | true | 3,610,506 | 99.07 | 59.98 | 4.22 |
| cross_date_guarded | 30 | 240 | false | 2,684,019 | 73.65 | 71.95 | 8.08 |
| cross_date_guarded | 30 | 240 | true | 2,652,071 | 72.77 | 71.63 | 6.45 |
| cross_date_guarded | 30 | 480 | false | 2,980,728 | 81.79 | 65.35 | 6.07 |
| cross_date_guarded | 30 | 480 | true | 2,948,588 | 80.91 | 65.01 | 4.55 |
| cross_date_guarded | 30 | 1440 | false | 3,508,250 | 96.27 | 60.18 | 5.92 |
| cross_date_guarded | 30 | 1440 | true | 3,475,771 | 95.37 | 59.84 | 4.54 |
| cross_date_guarded | 30 | none | false | 3,572,894 | 98.04 | 59.88 | 5.97 |
| cross_date_guarded | 30 | none | true | 3,540,415 | 97.15 | 59.55 | 4.62 |
| cross_date_guarded | 45 | 240 | false | 2,246,227 | 61.64 | 71.93 | 10.40 |
| cross_date_guarded | 45 | 240 | true | 2,221,622 | 60.96 | 71.58 | 8.83 |
| cross_date_guarded | 45 | 480 | false | 2,542,936 | 69.78 | 63.31 | 7.78 |
| cross_date_guarded | 45 | 480 | true | 2,518,139 | 69.10 | 62.94 | 6.33 |
| cross_date_guarded | 45 | 1440 | false | 3,070,458 | 84.25 | 57.28 | 7.31 |
| cross_date_guarded | 45 | 1440 | true | 3,045,322 | 83.56 | 56.92 | 6.00 |
| cross_date_guarded | 45 | none | false | 3,135,102 | 86.03 | 56.99 | 7.34 |
| cross_date_guarded | 45 | none | true | 3,109,966 | 85.34 | 56.64 | 6.06 |

The [sample composition comparison](SAMPLE_COMPOSITION.md) now reports category retention and share changes for all 64 scenarios.
