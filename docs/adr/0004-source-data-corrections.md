# 0004: Correct source data only with evidence

Status: accepted

## Context

The 2019 and 2020 reports contain figures that don't reconcile: subtotals that differ from the
sum of their parts, a 2019 population column printed in the wrong order for 8 units, and 2020
unit populations that add up to more than the state total. Silently "fixing" numbers in
official statistics would make the data untrustworthy; ignoring the problems would make the
validation useless.

## Decision

- `validate.py` checks every year (hierarchy sums, units against the state total, Table 1.4
  against Table 1.7, rate against population) and stops on any mismatch it can't explain.
- A mismatch that exists in the published report itself goes into
  `etl/mappings/known_source_issues.yaml` with the evidence. It then shows as a warning and the
  published figure is kept.
- A figure is only corrected when the report itself proves the right value. For 2019, the
  populations implied by each unit's published crime rate are exactly the 8 printed populations
  in a different order, so the printed column is wrong and the rates are right. The correction,
  the printed value and the reasoning are in `etl/mappings/population_corrections.yaml`.
- The semantic layer tells the model about these issues so answers about 2019-2020 carry a
  caveat.

## Consequences

- 2021-2023 reconcile exactly; 2019 and 2020 pass with documented warnings.
- Anyone can trace a number back to the page it came from and see every change made to it.
