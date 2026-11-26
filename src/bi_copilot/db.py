"""Database connections.

Two kinds, on purpose:
- admin_connection(): the 'sa' account. ONLY for setup and loading (warehouse/, etl/).
- reader_connection(): the read-only 'copilot_reader' account. The AI agent uses only this.
"""

import pymssql

from bi_copilot.config import get_settings


def admin_connection(database: str | None = None, autocommit: bool = False):
    settings = get_settings()
    if settings.mssql_sa_password is None:
        raise RuntimeError("MSSQL_SA_PASSWORD is not set: admin tasks need it in .env")
    return pymssql.connect(
        server=settings.mssql_host,
        port=str(settings.mssql_port),
        user="sa",
        password=settings.mssql_sa_password.get_secret_value(),
        database=database or "master",
        autocommit=autocommit,
        login_timeout=10,
    )


def reader_connection(timeout_seconds: int = 30):
    """Read-only connection. `timeout_seconds` stops any single query that runs too long."""
    settings = get_settings()
    return pymssql.connect(
        server=settings.mssql_host,
        port=str(settings.mssql_port),
        user=settings.copilot_db_user,
        password=settings.copilot_db_password.get_secret_value(),
        database=settings.mssql_database,
        login_timeout=10,
        timeout=timeout_seconds,
    )
