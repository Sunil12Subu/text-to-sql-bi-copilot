"""Reconciliation checks for the extracted Table 1.7 data. Stops the pipeline on any failure.

Checks, for every year:
  Table 1.7 (crime heads)
  1. Mapping   - every table column is linked to exactly one master crime-head code.
  2. Hierarchy - every subtotal equals the sum of its children, for every unit and the total row.
  3. Units     - the police units add up to the report's own total row, for every crime head.
  Tables 1.4 / 1.5 (unit totals and population)
  4. Cross-check - each unit's IPC total equals its Table 1.7 grand total (two tables agree).
  5. Totals      - units add up to the TOTAL row (cases exactly; population to rounding).
  6. Rates       - cases / population matches the published rate (after documented corrections).

Usage:
    uv run python etl/validate.py            # all years
    uv run python etl/validate.py 2023
"""

import csv
import sys
from collections import defaultdict
from pathlib import Path

import yaml

MAPPINGS = Path("etl/mappings")
IGNORE = "_ignore"
INTERIM = Path("data/interim")
TOTAL_ROW_NAMES = {"TOTAL", "Total Districts"}  # the report's own state-total row


def load_master() -> dict[str, dict]:
    text = (MAPPINGS / "crime_heads.yaml").read_text(encoding="utf-8")
    return {h["code"]: h for h in yaml.safe_load(text)["crime_heads"]}


def load_values(year: int) -> tuple[dict[tuple[str, str], float], list[str]]:
    """{(unit, code): incidence} plus the list of problems found while mapping."""
    mapping = yaml.safe_load((MAPPINGS / f"crime_heads_{year}.yaml").read_text(encoding="utf-8"))
    code_by_seq = {h["seq"]: h["code"] for h in mapping["heads"]}
    problems = [f"mapping: seq {s} has no crime-head code" for s, c in code_by_seq.items() if not c]
    used = [c for c in code_by_seq.values() if c and c != IGNORE]
    problems += [f"mapping: {c} is used for more than one column"
                 for c in sorted({c for c in used if used.count(c) > 1})]

    values: dict[tuple[str, str], float] = {}
    with (INTERIM / f"table_1_7_{year}.csv").open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            code = code_by_seq.get(int(row["seq"]))
            if code and code != IGNORE and row["incidence"] != "":
                values[(row["unit_raw"], code)] = float(row["incidence"])
    return values, problems


def validate_year(year: int, master: dict[str, dict]) -> list[str]:
    values, problems = load_values(year)
    units = sorted({u for u, _ in values})
    total_row = next((u for u in units if u in TOTAL_ROW_NAMES), None)
    if total_row is None:
        return [*problems, "no state-total row found"]
    present = {c for _, c in values}

    # 2) Hierarchy: subtotal == sum of children (children missing this year count as 0)
    children = defaultdict(list)
    for code, head in master.items():
        if head["parent"]:
            children[head["parent"]].append(code)
    for parent, kids in children.items():
        # Skip if the subtotal, or ALL of its parts, are not published this year
        # (e.g. the hit-and-run split of road accidents only starts in 2021)
        if parent not in present or not any(k in present for k in kids):
            continue
        for unit in units:
            expected = values.get((unit, parent), 0)
            actual = sum(values.get((unit, k), 0) for k in kids)
            if expected != actual:
                problems.append(
                    f"hierarchy: {unit} / {parent} = {expected:g}, children sum to {actual:g}"
                )

    # 3) Units add up to the report's own total row
    for code in sorted(present):
        expected = values.get((total_row, code), 0)
        actual = sum(values.get((u, code), 0) for u in units if u != total_row)
        if expected != actual:
            problems.append(f"units: {code} total row = {expected:g}, units sum to {actual:g}")
    return problems


POPULATION_ROUNDING = 0.6   # lakhs: units' populations are rounded, so their sum can drift
RATE_POPULATION_TOLERANCE = 0.06  # lakhs: populations are printed with 1-2 decimals


def validate_unit_totals(year: int) -> list[str]:
    corrections = (yaml.safe_load((MAPPINGS / "population_corrections.yaml")
                                  .read_text(encoding="utf-8")) or {}).get(year, {})
    with (INTERIM / f"unit_totals_{year}.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    units = [r for r in rows if r["unit_raw"] not in TOTAL_ROW_NAMES]
    total = next(r for r in rows if r["unit_raw"] in TOTAL_ROW_NAMES)
    t17, _ = load_values(year)
    problems = []

    for r in units:
        # 4) Table 1.4 and Table 1.7 must agree on each unit's IPC total
        expected = t17.get((r["unit_raw"], "total_cognizable_ipc"))
        if float(r["ipc_cases"]) != expected:
            problems.append(f"cross_check: {r['unit_raw']} / total_cognizable_ipc = "
                            f"{r['ipc_cases']} in Table 1.4 but {expected} in Table 1.7")
        # 6) The published rate must match cases / population
        population = corrections.get(r["unit_raw"], {}).get("corrected",
                                                            float(r["population_lakhs"] or 0))
        for cases, rate in (("ipc_cases", "ipc_rate"), ("sll_cases", "sll_rate")):
            if population and float(r[rate] or 0):
                implied = float(r[cases]) / float(r[rate])
                if abs(implied - population) > RATE_POPULATION_TOLERANCE:
                    problems.append(f"rates: {r['unit_raw']} / {rate} = {r[rate]} implies "
                                    f"population {implied:.2f}, table says {population}")

    # 5) Units add up to the TOTAL row
    for col in ("ipc_cases", "sll_cases", "population_lakhs"):
        units_sum = sum(float(r[col] or 0) for r in units)
        allowed = POPULATION_ROUNDING if col == "population_lakhs" else 0
        if abs(units_sum - float(total[col])) > allowed:
            problems.append(
                f"unit_totals: STATE / {col} = {total[col]}, units sum to {units_sum:.2f}"
            )
    return problems


def is_known(problem: str, year: int, known: list[dict]) -> bool:
    """True if the problem matches an entry in known_source_issues.yaml."""
    check, _, detail = problem.partition(": ")
    return any(
        k["year"] == year and k["check"] == check and f"/ {k['code']} =" in detail
        for k in known
    )


if __name__ == "__main__":
    master = load_master()
    known = yaml.safe_load((MAPPINGS / "known_source_issues.yaml").read_text(encoding="utf-8"))
    failed = False
    for y in [int(a) for a in sys.argv[1:]] or [2019, 2020, 2021, 2022, 2023]:
        problems = validate_year(y, master) + validate_unit_totals(y)
        warnings = [p for p in problems if is_known(p, y, known)]
        errors = [p for p in problems if p not in warnings]
        status = "OK" if not errors else f"FAILED: {len(errors)} problem(s)"
        note = f" ({len(warnings)} known source issue(s))" if warnings else ""
        print(f"{y}: {status}{note}")
        for p in errors[:15]:
            print("   ", p)
        if len(errors) > 15:
            print(f"    ... and {len(errors) - 15} more")
        failed = failed or bool(errors)
    sys.exit(1 if failed else 0)
