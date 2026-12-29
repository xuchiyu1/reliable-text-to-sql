# Metric search, tested on the committed index (docs/metric_tags.tsv): no database and no API needed.
import pytest
from metrics import alternate, hint, search, words


def found(question, k=15):
    return [row["tag"] for row in search(question, k)]


def test_words_splits_camel_case_and_plurals():
    assert words("InventoryNet") == ["inventory", "net"]
    assert words("What were the dividends of Baxter?") == ["dividend", "baxter"]


def test_exact_metric_comes_first():
    assert found("How much inventory did Stryker have?")[0] == "InventoryNet"


def test_finds_every_tag_of_a_split_metric():
    # R&D is reported under two tags; the model used to know only the first one (eval case v06)
    tags = found("Which company spent the most on research and development?")
    assert "ResearchAndDevelopmentExpense" in tags
    assert "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost" in tags


@pytest.mark.xfail(reason="keyword search misses synonyms: SEC calls it 'payments to acquire property, plant and equipment'", strict=True)
def test_synonym_capital_expenditures():
    assert "PaymentsToAcquirePropertyPlantAndEquipment" in found("How much did Dexcom spend on capital expenditures?")


def test_hint_all_lists_every_tag_and_unknown_mode_is_an_error():
    assert hint("anything", "all").count("\n- ") == 559
    with pytest.raises(ValueError):
        hint("anything", "typo")


def test_alternate_takes_turns_without_repeats():
    a, b, c = {"tag": "a"}, {"tag": "b"}, {"tag": "c"}
    assert alternate([a, b], [b, c], k=10) == [a, b, c]
    assert alternate([a, b], [c], k=2) == [a, c]
    assert alternate([], [c]) == [c]
