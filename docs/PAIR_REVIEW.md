# Pair review and cross-date comparison

We compared the same-source-date baseline with a policy that allows different source dates. This is a sensitivity check on the January–July 2022 file, not a final set of verified aircraft rotations. The baseline files remain unchanged.

## What changed

[`src/pair_review.py`](../src/pair_review.py) reads the prepared flights and existing candidates. It keeps the same next-flight order. It removes the same-date restriction but blocks a pair if any known-tail excluded or flagged record falls within the inclusive source-date interval between its endpoints. The interval uses the earlier and later date even when their order differs from actual departure order.

The primary rejection order is: no next flight, blocked endpoint day, blocked date interval, tied departure, flight overlap, airport mismatch, nonpositive actual gap. Remaining candidates receive `alternative_status = 'linked'`. The interval guard is conservative; source dates are not actual event dates, so it cannot catch every delayed record spilling into another day.

`build_review()` applies these rules. `summarize()` compares three groups: baseline, all guarded cross-date links, and newly added links only. `run()` checks input hashes and preserves the baseline count before writing outputs. We have not set a minimum or maximum ground-time requirement. Duration bins are review categories.

## Run and check

First complete the [baseline run and validation](FLIGHT_LINKING.md). Then run:

```bash
.venv/bin/python -m src.pair_review \
  --input-dir data/processed/2022_timestamps_v1 \
  --pair-dir data/processed/2022_pairs_v1 \
  --output-dir data/processed/2022_pair_review_v1

.venv/bin/python -m src.validate_pair_review \
  --input-dir data/processed/2022_timestamps_v1 \
  --pair-dir data/processed/2022_pairs_v1 \
  --review-dir data/processed/2022_pair_review_v1 \
  > data/processed/2022_pair_review_v1/validation.json

.venv/bin/python -m unittest discover -s tests -v
```

Use a new output directory for another review run. The validator prints JSON; the redirection above replaces `validation.json` if it exists. A failed command is not a successful validation.

The output `decisions.parquet` contains both source row IDs, baseline status, interval flag, and alternative status. Join it to the baseline candidates using `source_row_number` to recover timestamps, routes, and delays. For this policy, filter `alternative_status = 'linked'`. The baseline's `scheduled_gap_candidate` still describes the baseline: for the alternative, calculate eligibility as `alternative_status = 'linked' AND scheduled_ground_minutes > 0`. This remains only a first screen, not a minimum-turnaround model.

`report.json` stores input, input-report, output and review-code hashes, environment versions, status transitions, gap bins, airport counts, and source-linked examples. Airport lists rank the ten largest counts of short gaps in each group; they are not rankings of error rates. Example categories are exclusive: short gaps take precedence, then long gaps, then nonpositive scheduled gaps. The summary counts are separate and can overlap.

The validator checks saved hashes and provenance, row coverage, copied IDs and baseline statuses, accepted-pair flags, and interval flags using a separate join to prepared flights. It also checks reported status transitions and lists the three shortest and longest accepted intervals. These are implementation checks, not independent movement records. Generated files remain under `data/`, outside Git; teammates reproduce them from the same input files and code.

## Measured results

| Measurement | Baseline | Guarded cross-date | Added only |
|---|---:|---:|---:|
| Linked candidates | 2,794,704 | 3,644,327 | 849,623 |
| Median actual gap, minutes | 63 | 74 | 556 |
| Actual gap under 30 minutes | 71,049 | 71,433 | 384 |
| Actual gap at least 1,440 minutes | 98 | 64,713 | 64,615 |
| Nonpositive scheduled gap | 33,045 | 33,565 | 520 |
| Median incoming arrival delay, minutes | -6 | -6 | -2 |
| Median next departure delay, minutes | -1 | -2 | -3 |

No baseline links were lost. Of the 879,183 candidates previously rejected first for different source dates, 849,623 now pass, 3,363 encounter a blocked date interval, 26,172 fail airport continuity, and 25 touch flight overlaps. These are primary outcomes after applying the stated order, not independent issue counts.

| Actual gap, minutes | Baseline | Added only |
|---|---:|---:|
| 1–5 | 10 | 0 |
| 6–14 | 245 | 2 |
| 15–29 | 70,794 | 382 |
| 30–59 | 1,152,826 | 4,553 |
| 60–119 | 1,257,239 | 29,519 |
| 120–240 | 215,162 | 24,720 |
| 241–479 | 53,119 | 241,759 |
| 480–1,439 | 45,211 | 484,073 |
| 1,440+ | 98 | 64,615 |

There were 3,944,622 unique decision rows. Validation found zero copied-field, accepted-condition, or interval-flag errors. All 26 tests passed at this stage, including date-order reversal, an excluded intervening day, a different aircraft's bad day, route continuity, and duration-bin boundaries.

## Examples and interpretation

The following source row IDs refer to the unchanged prepared table:

- **1,602,506 → 1,566,488, N7877H:** ATL–MCO followed by MCO–MDW. Actual arrival is July 4 at 01:48 UTC and next departure is 01:49 UTC. Actual gap is 1 minute; scheduled gap is 80 minutes. Both source dates are July 3. Passing timestamp arithmetic does not verify this as a feasible turnaround.
- **3,391,804 → 2,361,748, N932EV:** MOT–DEN followed by DEN–BIS. Actual arrival is January 29 at 13:27 UTC and next departure is June 10 at 20:54 UTC. The gap is 190,527 minutes, about 132 days. These are consecutive usable observations in this file, not proof that the aircraft stayed at DEN throughout the interval.
- The [baseline JFK/LAX example](FLIGHT_LINKING.md) still has a 46-minute actual gap and a -214-minute scheduled gap. We cannot treat that scheduled interval as spare buffer or infer a tail swap from it alone.

The new links mainly add longer intervals. Unknown-tail records, unreported flights and operational changes remain unresolved. Both policies exclude known problematic aircraft/date groups, so both can select a less disrupted sample. Differences in delay medians are descriptive and do not show a causal effect.

Next we should define separate analysis eligibility flags and compare results across several stated ground-time limits. Keep all candidates and report how each screen changes coverage. We also need a defensible minimum-turnaround method before calling scheduled time a buffer. This comparison does not settle those choices, and it does not replace the remaining multi-year data, Spark, or benchmark work.

The first [ground-time sensitivity check](GAP_SENSITIVITY.md) now compares 64 scenarios without changing these candidates. Final analysis eligibility remains open.
