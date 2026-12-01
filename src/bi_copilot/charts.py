"""Pick a sensible chart from the SHAPE of a query result. Deterministic: no AI involved.

    years down the rows + a number    -> line chart   (a trend)
    names down the rows + a number    -> bar chart    (a comparison / ranking)
    a single value, or anything else  -> no chart     (show the number or the table)

Rules, not a model: the same result always gets the same chart, it costs nothing, and it is
easy to test. The UI and API just follow the spec.
"""

from typing import Literal

from pydantic import BaseModel

MAX_BARS = 30            # more bars than this is unreadable: show the table instead


class ChartSpec(BaseModel):
    kind: Literal["line", "bar"]
    x: str               # column for the x axis (years, or the category names)
    y: str               # column for the values
    title: str


def _is_number(value) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _is_year_column(name: str, values: list) -> bool:
    looks_like_year = all(isinstance(v, int) and 1900 <= v <= 2100 for v in values)
    return looks_like_year and ("year" in name.lower() or len(set(values)) == len(values))


def choose_chart(columns: list[str], rows: list[tuple]) -> ChartSpec | None:
    if len(rows) < 2 or len(columns) < 2:
        return None                                    # a single number needs no chart

    by_column = {c: [row[i] for row in rows] for i, c in enumerate(columns)}

    # 1) Trend: a year column plus at least one other numeric column
    year_col = next((c for c, v in by_column.items() if _is_year_column(c, v)), None)
    if year_col:
        value_col = next((c for c, v in by_column.items()
                          if c != year_col and all(_is_number(x) for x in v if x is not None)
                          and any(x is not None for x in v)), None)
        if value_col and len(set(by_column[year_col])) == len(rows):
            return ChartSpec(kind="line", x=year_col, y=value_col,
                             title=f"{_label(value_col)} by {_words(year_col)}")

    # 2) Comparison: one text column (names) plus a numeric column
    label_col = next((c for c, v in by_column.items() if all(isinstance(x, str) for x in v)),
                     None)
    value_col = next((c for c, v in by_column.items()
                      if c != label_col and all(_is_number(x) for x in v if x is not None)
                      and any(x is not None for x in v)), None)
    if label_col and value_col and len(rows) <= MAX_BARS:
        return ChartSpec(kind="bar", x=label_col, y=value_col,
                         title=f"{_label(value_col)} by {_words(label_col)}")
    return None


def _words(column: str) -> str:
    """'revenue_district' -> 'revenue district'."""
    return column.replace("_", " ").strip()


def _label(column: str) -> str:
    """'ipc_rate_per_lakh' -> 'Ipc rate per lakh' (good enough for a chart title)."""
    return _words(column).capitalize()
