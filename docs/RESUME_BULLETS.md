# Resume bullets

Use only the numbers that appear in [BENCHMARK.md](BENCHMARK.md). Do not add a time-saved figure
until [TIME_STUDY.md](TIME_STUDY.md) has measured results.

**Project title:** Excel Automation Copilot (offline, Python, pandas, Streamlit)

- Built an offline Excel/CSV cleaning tool with Streamlit and pandas; no LLM, no network access, and the source file is never changed.
- Designed Auto Clean with safe steps applied to a copy and risky steps offered only as suggestions; on 10 synthetic messy files it made 0 false changes in 1,009 cells and found 453 of 453 injected issues.
- Built a plan validator and a row-delete gate: plans that would remove more than 30% of rows need explicit confirmation; 15 of 15 unsafe test plans were blocked.
- Generated standalone Python scripts from fixed templates with values written via `repr()`; on 35 tasks the script output matched the engine output.
- Added saved workflows that rerun a checked plan on a new file, with column-compatibility checks and no overwriting of existing files.
- Shipped with 500+ automated tests, 90%+ coverage gate in CI, and a non-root Docker image bound to 127.0.0.1.
