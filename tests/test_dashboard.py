from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")


def test_dashboard_renders_and_reports_api_outage(demo_dir, monkeypatch):
    monkeypatch.setenv("CHURN_ARTIFACT_DIR", str(demo_dir))
    monkeypatch.setenv("CHURN_API_URL", "http://127.0.0.1:9")  # nothing listens here
    app = AppTest.from_file(APP, default_timeout=60).run()
    assert not app.exception
    assert [tab.label for tab in app.tabs] == [
        "Customer lookup", "Segments & portfolio", "Model", "Monitoring"]
    app.button[0].click().run()
    assert any("Scoring unavailable" in error.value for error in app.error)
