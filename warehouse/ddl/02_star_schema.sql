-- Star schema for Tamil Nadu IPC crime statistics (Crime Review - Tamil Nadu, Table 1.7).
-- Re-runnable: drops and recreates the tables. The data is reloaded by etl/load.py.
USE tn_crime;
GO

IF SCHEMA_ID('dw') IS NULL
    EXEC('CREATE SCHEMA dw');   -- "dw" = data warehouse; keeps our tables apart from anything else
GO

-- Drop in reverse dependency order: the fact table first, because it points at the dimensions
DROP TABLE IF EXISTS dw.fact_ipc_crime;
DROP TABLE IF EXISTS dw.dim_crime_head;
DROP TABLE IF EXISTS dw.dim_police_unit;
DROP TABLE IF EXISTS dw.dim_year;
GO

CREATE TABLE dw.dim_year (
    year_key                    SMALLINT      NOT NULL CONSTRAINT pk_dim_year PRIMARY KEY,
    [year]                      SMALLINT      NOT NULL,
    hit_and_run_split_available BIT           NOT NULL,
    data_quality_note           NVARCHAR(400) NULL
);

CREATE TABLE dw.dim_police_unit (
    police_unit_key  SMALLINT      NOT NULL CONSTRAINT pk_dim_police_unit PRIMARY KEY,
    police_unit_code VARCHAR(40)   NOT NULL CONSTRAINT uq_dim_police_unit_code UNIQUE,
    unit_name        NVARCHAR(60)  NOT NULL,
    unit_type        VARCHAR(30)   NOT NULL
        CONSTRAINT ck_dim_police_unit_type
        CHECK (unit_type IN ('district', 'city_commissionerate', 'railway', 'special_unit')),
    revenue_district NVARCHAR(60)  NULL,
    boundary_note    NVARCHAR(400) NULL,
    first_year       SMALLINT      NOT NULL,
    last_year        SMALLINT      NOT NULL
);

CREATE TABLE dw.dim_crime_head (
    crime_head_key   SMALLINT      NOT NULL CONSTRAINT pk_dim_crime_head PRIMARY KEY,
    crime_head_code  VARCHAR(60)   NOT NULL CONSTRAINT uq_dim_crime_head_code UNIQUE,
    crime_head_name  NVARCHAR(150) NOT NULL,
    ipc_sections     NVARCHAR(60)  NULL,
    crime_group      NVARCHAR(80)  NOT NULL,
    parent_code      VARCHAR(60)   NULL,
    is_total         BIT           NOT NULL,
    parent_key       SMALLINT      NULL
        CONSTRAINT fk_dim_crime_head_parent REFERENCES dw.dim_crime_head (crime_head_key),
    hierarchy_level  TINYINT       NOT NULL,   -- 0 = grand total, 1 = crime group, 2+ = heads
    is_leaf          BIT           NOT NULL,   -- 1 = no sub-heads; summing leaves never double counts
    first_year       SMALLINT      NULL,
    last_year        SMALLINT      NULL
);

CREATE TABLE dw.fact_ipc_crime (
    year_key        SMALLINT     NOT NULL
        CONSTRAINT fk_fact_year REFERENCES dw.dim_year (year_key),
    police_unit_key SMALLINT     NOT NULL
        CONSTRAINT fk_fact_police_unit REFERENCES dw.dim_police_unit (police_unit_key),
    crime_head_key  SMALLINT     NOT NULL
        CONSTRAINT fk_fact_crime_head REFERENCES dw.dim_crime_head (crime_head_key),
    incidence       INT          NOT NULL CONSTRAINT ck_fact_incidence CHECK (incidence >= 0),
    victims         INT          NULL,      -- NULL where the report has no victims column
    rate_per_lakh   DECIMAL(9,2) NULL,      -- as published; NULL where not given
    -- The grain: exactly one row per year x police unit x crime head
    CONSTRAINT pk_fact_ipc_crime PRIMARY KEY (year_key, police_unit_key, crime_head_key)
);
GO
