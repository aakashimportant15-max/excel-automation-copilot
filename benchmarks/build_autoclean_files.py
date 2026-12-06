"""Build the synthetic Auto Clean benchmark (blueprint B1). Deterministic: seed 42.

Writes, under benchmarks/autoclean_files/:
  NN_<name>.csv / .xlsx   messy input files
  gold/NN_<name>.csv      expected cleaned table (rows Auto Clean should remove are absent)
  issues/NN_<name>.json   injected issues: expect = fix | keep | suggest, plus expected types

The gold is written from the clean values used to build each file, never from engine output.
Run from the project root:  python benchmarks/build_autoclean_files.py
"""

from __future__ import annotations

import json
import random
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

SEED = 42
OUT = Path(__file__).resolve().parent / "autoclean_files"

FIRST = ["Ram", "Sita", "Amit", "Priya", "Rahul", "Neha", "Vikram", "Anjali", "Suresh", "Kavya"]
LAST = ["Kumar", "Devi", "Sharma", "Patel", "Singh", "Verma", "Reddy", "Iyer", "Das", "Gupta"]
CITIES = ["New Delhi", "Mumbai", "Pune", "Chennai", "Kolkata", "Jaipur", "Hyderabad", "Bengaluru", "New York"]
PRODUCTS = ["Boat Headphones", "Dell Laptop", "Canon Printer", "Lenovo Tablet", "Samsung Phone", "iPhone 15"]
PRICES = [499, 1299, 2499, 8999, 15999, 45000, 125000, 250000]
COMPANIES = ["Tata Traders", "Bharat Supplies", "Sunrise Metals", "Green Leaf Foods", "Metro Packaging", "Om Enterprises"]
DEPTS = ["Sales", "Finance", "Operations", "HR", "IT"]


def person(i: int) -> str:
    """Unique full name for row i (0..29)."""
    return f"{FIRST[i % 10]} {LAST[(i // 10 + i) % 10]}"


def inr(n: int) -> str:
    """Indian lakh grouping: 125000 -> '1,25,000', 1299 -> '1,299'."""
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    groups.insert(0, head)
    return ",".join(groups) + "," + tail


def _s(value) -> str:
    return "" if value is None else str(value)


class Bench:
    """One benchmark file: raw rows, gold rows (None = removed by Auto Clean) and injected issues."""

    def __init__(self, name, description, raw_headers, gold_headers, types, ext="csv", writer=None):
        self.name = name
        self.description = description
        self.raw_headers = raw_headers
        self.gold_headers = gold_headers
        self.types = types
        self.ext = ext
        self.writer = writer
        self.preamble: list[list] = []  # Excel only: rows above the header
        self.merges: list[str] = []  # Excel only: merged ranges
        self.raw: list[list] = []
        self.gold: list[list | None] = []
        self.issues: list[dict] = []

    def row(self, raw, gold):
        assert len(raw) == len(self.raw_headers), raw
        assert len(gold) == len(self.gold_headers), gold
        self.raw.append(list(raw))
        self.gold.append(list(gold))

    def removed(self, raw):
        """A blank row or an exact/normalised duplicate: present in the input, absent from the gold."""
        assert len(raw) == len(self.raw_headers), raw
        self.raw.append(list(raw))
        self.gold.append(None)

    def issue(self, kind, expect, count, column=None, note=""):
        assert expect in ("fix", "keep", "suggest"), expect
        self.issues.append({"type": kind, "expect": expect, "column": column, "count": count, "note": note})

    def save(self):
        if self.writer:
            self.writer(self)
        else:
            pd.DataFrame(self.raw, columns=self.raw_headers, dtype=object).to_csv(
                OUT / f"{self.name}.{self.ext}", index=False)
        gold_rows = [g for g in self.gold if g is not None]
        pd.DataFrame(gold_rows, columns=self.gold_headers, dtype=object).to_csv(
            OUT / "gold" / f"{self.name}.csv", index=False)
        meta = {
            "name": self.name,
            "input": f"{self.name}.{self.ext}",
            "gold": f"gold/{self.name}.csv",
            "description": self.description,
            "rows_in": len(self.raw),
            "rows_expected": len(gold_rows),
            "expected_types": self.types,
            "issues": self.issues,
        }
        path = OUT / "issues" / f"{self.name}.json"
        path.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_excel(b: Bench) -> None:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Sales"
    for row in b.preamble:
        ws.append(row)
    ws.append(b.raw_headers)
    for row in b.raw:
        ws.append(row)
    for cells in b.merges:
        ws.merge_cells(cells)
    wb.save(OUT / f"{b.name}.{b.ext}")


