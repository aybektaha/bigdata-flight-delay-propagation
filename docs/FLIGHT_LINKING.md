# First flight-linking baseline

We now have a first set of aircraft flight pairs from the prepared 2022 table. This version accepts links only within the same source `FlightDate`, when that aircraft/date group has no known excluded or timestamp-flagged records.

We chose this starting rule because dropping failed flights before linking could connect records across a missing leg. Blocking a whole affected group loses usable pairs too, but makes the policy easier to inspect. It is not our final treatment of disrupted operations.

## Run it

Complete and validate the [timestamp preparation](FULL_DATA_TIMESTAMPS.md), then run:

```bash
.venv/bin/python -m src.sequence \
  --input-dir data/processed/2022_timestamps_v1 \
  --output-dir data/processed/2022_pairs_v1
```

The input hash must match its timestamp report. The output directory must be new. The command writes:

- `candidates.parquet`: one row per timestamp-consistent flight with a known tail, including rejected candidates and the last observed flight for each tail.
- `report.json`: policy name, input/report/output hashes, code hash, environment, counts, examples, and limitations.

A directory without the completed report is not a successful run. Both files stay under `data/`, outside Git. Source tables are unchanged.

## Code and rules

In [`src/sequence.py`](../src/sequence.py), `build_candidates()` creates the ordered candidate table, `summarize()` counts outcomes and duration bands, and `run()` verifies the input and writes results. DuckDB uses a 1 GB memory limit and a temporary spill directory. This is a local implementation, not Spark.

The steps are:

1. Group all known-tail records by `Tail_Number` and source `FlightDate`. Block a group if any record is not `consistent_candidate`, including cancelled/diverted flights.
2. Order **all** timestamp-consistent records with tails by actual UTC departure within each tail. Source row numbers break ties for reproducible output, but tied departure candidates are rejected.
3. Use `lead()` to find the next record before filtering dates or routes. We do not skip a usable flight just to find a match.
4. Reject candidates touching a blocked group or crossing source dates.
5. Check departure ties, actual flight overlaps, airport continuity, and positive actual ground time.

The overlap check also catches an earlier flight whose arrival extends past a later departure. That third flight can make a pair questionable even when the pair itself has a positive gap.

`FlightDate` is not the UTC event date. A pair can cross UTC midnight and still pass the same-source-date rule. Different source dates are outside this baseline.

## Pair statuses

The first matching rule assigns one primary status:

| Status | Meaning |
|---|---|
| `no_next_flight` | Last observed usable record for that tail in this input. |
| `blocked_tail_day` | An endpoint's aircraft/date group contains an excluded or flagged record. |
| `different_source_date` | The source flight dates differ. |
| `tied_departure` | An endpoint shares its actual departure instant with another flight of the same tail. |
| `overlapping_flights` | An endpoint overlaps another observed actual flight of that tail. |
| `airport_mismatch` | The first destination does not match the next origin. |
| `nonpositive_ground_time` | Actual ground time is zero or negative. |
| `linked` | The candidate passes this baseline's rules. |

Separate flag columns record overlapping issues. Do not add flag counts to the primary status counts. `linked` means a plausible pair under this policy, not an independently verified rotation. Airport/carrier minimum turnaround times have not been estimated.

## Output fields

The table keeps both source row IDs, the tail, source dates, routes, operating airlines, delays, and UTC timestamps for both endpoints. The added measurements are:

```text
actual_ground_minutes    = next actual departure - previous actual arrival
scheduled_ground_minutes = next scheduled departure - previous scheduled arrival
delay_change_minutes     = next DepDelay - previous ArrDelay
```

Timestamp differences are in minutes. Rejected candidates also have measurements, so filter `pair_status = 'linked'` before treating them as accepted pairs.

`scheduled_gap_candidate` requires a linked pair and a strictly positive scheduled gap. It is only a first screen. A positive interval does not prove a planned aircraft assignment or measure spare buffer above minimum turnaround time.

We retain short positive actual gaps rather than apply an unsupported 30-minute cutoff. Duration bands are up to 240 minutes, over 240 but under 480, and at least 480. The last band does not automatically mean an overnight rest.

## Results on the 2022 file

There are 997,533 known-tail aircraft/source-date groups. Of these, 929,827 contain no excluded or timestamp-flagged records and hold 3,735,679 flights. Groups with a problem hold 315,844 records. Another 26,795 rows have no tail number and cannot be assigned to these groups.

The candidate table has one row per usable timestamp record:

| Primary outcome | Rows |
|---|---:|
| `linked` | 2,794,704 |
| `blocked_tail_day` | 254,734 |
| `different_source_date` | 879,183 |
| `airport_mismatch` | 10,063 |
| `overlapping_flights` | 45 |
| `no_next_flight` | 5,893 |
| **Total** | **3,944,622** |

No row had `tied_departure` or `nonpositive_ground_time` as its primary status. Independent flags among rows with a next flight counted 254,734 blocked-day contacts, 985,742 source-date boundaries, 85 overlap contacts, 55,106 airport mismatches, and zero departure ties. Status priority explains the differences.

Among linked pairs:

| Measurement | Result |
|---|---:|
| Positive scheduled gap | 2,761,659 |
| Zero or negative scheduled gap | 33,045 |
| Actual gap under 30 minutes | 71,049 |
| Minimum / median / maximum actual gap | 1 / 63 / 3,013 minutes |
| Actual gap up to 240 minutes | 2,696,276 |
| Actual gap over 240 and under 480 minutes | 53,119 |
| Actual gap at least 480 minutes | 45,309 |

A follow-up count found 98 linked pairs with actual gaps of at least 1,440 minutes. These long gaps, and the one-minute minimum, need review before calling the sample operationally feasible. Same source dates do not imply that actual events happened within one calendar day.

The earlier N102NN JFK/LAX example is linked: actual gap 46 minutes, scheduled gap -214 minutes, delay change +260 minutes. It fails the positive-scheduled-gap screen. Actual links and scheduled-buffer eligibility must stay separate.

## Validate it

```bash
.venv/bin/python -m src.validate_sequence \
  --input-dir data/processed/2022_timestamps_v1 \
  --pair-dir data/processed/2022_pairs_v1

.venv/bin/python -m unittest discover -s tests -v
```

[`src/validate_sequence.py`](../src/validate_sequence.py) checks hashes, anchor coverage and uniqueness, the next-record relation, copied source fields, gap/delay arithmetic, basic acceptance rules, and status counts. It passed on all 3,944,622 candidate rows with zero adjacency, lineage/arithmetic, or checked acceptance-rule errors. This verifies implementation consistency, not real-world aircraft movement.

All 22 tests passed at the baseline stage. New cases cover short turns, cancelled/flagged intervening records, a different source date between same-date records, route breaks, departure ties, overlaps, zero ground time, negative scheduled gaps, separate tails, UTC-midnight crossing, saved output validation, and output tampering.

## Limits and next work

Blocking disrupted aircraft/date groups selects a less disrupted sample. We should not generalize its delay statistics to all flights.

Unknown-tail records cannot be assigned to an aircraft, and unreported flights remain invisible. A problematic flight from another source date could be delayed into a clean group's actual time span. This policy does not fully solve that case or establish complete rotations.

Next we should inspect short/long gaps, airport breaks, and nonpositive scheduled gaps. Then we can compare alternative linking policies, including cross-date links, and estimate practical turnaround requirements. Keep coverage and rejection counts for each policy instead of silently replacing this baseline. Spark and multi-year processing remain later steps.

The first [cross-date comparison and gap review](PAIR_REVIEW.md) is now available. It keeps this baseline unchanged and reports added candidates separately.
