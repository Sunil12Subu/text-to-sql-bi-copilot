"""Retrieval should surface the right crime heads and KPIs for typical questions."""

import pytest

from bi_copilot.semantic import SemanticLayer, tokens


@pytest.fixture(scope="module")
def semantic():
    return SemanticLayer()


def test_tokens_handle_plurals_and_stopwords():
    assert tokens("How many Murders and thefts?") == ["murder", "theft"]


@pytest.mark.parametrize(
    ("question", "expected_head"),
    [
        ("How many motor vehicle thefts in Chennai?", "motor_vehicle_theft"),
        ("Murder rate by district", "murder"),
        ("dowry deaths in 2022", "dowry_deaths"),
        ("cruelty by husband cases", "cruelty_by_husband_or_relatives"),
    ],
)
def test_relevant_crime_heads_are_retrieved(semantic, question, expected_head):
    assert expected_head in semantic.retrieve(question).crime_head_codes


def test_parents_and_grand_total_are_always_included(semantic):
    codes = semantic.retrieve("motor vehicle theft").crime_head_codes
    assert {"theft_total", "property_total", "total_cognizable_ipc"} <= set(codes)


@pytest.mark.parametrize(
    ("question", "expected_kpi"),
    [
        ("Which is the most dangerous district by crime rate?", "district_rate_ranking"),
        ("What share of crimes are thefts?", "share_of_total"),
        ("How did theft change from last year?", "yoy_change_pct"),
    ],
)
def test_relevant_kpis_are_retrieved(semantic, question, expected_kpi):
    assert expected_kpi in semantic.retrieve(question).kpi_ids
