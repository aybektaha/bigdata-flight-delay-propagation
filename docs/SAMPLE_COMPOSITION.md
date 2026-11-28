# Sample composition across ground-time screens

We compared airport, operating-carrier, source-month and incoming-delay profiles for all 64 scenarios in the [gap sensitivity check](GAP_SENSITIVITY.md). This helps us see which pairs each screen keeps. It does not identify a final turnaround threshold or explain the differences causally.

## Run it

```bash
.venv/bin/python -m src.sample_composition \
  --pair-dir data/processed/2022_pairs_v1 \
  --review-dir data/processed/2022_pair_review_v1 \
  --sensitivity-dir data/processed/2022_gap_sensitivity_v1 \
  --output-dir data/processed/2022_composition_v1

.venv/bin/python -m unittest discover -s tests -q
```

The output directory must be new. `report.json` stores every category in every scenario, input and code hashes, definitions, count checks, and limitations. Generated data stays local under `data/`. Source and earlier result files are unchanged.

[`src/sample_composition.py`](../src/sample_composition.py) verifies input hashes and report provenance, checks unique source IDs and matching pair decisions, then builds four category rows per candidate. `profile()` counts reference and selected pairs for each category and calculates their shares and retention. It also reconciles four counts against the earlier sensitivity report for each dimension and scenario.

## Definitions and denominators

- **Airport:** incoming `Dest`, the shared airport in an accepted pair.
- **Carrier:** incoming `Operating_Airline`. We keep source codes; this is not a marketing-carrier grouping or a claim that both endpoints have the same operator.
- **Month:** incoming `FlightDate` month, not actual UTC arrival month or the next flight's date.
- **Incoming delay:** signed `ArrDelay`, grouped as <=0, 1–15, 16–30, 31–60, 61–120 and >120 minutes. These positive bins describe the integer-minute values in this input; the code uses successive inclusive upper bounds. Missing categories are retained as `[missing]`.

The reference for each scenario is **all linked pairs under that same policy before either screen**. It is not the full raw flight population. A baseline reference and a guarded cross-date reference are different populations.

```text
Reference share = category reference pairs / all policy reference pairs
Selected share  = category selected pairs / all selected pairs
Retention       = category selected pairs / category reference pairs
Share change    = selected share - reference share (percentage points)
```

Categories with zero selected pairs remain in the output. The report also stores incoming-late and next-late counts and their conditional percentage for each category. Late means signed delay >0. A category without late incoming pairs has a null conditional percentage, not zero. Counts refer to pairs, not unique aircraft or flights.

We summarize each marginal distribution with half the sum of absolute share changes, expressed in percentage points (`total_variation_pp`). Zero means unchanged shares. This describes composition, not operational quality or statistical significance. Do not add the four dimension summaries: they describe overlapping pairs.

## Focus example: guarded cross-date, 30–480 minutes

This example requires a positive scheduled gap and retains 2,948,588 of 3,644,327 reference pairs (80.91%). It is a comparison scenario, not our chosen final sample. Tables below are generated from the saved report. Airport and carrier rows show the six largest absolute share changes; month and delay tables show every category.

### Airport

| Category | Reference pairs | Selected pairs | Reference share % | Selected share % | Change, pp | Retention % |
|---|---:|---:|---:|---:|---:|---:|
| DEN | 144,099 | 128,901 | 3.95 | 4.37 | +0.42 | 89.45 |
| CLT | 109,799 | 97,317 | 3.01 | 3.30 | +0.29 | 88.63 |
| LAS | 90,355 | 80,138 | 2.48 | 2.72 | +0.24 | 88.69 |
| ATL | 169,038 | 142,946 | 4.64 | 4.85 | +0.21 | 84.56 |
| MIA | 56,485 | 39,791 | 1.55 | 1.35 | -0.20 | 70.45 |
| ORD | 153,271 | 129,436 | 4.21 | 4.39 | +0.18 | 84.45 |

### Carrier

