"""Error-message clean-up for database errors (no database needed)."""

import pymssql

from bi_copilot.executor import short_error


def test_sql_error_message_is_kept_and_driver_noise_dropped():
    e = pymssql.ProgrammingError(
        207,
        b"Invalid column name 'cases_count'.DB-Lib error message 20018, severity 16:\n"
        b"General SQL Server error: Check messages from the SQL Server\n",
    )
    assert short_error(e) == (
        "Invalid column name 'cases_count'. General SQL Server error: "
        "Check messages from the SQL Server"
    )


def test_nested_connection_error_is_readable():
    e = pymssql.OperationalError(
        (
            20009,
            b"DB-Lib error message 20009, severity 9:\nUnable to connect: TDS server is "
            b"unavailable or does not exist (localhost)\nNet-Lib error during Unknown error\n",
        )
    )
    assert short_error(e) == (
        "Unable to connect: TDS server is unavailable or does not exist (localhost)"
    )
