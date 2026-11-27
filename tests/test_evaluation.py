"""The benchmark scorer decides the accuracy number on the CV, so it is tested too."""

from bi_copilot.evaluation import is_ordered, results_match


def test_extra_columns_and_column_order_are_fine():
    gold = [("Chennai", 3333)]
    predicted = [(3333, "chennai", 12.5)]
    assert results_match(predicted, gold, ordered=True)


def test_numbers_are_compared_to_one_decimal():
    assert results_match([(243.66,)], [(243.7,)], ordered=False)
    assert not results_match([(243.9,)], [(243.7,)], ordered=False)


def test_ranking_order_matters_for_top_n():
    gold = [("Chennai", 3333), ("Chengalpattu", 1654)]
    swapped = [("Chengalpattu", 1654), ("Chennai", 3333)]
    assert not results_match(swapped, gold, ordered=True)
    assert results_match(swapped, gold, ordered=False)


def test_row_count_must_match():
    assert not results_match([(1,), (2,)], [(1,)], ordered=False)


def test_each_gold_row_needs_its_own_predicted_row():
    assert not results_match([(5,), (6,)], [(5,), (5,)], ordered=False)


def test_ordered_only_for_top():
    assert is_ordered("SELECT TOP 5 x FROM t ORDER BY x")
    assert not is_ordered("SELECT year_key, x FROM t ORDER BY year_key")