| Category | Reference pairs | Selected pairs | Reference share % | Selected share % | Change, pp | Retention % |
|---|---:|---:|---:|---:|---:|---:|
| WN | 654,500 | 587,412 | 17.96 | 19.92 | +1.96 | 89.75 |
| AA | 420,575 | 320,078 | 11.54 | 10.86 | -0.69 | 76.10 |
| UA | 329,000 | 249,454 | 9.03 | 8.46 | -0.57 | 75.82 |
| DL | 471,846 | 389,298 | 12.95 | 13.20 | +0.26 | 82.51 |
| F9 | 80,745 | 71,779 | 2.22 | 2.43 | +0.22 | 88.90 |
| HA | 41,456 | 27,378 | 1.14 | 0.93 | -0.21 | 66.04 |

### Month

| Category | Reference pairs | Selected pairs | Reference share % | Selected share % | Change, pp | Retention % |
|---|---:|---:|---:|---:|---:|---:|
| 2022-01 | 467,126 | 363,706 | 12.82 | 12.33 | -0.48 | 77.86 |
| 2022-02 | 454,300 | 359,822 | 12.47 | 12.20 | -0.26 | 79.20 |
| 2022-03 | 549,317 | 443,708 | 15.07 | 15.05 | -0.03 | 80.77 |
| 2022-04 | 529,986 | 428,565 | 14.54 | 14.53 | -0.01 | 80.86 |
| 2022-05 | 552,054 | 450,003 | 15.15 | 15.26 | +0.11 | 81.51 |
| 2022-06 | 531,624 | 439,620 | 14.59 | 14.91 | +0.32 | 82.69 |
| 2022-07 | 559,920 | 463,164 | 15.36 | 15.71 | +0.34 | 82.72 |

### Incoming Delay

| Category | Reference pairs | Selected pairs | Reference share % | Selected share % | Change, pp | Retention % |
|---|---:|---:|---:|---:|---:|---:|
| 01: early_or_on_time | 2,303,340 | 1,902,765 | 63.20 | 64.53 | +1.33 | 82.61 |
| 02: 1-15 | 615,328 | 489,787 | 16.88 | 16.61 | -0.27 | 79.60 |
| 03: 16-30 | 261,920 | 203,091 | 7.19 | 6.89 | -0.30 | 77.54 |
| 04: 31-60 | 226,113 | 173,633 | 6.20 | 5.89 | -0.32 | 76.79 |
| 05: 61-120 | 150,536 | 114,370 | 4.13 | 3.88 | -0.25 | 75.98 |
| 06: over_120 | 87,090 | 64,942 | 2.39 | 2.20 | -0.19 | 74.57 |

WN's share rises from 17.96% to 19.92%, while AA's falls from 11.54% to 10.86%. DEN retains 89.45% of its reference pairs, compared with 70.45% at MIA. These are selection differences, not carrier or airport performance rankings.

Early/on-time incoming pairs retain 82.61%, compared with 74.57% for incoming delays over 120 minutes. January retains 77.86%, while July retains 82.72%. The screen changes several parts of the sample at once.

## Comparing upper limits

Here the policy is guarded cross-date, the lower bound is 30 minutes, and scheduled gaps must be positive. Bounds are inclusive. The table shows distribution shifts relative to the same unscreened policy reference.

| Upper bound, min | Airport shift, pp | Carrier shift, pp | Month shift, pp | Incoming-delay shift, pp |
|---:|---:|---:|---:|---:|
| 240 | 4.805 | 2.483 | 0.695 | 3.050 |
| 480 | 3.203 | 2.679 | 0.779 | 1.328 |
| 1440 | 1.096 | 1.135 | 0.171 | 0.886 |
| none | 0.886 | 1.165 | 0.083 | 0.781 |

The airport shift falls from 4.805 to 1.096 percentage points when the upper bound expands from 240 to 1,440 minutes. Carrier shift is not monotonic: it rises from 2.483 to 2.679 between 240 and 480 minutes. A larger retained sample does not guarantee that every marginal distribution moves closer to the reference at every step.

