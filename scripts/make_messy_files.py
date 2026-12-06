"""Writes three synthetic, deliberately messy files to data/messy/ plus ISSUES.md.

Deterministic (fixed seed) so the planted issues and their counts are reproducible.
Run:  python scripts/make_messy_files.py
"""

from __future__ import annotations

import csv
import io
import random
from datetime import date, timedelta
from pathlib import Path

from openpyxl import Workbook

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "messy"
SEED = 42


def sales(rng: random.Random) -> tuple[str, list[str]]:
    regions = ["North", "north ", "NORTH", "South", "East", "west"]
    reps = ["  Ravi Kumar ", "priya sharma", "Amit Singh", "PRIYA SHARMA", "amit  singh"]
    statuses = ["Paid", "paid ", "Pending", "N/A", "Paid"]
    rows, issues = [], []
    start = date(2025, 1, 1)
    for i in range(60):
        d = start + timedelta(days=i * 2)
        pick = rng.random()
        if pick < 0.4:
            ds = d.strftime("%d-%m-%Y")
        elif pick < 0.8:
            ds = d.isoformat()
        else:
            ds = d.strftime("%d/%m/%Y")
        units = str(rng.randint(1, 40))
        if i in (7, 23):
            units = "NA"
        if i == 15:
            units = "-"
        price = rng.choice([1200, 850, 2500, 15000, 250000])
        price_s = f"₹{price:,}"
        if price == 250000:
            price_s = "₹2,50,000"
        disc = rng.choice(["5%", "10 %", "", "0%", "12.5%"])
        rows.append([ds, rng.choice(regions), rng.choice(reps), units, price_s, disc,
                     rng.choice(statuses)])
    # Exact duplicate rows (planted).
    rows.insert(30, list(rows[10]))
    rows.insert(31, list(rows[20]))
    rows.insert(45, list(rows[5]))
    # Two completely blank rows.
    rows.insert(12, ["", "", "", "", "", "", ""])
    rows.insert(40, ["", "", "", "", "", "", ""])
    # Two dates that are ambiguous on their own (day and month both <= 12).
    rows[3][0] = "03/04/2025"
    rows[50][0] = "05/06/2025"
    header = ["Order Date", "Region", "Rep Name", "Units", "Unit Price", "Discount %", "Status"]
    title = ["Monthly Sales Report - Q1 2025"]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(title)
    w.writerow(header)
    w.writerows(rows)
    issues += [
        "Title line above the header row (row 1 is not data).",
        "Dates in 3 formats: dd-mm-yyyy, yyyy-mm-dd, dd/mm/yyyy. 03/04/2025 and 05/06/2025 are ambiguous alone, but the column's other dd/mm dates set day-first, so Auto Clean reads them as 3 Apr and 5 Jun.",
        "Region has case and trailing-space variants (North / north  / NORTH) and 'west' in lower case.",
        "Rep Name has leading/trailing and double spaces, and mixed case.",
        "Units has placeholders 'NA' (2 rows) and '-' (1 row).",
        "Unit Price uses '₹' and Indian grouping (₹2,50,000) and is text.",
        "Discount % mixes '5%', '10 %' (space before %), '' and '12.5%'; one value is blank.",
        "Status has 'paid ' with a trailing space and 'N/A' as a placeholder.",
        "3 exact duplicate rows; 2 completely blank rows.",
    ]
    return buf.getvalue(), issues


