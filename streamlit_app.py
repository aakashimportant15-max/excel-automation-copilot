"""Entry point: streamlit run streamlit_app.py

It sits in the project root so that the `app` and `core` packages can be imported.
The top bar (status chips, Undo, Excel export) is drawn above every page.
"""

import streamlit as st

from app import state
from app.screens import custom, library, preview, report, summary, topbar, upload, workflow

st.set_page_config(page_title="Excel Automation Copilot", layout="wide")
state.ensure_state()

pages = [
    st.Page(upload.render, title="Upload", url_path="upload", default=True),
    st.Page(workflow.render, title="Setup", url_path="setup"),
    st.Page(report.render, title="Cleaning report", url_path="report"),
    st.Page(custom.render, title="Step Builder", url_path="step-builder"),
    st.Page(preview.render, title="Preview and approve", url_path="preview"),
    st.Page(summary.render, title="Summary & script", url_path="summary"),
    st.Page(library.render, title="Workflows & history", url_path="library"),
]
# The top bar sits in a slot above the page but is filled after the page runs,
# so Undo and the chips show the state that this run has just changed.
bar = st.container()
st.navigation(pages).run()
with bar:
    topbar.render()
