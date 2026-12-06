"""Entry point: streamlit run streamlit_app.py

It sits in the project root so that the `app` and `core` packages can be imported.
"""

import streamlit as st

from app import state
from app.screens import custom, library, report, summary, upload, workflow

st.set_page_config(page_title="Excel Automation Copilot", layout="wide")
state.ensure_state()

pages = [
    st.Page(upload.render, title="Upload", url_path="upload", default=True),
    st.Page(workflow.render, title="Workflow", url_path="workflow"),
    st.Page(report.render, title="Cleaning report", url_path="report"),
    st.Page(custom.render, title="Custom task", url_path="custom"),
    st.Page(summary.render, title="Summary & script", url_path="summary"),
    st.Page(library.render, title="Workflows & history", url_path="library"),
]
st.navigation(pages).run()