def customers(rng: random.Random) -> tuple[str, list[str]]:
    names = ["Anita Desai", "rahul MEHTA", "Sunita  Rao", "vikram patel", "Neha Gupta"]
    cities = ["Pune", "pune", "Punee", "Mumbai", "MUMBAI", "Bangalore", "Bengaluru"]
    flags = ["Y", "yes", "TRUE", "1", "no", "N", "false", "0"]
    header = ["Customer ID", "Name", "Email", "Phone", "City", "Active", "Signup Date"]
    rows = []
    for i in range(1, 41):
        name = rng.choice(names)
        email = f"{name.split()[0].lower()}{i}@Example.COM"
        phone = "0" + str(rng.randint(7000000000, 9999999999))
        rows.append([f"C{i:03d}", name, email, phone, rng.choice(cities),
                     rng.choice(flags), f"{rng.randint(1, 28):02d}-0{rng.randint(1, 9)}-2024"])
    rows.append(["C007", "Dup Entry", "dup@example.com", "09999999999", "Pune", "Y", "01-01-2024"])
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    issues = [
        "Customer IDs (C001) are codes and must stay text.",
        "Name has mixed case and double spaces.",
        "Email is upper-case in the domain.",
        "Phone numbers start with 0 and must stay text (leading zero).",
        "City has case variants and a typo ('Punee'); 'Bangalore' and 'Bengaluru' are the same city.",
        "Active uses 8 different yes/no spellings (Y, yes, TRUE, 1, no, N, false, 0).",
        "Customer ID C007 appears twice (one extra row).",
    ]
    return buf.getvalue(), issues


def orders(rng: random.Random) -> tuple[bytes, list[str]]:
    wb = Workbook()
    ws = wb.active
    ws.title = "Orders"
    ws.append(["Orders export - March 2025", None, None, None, None, None, None])
    ws.merge_cells("A1:G1")
    ws.append(["Order ID", "Customer ID", "Product", "Qty", "Amount", "Order Date", "Notes"])
    products = ["Notebook", "Pen Pack", "Stapler", "Desk Lamp"]
    pcs_qty = []
    start = date(2025, 3, 1)
    for i in range(1, 51):
        qty: object = rng.randint(1, 12)
        if i in (4, 19):
            qty = f"{qty} pcs"
            pcs_qty.append(qty)
        amount: object = rng.choice([250, 480, 1299, 3200])
        if i == 33:
            amount = 999999
        if i == 12:
            amount = -480
        notes = rng.choice(["", "", "gift", "express"])
        ws.append([f"O{i:04d}", f"C{rng.randint(1, 40):03d}", rng.choice(products), qty, amount,
                   start + timedelta(days=rng.randint(0, 30)), notes or None])
    ws.append(["TOTAL", None, None, None, "=SUM(E3:E52)", None, None])
    buf = io.BytesIO()
    wb.save(buf)
    issues = [
        "Merged title cell above the header (row 1), header on row 2.",
        f"Qty has text values {' and '.join(repr(q) for q in pcs_qty)} ({len(pcs_qty)} rows). Auto Clean keeps them as text and reports them as skipped: it does not strip unit words (known limitation).",
        "Amount has a typo outlier (999999, row 33) and a negative return (-480, row 12). Price 3200 is real but R2 flags it as an outlier too.",
        "A TOTAL row at the bottom is a formula row, not an order. Auto Clean keeps it (it is not blank); drop it with a filter_rows step (see docs/OPERATIONS.md).",
        "Notes is blank on about a third of the rows.",
        "TOTAL formula cell has no cached value, so it reads as blank.",
    ]
    return buf.getvalue(), issues


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEED)
    sales_text, sales_issues = sales(rng)
    cust_text, cust_issues = customers(rng)
    orders_bytes, order_issues = orders(rng)

    (OUT / "sales.csv").write_text(sales_text, encoding="utf-8", newline="")
    (OUT / "customers.csv").write_text(cust_text, encoding="utf-8", newline="")
    (OUT / "orders.xlsx").write_bytes(orders_bytes)

    lines = ["# Planted issues in data/messy/", "",
             "Generated by `scripts/make_messy_files.py` (seed 42). Do not edit by hand.", ""]
    for name, issues in (("sales.csv", sales_issues), ("customers.csv", cust_issues),
                         ("orders.xlsx", order_issues)):
        lines.append(f"## {name}")
        lines += [f"- {item}" for item in issues]
        lines.append("")
    (OUT / "ISSUES.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote 3 files and ISSUES.md to {OUT.relative_to(ROOT).as_posix()}/")


if __name__ == "__main__":
    main()
