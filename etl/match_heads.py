"""Link each year's Table 1.7 columns to the master crime-head list.

The master list (etl/mappings/crime_heads.yaml) was built from the 2023 table. Other years
have almost the same heads in almost the same order, but a few may be missing, added or
renamed. This script aligns each year's draft headers with the 2023 headers, in order,
allowing gaps - the same idea as `diff` comparing two files line by line.

Usage:
    uv run python etl/match_heads.py              # all years
    uv run python etl/match_heads.py 2019

Output: etl/mappings/crime_heads_<year>.yaml   (seq -> code, with a similarity score)
Header text is a weak signal (headers are split across lines), so the real check is
numeric: etl/validate.py. This script only prints the structural differences (heads missing
or extra in a year). Human decisions live in etl/mappings/overrides.yaml and always win.
"""

import re
import sys
from pathlib import Path

import yaml

MAPPINGS = Path("etl/mappings")
REFERENCE_YEAR = 2023
GAP = -0.4  # cost of skipping a head in one of the two lists

STOPWORDS = {
    "the",
    "of",
    "to",
    "and",
    "by",
    "in",
    "on",
    "for",
    "or",
    "a",
    "b",
    "c",
    "d",
    "e",
    "f",
    "g",
    "ipc",
    "sec",
    "total",
    "r",
    "w",
    "with",
}


def tokens(header: str) -> set[str]:
    """'Murder (Sec.302 IPC)' -> {'murder', '302'}. Lowercase words and numbers."""
    words = re.findall(r"[a-z]+|\d+[a-z]?", header.lower())
    return {w for w in words if w not in STOPWORDS}


def similarity(a: str, b: str) -> float:
    """Jaccard similarity: shared tokens / all tokens. 1.0 = same words, 0.0 = nothing shared."""
    ta, tb = tokens(a), tokens(b)
    if not ta and not tb:
        return 1.0
    return len(ta & tb) / len(ta | tb)


def align(year_heads: list[str], ref_heads: list[str]) -> list[tuple[int | None, int | None]]:
    """Needleman-Wunsch alignment: best in-order pairing of two lists, allowing gaps.

    Returns pairs of (index in year_heads, index in ref_heads); None marks a gap.
    """
    n, m = len(year_heads), len(ref_heads)
    score = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        score[i][0] = i * GAP
    for j in range(1, m + 1):
        score[0][j] = j * GAP
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            score[i][j] = max(
                score[i - 1][j - 1] + similarity(year_heads[i - 1], ref_heads[j - 1]),
                score[i - 1][j] + GAP,
                score[i][j - 1] + GAP,
            )
    # Walk back from the bottom-right corner to recover the pairing
    pairs: list[tuple[int | None, int | None]] = []
    i, j = n, m
    while i > 0 or j > 0:
        if (
            i > 0
            and j > 0
            and score[i][j] == score[i - 1][j - 1] + similarity(year_heads[i - 1], ref_heads[j - 1])
        ):
            pairs.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif i > 0 and score[i][j] == score[i - 1][j] + GAP:
            pairs.append((i - 1, None))
            i -= 1
        else:
            pairs.append((None, j - 1))
            j -= 1
    return pairs[::-1]


def load_draft(year: int) -> list[dict]:
    path = MAPPINGS / f"crime_heads_{year}.draft.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))["heads"]


def match_year(year: int) -> None:
    master = yaml.safe_load((MAPPINGS / "crime_heads.yaml").read_text(encoding="utf-8"))
    code_by_ref_seq = {h["seq_2023"]: h["code"] for h in master["crime_heads"]}
    ref = load_draft(REFERENCE_YEAR)
    draft = load_draft(year)

    pairs = align([h["draft_header"] for h in draft], [h["draft_header"] for h in ref])
    overrides = (
        yaml.safe_load((MAPPINGS / "overrides.yaml").read_text(encoding="utf-8")) or {}
    ).get(year, {})
    mapping, review = [], []
    for yi, ri in pairs:
        if yi is None:  # head exists in 2023 but not in this year
            review.append(f"  not in {year}: {code_by_ref_seq[ref[ri]['seq']]}")
            continue
        head = draft[yi]
        if ri is None:  # head exists in this year but not in 2023
            mapping.append(
                {
                    "seq": head["seq"],
                    "code": None,
                    "score": 0.0,
                    "draft_header": head["draft_header"],
                }
            )
            review.append(f"  seq {head['seq']}: NO MATCH  <- {head['draft_header']!r}")
            continue
        code = code_by_ref_seq[ref[ri]["seq"]]
        score = round(similarity(head["draft_header"], ref[ri]["draft_header"]), 2)
        mapping.append(
            {"seq": head["seq"], "code": code, "score": score, "draft_header": head["draft_header"]}
        )

    for entry in mapping:
        if entry["seq"] in overrides:
            entry["code"] = overrides[entry["seq"]]
            entry["score"] = "override"
    review = [
        r
        for r in review
        if "NO MATCH" not in r or int(r.split("seq ")[1].split(":")[0]) not in overrides
    ]
    used = {e["code"] for e in mapping}
    review = [r for r in review if not (r.startswith("  not in") and r.split(": ")[1] in used)]

    out = MAPPINGS / f"crime_heads_{year}.yaml"
    out.write_text(
        yaml.safe_dump(
            {"year": year, "heads": mapping}, sort_keys=False, allow_unicode=True, width=120
        ),
        encoding="utf-8",
    )
    print(f"{year}: {len(mapping)} heads mapped -> {out}; {len(review)} to review")
    for line in review:
        print(line)


if __name__ == "__main__":
    for y in [int(a) for a in sys.argv[1:]] or [2019, 2020, 2021, 2022, 2023]:
        match_year(y)
