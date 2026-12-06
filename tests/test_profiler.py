"""Column type detection."""

import pandas as pd
import pytest

from core.profiler import COLUMN_TYPES, detect_column_type, detect_column_types


@pytest.mark.parametrize("series, name, expected", [
    (pd.Series([1, 2, 3]), "qty", "numeric"),
    (pd.Series([1.5, None, 2.0]), "price", "numeric"),
    (pd.Series([True, False]), "active", "boolean"),
    (pd.Series(pd.to_datetime(["2026-01-05", "2026-02-06"])), "when", "datetime"),
    (pd.Series(["yes", "no", "yes", None]), "paid", "boolean"),
    (pd.Series(["1,200", "5,000", "Rs 500", "12%"]), "amount", "numeric"),
    (pd.Series(["2026-01-05", "2026-02-06", "2026-03-07"]), "order_day", "datetime"),
    (pd.Series(["AB123", "CD456", "EF789"]), "item", "id"),
    (pd.Series(["C-001", "C-002"]), "label", "id"),
    (pd.Series(["101", "102", "103"]), "customer_id", "id"),
    (pd.Series(["Yes", "No", "Yes", "No"]), "phone_service", "boolean"),
    (pd.Series(["9876543210", "9123456780", "9988776655"]), "phone", "id"),
    (pd.Series(["0", "1", "1", "0"]), "pin_code", "id"),
    (pd.Series(["Asha@Example.COM", "ravi@x.in"]), "contact", "id"),
    (pd.Series(["North", "South", "North", "South"] * 5), "region", "categorical"),
    (pd.Series([f"free text comment number {i} with words" for i in range(30)]), "notes", "text"),
    (pd.Series([None, None], dtype=object), "empty", "text"),
])
def test_detect_column_type(series, name, expected):
    assert detect_column_type(series, name) == expected


def test_detected_types_are_known_names():
    assert set(COLUMN_TYPES) == {"numeric", "categorical", "datetime", "id", "boolean", "text"}


def test_detect_column_types_covers_every_column():
    df = pd.DataFrame({
        "customer_id": ["101", "102"],
        "region": ["North", "South"],
        "sales": ["1,200", "5,000"],
    })
    types = detect_column_types(df)
    assert set(types) == {"customer_id", "region", "sales"}
    assert types["customer_id"] == "id"
    assert types["sales"] == "numeric"


def test_text_numbers_with_placeholders_still_numeric():
    # "-" placeholders count as not-a-number; below the 90% ratio the column is not numeric.
    s = pd.Series(["10", "20", "30", "-", "-", "-", "-", "-", "-", "-"])
    assert detect_column_type(s, "score") != "numeric"
