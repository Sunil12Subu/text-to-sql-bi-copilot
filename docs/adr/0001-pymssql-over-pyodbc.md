# 0001: pymssql instead of pyodbc

Status: accepted

## Context

The project needs a Python driver for SQL Server 2022, used by the loader, the setup script and
the copilot itself. It has to work on Windows for development and in a slim Linux container.

## Options

- **pyodbc** with Microsoft's ODBC Driver 18: the official route and the most complete, but it
  needs the ODBC driver installed separately on every machine and in the Docker image (extra apt
  repositories, a licence prompt and a bigger image).
- **pymssql**: a self-contained wheel based on FreeTDS. `uv add pymssql` is the whole install on
  Windows and Linux.

## Decision

Use pymssql. The project only runs plain SELECTs and batched INSERTs, so it doesn't need
anything pyodbc does better (Always Encrypted, Azure AD sign-in, the newest TDS features).

## Consequences

- The Docker image stays small and `uv sync` is the only install step.
- pymssql error messages wrap the SQL Server message in driver text, so `executor.short_error()`
  strips that before errors are shown to the model.
- Switching to pyodbc later only touches `db.py`.
