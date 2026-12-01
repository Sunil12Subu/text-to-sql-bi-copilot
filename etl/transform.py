"""Build the star schema as clean CSV files, ready to load into SQL Server.

Reads:  data/interim/table_1_7_<year>.csv           (from extract.py)
        data/interim/unit_totals_<year>.csv         (from extract_unit_totals.py)
        etl/mappings/population_corrections.yaml    (documented fixes to printed populations)
        etl/mappings/crime_heads.yaml               (master crime-head list)
        etl/mappings/crime_heads_<year>.yaml        (column -> crime head, per year)
        etl/mappings/police_units.yaml              (unit names, types, districts)
        etl/mappings/known_source_issues.yaml       (documented problems in the reports)
Writes: data/processed/dim_year.csv
        data/processed/dim_police_unit.csv
        data/processed/dim_crime_head.csv
        data/processed/fact_ipc_crime.csv
        data/processed/fact_unit_year.csv

Run etl/validate.py first: this script trusts that the extracted numbers reconcile.

Usage:
    uv run python etl/transform.py
"""

from pathlib import Path

import pandas as pd
import yaml

YEARS = [2019, 2020, 2021, 2022, 2023]
MAPPINGS = Path("etl/mappings")
INTERIM = Path("data/interim")
PROCESSED = Path("data/processed")
TOTAL_ROW_NAMES = {"TOTAL", "Total Districts"}  # the report's state-total row, not a unit
IGNORE = "_ignore"


def read_yaml(name: str):
    return yaml.safe_load((MAPPINGS / name).read_text(encoding="utf-8"))


def load_long_table() -> pd.DataFrame:
    """All years of Table 1.7 in one table, with crime-head codes instead of column numbers."""
    frames = []
    for year in YEARS:
        df = pd.read_csv(INTERIM / f"table_1_7_{year}.csv")
        mapping = read_yaml(f"crime_heads_{year}.yaml")["heads"]
        df["crime_head_code"] = df["seq"].map({h["seq"]: h["code"] for h in mapping})
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    df = df[df["crime_head_code"] != IGNORE]  # documented empty columns
    return df[~df["unit_raw"].isin(TOTAL_ROW_NAMES)]  # the state total is not a unit


def build_dim_crime_head(facts: pd.DataFrame) -> pd.DataFrame:
    master = read_yaml("crime_heads.yaml")["crime_heads"]
    heads = pd.DataFrame(master)
    heads.insert(0, "crime_head_key", range(1, len(heads) + 1))
    key_by_code = dict(zip(heads["code"], heads["crime_head_key"], strict=True))
    heads["parent_key"] = heads["parent"].map(key_by_code).astype("Int64")

    # hierarchy_level: 0 = grand total, 1 = crime group totals, 2+ = heads and sub-heads
    # (read from the YAML, not the DataFrame: pandas turns a missing parent into NaN)
    parent_of = {h["code"]: h["parent"] for h in master}

    def level(code: str) -> int:
        depth = 0
        while parent_of[code]:
            code, depth = parent_of[code], depth + 1
        return depth

    heads["hierarchy_level"] = heads["code"].map(level)
    heads["is_leaf"] = ~heads["code"].isin(heads["parent"].dropna())

    years = facts.groupby("crime_head_code")["year"].agg(["min", "max"])
    heads["first_year"] = heads["code"].map(years["min"]).astype("Int64")
    heads["last_year"] = heads["code"].map(years["max"]).astype("Int64")
    return heads.rename(
        columns={"code": "crime_head_code", "name": "crime_head_name", "parent": "parent_code"}
    ).drop(columns=["seq_2023"])


def build_dim_police_unit(facts: pd.DataFrame) -> pd.DataFrame:
    units = pd.DataFrame(read_yaml("police_units.yaml")["police_units"])
    unknown = set(facts["unit_raw"]) - set(units["report_name"])
    if unknown:
        raise SystemExit(f"Units missing from police_units.yaml: {sorted(unknown)}")

    units.insert(0, "police_unit_key", range(1, len(units) + 1))
    years = facts.groupby("unit_raw")["year"].agg(["min", "max"])
    units["first_year"] = units["report_name"].map(years["min"]).astype("Int64")
    units["last_year"] = units["report_name"].map(years["max"]).astype("Int64")
    return units.rename(columns={"code": "police_unit_code", "report_name": "unit_name"})


