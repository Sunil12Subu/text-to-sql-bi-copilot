"""The SQL guard is a security boundary, so it gets many small, explicit tests."""

import pytest

from bi_copilot.sql_guard import check_sql

ALLOWED = [
    "SELECT TOP 5 * FROM dw.fact_ipc_crime",
    "select year_key, sum(incidence) from dw.fact_ipc_crime group by year_key",
    """SELECT u.unit_name, SUM(f.incidence) AS cases
       FROM dw.fact_ipc_crime f
       JOIN dw.dim_police_unit u ON u.police_unit_key = f.police_unit_key
       JOIN dw.dim_crime_head h ON h.crime_head_key = f.crime_head_key
       WHERE h.crime_head_code = 'murder' AND f.year_key = 2023
       GROUP BY u.unit_name ORDER BY cases DESC""",
    """WITH yearly AS (
           SELECT year_key, SUM(incidence) AS n FROM dw.fact_ipc_crime GROUP BY year_key)
       SELECT * FROM yearly""",
    "SELECT year FROM dw.dim_year UNION ALL SELECT year FROM dw.dim_year",
    "SELECT * FROM fact_ipc_crime",  # default schema of the read-only login is dw
    """SELECT u.revenue_district,
              SUM(y.ipc_cases) / NULLIF(SUM(y.projected_population_lakhs), 0) AS rate
       FROM dw.fact_unit_year y
       JOIN dw.dim_police_unit u ON u.police_unit_key = y.police_unit_key
       GROUP BY u.revenue_district""",
]

REJECTED = [
    ("DROP TABLE dw.dim_year", "Only SELECT"),
    ("DELETE FROM dw.fact_ipc_crime", "Only SELECT"),
    ("UPDATE dw.dim_year SET year = 1", "Only SELECT"),
    ("INSERT INTO dw.dim_year VALUES (1, 1, 0, NULL)", "Only SELECT"),
    ("SELECT 1 AS a; DROP TABLE dw.dim_year", "Exactly one"),
    ("SELECT * INTO dw.copy FROM dw.dim_year", "Forbidden operation: INTO"),
    ("EXEC xp_cmdshell 'dir'", "Only SELECT"),
    ("SELECT name FROM sys.tables", "not allowed"),
    ("SELECT * FROM master.dbo.sysdatabases", "not allowed"),
    ("SELECT * FROM OPENROWSET('SQLNCLI', 'server', 'SELECT 1')", "not allowed"),
    ("SELECT * FROM dbo.fact_ipc_crime", "not allowed"),
    ("SELECT 1", "at least one dw table"),
    ("SELEC * FRM dw.dim_year", "parsed"),
    ("dRoP TaBlE dw.dim_year", "Only SELECT"),
    ("WAITFOR DELAY '00:00:30'", "parsed"),  # would tie up the server
]


@pytest.mark.parametrize("sql", ALLOWED)
def test_allowed_queries_pass(sql):
    result = check_sql(sql)
    assert result.ok, result.reason
    assert result.tables


@pytest.mark.parametrize(("sql", "reason"), REJECTED)
def test_dangerous_or_invalid_queries_are_rejected(sql, reason):
    result = check_sql(sql)
    assert not result.ok
    assert reason in result.reason


def test_rejection_names_the_allowed_tables():
    """The reason is fed back to the model, so it should say what IS allowed."""
    result = check_sql("SELECT * FROM sys.objects")
    assert "dw.fact_ipc_crime" in result.reason
