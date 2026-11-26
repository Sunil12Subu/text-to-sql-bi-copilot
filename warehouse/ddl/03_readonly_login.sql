-- The login the copilot uses. It can READ the dw schema and nothing else.
-- $(COPILOT_DB_PASSWORD) is filled in by warehouse/setup_db.py from .env (never stored here).
IF SUSER_ID('copilot_reader') IS NULL
    CREATE LOGIN copilot_reader WITH PASSWORD = '$(COPILOT_DB_PASSWORD)', CHECK_POLICY = ON;
ELSE
    ALTER LOGIN copilot_reader WITH PASSWORD = '$(COPILOT_DB_PASSWORD)';
GO

USE tn_crime;
GO

IF USER_ID('copilot_reader') IS NULL
    CREATE USER copilot_reader FOR LOGIN copilot_reader WITH DEFAULT_SCHEMA = dw;
GO

-- Allow reading; explicitly forbid everything that changes data or structure.
-- (DENY beats GRANT in SQL Server, so this holds even if someone grants more by mistake.)
GRANT SELECT ON SCHEMA::dw TO copilot_reader;
DENY INSERT, UPDATE, DELETE, ALTER, EXECUTE, REFERENCES ON SCHEMA::dw TO copilot_reader;
GO