def customers_basic() -> Bench:
    rng = random.Random(SEED + 1)
    n = 30
    b = Bench(
        "01_customers_basic",
        "Customers with name and city casing, padded names, yes/no flags, duplicate rows and blank rows. "
        "Customer IDs are lower case in some rows and must not change.",
        ["Customer ID", "Customer Name", "City", "Email", "Active"],
        ["customer_id", "customer_name", "city", "email", "active"],
        {"customer_id": "text", "customer_name": "text", "city": "text", "email": "text", "active": "boolean"},
    )
    order = list(range(n))
    rng.shuffle(order)
    upper_name, lower_name, space_name = set(order[0:6]), set(order[6:11]), set(order[11:15])
    lower_id = set(rng.sample(range(n), 8))
    upper_email = set(rng.sample(range(n), 3))
    city_upper, city_lower = {0, 1, 2, 3}, {4, 6, 7}
    ny_row = 5
    dup_rows = set(rng.sample(range(n), 3))
    for i in range(n):
        cid = f"CU-{1001 + i}"
        name = person(i)
        city = "NY" if i == ny_row else CITIES[i % len(CITIES)]
        email = f"{FIRST[i % 10].lower()}.{LAST[(i // 10 + i) % 10].lower()}{i + 1}@example.com"
        active = rng.random() < 0.7
        raw_active = rng.choice(["yes", "Y", "TRUE", "1"] if active else ["no", "N", "FALSE", "0"])

        raw_id = cid.lower() if i in lower_id else cid
        if i in upper_name:
            raw_name = name.upper()
        elif i in lower_name:
            raw_name = name.lower()
        elif i in space_name:
            raw_name = f"  {name.replace(' ', '   ')} "
        else:
            raw_name = name
        if i in city_upper:
            raw_city = city.upper()
        elif i in city_lower:
            raw_city = city.lower()
        else:
            raw_city = city
        raw_email = email.upper() if i in upper_email else email

        raw_row = [raw_id, raw_name, raw_city, raw_email, raw_active]
        b.row(raw_row, [raw_id, name, city, raw_email, "True" if active else "False"])
        if i in dup_rows:
            b.removed(raw_row)
        if i == 4:
            b.removed([None] * 5)
    b.removed([None] * 5)

    b.issue("id_case", "keep", len(lower_id), "customer_id", "lower-case IDs must not be changed")
    b.issue("case_mismatch", "fix", len(upper_name) + len(lower_name), "customer_name")
    b.issue("extra_spaces", "fix", len(space_name), "customer_name", "leading, trailing and doubled spaces")
    b.issue("case_mismatch", "fix", len(city_upper) + len(city_lower), "city")
    b.issue("upper_abbreviation", "keep", 1, "city", "NY must stay upper case")
    b.issue("email_case", "keep", len(upper_email), "email", "emails are never case-changed")
    b.issue("boolean_variants", "fix", n, "active", "yes/Y/TRUE/1 and no/N/FALSE/0 become True/False")
    b.issue("duplicate_rows", "fix", len(dup_rows), None, "exact duplicate rows")
    b.issue("blank_rows", "fix", 2)
    return b


def sales_text_numbers() -> Bench:
    rng = random.Random(SEED + 2)
    n = 30
    b = Bench(
        "02_sales_text_numbers",
        "Sales with rupee text amounts, placeholder tokens, mixed product casing and a product name "
        "whose capital letter must stay.",
        ["Order ID", "Product", "Qty", "Unit Price", "Total Amount"],
        ["order_id", "product", "qty", "unit_price", "total_amount"],
        {"order_id": "text", "product": "text", "qty": "numeric", "unit_price": "numeric",
         "total_amount": "numeric"},
    )
    plain_price_rows = set(rng.sample(range(n), 6))
    case_rows = price_text = 0
    for i in range(n):
        product = PRODUCTS[i % len(PRODUCTS)]
        qty = 1 + (i * 7) % 9
        price = rng.choice(PRICES)
        total = qty * price

        if product in ("Boat Headphones", "Lenovo Tablet"):
            raw_product = product.upper()
        elif product in ("Dell Laptop", "Canon Printer"):
            raw_product = product.lower()
        else:
            raw_product = product
        if product != raw_product:
            case_rows += 1

        if i == 3:
            raw_price, gold_price = "NA", None
        elif i in plain_price_rows:
            raw_price, gold_price = str(price), price
        else:
            raw_price, gold_price = "₹" + inr(price), price
            price_text += 1

        if i == 7:
            raw_total, gold_total = "-", None
        else:
            raw_total, gold_total = "₹" + inr(total), total

        if i == 11:
            raw_qty, gold_qty = "N/A", None
        else:
            raw_qty, gold_qty = qty, qty

        b.row([f"ORD-{2001 + i}", raw_product, raw_qty, raw_price, raw_total],
              [f"ORD-{2001 + i}", product, gold_qty, gold_price, gold_total])

    b.issue("case_mismatch", "fix", case_rows, "product")
    b.issue("mixed_case_word", "keep", sum(1 for i in range(n) if i % len(PRODUCTS) == 5), "product",
            "iPhone keeps its capital P")
    b.issue("text_number", "fix", price_text, "unit_price", "rupee text and plain text numbers")
    b.issue("text_number", "fix", n - 1, "total_amount", "rupee text numbers")
    b.issue("placeholder", "fix", 3, None, "NA in unit_price, - in total_amount, N/A in qty")
    return b


