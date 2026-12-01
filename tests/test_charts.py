"""Chart choice is pure logic on the result's shape, so it is easy to pin down with tests."""

from bi_copilot.charts import choose_chart


def test_years_give_a_line_chart():
    spec = choose_chart(["year_key", "cases"], [(2019, 5), (2020, 7), (2021, 6)])
    assert spec.kind == "line"
    assert (spec.x, spec.y) == ("year_key", "cases")


def test_names_give_a_bar_chart():
    spec = choose_chart(["revenue_district", "cases"], [("Chennai", 3333), ("Madurai", 1101)])
    assert spec.kind == "bar"
    assert (spec.x, spec.y) == ("revenue_district", "cases")


def test_a_single_value_gets_no_chart():
    assert choose_chart(["total"], [(203804,)]) is None
    assert choose_chart(["district", "cases"], [("Chennai", 3333)]) is None


def test_too_many_bars_falls_back_to_the_table():
    rows = [(f"Unit {i}", i) for i in range(40)]
    assert choose_chart(["unit", "cases"], rows) is None


def test_year_column_is_found_by_its_values_too():
    spec = choose_chart(["yr", "rate"], [(2021, 422.1), (2022, 252.8), (2023, 264.9)])
    assert spec.kind == "line"


def test_text_without_numbers_gets_no_chart():
    assert choose_chart(["unit", "type"], [("Avadi", "city"), ("Salem", "district")]) is None


def test_titles_are_readable():
    spec = choose_chart(["year_key", "ipc_cases"], [(2019, 5), (2020, 7)])
    assert spec.title == "IPC cases by year"
    rows = [("Chennai", 1.0), ("Salem", 2.0)]
    spec = choose_chart(["revenue_district", "ipc_rate_per_lakh"], rows)
    assert spec.title == "IPC rate per lakh people by revenue district"


def test_bar_chart_plots_the_column_the_ranking_is_sorted_by():
    # Top districts by rate: cases come first but are not in order, the rate is
    rows = [("Kancheepuram", 6409, 660.7), ("Tirunelveli", 8968, 506.7), ("Theni", 4683, 352.1)]
    spec = choose_chart(["revenue_district", "ipc_cases", "ipc_rate_per_lakh"], rows)
    assert spec.y == "ipc_rate_per_lakh"