These profiles do not establish how much of the earlier next-late percentage difference is explained by composition. Airport, carrier, month and incoming delay are related; separate marginal tables do not jointly adjust for them. Actual gap also equals scheduled gap plus delay change, so filtering it directly selects on the outcome. The clean-record linking policies already select the population before this analysis begins.

## Checks and next step

All 32 tests passed. Three new tests cover category boundaries, missing and zero-retained groups, empty selections, hand-calculated share distance, and failure on inconsistent reference counts. In the full run, 1,024 group count reconciliations passed: 64 scenarios × four dimensions × four counts (reference, selected, incoming-late, incoming-and-next-late). Copied decision fields had zero mismatches and input IDs were unique. These checks are not independent verification of aircraft movements.

For the interim report, we can now describe both the change in delay summaries and the change in selected sample composition. We should retain several sensitivity scenarios rather than present one as a validated threshold. Next, examine scheduled-ground-time groups and incoming-delay strata explicitly, with coverage and denominators shown. Any standardization or buffer simulation will require a separate method and assumptions; neither was performed here.

## All scenario distribution shifts

Each row uses its own policy's unscreened reference. Full category counts and conditional delay rates are in `report.json`.

| Policy | Min | Max | Positive scheduled | Airport pp | Carrier pp | Month pp | Incoming-delay pp |
|---|---:|---:|---|---:|---:|---:|---:|
| baseline | 1 | 240 | false | 1.174 | 0.775 | 0.058 | 0.190 |
| baseline | 1 | 240 | true | 1.435 | 0.907 | 0.062 | 0.209 |
| baseline | 1 | 480 | false | 0.694 | 0.554 | 0.021 | 0.116 |
| baseline | 1 | 480 | true | 0.934 | 0.703 | 0.039 | 0.133 |
| baseline | 1 | 1440 | false | 0.002 | 0.002 | 0.000 | 0.000 |
| baseline | 1 | 1440 | true | 0.315 | 0.216 | 0.039 | 0.023 |
| baseline | 1 | none | false | 0.000 | 0.000 | 0.000 | 0.000 |
| baseline | 1 | none | true | 0.316 | 0.214 | 0.039 | 0.024 |
| baseline | 15 | 240 | false | 1.171 | 0.772 | 0.059 | 0.186 |
| baseline | 15 | 240 | true | 1.431 | 0.904 | 0.063 | 0.204 |
| baseline | 15 | 480 | false | 0.693 | 0.551 | 0.021 | 0.111 |
| baseline | 15 | 480 | true | 0.931 | 0.700 | 0.039 | 0.128 |
| baseline | 15 | 1440 | false | 0.008 | 0.006 | 0.001 | 0.006 |
| baseline | 15 | 1440 | true | 0.313 | 0.218 | 0.038 | 0.021 |
| baseline | 15 | none | false | 0.007 | 0.006 | 0.001 | 0.006 |
| baseline | 15 | none | true | 0.314 | 0.216 | 0.038 | 0.021 |
| baseline | 30 | 240 | false | 1.444 | 1.454 | 0.217 | 0.997 |
| baseline | 30 | 240 | true | 1.459 | 1.502 | 0.188 | 0.986 |
| baseline | 30 | 480 | false | 1.374 | 1.300 | 0.168 | 1.023 |
| baseline | 30 | 480 | true | 1.294 | 1.318 | 0.138 | 1.014 |
| baseline | 30 | 1440 | false | 1.355 | 1.497 | 0.155 | 1.117 |
| baseline | 30 | 1440 | true | 1.211 | 1.470 | 0.125 | 1.111 |
| baseline | 30 | none | false | 1.354 | 1.496 | 0.155 | 1.116 |
| baseline | 30 | none | true | 1.211 | 1.470 | 0.125 | 1.111 |
| baseline | 45 | 240 | false | 6.503 | 6.575 | 0.277 | 5.617 |
| baseline | 45 | 240 | true | 6.321 | 6.396 | 0.275 | 5.664 |
| baseline | 45 | 480 | false | 6.770 | 6.615 | 0.262 | 5.538 |
| baseline | 45 | 480 | true | 6.593 | 6.452 | 0.259 | 5.585 |
| baseline | 45 | 1440 | false | 7.182 | 7.098 | 0.249 | 5.560 |
| baseline | 45 | 1440 | true | 7.011 | 6.941 | 0.246 | 5.611 |
| baseline | 45 | none | false | 7.182 | 7.099 | 0.248 | 5.560 |
| baseline | 45 | none | true | 7.010 | 6.942 | 0.246 | 5.610 |
| cross_date_guarded | 1 | 240 | false | 4.126 | 2.809 | 0.598 | 1.936 |
| cross_date_guarded | 1 | 240 | true | 4.026 | 2.937 | 0.561 | 1.905 |
| cross_date_guarded | 1 | 480 | false | 2.682 | 2.362 | 0.693 | 0.390 |
| cross_date_guarded | 1 | 480 | true | 2.609 | 2.485 | 0.667 | 0.363 |
| cross_date_guarded | 1 | 1440 | false | 0.616 | 0.420 | 0.089 | 0.089 |
| cross_date_guarded | 1 | 1440 | true | 0.772 | 0.542 | 0.060 | 0.065 |
| cross_date_guarded | 1 | none | false | 0.000 | 0.000 | 0.000 | 0.000 |
| cross_date_guarded | 1 | none | true | 0.263 | 0.157 | 0.035 | 0.038 |
| cross_date_guarded | 15 | 240 | false | 4.127 | 2.806 | 0.599 | 1.941 |
| cross_date_guarded | 15 | 240 | true | 4.027 | 2.934 | 0.562 | 1.911 |
| cross_date_guarded | 15 | 480 | false | 2.682 | 2.360 | 0.694 | 0.395 |
| cross_date_guarded | 15 | 480 | true | 2.609 | 2.483 | 0.668 | 0.368 |
| cross_date_guarded | 15 | 1440 | false | 0.614 | 0.418 | 0.090 | 0.093 |
| cross_date_guarded | 15 | 1440 | true | 0.770 | 0.541 | 0.061 | 0.069 |
| cross_date_guarded | 15 | none | false | 0.006 | 0.005 | 0.001 | 0.004 |
| cross_date_guarded | 15 | none | true | 0.261 | 0.159 | 0.034 | 0.034 |
| cross_date_guarded | 30 | 240 | false | 4.903 | 2.372 | 0.736 | 3.065 |
| cross_date_guarded | 30 | 240 | true | 4.805 | 2.483 | 0.695 | 3.050 |
| cross_date_guarded | 30 | 480 | false | 3.303 | 2.529 | 0.808 | 1.359 |
| cross_date_guarded | 30 | 480 | true | 3.203 | 2.679 | 0.779 | 1.328 |
| cross_date_guarded | 30 | 1440 | false | 1.141 | 1.131 | 0.198 | 0.914 |
| cross_date_guarded | 30 | 1440 | true | 1.096 | 1.135 | 0.171 | 0.886 |
| cross_date_guarded | 30 | none | false | 0.993 | 1.174 | 0.110 | 0.810 |
| cross_date_guarded | 30 | none | true | 0.886 | 1.165 | 0.083 | 0.781 |
| cross_date_guarded | 45 | 240 | false | 9.397 | 5.459 | 0.659 | 7.530 |
| cross_date_guarded | 45 | 240 | true | 9.229 | 5.399 | 0.620 | 7.572 |
| cross_date_guarded | 45 | 480 | false | 7.079 | 5.689 | 0.821 | 5.009 |
| cross_date_guarded | 45 | 480 | true | 6.917 | 5.604 | 0.789 | 5.023 |
| cross_date_guarded | 45 | 1440 | false | 4.604 | 5.441 | 0.205 | 3.874 |
| cross_date_guarded | 45 | 1440 | true | 4.438 | 5.332 | 0.202 | 3.878 |
| cross_date_guarded | 45 | none | false | 4.915 | 5.640 | 0.179 | 3.694 |
| cross_date_guarded | 45 | none | true | 4.752 | 5.526 | 0.195 | 3.697 |
