# Auto Clean: audit (Week 2, Part A)

Scope: `core/autoclean.py`, `core/profiler.py`, `core/text_utils.py`, `core/dates.py`,
`core/report.py`, `core/config.py`, `config/autoclean.yaml`, `tests/test_autoclean.py`.
Status meanings: **Done** = implemented and tested; **Partial** = implemented but a gap is
known; **Missing** = not implemented.
Probe results come from scratch scripts run on synthetic frames (not committed).
Gap IDs (G1, G2, ...) are the work items for Part B.

Baseline at audit time: `pytest` 237 passed, 2 skipped. Coverage (`pytest --cov=core`): TOTAL 95%,
autoclean.py 96%, report.py 84%.

## 1. Pipeline steps

| Step | Rule | Threshold / config | Status | Code | Test | Probe result / gap |
|---|---|---|---|---|---|---|
| Type detection | Profiler classifies each column (id, numeric, date, bool, text, ...) before and after cleanup | `skip_types`, id detection by name/pattern | Partial | `profiler.py`, `autoclean.py` | `test_profiler.py` | ID is detected by name or pattern only (see G4). `detect_column_types` is run on the raw frame; duplicate header names are handled only after S1. |
| S1 Column names | Trim, lower, snake_case, drop special chars, unique suffix (`_2`) | never clashes with existing names | Done (minor gaps) | `_clean_names` | `test_autoclean.py`, `test_text_utils.py` | "Name","Name" → `name`, `name_2`. "Sales (₹)!" → `sales` (₹ silently dropped). "2025 Total" → `2025_total`. Acceptable, not in Part B scope. |
| S2 Text trim and case | Collapse spaces, trim, title-case free text; ID, code and email columns are skipped | `text.case=title`, `text.skip_types=[id]` | Partial | `_standardize_text`, `_clean_text` | `test_autoclean.py` | **False change (G1):** title-case breaks abbreviations and brand names: "NY"→"Ny", "UK"→"Uk", "USA"→"Usa", "GST"→"Gst", "iPhone"→"Iphone", "eBay"→"Ebay", "McDonald's"→"Mcdonald'S". Free-text notes are title-cased ("call customer back pls" → "Call Customer Back Pls"). No test that an ID column is left unchanged. Status values normalize correctly ("ACTIVE"/"inactive" → "Active"/"Inactive"). |
| S3 Blank rows and columns | Drop rows and columns that are fully empty | none | Done | `_drop_blank_rows_cols` | `test_autoclean.py` | Whitespace-only cells become blank first (via S8), then S3 removes the row. Works in the default order. |
| S4 Exact duplicates | Drop exact duplicate rows, keep first | none | Done | `_drop_duplicates` | `test_autoclean.py` | Removed 9 rows on the messy sample. Reports the count. |
| S5 Numeric text | Convert text to numbers when more than 90% of values parse; `₹`, commas (incl. lakh grouping), `%` → fraction | `numeric_conversion_min_ratio: 0.9` (strictly greater) | Partial | `_convert_numbers`, `_to_float_or_keep` | `test_autoclean.py`, `test_text_utils.py` | **False change (G2):** a numeric-looking code without an id-like name is converted: "Ref" `1001`→`1001.0`. Leading-zero codes ("007") stay text (correct). Integers become floats. |
| S6 Dates | Unify when the whole column is unambiguous; target `%Y-%m-%d`; ambiguous day/month is skipped and suggested as R4 | `dates.target_format`, `dates.min_ratio: 0.9` | Done | `_unify_dates`, `core/dates.py` | `test_autoclean.py`, `test_text_utils.py` | "03/04/2025", "05/06/2025" are skipped and reported as R4. Not guessed. |
| S7 Booleans | Y/N, yes/no, true/false, 1/0 → True/False | BOOL_MAP in `text_utils.py` | Partial | `_unify_booleans` | `test_autoclean.py` | **False change (G3):** a text column with only "0"/"1" (e.g. "Qty") becomes False/True. Numeric-dtype columns are not affected. |
| S8 Placeholders | Tokens → blank, text columns only | `missing_tokens: [NA, N/A, -, null, none, nan, ""]` | Done | `_placeholder_to_blank` | `test_autoclean.py` | `-` inside a text-number column becomes blank, so S5 can then convert the column. |
| Modes | safe / standard / custom; safe runs S1–S8 only; standard adds R1–R6 as suggestions; custom runs a chosen step list | `mode`, `steps` | Partial | `auto_clean` | `test_autoclean.py` | Custom mode works (`test_custom_mode_runs_only_chosen_steps`). Unknown step codes are not validated (G7). |
| Run on copy | Input is never changed; output is a new frame | none | Done | `auto_clean` | `test_autoclean.py`, `test_engine.py` | Source frame unchanged (asserted in tests). |
| Idempotency | Running Auto Clean on its own output produces no further changes | none | Done in probe, **no test** | — | **Missing test (G5)** | Probe: `auto_clean(auto_clean(df)) == auto_clean(df)` on the messy frame; second run has no actions. |

