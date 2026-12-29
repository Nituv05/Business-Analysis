"""Retention Console. Run from repository root: streamlit run app/streamlit_app.py.

Two roles, one app: the retention team works the call list and scores customers;
model operations replays the model lifecycle and reads the model card.
"""
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import CSS  # noqa: E402
from views import control_room, insights, model_card, monitoring, score, work_queue  # noqa: E402

st.set_page_config(page_title="Retention Console", page_icon=":material/savings:", layout="wide",
                   initial_sidebar_state="collapsed")
st.markdown(CSS, unsafe_allow_html=True)

pages = [
    st.Page(work_queue.render, title="Work queue", icon=":material/support_agent:",
            url_path="queue", default=True),
    st.Page(score.render, title="Score customers", icon=":material/bolt:", url_path="score"),
    st.Page(insights.render, title="Portfolio insights", icon=":material/insights:",
            url_path="insights"),
    st.Page(control_room.render, title="Lifecycle control room",
            icon=":material/model_training:", url_path="lifecycle"),
    st.Page(model_card.render, title="Model card & registry", icon=":material/fact_check:",
            url_path="model"),
    st.Page(monitoring.render, title="Monitoring reports", icon=":material/monitoring:",
            url_path="monitoring"),
]
st.navigation(pages, position="top").run()