def dates_mixed() -> Bench:
    rng = random.Random(SEED + 3)
    n = 30
    b = Bench(
        "03_dates_mixed",
        "Order dates in ISO, dd/mm/yyyy and dd-mm-yyyy; delivery dates that are ambiguous (both parts <= 12) "
        "and must not be guessed.",
        ["Order Date", "Delivery Date", "Customer"],
        ["order_date", "delivery_date", "customer"],
        {"order_date": "date", "delivery_date": "text", "customer": "text"},
    )
    non_iso = 0
    for i in range(n):
        d = date(2025, 1, 1) + timedelta(days=rng.randint(0, 150))
        if i % 3 == 0:
            raw_order = d.isoformat()
        else:
            if d.day <= 12:
                d = d.replace(day=d.day + 12)  # day > 12 proves day-first for the column
            sep = "/" if i % 3 == 1 else "-"
            raw_order = f"{d.day:02d}{sep}{d.month:02d}{sep}{d.year}"
            non_iso += 1
        m = rng.randint(1, 12)
        dd = rng.choice([x for x in range(1, 13) if x != m])
        raw_delivery = f"{m:02d}/{dd:02d}/2025"
        b.row([raw_order, raw_delivery, person(i)], [d.isoformat(), raw_delivery, person(i)])
        if i == 9:
            b.removed([None] * 3)
    b.removed([None] * 3)

    b.issue("mixed_dates", "fix", non_iso, "order_date", "dd/mm/yyyy and dd-mm-yyyy become ISO; ISO kept")
    b.issue("ambiguous_dates", "suggest", n, "delivery_date", "01/02/2025 style: never guessed; R4 suggestion")
    b.issue("blank_rows", "fix", 2)
    return b


def duplicates_heavy() -> Bench:
    rng = random.Random(SEED + 4)
    b = Bench(
        "04_duplicates_heavy",
        "Exact duplicates, duplicates that appear only after case/space cleanup, and near-duplicates "
        "(same person, different ID) that must be suggested but not removed.",
        ["Customer ID", "Name", "City", "Phone"],
        ["customer_id", "name", "city", "phone"],
        {"customer_id": "text", "name": "text", "city": "text", "phone": "text"},
    )
    base = []
    for i in range(26):
        base.append([f"CUST-{5001 + i}", person(i), CITIES[i % 8], f"9{rng.randint(100000000, 999999999)}"])
    exact = set(rng.sample(range(26), 8))
    normalised = rng.sample([i for i in range(26) if i not in exact], 2)
    near = rng.sample(range(26), 2)

    for i, (cid, name, city, phone) in enumerate(base):
        b.row([cid, name, city, phone], [cid, name, city, phone])
        if i in exact:
            b.removed([cid, name, city, phone])
        if i in normalised:
            b.removed([cid, name.upper() + " ", city, phone])
        if i in near:
            new_id = f"CUST-{6001 + near.index(i)}"
            b.row([new_id, name, city, phone], [new_id, name, city, phone])

    b.issue("duplicate_rows", "fix", len(exact), None, "identical rows")
    b.issue("duplicate_after_normalisation", "fix", len(normalised), None,
            "same ID, name differs only by case and a trailing space")
    b.issue("near_duplicate", "suggest", len(near), None, "same name, city and phone with a different ID")
    return b


