"""File reading and writing safety."""

import io as _io

import pandas as pd
import pytest

from core import io as cio


def _xlsx_bytes(rows, merge=None):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    if merge:
        ws.merge_cells(merge)
    buf = _io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_csv_plain_header_read():
    df = cio.read_table(b"Name,Amount\nAsha,1200\nRavi,300\n", "a.csv")
    assert list(df.columns) == ["Name", "Amount"]
    assert len(df) == 2


def test_xlsx_header_detected_below_title_rows():
    data = _xlsx_bytes([
        ["Monthly sales report"],
        [None],
        ["Region", "Sales"],
        ["North", 100],
        ["South", 200],
    ])
    df = cio.read_table(data, "report.xlsx")
    assert list(df.columns) == ["Region", "Sales"]
    assert df["Sales"].tolist() == [100, 200]


def test_merged_cells_filled_from_top_left():
    data = _xlsx_bytes([
        ["Region", "Sales"],
        ["North", 100],
        [None, 200],
    ], merge="A2:A3")
    df = cio.read_table(data, "merged.xlsx")
    assert df["Region"].tolist() == ["North", "North"]


def test_blank_and_duplicate_headers_are_cleaned():
    df = cio.read_table(b"a,,a\n1,2,3\n", "h.csv")
    assert len(set(df.columns)) == len(df.columns)
    assert all(str(c).strip() for c in df.columns)


def test_repeated_headers_follow_file_order_not_pandas_suffix():
    # Regression: pandas names the repeats 'Phone.1'; the file says 'phone' twice.
    df = cio.read_table(b"Name,Phone,Phone,Amount,Amount\nA,1,2,3,4\n", "h.csv")
    assert list(df.columns) == ["Name", "Phone", "Phone_2", "Amount", "Amount_2"]


def test_size_cap_rejects_large_file():
    csv = b"a\n1\n2\n3\n"
    with pytest.raises(ValueError, match="limit"):
        cio.read_table(csv, "big.csv", max_rows=2)


def test_password_protected_file_gets_clear_error():
    # OLE2 magic header is what encrypted Office files use.
    fake = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100
    with pytest.raises(ValueError, match="password"):
        cio.read_table(fake, "secret.xlsx")


def test_unsupported_extension_rejected():
    with pytest.raises(ValueError, match="Unsupported"):
        cio.read_table(b"x", "notes.txt")


def test_output_path_never_overwrites(tmp_path):
    first = cio.output_path(tmp_path, "sales.xlsx")
    first.write_bytes(b"existing")
    second = cio.output_path(tmp_path, "sales.xlsx")
    assert second != first
    assert first.read_bytes() == b"existing"


def test_write_workbook_creates_file(tmp_path):
    target = cio.output_path(tmp_path, "sales.xlsx")
    cio.write_workbook(target, pd.DataFrame({"a": [1, 2]}), {"Log": pd.DataFrame({"b": [3]})})
    assert target.exists()
    assert pd.read_excel(target, sheet_name=0)["a"].tolist() == [1, 2]
    assert pd.read_excel(target, sheet_name="Log")["b"].tolist() == [3]


def test_csv_keeps_leading_zeros_and_placeholders_as_text():
    csv = b"Code,Phone,Qty,Note\n007,09876543210,3,NA\n008,08123456789,4,\n"
    df = cio.read_table(csv, "codes.csv")
    assert df["Phone"].tolist() == ["09876543210", "08123456789"]
    assert df["Code"].tolist() == ["007", "008"]
    assert df["Note"].iloc[0] == "NA"
    assert df["Note"].isna().iloc[1]
    assert pd.api.types.is_numeric_dtype(df["Qty"])


def test_csv_with_title_line_before_header():
    csv = b"Report title\nRegion,Sales\nNorth,100\nSouth,200\n"
    df = cio.read_table(csv, "titled.csv")
    assert list(df.columns) == ["Region", "Sales"]
