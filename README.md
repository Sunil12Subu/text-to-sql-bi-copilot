# TN Crime BI Copilot

[![CI](https://github.com/Sunil12Subu/text-to-sql-bi-copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/Sunil12Subu/text-to-sql-bi-copilot/actions/workflows/ci.yml)

Ask questions in plain English about Tamil Nadu police crime statistics (2019-2023) and get an
answer, the SQL that produced it, a chart and the caveats you need to read it correctly.

The data comes from the official SCRB "Crime Review - Tamil Nadu" reports. I extracted it from
the PDFs, checked it against the reports' own totals, modelled it as a star schema in SQL Server
and put a Claude-based text-to-SQL agent on top.

![Demo: asking for the 5 districts with the highest IPC crime rate in 2023](docs/demo.gif)

## Results

Execution accuracy: the copilot's query result is compared with the result of a hand-written
gold query (numbers to 1 decimal place, row order only for top-n questions).

| Question set | Questions | Claude Sonnet 5.5 | Claude Haiku 5.5 |
|---|---|---|---|
| Development set (written by me) | 50 | 50/50 ** | 50/50 |
| Held-out set (written by an independent reviewer *) | 25 | 24/24 + 1 manual review | 24/24 + 1 manual review |
| Unanswerable questions correctly refused (both sets) | 11 | 11/11 | 11/11 |

\* The held-out questions were written by someone who works in this field and had not seen the
semantic layer or the development questions.

\*\* The first full Sonnet run scored 48/50. Both misses (q14, q28) returned the right answer
followed by a longer ranked list, which the scorer wrongly failed. I changed the scorer to accept
a correct prefix for top-n questions (with tests for both cases) and re-ran those two questions.

Other observations:

- **The manual-review question (h07)** asked for a share the data cannot give cleanly. Sonnet
  declined and explained why; Haiku answered with a misleading 1.1% and no caveat. A benchmark
  score alone would hide this difference.
- **No question needed a retry.** The self-correction loop exists and is tested, but on these
  75 questions every first SQL draft ran successfully.
- **Speed and cost.** Median 3.5-4.5 s per question for SQL generation and execution (the UI adds
  one more call to write the answer). A full 50-question Sonnet run used about 317k input and
  20k output tokens, roughly US$0.85, i.e. under 2 US cents per question.

Raw results for every run are in [`eval/results/`](eval/results/).

## How it works

```
  SCRB Crime Review PDFs (2019-2023)
          |  etl/extract*.py      pdfplumber, word coordinates
          v
  data/interim/*.csv
          |  etl/validate.py      hierarchy sums, units vs state total,
          |                       Table 1.4 vs 1.7, rate vs population
          v
  etl/transform.py  ->  data/processed/*.csv  (star schema)
          |  etl/load.py
          v
  SQL Server: dw.fact_ipc_crime, dw.fact_unit_year, dw.dim_year,
              dw.dim_police_unit, dw.dim_crime_head
          ^
          |  read-only login (copilot_reader)
          |
  LangGraph agent:  retrieve -> generate -> guard -> execute -> answer
                                   ^          |          |
                                   +----------+----------+   retry with the error (max 3)
          ^
          |  POST /ask
  FastAPI  <---  Streamlit chat UI (charts, table, "Show SQL")
```

**Retrieve.** A semantic layer (`warehouse/semantic/`) holds table descriptions, business rules
(e.g. never add a subtotal to its own children) and 16 KPI definitions with SQL patterns.
For each question, a keyword search weighted by word rarity picks the relevant KPIs and crime
heads, plus their parent rows, so the prompt stays small.

**Generate.** Claude returns a structured `SqlDraft` (whether it can answer, the SQL, an
explanation and its assumptions) using structured output, so there is no free-text parsing.

**Guard.** `sql_guard.py` parses the SQL with sqlglot and allows only a single SELECT over the
five `dw` tables. Errors go back to the model for another attempt; database outages stop
immediately instead of wasting model calls.

**Execute.** Queries run as a read-only SQL Server login with a timeout and a row cap.

**Answer.** A second Claude call writes a short answer with caveats (COVID-era cases, registered
cases vs actual crime, new police units). The chart type is chosen by simple rules from the shape
of the result, not by the model.

## Data

| | |
|---|---|
| Source | SCRB Tamil Nadu, "Crime Review - Tamil Nadu" 2019-2023, via [OpenCity](https://data.opencity.in) |
| Tables used | 1.7 (IPC crimes by crime head and unit), 1.4 / 1.5 (IPC and SLL totals, population) |
| Coverage | 5 years, 50 police units, 142 crime heads |
| Rows | 33,046 in `fact_ipc_crime`, 235 in `fact_unit_year` |
| State IPC totals | 2019: 168,116 / 2020: 891,700 / 2021: 322,852 / 2022: 193,913 / 2023: 203,804 |

Hashes, download links and caveats for every PDF are in [`data/sources.md`](data/sources.md).
The cleaned CSVs are committed, so you don't need the PDFs to run the app.

**Data quality findings.** 2021-2023 reconcile exactly. In the 2019 and 2020 reports I found
and documented:

- subtotals that do not equal the sum of their parts (kept as published, flagged as known issues);
- a 2019 "Offences against the State" total of 8 in Table 1.7, where the report's own Table 1.2
  and grand total use 4;
- a 2019 population column printed in the wrong order for 8 units. The populations implied by
  the published crime rates are a permutation of the printed ones, so I corrected them, with the
  evidence in `etl/mappings/population_corrections.yaml`;
- 2020 unit populations that add up to more than the state total.

These are listed in `etl/mappings/known_source_issues.yaml`, and the semantic layer tells the
model about them so it can warn users.

**Why 2020 looks so high:** "Other IPC crimes" jumps to 750,300 in 2020 and 158,695 in 2021,
most likely COVID-period cases. The copilot mentions this whenever those years are compared.

## Quick start

Requirements: Docker Desktop, [uv](https://docs.astral.sh/uv/) and an Anthropic API key.

```bash
git clone https://github.com/Sunil12Subu/text-to-sql-bi-copilot.git
cd text-to-sql-bi-copilot
cp .env.example .env            # then fill in the passwords and your API key
uv sync

# 1. Start SQL Server, create the database and the read-only login, load the data
docker compose up -d sqlserver
uv run python warehouse/setup_db.py
uv run python etl/load.py

# 2. Start the API and the UI
docker compose up -d --build
```

Open http://localhost:8501 for the chat UI, or http://localhost:8000/docs for the API.

From the terminal:

```bash
uv run python -m bi_copilot.ask "Which 5 districts had the highest IPC crime rate in 2023?"
```

### Rebuilding the data from the PDFs

Download the five PDFs listed in `data/sources.md` into `data/raw/`, then:

```bash
uv run python etl/extract.py
uv run python etl/extract_unit_totals.py
uv run python etl/validate.py      # stops on any unexplained mismatch
uv run python etl/transform.py
uv run python etl/load.py
```

`draft_mappings.py` and `match_heads.py` were used once to build the crime-head mappings, which
I then reviewed by hand. They are only needed when a new year's report is added.

### Running the benchmark

```bash
uv run python eval/run_benchmark.py                  # development set
uv run python eval/run_benchmark.py --set heldout
uv run python eval/run_benchmark.py --model claude-haiku-5-5
```

This calls the real API and costs money (see Results for typical usage).

## Tests and CI

```bash
uv run pytest -q
```

The tests use a fake LLM and a fake database, so they are free, fast and repeatable. GitHub
Actions runs lint, formatting checks, the tests and a Docker build with a health check on every
push. CI needs no secrets.

## Security

- No secrets in the code: everything comes from `.env`, which is git-ignored.
- The copilot connects with a login that can only `SELECT` from the `dw` schema; writes are
  explicitly denied.
- Generated SQL is parsed and checked before it reaches the database.
- In Docker, each service gets only the secrets it needs. The API never sees the SQL Server
  admin password, and the UI gets neither database nor Claude credentials.
- Set `API_KEY` in `.env` to require an `X-API-Key` header on `/ask` before exposing the API
  beyond your own machine.

## Project structure

```
etl/               PDF extraction, validation, transformation and loading
  mappings/        crime-head and police-unit mappings, overrides, documented source issues
warehouse/
  ddl/             database, star schema and read-only login
  semantic/        schema description, business rules and KPI definitions for the model
src/bi_copilot/
  agent/           LangGraph graph and prompts
  api.py           FastAPI service
  sql_guard.py     SQL safety checks
  semantic.py      retrieval over the semantic layer
  executor.py      runs queries with the read-only login
  charts.py        rule-based chart choice
ui/app.py          Streamlit chat UI
eval/              benchmark questions, runner and results
docs/adr/          architecture decision records
```

## Design decisions

- [0001 pymssql instead of pyodbc](docs/adr/0001-pymssql-over-pyodbc.md)
- [0002 Execution accuracy with a held-out question set](docs/adr/0002-execution-accuracy-benchmark.md)
- [0003 Three layers of protection for generated SQL](docs/adr/0003-generated-sql-safety.md)
- [0004 Correct source data only with evidence](docs/adr/0004-source-data-corrections.md)

## Limitations

- The figures are registered cases (FIRs), not the true level of crime.
- Police units changed during 2019-2023 (Avadi and Tambaram commissionerates, several new
  districts). Unit-to-district mappings for the new units are approximate, so district-level
  trends around those changes need care.
- Only IPC crimes are available by crime head (Table 1.7); SLL crimes are available as totals.
- The benchmark has 75 questions. It shows the approach works on this schema, not that every
  possible question will be answered correctly.

## Licence

Code: MIT, see [LICENSE](LICENSE). Data: State Crime Records Bureau, Tamil Nadu, via OpenCity;
this repository contains derived, aggregated figures for analysis and education.