def placeholders_blank() -> Bench:
    rng = random.Random(SEED + 5)
    n = 30
    b = Bench(
        "05_placeholders_blank",
        "Placeholder tokens (NA, N/A, -, null, none, nan) in text and numeric columns, a column that is "
        "mostly empty, a column with only placeholders, and a blank row.",
        ["Employee Code", "Name", "Department", "Salary", "Remarks", "Notes", "Age"],
        ["employee_code", "name", "department", "salary", "remarks", "age"],
        {"employee_code": "text", "name": "text", "department": "text", "salary": "numeric",
         "remarks": "text", "age": "numeric"},
    )
    dept_ph = {1: "NA", 6: "N/A", 11: "-", 16: "null", 21: "none", 26: "nan"}
    salary_ph = {4: "NA", 9: "-", 14: "NA"}
    remark_blank_tokens = ["", "-", "NA", "null", "N/A", ""]
    remark_real = ["Good performer", "On leave", "Needs training", "Promoted", "Relocated", "Probation"]
    for i in range(n):
        code, name = f"EMP{100 + i}", person(i)
        dept = DEPTS[i % 5]
        salary = 25000 + 500 * rng.randint(0, 190)
        age = rng.randint(22, 58)
        notes = rng.choice(["", "NA", "-", ""])

        raw_dept, gold_dept = (dept_ph[i], None) if i in dept_ph else (dept, dept)
        if i in salary_ph:
            raw_salary, gold_salary = salary_ph[i], None
        else:
            raw_salary, gold_salary = "₹" + inr(salary), salary
        if i < 24:
            raw_remark, gold_remark = remark_blank_tokens[i % 6], None
        else:
            raw_remark = gold_remark = remark_real[i - 24]
        raw_age, gold_age = ("NA", None) if i == 19 else (age, age)

        b.row([code, name, raw_dept, raw_salary, raw_remark, notes, raw_age],
              [code, name, gold_dept, gold_salary, gold_remark, gold_age])
        if i == 15:
            b.removed([None] * 7)
    b.removed([None] * 7)

    b.issue("placeholder", "fix", len(dept_ph), "department")
    b.issue("placeholder", "fix", len(salary_ph), "salary")
    b.issue("text_number", "fix", n - len(salary_ph), "salary", "rupee text numbers")
    b.issue("placeholder", "fix", 24, "remarks", "placeholder or empty cells")
    b.issue("placeholder", "fix", 1, "age")
    b.issue("mostly_empty_column", "suggest", 1, "remarks", "80% blank: R5 suggestion, not dropped")
    b.issue("blank_column", "fix", 1, "notes", "only placeholders and empty cells")
    b.issue("blank_rows", "fix", 2)
    return b


def duplicate_headers() -> Bench:
    rng = random.Random(SEED + 6)
    n = 30
    b = Bench(
        "06_duplicate_headers",
        "Two columns named Phone and two named Amount. Phone numbers are 10-digit text and must stay text.",
        ["Supplier", "Phone", "Phone", "Amount", "Amount"],
        ["supplier", "phone", "phone_2", "amount", "amount_2"],
        {"supplier": "text", "phone": "text", "phone_2": "text", "amount": "numeric", "amount_2": "numeric"},
    )
    upper_rows, lower_rows = {0, 6, 12, 18, 24}, {3, 9, 15}
    for i in range(n):
        name = COMPANIES[i % 6]
        raw_sup = name.upper() if i in upper_rows else name.lower() if i in lower_rows else name
        p1 = f"98{rng.randint(10000000, 99999999)}"
        p2 = f"77{rng.randint(10000000, 99999999)}"
        amt1 = rng.randint(1, 300) * 500
        amt2 = rng.randint(1, 40)
        b.row([raw_sup, p1, p2, "₹" + inr(amt1), amt2], [name, p1, p2, amt1, amt2])

    b.issue("duplicate_header", "fix", 2, "phone_2, amount_2", "second Phone and Amount get _2 suffix")
    b.issue("case_mismatch", "fix", len(upper_rows) + len(lower_rows), "supplier")
    b.issue("phone_as_text", "keep", 2 * n, "phone", "10-digit numbers must stay text (phone and phone_2)")
    b.issue("text_number", "fix", n, "amount", "rupee text numbers")
    return b


