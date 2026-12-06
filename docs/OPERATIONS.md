# Operations reference

A plan is a JSON list of steps. Each step has an `op` and its parameters. The engine
checks the plan first (allowed op, known parameter names, required fields), then runs
the steps in order on a **copy** of the data. The source table is never changed.

```json
[
  {"op": "filter_rows", "column": "status", "operator": "==", "value": "Paid"},
  {"op": "group_summary", "by": ["region"], "agg": {"revenue": "sum"}}
]
```

Notes:
- Column names are case-sensitive. After Auto Clean, names are snake_case (`Unit Price` becomes `unit_price`), so plans must use the new names.
- Lookup tables for `merge` are passed by the caller as `tables={"name": DataFrame}`. The step refers to them by name in `right`.
- Errors name the failing step, for example `Step 1 (group_summary): 'qty' is not numeric; cannot sum`.
- The op list is fixed (16 ops). Any other op is rejected before anything runs.

## Shaping columns

### select_columns
Keeps only the listed columns, in the listed order.
- `columns` (list, required)

```json
{"op": "select_columns", "columns": ["order_id", "name", "city", "amount"]}
```

### drop_columns
Removes the listed columns.
- `columns` (list, required)

```json
{"op": "drop_columns", "columns": ["notes"]}
```

### rename_columns
Renames columns. Mapping is `{old: new}`.
- `mapping` (object, required)

```json
{"op": "rename_columns", "mapping": {"rep_name": "salesperson"}}
```

### add_column
Adds a column computed from an arithmetic expression. Allowed: column names, numbers, `+ - * /`, parentheses and unary `+ -`. Function calls, attributes, subscripts, and imports are rejected. Nothing is evaluated with `eval`.
- `name` (text, required): new column name. Must not be blank.
- `expression` (text, required)

```json
{"op": "add_column", "name": "revenue", "expression": "units * unit_price"}
```

### sort
Sorts rows. Sorting is stable.
- `by` (list, required)
- `ascending` (bool, default `true`)

```json
{"op": "sort", "by": ["unit_price"], "ascending": false}
```

## Filtering and duplicates

### filter_rows
Keeps the rows where the condition is true. Blank cells do not match `==`, `>`, `contains`, or `in`. `!=` keeps blank cells, because a blank is not equal to the value.
- `column` (required)
- `operator` (required): one of `==`, `!=`, `>`, `>=`, `<`, `<=`, `contains` (case-insensitive text match), `in` (value is a list)
- `value` (required)

`operator` is the parameter name. (It was called `op` earlier, but `op` is the step key, so it was renamed.)

```json
{"op": "filter_rows", "column": "order_id", "operator": "!=", "value": "TOTAL"}
{"op": "filter_rows", "column": "region", "operator": "in", "value": ["North", "South"]}
```

### drop_duplicates
Removes repeated rows.
- `subset` (list, optional): columns to compare. Default is all columns.
- `keep` (`first` or `last`, default `first`)

```json
{"op": "drop_duplicates", "subset": ["customer_id"], "keep": "first"}
```

## Missing values

### fill_missing
Fills blanks in one column.
- `column` (required)
- `method` (required): `value`, `mean`, `median`, or `mode`
- `value` (required only for `method: value`)

`mean` and `median` need a numeric column. Auto Clean suggests these (R1) but never applies them.

```json
{"op": "fill_missing", "column": "notes", "method": "value", "value": "none"}
```

### drop_missing
Removes rows that are blank in any of the listed columns. With no `columns`, it checks every column.
- `columns` (list, optional)

```json
{"op": "drop_missing", "columns": ["amount"]}
```

## Types and text

### standardize_text
Trims spaces, collapses repeated inner spaces, and changes case in text columns. Numbers and dates are skipped.
- `columns` (list, required)
- `case` (`trim`, `title`, `upper`, `lower`; default `trim`)

```json
{"op": "standardize_text", "columns": ["city"], "case": "title"}
```

