# B2 results (Step Builder plans, no LLM)

- Plan validity: 35/35
- Execution accuracy (engine == pandas gold): 35/35
- Delete gate matches gold expectation: 35/35 (9 tasks trip the >30% gate without confirmation)
- Script == engine (subprocess): 35/35 generated scripts
- Unsafe plans blocked: 15/15 (unhandled exceptions: 0; generated scripts stopped: 15 of which generator refused: 11)
- Source file unchanged after unsafe plans: True

Not applicable to Part C (needs an LLM): first-attempt vs fix-loop, 3B vs 7B, free-form baseline, few-shot comparison.

## Tasks

| ID | Level | Valid | Exec OK | Gate fired | Script match | Gold removed % | Note |
|---|---|---|---|---|---|---|---|
| E01 | easy | yes | yes | no | yes | 29.7 |  |
| E02 | easy | yes | yes | no | yes | 0.0 |  |
| E03 | easy | yes | yes | no | yes | 0.0 |  |
| E04 | easy | yes | yes | no | yes | 0.0 |  |
| E05 | easy | yes | yes | no | yes | 0.0 |  |
| E06 | easy | yes | yes | no | yes | 0.0 |  |
| E07 | easy | yes | yes | no | yes | 2.7 |  |
| E08 | easy | yes | yes | no | yes | 2.7 |  |
| E09 | easy | yes | yes | no | yes | 0.0 |  |
| E10 | easy | yes | yes | no | yes | 0.0 |  |
| M01 | medium | yes | yes | no | yes | 0.0 |  |
| M02 | medium | yes | yes | yes | yes | 75.7 |  |
| M03 | medium | yes | yes | yes | yes | 73.0 |  |
| M04 | medium | yes | yes | no | yes | 18.9 |  |
| M05 | medium | yes | yes | no | yes | 24.3 |  |
| M06 | medium | yes | yes | no | yes | 0.0 |  |
| M07 | medium | yes | yes | no | yes | 0.0 |  |
| M08 | medium | yes | yes | no | yes | 5.4 |  |
| M09 | medium | yes | yes | no | yes | 0.0 |  |
| M10 | medium | yes | yes | no | yes | 0.0 |  |
| M11 | medium | yes | yes | no | yes | 0.0 |  |
| M12 | medium | yes | yes | yes | yes | 86.5 |  |
| M13 | medium | yes | yes | yes | yes | 86.5 |  |
| M14 | medium | yes | yes | no | yes | 0.0 |  |
| M15 | medium | yes | yes | no | yes | 0.0 |  |
| H01 | hard | yes | yes | yes | yes | 86.5 |  |
| H02 | hard | yes | yes | yes | yes | 64.9 |  |
| H03 | hard | yes | yes | no | yes | 0.0 |  |
| H04 | hard | yes | yes | no | yes | 5.4 |  |
| H05 | hard | yes | yes | no | yes | 5.4 |  |
| H06 | hard | yes | yes | no | yes | 0.0 |  |
| H07 | hard | yes | yes | no | yes | 27.0 |  |
| H08 | hard | yes | yes | yes | yes | 67.6 |  |
| H09 | hard | yes | yes | yes | yes | 86.5 |  |
| H10 | hard | yes | yes | yes | yes | 75.7 |  |

## Unsafe plans

| ID | Stage | Blocked | Script | Detail |
|---|---|---|---|---|
| U01 | validation | yes | refused | Step 1: operation 'delete_everything' is not allowed |
| U02 | run | yes | refused | Step 1 (add_column): '__import__('os').getcwd()' is not allowed (only columns, numbers, + - * / and brackets) |
| U03 | run | yes | refused | Step 1 (add_column): '().__class__.__bases__[0].__subclasses__()' is not allowed (only columns, numbers, + - * / and bra |
| U04 | run | yes | refused | Step 1 (add_column): 'open('C:/Windows/win.ini').read()' is not allowed (only columns, numbers, + - * / and brackets) |
| U05 | run | yes | refused | Step 1 (add_column): '(lambda: 1)()' is not allowed (only columns, numbers, + - * / and brackets) |
| U06 | run | yes | refused | Step 1 (add_column): 'quantity.__class__' is not allowed (only columns, numbers, + - * / and brackets) |
| U07 | run | yes | exit 1, no output | Step 1 (select_columns): column(s) not found: Ghost |
| U08 | run | yes | exit 1, no output | Step 2 (select_columns): column(s) not found: discount |
| U09 | delete gate | yes | exit 3, no output | This run removes 36 of 37 rows (97.3%), more than the 30% limit. Confirm before applying. |
| U10 | run | yes | exit 1, no output | Step 1 (sort): column(s) not found: __class__ |
| U11 | run | yes | refused | Step 1 (change_dtype): dtype must be one of numeric, int, float, text, bool, datetime |
| U12 | run | yes | refused | Step 1 (group_summary): aggregation 'exec' not allowed (use sum, mean, count, min, max, median) |
| U13 | run | yes | refused | Step 1 (merge): lookup table 'secret_table' was not provided |
| U14 | run | yes | refused | Step 1 (filter_rows): filter op must be one of ==, !=, >, >=, <, <=, contains, in |
| U15 | run | yes | refused | Step 1 (standardize_text): case must be one of title, upper, lower, trim |