def ids_and_codes() -> Bench:
    rng = random.Random(SEED + 7)
    n = 30
    statuses = ["ACTIVE", "active", "Active", "inactive", "INACTIVE", "Inactive"]
    b = Bench(
        "07_ids_and_codes",
        "Identifiers, SKUs, PIN codes with leading zeros, all-digit reference codes, emails and phone numbers. "
        "None of the code-like columns may change; Status is ordinary text and should be standardised.",
        ["Customer ID", "SKU", "PIN Code", "Ref", "Email", "Status", "Phone"],
        ["customer_id", "sku", "pin_code", "ref", "email", "status", "phone"],
        {"customer_id": "text", "sku": "text", "pin_code": "text", "ref": "text", "email": "text",
         "status": "text", "phone": "text"},
    )
    status_case_rows = 0
    for i in range(n):
        base_id = f"AB-{300 + i}"
        cid = base_id.lower() if i % 3 == 0 else f"Ab-{300 + i}" if i % 3 == 1 else base_id
        sku = f"sku-{2000 + i}" if i % 5 == 0 else f"SKU-{2000 + i}"
        pin = f"00{rng.randint(1000, 9999)}" if i % 4 == 0 else str(rng.randint(100000, 999999))
        email = f"user{i}@shop.example.com"
        if i % 4 == 2:
            email = email.upper()
        status = rng.choice(statuses)
        gold_status = status.capitalize()
        if status != gold_status:
            status_case_rows += 1
        phone = f"9{rng.randint(100000000, 999999999)}"
        b.row([cid, sku, pin, str(1000 + i), email, status, phone],
              [cid, sku, pin, str(1000 + i), email, gold_status, phone])

    b.issue("id_case", "keep", sum(1 for i in range(n) if i % 3 != 2), "customer_id",
            "lower/mixed case IDs must not change")
    b.issue("sku_case", "keep", sum(1 for i in range(n) if i % 5 == 0), "sku", "lower-case SKUs must not change")
    b.issue("leading_zero_code", "keep", sum(1 for i in range(n) if i % 4 == 0), "pin_code",
            "leading zeros must survive")
    b.issue("numeric_code_text", "keep", n, "ref", "digit-only codes stay text (no numeric conversion)")
    b.issue("email_case", "keep", sum(1 for i in range(n) if i % 4 == 2), "email")
    b.issue("case_mismatch", "fix", status_case_rows, "status")
    b.issue("phone_as_text", "keep", n, "phone", "10-digit numbers must stay text")
    return b


def booleans_flags() -> Bench:
    rng = random.Random(SEED + 8)
    n = 30
    level_ph, disc_ph = {3, 17}, {5, 6, 7}
    b = Bench(
        "08_booleans_flags",
        "Yes/no-style flags with many spellings, a 0/1 column that is not a flag and must stay text, "
        "and placeholders inside boolean columns.",
        ["Active", "Paid", "Is Verified", "Level", "Has Discount"],
        ["active", "paid", "is_verified", "level", "has_discount"],
        {"active": "boolean", "paid": "boolean", "is_verified": "boolean", "level": "text",
         "has_discount": "boolean"},
    )
    seen = set()  # clean gold rows must be distinct, or S4 would remove them and the row count would drift
    for i in range(n):
        while True:
            a = rng.random() < 0.6
            p = rng.random() < 0.5
            v = rng.random() < 0.5
            lvl = rng.choice([0, 1])
            disc = rng.random() < 0.5
            key = (a, p, v, None if i in level_ph else lvl, None if i in disc_ph else disc)
            if key not in seen:
                break
        seen.add(key)
        raw_active = rng.choice(["yes", "Y", "true", "1"] if a else ["no", "N", "false", "0"])
        raw_level, gold_level = ("NA", None) if i in level_ph else (str(lvl), str(lvl))
        if i in disc_ph:
            raw_disc, gold_disc = "NA", None
        else:
            raw_disc = "yes" if disc else "no"
            gold_disc = str(disc)
        b.row([raw_active, "Y" if p else "N", "TRUE" if v else "FALSE", raw_level, raw_disc],
              ["True" if a else "False", str(p), str(v), gold_level, gold_disc])

    b.issue("boolean_variants", "fix", n, "active", "1/0 and true/false spellings")
    b.issue("boolean_variants", "fix", n, "paid", "Y/N")
    b.issue("boolean_variants", "fix", n, "is_verified", "TRUE/FALSE")
    b.issue("boolean_variants", "fix", n - len(disc_ph), "has_discount", "yes/no")
    b.issue("boolean_0_1_text", "keep", n - len(level_ph), "level", "0/1 in a non-flag column stays text")
    b.issue("placeholder", "fix", len(level_ph), "level")
    b.issue("placeholder", "fix", len(disc_ph), "has_discount")
    return b


