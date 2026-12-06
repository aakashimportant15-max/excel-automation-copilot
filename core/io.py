"""Read uploaded CSV/Excel files and write the cleaned workbook. Originals are never changed."""

from __future__ import annotations

import csv
import io
import itertools
from datetime import date
from pathlib import Path

import pandas as pd

from core.profiler import is_id_name
from core.text_utils import parse_number, unique_names

SUPPORTED = (".csv", ".xlsx", ".xlsm")
MAX_ROWS = 200_000
HEADER_SCAN_ROWS = 20
_PLAIN_NUMBER = r"-?(?:0|[1-9]\d*)(?:\.\d+)?"  # no leading zeros
_WHOLE_NUMBER = r"-?(?:0|[1-9]\d*)"
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # encrypted OOXML files are OLE containers


def read_table(source: str | Path | bytes, filename: str | None = None,
               max_rows: int = MAX_ROWS) -> pd.DataFrame:
    if isinstance(source, (str, Path)):
        path = Path(source)
        filename = filename or path.name
        data = path.read_bytes()
    else:
        data = source
    suffix = Path(filename or "").suffix.lower()
    if suffix not in SUPPORTED:
        raise ValueError(f"Unsupported file type '{suffix or '?'}'. Use CSV or XLSX "
                         "(save old .xls files as .xlsx first).")
    if suffix != ".csv" and data[:8] == _OLE_MAGIC:
        raise ValueError(f"'{filename}' is password-protected or encrypted. Remove the password "
                         "in Excel (File > Info > Protect Workbook) and upload it again.")
    try:
        if suffix == ".csv":
            df = _read_csv(data)
        else:
            df = _read_excel(data)
    except ValueError:
        raise
    except Exception as exc:  # corrupt file, unsupported workbook, etc.
        raise ValueError(f"Could not read '{filename}': {exc}") from exc
    if len(df) > max_rows:
        raise ValueError(f"'{filename}' has {len(df):,} rows; the limit is {max_rows:,}. "
                         "Split the file or filter it before cleaning.")
    df.columns = _clean_headers(df.columns)
    return df


def _find_header(raw: pd.DataFrame) -> int:
    """Row index of the header: first early row that has (almost) every column filled with text."""
    counts = raw.notna().sum(axis=1)
    if counts.max() == 0:
        return 0
    width = max(2, 0.6 * counts.max())  # a header may leave a cell blank (A4)
    for idx, row in raw.iterrows():
        values = row.dropna()
        if len(values) >= width and all(_is_header_text(v) for v in values):
            return int(idx)
    return 0


def _is_header_text(value) -> bool:
    """Header cells are text. A number, even as CSV text, marks a data row."""
    return isinstance(value, str) and parse_number(value) is None


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _read_csv(data: bytes) -> pd.DataFrame:
    text = _decode(data)
    # The csv module scans the first rows; unlike pandas it accepts title lines with fewer fields.
    rows = list(itertools.islice(csv.reader(io.StringIO(text)), HEADER_SCAN_ROWS))
    raw = pd.DataFrame([[v if v != "" else None for v in row] for row in rows], dtype=object)
    header = _find_header(raw)
    # Read everything as text so pandas never drops leading zeros (phone, codes) or hides "NA".
    df = pd.read_csv(io.StringIO(text), header=0, skiprows=header, dtype=str,
                     keep_default_na=False, na_values=[""])
    names = _fit_names(rows[header] if header < len(rows) else [], len(df.columns))
    for i, name in enumerate(names):
        df.isetitem(i, _typed_column(df.iloc[:, i], name))
    df.columns = names
    return df


def _typed_column(values: pd.Series, name) -> pd.Series:
    """Plain numbers become numeric; ID-like headers (phone, PIN, ref) stay text. Whole numbers
    become nullable integers, so a blank cell does not turn 5 into 5.0."""
    present = values.dropna()
    if not len(present) or is_id_name(name) or not present.str.fullmatch(_PLAIN_NUMBER).all():
        return values
    numbers = pd.to_numeric(values)
    if present.str.fullmatch(_WHOLE_NUMBER).all():
        return numbers.astype("Int64")
    return numbers


def _read_excel(data: bytes) -> pd.DataFrame:
    raw = pd.read_excel(io.BytesIO(data), sheet_name=0, header=None, nrows=HEADER_SCAN_ROWS)
    header = _find_header(raw)
    data = _unmerge_cells(data)
    df = pd.read_excel(io.BytesIO(data), sheet_name=0, header=header)
    head = pd.read_excel(io.BytesIO(data), sheet_name=0, header=None, nrows=header + 1)
    df.columns = _fit_names(head.iloc[header].tolist() if len(head) > header else [], len(df.columns))
    for i in range(df.shape[1]):
        column = df.iloc[:, i]
        if pd.api.types.is_float_dtype(column) and column.notna().any() and (column.dropna() % 1 == 0).all():
            df.isetitem(i, column.astype("Int64"))  # Excel gives 5.0 when a column has blanks
    return df


def _fit_names(row, width: int) -> list:
    """Header names taken from the header row itself. pandas renames repeats to 'Phone.1', which
    would turn into 'phone_1' instead of the 'phone_2' the user sees in the file."""
    names = [None if v == "" else v for v in list(row)[:width]]
    return names + [None] * (width - len(names))


def _unmerge_cells(data: bytes) -> bytes:
    """Copy each merged cell's value into every cell it covers, so pandas sees the value on each row."""
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data))
    ws = wb.worksheets[0]
    ranges = list(ws.merged_cells.ranges)
    if not ranges:
        return data
    for rng in ranges:
        top_left = ws.cell(rng.min_row, rng.min_col).value
        ws.unmerge_cells(str(rng))
        for row in ws.iter_rows(min_row=rng.min_row, max_row=rng.max_row,
                                min_col=rng.min_col, max_col=rng.max_col):
            for cell in row:
                cell.value = top_left
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _clean_headers(columns) -> list[str]:
    names = []
    for i, col in enumerate(columns, start=1):
        if isinstance(col, float) and col.is_integer():
            col = int(col)  # Excel stores 2025 as 2025.0 when a column has blanks
        text = "" if col is None or (isinstance(col, float) and pd.isna(col)) else str(col).strip()
        names.append(text or f"column_{i}")
    return unique_names(names)


def output_path(out_dir: str | Path, source_name: str) -> Path:
    """<name>_cleaned_<YYYY-MM-DD>.xlsx, with _2, _3... instead of overwriting."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{Path(source_name).stem}_cleaned_{date.today():%Y-%m-%d}"
    candidate = out_dir / f"{stem}.xlsx"
    counter = 2
    while candidate.exists():
        candidate = out_dir / f"{stem}_{counter}.xlsx"
        counter += 1
    return candidate


def write_workbook(path: Path, df: pd.DataFrame, extra_sheets: dict[str, pd.DataFrame]) -> Path:
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Cleaned", index=False)
        for name, sheet in extra_sheets.items():
            sheet.to_excel(writer, sheet_name=name[:31], index=False)
    return path
