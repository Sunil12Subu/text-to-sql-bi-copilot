"""Load the star-schema CSVs from data/processed/ into SQL Server (database tn_crime, schema dw).

Full reload inside ONE transaction: if anything fails, nothing changes in the database.

Usage:
    uv run python etl/load.py
"""

from pathlib import Path

import pandas as pd

from bi_copilot.db import admin_connection

PROCESSED = Path("data/processed")
MAX_PARAMETERS = 2000  # SQL Server allows at most 2,100 parameters per statement

# Load order matters: dimensions before the fact table that points at them
TABLES = ["dim_year", "dim_police_unit", "dim_crime_head", "fact_ipc_crime", "fact_unit_year"]


def read_csv(name: str) -> pd.DataFrame:
    df = pd.read_csv(PROCESSED / f"{name}.csv")
    if name == "dim_crime_head":
        # A head points at its parent (a row in the same table). Insert parents first:
        # a parent always has a lower hierarchy_level than its children.
        df = df.sort_values(["hierarchy_level", "crime_head_key"])
    return df


def to_python_rows(df: pd.DataFrame) -> list[tuple]:
    """Turn pandas values into plain Python values the database driver understands.

    pandas uses NaN for missing values and numpy types (e.g. numpy.int64) for numbers;
    the driver needs None and plain int/float/str/bool.
    """
    def clean(value):
        if pd.isna(value):
            return None
        if hasattr(value, "item"):       # numpy number -> Python number
            value = value.item()
        if isinstance(value, float) and value.is_integer():
            return int(value)            # 61.0 -> 61 (pandas reads a column with blanks as float)
        return value

    return [tuple(clean(v) for v in row) for row in df.itertuples(index=False)]


def insert(cursor, table: str, df: pd.DataFrame) -> None:
    """Insert many rows per statement: much faster than one INSERT per row."""
    columns = list(df.columns)
    rows = to_python_rows(df)
    per_statement = MAX_PARAMETERS // len(columns)
    placeholders = "(" + ", ".join(["%s"] * len(columns)) + ")"
    column_list = ", ".join(f"[{c}]" for c in columns)
    for start in range(0, len(rows), per_statement):
        chunk = rows[start : start + per_statement]
        sql = (f"INSERT INTO dw.{table} ({column_list}) VALUES "  # noqa: S608 - names are ours
               + ", ".join([placeholders] * len(chunk)))
        cursor.execute(sql, tuple(v for row in chunk for v in row))


def main() -> None:
    frames = {name: read_csv(name) for name in TABLES}
    with admin_connection(database="tn_crime") as conn:
        cursor = conn.cursor()
        for name in reversed(TABLES):            # empty the fact table first, then dimensions
            cursor.execute(f"DELETE FROM dw.{name}")  # noqa: S608 - table names are constants
        for name in TABLES:
            insert(cursor, name, frames[name])
            print(f"{name}: {len(frames[name]):,} rows loaded")
        conn.commit()                            # all or nothing

        # Check against the CSVs and the report's state totals
        for name in TABLES:
            cursor.execute(f"SELECT COUNT(*) FROM dw.{name}")  # noqa: S608
            loaded = cursor.fetchone()[0]
            if loaded != len(frames[name]):
                raise SystemExit(f"{name}: expected {len(frames[name])} rows, found {loaded}")
        cursor.execute("""
            SELECT f.year_key, SUM(f.incidence)
            FROM dw.fact_ipc_crime AS f
            JOIN dw.dim_crime_head AS h ON h.crime_head_key = f.crime_head_key
            WHERE h.crime_head_code = 'total_cognizable_ipc'
            GROUP BY f.year_key ORDER BY f.year_key
        """)
        print("Total cognizable IPC crimes in SQL Server:",
              ", ".join(f"{y}: {n:,}" for y, n in cursor.fetchall()))


if __name__ == "__main__":
    main()
