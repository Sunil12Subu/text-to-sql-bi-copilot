"""Run a checked SELECT with the READ-ONLY login, with limits (safety layer 3)."""

import re
from dataclasses import dataclass, field
from decimal import Decimal

import pymssql

from bi_copilot.config import get_settings
from bi_copilot.db import reader_connection

CANNOT_CONNECT = (
    "Cannot connect to the database. Is Docker Desktop running and is the "
    "SQL Server container healthy? (check with: docker compose ps)"
)


@dataclass
class QueryResult:
    columns: list[str] = field(default_factory=list)
    rows: list[tuple] = field(default_factory=list)
    truncated: bool = False          # True if there were more than max_rows rows
    error: str | None = None         # error message, if the query failed
    # True  = the SQL was at fault: the model may fix it and try again.
    # False = infrastructure problem (database down, login refused): retrying cannot help.
    retryable: bool = True


def run_query(sql: str) -> QueryResult:
    max_rows = get_settings().max_rows
    try:
        conn = reader_connection(timeout_seconds=30)
    except pymssql.Error:
        return QueryResult(error=CANNOT_CONNECT, retryable=False)

    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute(sql)
            rows = cursor.fetchmany(max_rows + 1)   # one extra row tells us if there are more
            columns = [d[0] or f"col{i + 1}" for i, d in enumerate(cursor.description or [])]
    except pymssql.Error as e:
        return QueryResult(error=short_error(e))

    clean = [tuple(float(v) if isinstance(v, Decimal) else v for v in row) for row in rows]
    return QueryResult(columns=columns, rows=clean[:max_rows], truncated=len(clean) > max_rows)


def short_error(e: Exception) -> str:
    """Turn pymssql's (207, b"Invalid column name 'x'.DB-Lib error ...") into readable text."""
    def find_message(value) -> str | None:
        if isinstance(value, bytes):
            return value.decode(errors="replace")
        if isinstance(value, tuple):
            for item in value:
                if (found := find_message(item)) is not None:
                    return found
        return None

    text = find_message(e.args) or str(e)
    # Keep the SQL Server message; drop the driver's "DB-Lib/Net-Lib error ..." markers
    text = re.sub(r"DB-Lib error message \d+, severity \d+:", "\n", text)
    lines = []
    for line in (ln.strip() for ln in text.splitlines()):
        if line and not line.startswith("Net-Lib") and line not in lines:
            lines.append(line)
    return " ".join(lines) or text.strip()