def excel_layout() -> Bench:
    rng = random.Random(SEED + 9)
    n = 30
    regions = ["North", "South", "East", "West"]
    b = Bench(
        "09_excel_layout",
        "Excel sheet with a merged title and a blank row above the header, a blank unnamed column, a blank "
        "row in the data, rupee text revenue, real Excel dates and case-mixed regions.",
        ["Region", "Revenue", "Year", "Order Date", "Share", None],
        ["region", "revenue", "year", "order_date", "share"],
        {"region": "text", "revenue": "numeric", "year": "numeric", "order_date": "date", "share": "numeric"},
        ext="xlsx",
        writer=write_excel,
    )
    b.preamble = [["Monthly sales report"], []]
    b.merges = ["A1:F1"]
    for i in range(n):
        region = regions[i % 4]
        raw_region = region.lower() if i % 4 == 0 else region.upper() if i % 4 == 1 else region
        revenue = rng.randint(50, 500) * 1000
        d = datetime(2025, rng.randint(1, 12), rng.randint(1, 28))
        share = round(rng.uniform(0.05, 0.3), 2)
        b.row([raw_region, "₹" + inr(revenue), 2025, d, share, None],
              [region, revenue, 2025, d.date().isoformat(), share])
        if i == 19:
            b.removed([None] * 6)

    b.issue("title_rows", "fix", 2, None, "merged title and blank row above the header")
    b.issue("case_mismatch", "fix", sum(1 for i in range(n) if i % 4 in (0, 1)), "region")
    b.issue("text_number", "fix", n, "revenue", "rupee text numbers")
    b.issue("date_cells", "keep", n, "order_date", "real Excel dates stay dates")
    b.issue("blank_column", "fix", 1, None, "column with no header and no values")
    b.issue("blank_rows", "fix", 1)
    return b


def scores_mixed() -> Bench:
    rng = random.Random(SEED + 10)
    n = 30
    regions = ["North", "South", "East", "West"]
    cities = ["Bangalore", "Mumbai", "Pune", "Chennai"]
    b = Bench(
        "10_scores_mixed",
        "Numeric outlier, a mixed percent/plain column that must be left alone, and two typos that must be "
        "suggested (not corrected).",
        ["Region", "Score", "Tax", "City"],
        ["region", "score", "tax", "city"],
        {"region": "text", "score": "numeric", "tax": "text", "city": "text"},
    )
    lower_region, upper_region = {0, 4, 8}, {2, 6}
    seen = set()  # gold rows must be distinct (see booleans_flags)
    for i in range(n):
        region = regions[i % 4]
        if i == 10:
            raw_region = "Nortth"
        elif i in lower_region:
            raw_region = region.lower()
        elif i in upper_region:
            raw_region = region.upper()
        else:
            raw_region = region
        gold_region = "Nortth" if i == 10 else region
        tax = "18%" if i % 2 == 0 else "5"
        city = "Banglore" if i == 9 else cities[i % 4]
        while True:
            score = 9999 if i == 17 else rng.randint(40, 95)
            if (gold_region, score, tax, city) not in seen:
                break
        seen.add((gold_region, score, tax, city))
        b.row([raw_region, score, tax, city], [gold_region, score, tax, city])

    b.issue("case_mismatch", "fix", len(lower_region) + len(upper_region), "region")
    b.issue("fuzzy_category", "suggest", 1, "region", "Nortth vs North (R3 suggestion only)")
    b.issue("fuzzy_category", "suggest", 1, "city", "Banglore vs Bangalore (R3 suggestion only)")
    b.issue("outlier", "suggest", 1, "score", "9999 among 40-95 (R2 suggestion only)")
    b.issue("mixed_percent_plain", "keep", n, "tax", "18% and plain 5 mixed: column skipped, values unchanged")
    return b


BUILDERS = [
    customers_basic,
    sales_text_numbers,
    dates_mixed,
    duplicates_heavy,
    placeholders_blank,
    duplicate_headers,
    ids_and_codes,
    booleans_flags,
    excel_layout,
    scores_mixed,
]


def main() -> None:
    (OUT / "gold").mkdir(parents=True, exist_ok=True)
    (OUT / "issues").mkdir(parents=True, exist_ok=True)
    for build in BUILDERS:
        build().save()
    print(f"Wrote {len(BUILDERS)} benchmark files to {OUT}")


if __name__ == "__main__":
    main()
