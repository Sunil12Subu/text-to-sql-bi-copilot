"""Draft the crime-head mapping for Table 1.7, one YAML file per year, for human review.

Table 1.7 ("IPC Crimes, Crime Head-wise & District-wise") spreads ~140 crime heads over
~46 pages. Each crime head owns three columns, labelled I (incidence), V (victims) and
R (rate per lakh). Most years also print a column number under each label, e.g. [3] or (3).

This script finds every I/V/R trio on every page, numbers the heads in table order (seq),
and collects the header text printed above each trio, so a human only has to CONFIRM
names instead of typing ~140 of them from scratch.

Usage:
    uv run python etl/draft_mappings.py 2023          # one year
    uv run python etl/draft_mappings.py 2019 2023     # several years

Output: etl/mappings/crime_heads_<year>.draft.yaml  (rename to .yaml once reviewed)
"""

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber
import yaml

RAW_DIR = Path("data/raw")
OUT_DIR = Path("etl/mappings")
TABLE_MARKER = re.compile(r"TABLE\s*1\.7\b")
COLUMN_NUMBER = re.compile(r"^[\[(](\d+)[\])]$")  # [3] in most years, (3) in 2020


@dataclass
class Head:
    """One crime head = three consecutive numeric columns (I, V, R)."""

    page: int
    columns: list[int] | None  # printed column numbers, if the year prints them
    x_left: float
    x_right: float
    header_lines: list[str] = field(default_factory=list)


def find_table_pages(pdf: pdfplumber.PDF) -> list[int]:
    """Page indexes (0-based) of Table 1.7: the title AND a row of I V R labels.

    Checking for the I V R labels skips the table of contents, which also mentions 1.7.
    """
    pages = []
    for i, page in enumerate(pdf.pages):
        text = page.extract_text() or ""
        if TABLE_MARKER.search(text) and re.search(r"\bI\s+V\s+R\b", text):
            pages.append(i)
        elif (
            pages
        ):  # the table is one continuous block: stop at the first page after it
            break
    return pages


def group_into_phrases(words: list[dict], max_gap: float = 6.0) -> list[dict]:
    """Merge words on the same line that sit close together into phrases."""
    phrases: list[dict] = []
    for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
        last = phrases[-1] if phrases else None
        same_line = last is not None and abs(last["top"] - w["top"]) < 3
        if same_line and w["x0"] - last["x1"] <= max_gap:
            last["text"] += " " + w["text"]
            last["x1"] = w["x1"]
        else:
            phrases.append(
                {"text": w["text"], "x0": w["x0"], "x1": w["x1"], "top": w["top"]}
            )
    return phrases


def heads_on_page(page: pdfplumber.page.Page, page_number: int) -> list[Head]:
    words = page.extract_words()

    # 1) Find the line of I / V / R labels: the line with the most of them
    labels = [w for w in words if w["text"] in {"I", "V", "R"}]
    if not labels:
        return []
    lines: dict[int, list[dict]] = {}
    for w in labels:
        lines.setdefault(round(w["top"]), []).append(w)
    label_row = sorted(max(lines.values(), key=len), key=lambda w: w["x0"])
    label_row_top = label_row[0]["top"]

    # 2) Optional printed column numbers just below the labels: [3] or (3)
    numbers = [
        (int(m.group(1)), w)
        for w in words
        if (m := COLUMN_NUMBER.match(w["text"])) and 0 < w["top"] - label_row_top < 30
    ]

    def nearest_number(label: dict) -> int | None:
        centre = (label["x0"] + label["x1"]) / 2
        close = [(abs((w["x0"] + w["x1"]) / 2 - centre), n) for n, w in numbers]
        return min(close)[1] if close and min(close)[0] < 20 else None

    # 3) Every "I" starts a new crime head; its V and R follow it.
    #    (Grouping by "I" also copes with pages where a V or R label is missing in the PDF.)
    groups: list[list[dict]] = []
    for w in label_row:
        if w["text"] == "I" or not groups:
            groups.append([w])
        else:
            groups[-1].append(w)

    heads = []
    for trio in groups:
        printed = [nearest_number(w) for w in trio]
        heads.append(
            Head(
                page=page_number,
                columns=printed if len(trio) == 3 and None not in printed else None,
                x_left=trio[0]["x0"],
                x_right=trio[-1]["x1"],
            )
        )

    # 4) Header text: everything above the I/V/R line, merged into phrases
    header_words = [w for w in words if w["top"] < label_row_top - 1]
    phrases = [
        p
        for p in group_into_phrases(header_words)
        if not TABLE_MARKER.search(p["text"])
        and "Crime Head-wise" not in p["text"]
        and p["text"]
        not in {"S.", "No.", "SL", "SNo", "S.No", "Districts", "DISTRICTS"}
    ]

    # 5) Give each phrase to every head it overlaps horizontally
    for head in heads:
        margin = 15  # header text is often a little wider than the numbers below it
        for p in sorted(phrases, key=lambda p: (p["top"], p["x0"])):
            if p["x1"] >= head.x_left - margin and p["x0"] <= head.x_right + margin:
                head.header_lines.append(p["text"])
    return heads


def draft_year(year: int) -> Path:
    pdf_path = RAW_DIR / f"crime_review_{year}.pdf"
    with pdfplumber.open(pdf_path) as pdf:
        heads = [
            h for i in find_table_pages(pdf) for h in heads_on_page(pdf.pages[i], i + 1)
        ]

    entries = [
        {
            "seq": seq,  # position in the table: 1, 2, 3, ...
            "page": h.page,
            "columns": h.columns,  # printed [I, V, R] column numbers, if any
            "draft_header": " | ".join(h.header_lines),
            # --- fill in / correct during review ---
            "crime_head": None,
            "ipc_section": None,
            "crime_group": None,
            "parent_head": None,
        }
        for seq, h in enumerate(heads, start=1)
    ]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"crime_heads_{year}.draft.yaml"
    out.write_text(
        yaml.safe_dump(
            {"year": year, "table": "1.7", "source": pdf_path.name, "heads": entries},
            sort_keys=False,
            allow_unicode=True,
            width=120,
        ),
        encoding="utf-8",
    )
    print(
        f"{year}: {len(entries)} crime heads on {len({h.page for h in heads})} pages -> {out}"
    )
    return out


if __name__ == "__main__":
    years = [int(y) for y in sys.argv[1:]] or [2019, 2020, 2021, 2022, 2023]
    for y in years:
        draft_year(y)
