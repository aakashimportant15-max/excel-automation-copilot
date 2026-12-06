import pytest

from core.data_dictionary import (
    DictionaryError,
    clean_dictionary,
    clean_entry,
    meaning_of,
    suggest_dictionary,
    suggest_meaning,
)


def test_clean_entry_keeps_text_and_collapses_spaces():
    out = clean_entry("Amount", {"meaning": "  Sale   value ", "unit": "INR", "notes": ""})
    assert out == {"meaning": "Sale value", "unit": "INR", "notes": ""}


def test_missing_fields_default_to_blank():
    assert clean_entry("Amount", {"meaning": "x"}) == {"meaning": "x", "unit": "", "notes": ""}


@pytest.mark.parametrize("entry, message", [
    ("text", "Entry for column 'Amount' must be an object."),
    ({"colour": "red"}, "Unknown fields for column 'Amount': colour."),
    ({"meaning": 5}, "'meaning' for column 'Amount' must be text."),
    ({"unit": "x" * 21}, "'unit' for column 'Amount' is longer than 20 characters."),
])
def test_bad_entries_are_refused(entry, message):
    with pytest.raises(DictionaryError) as err:
        clean_entry("Amount", entry)
    assert str(err.value) == message


def test_clean_dictionary_drops_blank_entries_and_accepts_none():
    data = {"Amount": {"meaning": "Sale", "unit": "", "notes": ""},
            "Region": {"meaning": " ", "unit": "", "notes": ""}}
    assert clean_dictionary(data) == {"Amount": {"meaning": "Sale", "unit": "", "notes": ""}}
    assert clean_dictionary(None) == {}


@pytest.mark.parametrize("data, message", [
    (["Amount"], "The dictionary must map column names to entries."),
    ({"  ": {"meaning": "x"}}, "Column names in the dictionary must be non-empty text."),
    ({3: {"meaning": "x"}}, "Column names in the dictionary must be non-empty text."),
])
def test_clean_dictionary_refuses_bad_shapes(data, message):
    with pytest.raises(DictionaryError) as err:
        clean_dictionary(data)
    assert str(err.value) == message


@pytest.mark.parametrize("column, meaning", [
    ("customer_id", "Customer id"),
    ("TotalAmount", "Total amount"),
    ("order-date", "Order date"),
    ("  Region  ", "Region"),
    ("", ""),
])
def test_suggest_meaning_from_name(column, meaning):
    assert suggest_meaning(column) == meaning


def test_suggest_dictionary_fills_meaning_only():
    out = suggest_dictionary(["Amount", "order_id"])
    assert out == {
        "Amount": {"meaning": "Amount", "unit": "", "notes": ""},
        "order_id": {"meaning": "Order id", "unit": "", "notes": ""},
    }


def test_meaning_of_returns_blank_when_missing():
    dictionary = {"Amount": {"meaning": "Sale value", "unit": "", "notes": ""}}
    assert meaning_of(dictionary, "Amount") == "Sale value"
    assert meaning_of(dictionary, "Region") == ""
