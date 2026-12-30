"""Retention Console. Run from repository root: streamlit run app/streamlit_app.py.

Two roles, one app: the retention team works the call list and scores customers;
model operations replays the model lifecycle.
"""
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import CSS  # noqa: E402
from views import control_room, insights, score, work_queue  # noqa: E402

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
]
# The model card (views/model_card.py) and monitoring reports (views/monitoring.py) are kept and
# tested but left out of the bar: their evidence is in the report and slides. Add them back here.
st.navigation(pages, position="top").run()
