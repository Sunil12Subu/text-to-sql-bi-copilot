"""Safety check for SQL written by the AI, BEFORE it reaches the database.

This is layer 1 of 3 (defence in depth):
  1. sql_guard.py      - only one plain SELECT, only on our own tables   (this file)
  2. read-only login   - the database refuses any write, whatever the SQL says
  3. limits            - query timeout and row cap when the SQL is executed

The check works on the PARSED SQL (a syntax tree from sqlglot), not on text patterns.
Text checks are easy to fool: "DrOp", comments, odd spacing. A parser is not.
"""

from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

DIALECT = "tsql"
ALLOWED_SCHEMA = "dw"
ALLOWED_TABLES = {
    "fact_ipc_crime", "fact_unit_year", "dim_year", "dim_police_unit", "dim_crime_head",
}

# Statement types that change data or structure, or run code. Never allowed anywhere.
FORBIDDEN = (
    exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Drop, exp.Create, exp.Alter,
    exp.TruncateTable, exp.Into, exp.Command, exp.Transaction, exp.Use, exp.Execute,
    exp.Grant,
)


@dataclass
class GuardResult:
    ok: bool
    sql: str = ""                      # cleaned-up SQL, safe to run (when ok)
    reason: str = ""                   # why it was rejected (when not ok), shown to the model
    tables: list[str] = field(default_factory=list)


def check_sql(sql: str) -> GuardResult:
    """Accept only a single read-only SELECT on the allowed tables."""
    try:
        statements = [s for s in sqlglot.parse(sql, read=DIALECT) if s is not None]
    except ParseError as e:
        return GuardResult(ok=False, reason=f"SQL could not be parsed: {str(e).splitlines()[0]}")

    if len(statements) != 1:
        return GuardResult(ok=False, reason="Exactly one SQL statement is allowed.")
    tree = statements[0]

    # A query must be a SELECT, or a UNION/INTERSECT/EXCEPT of SELECTs (CTEs are fine)
    if not isinstance(tree, exp.Select | exp.SetOperation):
        return GuardResult(ok=False, reason=f"Only SELECT queries are allowed, got {tree.key}.")

    forbidden = next((node for node in tree.walk() if isinstance(node, FORBIDDEN)), None)
    if forbidden is not None:
        return GuardResult(ok=False, reason=f"Forbidden operation: {forbidden.key.upper()}.")

    # Every table must be one of ours (or a CTE defined inside this query)
    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    used = []
    for table in tree.find_all(exp.Table):
        name, schema = table.name.lower(), table.db.lower()
        if name in cte_names and not schema:
            continue
        if not name or name not in ALLOWED_TABLES or schema not in {"", ALLOWED_SCHEMA}:
            shown = f"{schema}.{name}" if schema else (name or table.sql(dialect=DIALECT))
            return GuardResult(
                ok=False,
                reason=f"Table '{shown}' is not allowed. Use only: "
                       + ", ".join(f"{ALLOWED_SCHEMA}.{t}" for t in sorted(ALLOWED_TABLES)),
            )
        used.append(f"{ALLOWED_SCHEMA}.{name}")

    if not used:
        return GuardResult(ok=False, reason="The query must read from at least one dw table.")

    clean_sql = tree.sql(dialect=DIALECT, pretty=True)
    return GuardResult(ok=True, sql=clean_sql, tables=sorted(set(used)))
