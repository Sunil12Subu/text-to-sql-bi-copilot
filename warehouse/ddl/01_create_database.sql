-- Creates the warehouse database (safe to run more than once).
IF DB_ID('tn_crime') IS NULL
    CREATE DATABASE tn_crime;
GO
