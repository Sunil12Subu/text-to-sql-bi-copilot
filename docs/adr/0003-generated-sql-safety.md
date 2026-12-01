# 0003: Three layers of protection for generated SQL

Status: accepted

## Context

The copilot runs SQL written by a language model against a real database. A prompt cannot
guarantee the model never writes a DELETE, a DROP or a query that runs for minutes, whether by
mistake or because a user tries to trick it.

## Decision

Three independent layers, so no single failure is enough:

1. **SQL guard** (`sql_guard.py`): the query is parsed with sqlglot and accepted only if it is a
   single SELECT (or UNION/INTERSECT/EXCEPT of SELECTs) over the five `dw` tables. Parsing
   instead of regex matching means casing, comments and odd spacing can't hide a statement.
2. **Read-only login**: the copilot connects as `copilot_reader`, which has `SELECT` on schema
   `dw` and an explicit `DENY` on everything that writes. `setup_db.py` checks that an INSERT
   really is refused.
3. **Limits**: a 30-second query timeout and a 500-row cap.

The SQL Server admin password is only used by setup and loading scripts. The API container
never receives it.

## Consequences

- A bug in any one layer is caught by the others.
- Some valid SQL is rejected (temporary tables, stored procedures). The model is told why and
  rewrites the query; in practice it never needed to.