def build_dim_year(facts: pd.DataFrame) -> pd.DataFrame:
    issues = read_yaml("known_source_issues.yaml")
    split_years = set(facts.loc[facts["crime_head_code"] == "road_hit_and_run", "year"])
    rows = []
    for year in YEARS:
        notes = sorted({i["code"] for i in issues if i["year"] == year})
        totals = pd.read_csv(INTERIM / f"unit_totals_{year}.csv")
        state = totals[totals["unit_raw"].isin(TOTAL_ROW_NAMES)].iloc[0]
        rows.append(
            {
                "year_key": year,
                "year": year,
                # The report's own state-level figures (the TOTAL row of Tables 1.4/1.5)
                "state_population_lakhs": state["population_lakhs"],
                "state_ipc_rate_per_lakh": state["ipc_rate"],
                "state_sll_rate_per_lakh": state["sll_rate"],
                "hit_and_run_split_available": year in split_years,
                "data_quality_note": (
                    "Known problems in the published report (see etl/mappings/"
                    "known_source_issues.yaml): " + ", ".join(notes)
                    if notes
                    else None
                ),
            }
        )
    return pd.DataFrame(rows)


def build_fact(facts: pd.DataFrame, units: pd.DataFrame, heads: pd.DataFrame) -> pd.DataFrame:
    fact = pd.DataFrame(
        {
            "year_key": facts["year"],
            "police_unit_key": facts["unit_raw"].map(
                dict(zip(units["unit_name"], units["police_unit_key"], strict=True))
            ),
            "crime_head_key": facts["crime_head_code"].map(
                dict(zip(heads["crime_head_code"], heads["crime_head_key"], strict=True))
            ),
            "incidence": facts["incidence"].astype("Int64"),
            "victims": facts["victims"].astype("Int64"),  # empty where not applicable
            "rate_per_lakh": facts["rate"],  # as published; empty if not given
        }
    )
    grain = ["year_key", "police_unit_key", "crime_head_key"]
    if fact.duplicated(grain).any():
        raise SystemExit("Duplicate rows at the fact grain (year x unit x crime head)")
    if fact[grain].isna().any().any():
        raise SystemExit("Fact rows with a missing key")
    return fact.sort_values(grain)


def build_fact_unit_year(units: pd.DataFrame) -> pd.DataFrame:
    """One row per year x police unit: IPC and SLL totals, population and published rates."""
    corrections = read_yaml("population_corrections.yaml") or {}
    frames = []
    for year in YEARS:
        df = pd.read_csv(INTERIM / f"unit_totals_{year}.csv")
        df = df[~df["unit_raw"].isin(TOTAL_ROW_NAMES)].copy()
        fixes = {u: c["corrected"] for u, c in corrections.get(year, {}).items()}
        df["population_corrected"] = df["unit_raw"].isin(fixes)
        df["population_lakhs"] = df["unit_raw"].map(fixes).fillna(df["population_lakhs"])
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)

    # Railway, Cyber Cell and Other Units have no population: store "unknown", not 0
    no_population = df["population_lakhs"].fillna(0) == 0
    df.loc[no_population, ["population_lakhs", "ipc_rate", "sll_rate"]] = None

    fact = pd.DataFrame(
        {
            "year_key": df["year"],
            "police_unit_key": df["unit_raw"].map(
                dict(zip(units["unit_name"], units["police_unit_key"], strict=True))
            ),
            "ipc_cases": df["ipc_cases"].astype("Int64"),
            "sll_cases": df["sll_cases"].astype("Int64"),
            "projected_population_lakhs": df["population_lakhs"],
            "ipc_rate_per_lakh": df["ipc_rate"],
            "sll_rate_per_lakh": df["sll_rate"],
            "population_corrected": df["population_corrected"],
        }
    )
    if fact["police_unit_key"].isna().any():
        raise SystemExit("fact_unit_year has units missing from police_units.yaml")
    if fact.duplicated(["year_key", "police_unit_key"]).any():
        raise SystemExit("Duplicate rows at the fact_unit_year grain (year x unit)")
    return fact.sort_values(["year_key", "police_unit_key"])


def main() -> None:
    facts = load_long_table()
    heads = build_dim_crime_head(facts)
    units = build_dim_police_unit(facts)
    years = build_dim_year(facts)
    fact = build_fact(facts, units, heads)
    unit_year = build_fact_unit_year(units)

    PROCESSED.mkdir(parents=True, exist_ok=True)
    for name, df in [
        ("dim_year", years),
        ("dim_police_unit", units),
        ("dim_crime_head", heads),
        ("fact_ipc_crime", fact),
        ("fact_unit_year", unit_year),
    ]:
        df.to_csv(PROCESSED / f"{name}.csv", index=False)
        print(f"{name}: {len(df):,} rows")

    # Sanity check you can compare with the report: state total IPC crimes per year
    grand_total_key = heads.loc[
        heads["crime_head_code"] == "total_cognizable_ipc", "crime_head_key"
    ].item()
    totals = fact[fact["crime_head_key"] == grand_total_key].groupby("year_key")["incidence"].sum()
    print(
        "Total cognizable IPC crimes by year:", ", ".join(f"{y}: {v:,}" for y, v in totals.items())
    )
    population = unit_year.groupby("year_key")["projected_population_lakhs"].sum()
    print(
        "Population of all units (lakhs):",
        ", ".join(f"{y}: {v:,.1f}" for y, v in population.items()),
    )


if __name__ == "__main__":
    main()
