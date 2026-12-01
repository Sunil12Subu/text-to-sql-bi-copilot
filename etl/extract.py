"""Extract every number from Table 1.7 into a long CSV: one row per unit x crime head.

Usage:
    uv run python etl/extract.py            # all years
    uv run python etl/extract.py 2023

Output: data/interim/table_1_7_<year>.csv with columns
    year, s_no, unit_raw, seq, incidence, victims, rate

`seq` is the crime head's position in the table (1, 2, 3, ...). It is linked to a master
crime-head code later, using etl/mappings/crime_heads_<year>.yaml.
"""

import csv
import re
import sys
from collections import Counter
from pathlib import Path

import pdfplumber
from draft_mappings import RAW_DIR, find_table_pages

OUT_DIR = Path("data/interim")
NUMBER = re.compile(r"^(-|\d+(\.\d+)?)$")  # 12, 3.4 or "-" (not applicable)
LINE_TOLERANCE = 4  # words within 4 points vertically = same line
FOOTER_HEIGHT = 35  # bottom margin holds the printed page number


def column_positions(words: list[dict]) -> tuple[float, list[dict[str, float]]]:
    """Find the I/V/R label line. Return its y position and, per crime head on the page,
    the x centre of each of its columns. Some heads have no V column (e.g. unlawful
    assembly has no "victims"), so a head may have only I and R."""
    labels = [w for w in words if w["text"] in {"I", "V", "R"}]
    lines: dict[int, list[dict]] = {}
    for w in labels:
        lines.setdefault(round(w["top"]), []).append(w)
    row = sorted(max(lines.values(), key=len), key=lambda w: w["x0"])

    heads: list[dict[str, float]] = []
    for w in row:
        if w["text"] == "I" or not heads:
            heads.append({})
        heads[-1][w["text"]] = (w["x0"] + w["x1"]) / 2
    return row[0]["top"], heads


def group_lines(words: list[dict]) -> list[list[dict]]:
    """Group words into text lines by their vertical position."""
    lines: list[list[dict]] = []
    for w in sorted(words, key=lambda w: w["top"]):
        if lines and w["top"] - lines[-1][0]["top"] <= LINE_TOLERANCE:
            lines[-1].append(w)
        else:
            lines.append([w])
    return [sorted(line, key=lambda w: w["x0"]) for line in lines]


def rows_on_page(page: pdfplumber.page.Page) -> tuple[int, list[dict]]:
    words = page.extract_words()
    label_top, heads = column_positions(words)
    columns = [(i, letter, x) for i, h in enumerate(heads) for letter, x in h.items()]
    first_column_x = min(x for _, _, x in columns)
    # Numbers are right-aligned under labels that are centred, so they don't sit exactly
    # under their label. Each number simply goes to the nearest column label. Anything left
    # of the first column (by at least half a column gap) is the row label: S.No + unit name.
    xs = sorted(x for _, _, x in columns)
    gaps = [b - a for a, b in zip(xs, xs[1:], strict=False)]
    label_edge = first_column_x - (min(gaps) / 2 if gaps else 25)

    body = [w for w in words if label_top + 12 < w["top"] < page.height - FOOTER_HEIGHT]
    rows = []
    for line in group_lines(body):
        if is_column_number_row(line, label_top):
            continue
        label_words = [w for w in line if w["x1"] < label_edge]
        value_words = [w for w in line if w not in label_words and NUMBER.match(w["text"])]
        if not value_words:
            continue
        label = " ".join(w["text"] for w in label_words)
        m = re.match(r"^(\d+)\s*(.*)$", label)
        s_no, unit = (int(m.group(1)), m.group(2).strip()) if m else (None, label.strip())

        values: dict[tuple[int, str], str] = {}
        for w in value_words:
            centre = (w["x0"] + w["x1"]) / 2
            i, letter, _ = min(columns, key=lambda c: abs(c[2] - centre))
            values[(i, letter)] = w["text"]
        rows.append({"s_no": s_no, "unit_raw": unit, "values": values})
    return len(heads), rows


def is_column_number_row(line: list[dict], label_top: float) -> bool:
    """2019 prints plain column numbers (1 2 12 13 14) just under the I V R labels.
    That line has only whole numbers and sits right below the labels: not a data row."""
    just_below_labels = line[0]["top"] < label_top + 30
    return just_below_labels and all(w["text"].isdigit() for w in line)


def to_number(text: str | None) -> float | None:
    return None if text in (None, "-") else float(text)


def extract_year(year: int) -> Path:
    records = []
    with pdfplumber.open(RAW_DIR / f"crime_review_{year}.pdf") as pdf:
        seq_offset = 0
        for page_index in find_table_pages(pdf):
            n_heads, rows = rows_on_page(pdf.pages[page_index])
            for row in rows:
                for i in range(n_heads):
                    records.append(
                        {
                            "year": year,
                            "s_no": row["s_no"],
                            "unit_raw": row["unit_raw"],
                            "seq": seq_offset + i + 1,
                            "incidence": to_number(row["values"].get((i, "I"))),
                            "victims": to_number(row["values"].get((i, "V"))),
                            "rate": to_number(row["values"].get((i, "R"))),
                        }
                    )
            seq_offset += n_heads

    # A unit's name sometimes fails to print on a page (only its serial number shows).
    # Serial numbers are the same on every page, so fill names in from the most common one.
    names: dict[int, Counter] = {}
    for r in records:
        if r["s_no"] is not None and r["unit_raw"]:
            names.setdefault(r["s_no"], Counter())[r["unit_raw"]] += 1
    for r in records:
        if r["s_no"] is not None and r["s_no"] in names:
            r["unit_raw"] = names[r["s_no"]].most_common(1)[0][0]

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"table_1_7_{year}.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)

    units = {r["unit_raw"] for r in records}
    print(
        f"{year}: {len(records):,} values, {seq_offset} crime heads, {len(units)} rows "
        f"(units + total rows) -> {out}"
    )
    return out


if __name__ == "__main__":
    for y in [int(a) for a in sys.argv[1:]] or [2019, 2020, 2021, 2022, 2023]:
        extract_year(y)
