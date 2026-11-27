"""Scoring for the benchmark: does the copilot's result match the gold result?

EXECUTION accuracy: we compare query RESULTS, not SQL text. Two different queries that return
the same numbers are both correct, e.g. `x IS NOT NULL` vs `NOT x IS NULL`.

Lenient on presentation, strict on numbers:
  - column names and column order do not matter;
  - extra columns are fine (e.g. the copilot also shows the case count next to a rate);
  - numbers are compared after rounding to 1 decimal; text ignores case and spaces;
  - row order only matters for TOP-n questions (rankings), where order IS the answer;
  - for TOP-n questions, a longer ranked list also passes if its FIRST n rows match:
    "Which district had the most murders?" answered with the full ranking, correct district
    on top, is a correct answer. (A longer list for a non-ranking question still fails.)
"""

from collections import Counter


def normalise(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return str(int(value))
    if isinstance(value, int | float):
        return f"{round(float(value), 1):.1f}"
    try:
        return f"{round(float(value), 1):.1f}"      # numbers that arrived as text, e.g. "105"
    except (TypeError, ValueError):
        return str(value).strip().lower()


def row_contains(predicted: tuple, gold: tuple) -> bool:
    """True if every gold value appears in the predicted row (extra columns allowed)."""
    available = Counter(normalise(v) for v in predicted)
    needed = Counter(normalise(v) for v in gold)
    return all(available[v] >= n for v, n in needed.items())


def results_match(predicted: list[tuple], gold: list[tuple], ordered: bool) -> bool:
    if ordered:
        # Ranking: the first len(gold) rows must match, in order
        if len(predicted) < len(gold):
            return False
        return all(row_contains(p, g) for p, g in zip(predicted, gold, strict=False))
    if len(predicted) != len(gold):
        return False
    # Unordered: match each gold row to a different predicted row
    unused = list(predicted)
    for g in gold:
        match = next((p for p in unused if row_contains(p, g)), None)
        if match is None:
            return False
        unused.remove(match)
    return True


def is_ordered(gold_sql: str) -> bool:
    """Order only matters for TOP-n rankings."""
    return "TOP " in gold_sql.upper()