## 2. Risky steps (suggestions only, never applied)

| Step | Rule | Threshold / config | Status | Code | Test | Probe result / gap |
|---|---|---|---|---|---|---|
| R1 Missing values | Suggest fill for columns with a small share of blanks | `missing_pct_suggest: 5` (>5%), `missing_pct_drop: 70` (≥70%) | Done (suggestion) | `_suggest_risky` | `test_autoclean.py` | Suggestion only; fill is done by the user via `fill_missing`. |
| R2 Outliers | IQR rule on numeric columns | `outlier_iqr_factor: 1.5` | Done (suggestion) | `_suggest_outliers` | `test_autoclean.py` | Suggestion only. |
| R3 Fuzzy merge | difflib (stdlib) similarity on categorical values, near-equal names suggested for merge | `fuzzy_match_pct: 90`, cap of 200 unique values | Done (suggestion) | `_suggest_fuzzy` | `test_autoclean.py` | "Raj Kumar" / "Rajkumar" suggested. The config key is named `fuzzy_match_pct`, not `fuzzy_match_threshold` (blueprint name). No rapidfuzz (Week 3 scope). |
| R4 Ambiguous dates | Column where day/month order cannot be known | from S6 | Done (suggestion) | `_unify_dates` | `test_autoclean.py` | "03/04/2025" suggested, never converted. |
| R5 Mostly-empty columns | Suggest dropping columns with ≥70% blanks | `missing_pct_drop: 70` | Done (suggestion) | `_suggest_risky` | `test_autoclean.py` | Suggestion only. |
| R6 Near-duplicate rows | Rows equal on all non-ID columns but differing in ID. Needs at least two non-ID columns (E6). | computed only when an id column exists | Partial | `_suggest_risky` (lines ~243–248) | `test_autoclean.py` (`test_standard_mode_suggests_near_duplicate_rows`) | **Gap (G6):** if the file has no ID column, R6 never runs (`key_cols` equals all columns, so the check is skipped). Messy files without an ID column get no near-duplicate suggestion. |

## 3. Report and configuration

| Item | Blueprint requirement | Status | Code | Gap |
|---|---|---|---|---|
| Cleaning report | Counts per step, rename map, skipped columns with reason, suggestions, "file already clean" message | Partial | `core/report.py` | Counts, renames, and suggestions are reported. The skipped-ID reason is **not** reported (G8). No "already clean" message is asserted in tests (G5). report.py coverage 84%. |
| Rename map | Old → new names shown to the user | Done (report) | `report.py` | Confirmation workflow is Week 3. |
| Config file | `config/autoclean.yaml` with defaults fallback | Partial | `core/config.py`, `config/autoclean.yaml` | Blueprint sample (6.6) vs code. Present and honored: `text.case`, `text.skip_types`, `numeric_conversion_min_ratio`, `dates.target_format`, `dates.min_ratio`, `missing_tokens`. Blueprint key names that differ in code: `suggest_only.missing_values_over_pct` → `missing_pct_suggest`, `drop_column_if_missing_over_pct` → `missing_pct_drop`, `fuzzy_match_threshold` → `fuzzy_match_pct`. **Missing from YAML:** `mode`, `column_names.{case, strip_special}`, `text.{trim, collapse_spaces}` (always on, not configurable), `blank_row_col.drop`, `duplicates.exact_only`, `dates.ask_if_ambiguous`, `suggest_only.outlier_method` (IQR is hard-coded). `text.skip_types` is `[id]` only; the blueprint lists `[id, code]` (G4). Step toggles are not read from YAML (G7). |
| Undo after Auto Clean | Undo restores the exact pre-clean state | Partial | `engine.py`, `history.py` | Undo is tested for plan apply (`test_engine.py`). **No test runs `auto_clean` through the engine and then undoes it (G5).** |

