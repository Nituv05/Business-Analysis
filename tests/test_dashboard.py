from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")
TABS = ["Overview", "Customer lookup", "Retention queue", "Segments", "Model",
        "Monitoring & lifecycle"]


def test_dashboard_renders_and_reports_api_outage(demo_dir, monkeypatch):
    monkeypatch.setenv("CHURN_ARTIFACT_DIR", str(demo_dir))
    monkeypatch.setenv("CHURN_API_URL", "http://127.0.0.1:9")  # nothing listens here
    app = AppTest.from_file(APP, default_timeout=60).run()
    assert not app.exception
    assert [tab.label for tab in app.tabs] == TABS
    assert any("Scoring unavailable" in error.value for error in app.error)
    what_if = next(b for b in app.button if b.label == "Score edited customer")
    what_if.click().run()
    assert not app.exception
    assert sum("Scoring unavailable" in error.value for error in app.error) >= 2


def test_dashboard_renders_committed_bundle(monkeypatch):
    monkeypatch.setenv("CHURN_ARTIFACT_DIR", "deploy/artifacts")
    monkeypatch.setenv("CHURN_API_URL", "http://127.0.0.1:9")
    app = AppTest.from_file(APP, default_timeout=60).run()
    assert not app.exception
    labels = {metric.label for metric in app.metric}
    assert {"Past churners reached", "ROC-AUC", "Manual review"} <= labels
