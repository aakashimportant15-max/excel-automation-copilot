"""Shared text helpers: number/bool parsing, missing tokens, names."""

import numpy as np
import pytest

from core.text_utils import (
    DEFAULT_MISSING_TOKENS,
    is_bool_word,
    is_missing,
    is_missing_token,
    parse_bool,
    parse_number,
    standardize_text_value,
    to_snake,
    unique_names,
)


@pytest.mark.parametrize("raw, expected", [
    ("1200", 1200.0),
    ("1,200", 1200.0),
    ("₹1,20,000", 120000.0),
    ("Rs. 500", 500.0),
    ("$1,000.50", 1000.5),
    ("(300)", -300.0),
    ("-42", -42.0),
    ("+12.5", 12.5),
    ("-.5", -0.5),
    ("12%", 0.12),
    ("0", 0.0),
    (" 7 ", 7.0),
    (5, 5.0),
    (np.int64(5), 5.0),
    (3.5, 3.5),
])
def test_parse_number_accepts_common_forms(raw, expected):
    assert parse_number(raw) == pytest.approx(expected)


@pytest.mark.parametrize("raw", [
    "1,2",        # wrong grouping
    "007",        # leading zero: a code, not a number
    "00",
    "abc",
    "",
    "   ",
    "-",
    "(abc)",
    None,
    np.nan,
    True,         # bools are not numbers here
    ["1"],
])
def test_parse_number_rejects_non_numbers(raw):
    assert parse_number(raw) is None


def test_is_missing():
    assert is_missing(None)
    assert is_missing(np.nan)
    assert not is_missing(0)
    assert not is_missing("")


def test_missing_tokens_are_case_and_space_insensitive():
    assert is_missing_token(" NA ", DEFAULT_MISSING_TOKENS)
    assert is_missing_token("n/a", DEFAULT_MISSING_TOKENS)
    assert is_missing_token("", DEFAULT_MISSING_TOKENS)
    assert not is_missing_token("Nagpur", DEFAULT_MISSING_TOKENS)
    assert not is_missing_token(None, DEFAULT_MISSING_TOKENS)


@pytest.mark.parametrize("raw, expected", [
    ("Yes", True), ("n", False), (" TRUE ", True), ("f", False),
    (True, True), ("maybe", None), (1, None), ("1", True), ("0", False),
])
def test_parse_bool(raw, expected):
    assert parse_bool(raw) is expected


def test_is_bool_word():
    assert is_bool_word("Y")
    assert not is_bool_word("maybe")
    assert not is_bool_word(1)


@pytest.mark.parametrize("value, case, expected", [
    ("  hello   world ", "title", "Hello World"),
    ("abc", "upper", "ABC"),
    ("ABC", "lower", "abc"),
    ("  Keep  Case ", "none", "Keep Case"),
    (12, "title", 12),
    # sentence case is deliberate wording: kept; all-lower / all-upper are fixed
    ("Good performer", "title", "Good performer"),
    ("On leave", "title", "On leave"),
    ("amit sharma", "title", "Amit Sharma"),
    ("ANJALI IYER", "title", "Anjali Iyer"),
])
def test_standardize_text_value(value, case, expected):
    assert standardize_text_value(value, case) == expected


@pytest.mark.parametrize("raw, expected", [
    ("Sales Amount (Rs)", "sales_amount_rs"),
    ("CustomerID", "customer_id"),
    ("  Café Name ", "cafe_name"),
    ("!!!", "column"),
    ("order-no.", "order_no"),
])
def test_to_snake(raw, expected):
    assert to_snake(raw) == expected


def test_unique_names_suffixes_repeats():
    assert unique_names(["a", "b", "a"]) == ["a", "b", "a_2"]


def test_unique_names_never_clashes_with_existing_names():
    assert unique_names(["a", "a", "a_2"]) == ["a", "a_3", "a_2"]


def test_default_keep_list_keeps_dsl_in_title_case():
    from core.config import load_config
    keep = load_config()["text"]["keep_upper"]
    assert standardize_text_value("DSL", "title", keep) == "DSL"
    assert standardize_text_value("DSL service", "title", keep) == "DSL Service"