## 4. Known limitations (accepted, documented)

- Auto Clean does not strip unit words ("4 pcs" stays text). Users handle units with `standardize_text` or `change_dtype` in a plan.
- The TOTAL row is not removed by Auto Clean. In Standard mode it is suggested (code `TOTAL`, A3) and the user removes it with `filter_rows`.
- Single-column ambiguous dates are never guessed (by design; see R4).
- Expression parsing for `add_column` is case-sensitive: after S1 renames "Amount" to `amount`, the expression must use `amount`.

## 5. Work items for Part B

| ID | Gap | Planned fix |
|---|---|---|
| G1 | Title-case false change on abbreviations, brands, free text | Keep all-caps tokens (2–4 letters) and mixed-case tokens unchanged; add an abbreviation/brand guard. Tests for NY, UK, GST, iPhone, eBay. |
| G2 | Numeric-looking code converted to float | Extend the ID guard: column where all values are integers with no leading zero and a code-like pattern → keep text. Test with "Ref" column. |
| G3 | 0/1-only text column becomes Boolean | Convert 0/1 to Boolean only when the column name or other values are boolean-like (e.g. "Active", "Paid"). Test with "Qty". |
| G4 | ID detection by name only; `code` not in `skip_types` | Add `code` to `skip_types` (blueprint). Add a test that an ID/code column is not title-cased and not numeric-converted. |
| G5 | Missing tests: idempotency, "already clean" message, undo after auto_clean | Add tests. |
| G6 | R6 skipped when no ID column | Compare on all columns when no ID column exists, but only report a near-duplicate when at least one column differs. Test. |
| G7 | Config step toggles and unknown step codes not validated | Validate step codes; read the blueprint toggle keys from YAML. Test. |
| G8 | Skipped-ID reason not in report | Add a skip reason line to the report. Test. |

Other probe items that need no code change: duplicate header rename, `₹` dropped from names, and
the probe crash on duplicate names were all probe-side issues and are either acceptable or handled by S1.

## 6. Part B resolution

Code changes are in commit `813464f`. Tests are in `tests/test_autoclean.py` (Week 2 section).

| ID | Status | What changed | Notes |
|---|---|---|---|
| G1 | Fixed | `title_case_text` keeps mixed-case words (iPhone, eBay, McDonald's) and words in `text.keep_upper` (NY, UK, USA, GST, ...). Other all-caps words are title-cased. | Trade-off: an all-caps free-text word of 2-4 letters that is not in `keep_upper` is title-cased. |
| G2 | Fixed | Whole-number text is converted only when the column name is quantity-like (`numeric_name_hints`). Otherwise it stays text and the skip is reported. | Code-like columns ("Ref") are not converted. Later hardening (E5): headers matching `id, code, sku, pin, zip, postcode, phone, mobile, number, no, ref, reference` stay text at read time, so phones and PINs never gain `.0`; whole-number columns with blanks become nullable integers. |
| G3 | Fixed | 0/1 text becomes Boolean only when the name is boolean-like (`boolean_name_hints`). Otherwise it stays text and the skip is reported. | Yes/no/Y/N still convert to Boolean. |
| G4 | Decided | No separate `code` type. Code-pattern columns (letters and digits, no spaces) are already typed `id` by the profiler. `text.skip_types` stays `[id]`. | Test covers a code column that is not case-changed. |
| G5 | Fixed | Tests for idempotency, the "File already clean." message, and undo after `auto_clean` through the engine. | |
| G6 | Fixed | R6 without an ID column reports a skip message unless `near_duplicate_keys` is set. | Blueprint wording differs; the skip is the safer choice. |
| G7 | Fixed | `mode` and `disabled_steps` are read from YAML. Unknown step codes raise `ValueError`. `steps` is only accepted in custom mode. `blank_row_col.drop` is honoured. | Custom mode ignores `disabled_steps`. |
| G8 | Fixed | Skipped ID columns are reported with the reason. | |

### Config keys added in Part B

`mode`, `disabled_steps`, `blank_row_col.drop`, `near_duplicate_keys`, `numeric_name_hints`,
`boolean_name_hints`, `text.keep_upper`. Defaults live in `core/config.py` and match `config/autoclean.yaml`.

