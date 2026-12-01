"""Create the database, the star-schema tables and the read-only login.

Runs every warehouse/ddl/*.sql file in name order, as the admin ('sa') account.
Then it checks the read-only login: reading succeeds, writing is refused.

Usage:
    uv run python warehouse/setup_db.py
"""

import re
import sys
from pathlib import Path

import pymssql

from bi_copilot.config import get_settings
from bi_copilot.db import admin_connection, reader_connection

DDL_DIR = Path("warehouse/ddl")


def batches(sql: str) -> list[str]:
    """Split a script on 'GO' lines. GO is a client command (sqlcmd/SSMS), not T-SQL."""
    return [
        b.strip()
        for b in re.split(r"^\s*GO\s*$", sql, flags=re.MULTILINE | re.IGNORECASE)
        if b.strip()
    ]


def fill_variables(sql: str, variables: dict[str, str]) -> str:
    """Replace sqlcmd-style $(NAME) placeholders. Quotes are doubled, the SQL-safe escape."""

    def replace(m: re.Match) -> str:
        name = m.group(1)
        if name not in variables:
            raise KeyError(f"No value for $({name})")
        return variables[name].replace("'", "''")

    return re.sub(r"\$\((\w+)\)", replace, sql)


def run_scripts() -> None:
    settings = get_settings()
    variables = {"COPILOT_DB_PASSWORD": settings.copilot_db_password.get_secret_value()}
    # autocommit: CREATE DATABASE cannot run inside a transaction
    with admin_connection(autocommit=True) as conn:
        cursor = conn.cursor()
        for script in sorted(DDL_DIR.glob("*.sql")):
            for batch in batches(script.read_text(encoding="utf-8")):
                cursor.execute(fill_variables(batch, variables))
            print(f"ran {script.name}")


def check_reader() -> None:
    with reader_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM dw.dim_year")
        print(f"read-only login can read: dim_year has {cursor.fetchone()[0]} rows")
        try:
            cursor.execute("INSERT INTO dw.dim_year VALUES (1999, 1999, 0, NULL)")
            conn.commit()
        except pymssql.DatabaseError:
            print("read-only login cannot write: INSERT was refused (as intended)")
        else:
            sys.exit("SECURITY PROBLEM: the read-only login was able to INSERT")


if __name__ == "__main__":
    run_scripts()
    check_reader()