### parse_dates
Converts a column to dates. Any value that cannot be read as a date stops the step, so the plan does not guess.
- `column` (required)
- `dayfirst` (bool, default `false`): set `true` for `dd/mm/yyyy` data

```json
{"op": "parse_dates", "column": "order_date", "dayfirst": true}
```

### change_dtype
Converts a column type.
- `column` (required)
- `dtype` (required): `numeric`, `int`, `float`, `text`, `bool`, or `datetime`

`numeric`/`int`/`float` accept `1,20,000`, `₹500`, `12%` (becomes `0.12`), and `(300)` (becomes `-300`). Values with leading zeros, such as `007`, are not numbers. Any value that cannot be converted stops the step with a count. `int` also stops when a value has decimals.

```json
{"op": "change_dtype", "column": "qty", "dtype": "numeric"}
```

## Combining tables

### merge
Joins the current table with a lookup table.
- `right` (required): name of a table the caller passed in `tables`
- `on` (column name or list, required): must exist in both tables
- `how` (`left` or `inner`, default `left`)

The lookup table is de-duplicated on `on` first, so a left join never adds rows. Column names that clash get the suffix `_lookup`.

```json
{"op": "merge", "right": "customers", "on": "customer_id", "how": "left"}
```

## Summaries

### group_summary
Groups rows and aggregates columns. **Output names are `{column}_{agg}`**: `{"revenue": "sum"}` gives a `revenue_sum` column.
- `by` (list, required)
- `agg` (object, required): `{column: function}`. Functions: `sum`, `mean`, `count`, `min`, `max`, `median`. `sum`, `mean`, and `median` need numeric columns.

```json
{"op": "group_summary", "by": ["region"], "agg": {"revenue": "sum", "units": "sum"}}
```
Result columns: `region`, `revenue_sum`, `units_sum`.

### describe_data
Returns a summary of every column (`df.describe(include="all")`). It does not change the table. Output key: `describe`.

```json
{"op": "describe_data"}
```

### auto_clean
Runs Auto Clean as a step. Optional: `mode` (`safe` default, or `standard`) and `steps` (for custom mode). The report goes to the output key `auto_clean_report`. Only safe steps change the data. Risky items are suggestions.

```json
{"op": "auto_clean", "mode": "safe"}
```

## Example: messy orders file

`data/messy/orders.xlsx` has a title row, a `TOTAL` formula row, and text in the `qty` column. Auto Clean keeps the `TOTAL` row because it is not blank. Remove it with a plan step:

```json
[
  {"op": "filter_rows", "column": "order_id", "operator": "!=", "value": "TOTAL"},
  {"op": "group_summary", "by": ["product"], "agg": {"amount": "sum"}}
]
```

Known limitation: `qty` values such as `10 pcs` are kept as text, and Auto Clean reports them as skipped. No op strips unit words yet, so `change_dtype` or `sum` on `qty` fails with a clear message until those cells are fixed in the source.

## Structure compared with the blueprint

The blueprint planned several op modules and a separate validator and executor. The code today:

| Blueprint | Built |
|---|---|
| `core/ops/cleaning.py`, `shaping.py`, `combine.py`, `summarize.py` | `core/ops/transforms.py` (one module, 16 ops in `SPECS`) |
| `core/ops/__init__.py` registry | `SPECS` dict in `transforms.py` |
| `plan_schema.py` (pydantic), `plan_validator.py` | `core/engine.py` `validate_plan` (plain Python; pydantic not installed) |
| `executor.py`, `preview.py` | `core/engine.py` `run_plan`, `preview`, `apply_plan` |
| expression evaluation in `ops/` | `core/ops/expr.py` (AST whitelist, no `eval`) |
| `cleaning_report.py` | `core/report.py` |
| `dates.py`, `text_utils.py` | `core/dates.py`, `core/text_utils.py` |
| `autoclean.py`, `history.py`, `io.py`, `profiler.py` | same names |
| `config` | `config/autoclean.yaml` + `core/config.py` |

`group_summary` output names (`{column}_{agg}`) are set by this code. The blueprint did not fix them.
