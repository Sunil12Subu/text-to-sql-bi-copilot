"""Extract Tables 1.4 (IPC) and 1.5 (SLL): totals and projected population per police unit.

Both tables have the same simple layout, one line per unit:
    S.No | Unit | cases (year-2) | cases (year-1) | cases (year) | % share | population | rate

Only the current year's columns are kept (earlier years are cross-checked with older reports).

Usage:
    uv run python etl/extract_unit_totals.py            # all years
    uv run python etl/extract_unit_totals.py 2023

Output: data/interim/unit_totals_<year>.csv with columns
    year, s_no, unit_raw, ipc_cases, sll_cases, population_lakhs, ipc_rate, sll_rate
"""

import csv
import re
import sys
from pathlib import Path

import pdfplumber

RAW_DIR = Path("data/raw")
OUT_DIR = Path("data/interim")

TABLES = {
    "ipc": re.compile(r"TABLE\s*1\.4\b.*?IPC Crimes", re.S),
    "sll": re.compile(r"TABLE\s*1\.5\b.*?SLL Crimes", re.S),
}
VALUE = r"(\d+(?:\.\d+)?|NA|N/C|-)"  # NA = not available, N/C = not commenced (unit is new)
# S.No (missing on the TOTAL row), unit name, then six values
ROW = re.compile(r"^\s*(\d+)?\s*([A-Za-z][A-Za-z .]*?)" + rf"\s+{VALUE}" * 6 + r"\s*$")


def number(text: str) -> float | None:
    return None if text in {"NA", "N/C", "-"} else float(text)


def find_page(pdf: pdfplumber.PDF, pattern: re.Pattern) -> str:
    """Layout text of the first page holding the table. The table sits early in the report."""
    for page in pdf.pages[:80]:
        text = page.extract_text(layout=True) or ""
        if pattern.search(text) and re.search(r"\bTOTAL\b", text):
            return text
    raise SystemExit(f"Table not found: {pattern.pattern}")


def parse_rows(text: str) -> dict[str, dict]:
    rows = {}
    for line in text.splitlines():
        m = ROW.match(line)
        if not m:
            continue
        s_no, unit, _, _, cases, _share, population, rate = m.groups()
        rows[unit.strip()] = {
            "s_no": int(s_no) if s_no else None,
            "cases": number(cases),
            "population": number(population),
            "rate": number(rate),
        }
    return rows


def extract_year(year: int) -> Path:
    with pdfplumber.open(RAW_DIR / f"crime_review_{year}.pdf") as pdf:
        ipc = parse_rows(find_page(pdf, TABLES["ipc"]))
        sll = parse_rows(find_page(pdf, TABLES["sll"]))

    if set(ipc) != set(sll):
        raise SystemExit(
            f"{year}: units differ between Table 1.4 and 1.5: {sorted(set(ipc) ^ set(sll))}"
        )
    records = []
    for unit, i in ipc.items():
        s = sll[unit]
        if i["population"] != s["population"]:
            raise SystemExit(f"{year}: population for {unit} differs between the two tables")
        records.append(
            {
                "year": year,
                "s_no": i["s_no"],
                "unit_raw": unit,
                "ipc_cases": i["cases"],
                "sll_cases": s["cases"],
                "population_lakhs": i["population"],
                "ipc_rate": i["rate"],
                "sll_rate": s["rate"],
            }
        )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"unit_totals_{year}.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    print(f"{year}: {len(records)} rows (units + total) -> {out}")
    return out


if __name__ == "__main__":
    for y in [int(a) for a in sys.argv[1:]] or [2019, 2020, 2021, 2022, 2023]:
        extract_year(y)
