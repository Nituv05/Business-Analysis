from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP_DIR = Path(__file__).resolve().parents[1] / "app"
PAGES = ["work_queue", "score", "insights", "control_room", "model_card", "monitoring"]


def page(module):
    """One page function on its own (AppTest cannot switch to function-based pages)."""
    script = (f"import sys\nsys.path.insert(0, {str(APP_DIR)!r})\nfrom common import CSS\n"
              f"from views import {module}\n{module}.render()\n")
    return AppTest.from_string(script, default_timeout=60)


def button(app, label):
    return next(b for b in app.button if b.label.startswith(label))


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.setenv("CHURN_API_URL", "http://127.0.0.1:9")  # nothing listens here
    monkeypatch.setenv("CHURN_DEMO_DELAY", "0")


def test_console_works_offline_on_demo_artifacts(demo_dir, offline, monkeypatch):
    monkeypatch.setenv("CHURN_ARTIFACT_DIR", str(demo_dir))
    app = AppTest.from_file(str(APP_DIR / "streamlit_app.py"), default_timeout=60).run()
    assert not app.exception
    assert any("Live scoring unavailable" in warning.value for warning in app.warning)
    first = app.session_state["current_case"]
    button(app, "Accepted").click().run()
    assert not app.exception
    assert app.session_state["outcomes"][first]["outcome"] == "accepted"
    assert app.session_state["current_case"] != first
    for module in PAGES:
        assert not page(module).run().exception, module
    scoring = page("score").run()
    button(scoring, "Score customer").click().run()
    assert any("API unreachable" in error.value for error in scoring.error)


def test_lifecycle_replay_on_committed_bundle(offline, monkeypatch):
    monkeypatch.setenv("CHURN_ARTIFACT_DIR", "deploy/artifacts")
    app = page("control_room").run()
    for _ in range(5):
        button(app, "Receive week").click().run()
    assert not app.exception
    incidents = app.session_state["lifecycle"]["incidents"]
    assert sorted(incidents) == [2, 3, 4, 5]
    button(app, "Open retraining review").click().run()
    button(app, "Train challenger").click().run()
    button(app, "Run champion").click().run()
    assert button(app, "Approve & promote").disabled  # needs the reviewer's confirmation
    app.checkbox[0].check().run()
    button(app, "Approve & promote").click().run()
    state = app.session_state["lifecycle"]
    assert state["challenger"] == "promoted" and state["served"].endswith("xgb-profile-v2-recent")
    assert [e["status"] for e in state["registry"]].count("production") == 1
    button(app, "Roll back").click().run()
    state = app.session_state["lifecycle"]
    assert state["served"].endswith("xgb-profile-v1") and not app.exception

    card = page("model_card").run()
    assert {"ROC-AUC", "PR-AUC", "Brier score"} <= {metric.label for metric in card.metric}
    insights = page("insights").run()
    assert "Past churners reached" in {metric.label for metric in insights.metric}


def test_weekly_batch_checks_read_plainly():
    import json
    import sys
    sys.path.insert(0, str(APP_DIR))
    from views.control_room import pipeline_steps, week_verdict

    history = json.loads(Path("deploy/artifacts/monitoring/monitoring_history.json").read_text())
    batches = history["batches"]
    assert [week_verdict(b)[1] for b in batches] == [
        "Healthy", "Inputs drifted", "Feed blocked", "Model failing", "Unusual customers"]
    assert [s[1] for s in pipeline_steps(batches[0], history)] == ["ok"] * 5
    blocked = pipeline_steps(batches[2], history)
    assert blocked[0][1] == "fail" and "tenure" in blocked[0][3]
    assert {s[1] for s in blocked[1:]} == {"skip"}
    failing = pipeline_steps(batches[3], history)
    assert failing[3][2] == "0 features drifted" and failing[4][1] == "fail"
    assert pipeline_steps(batches[4], history)[4][1] == "wait"  # labels not yet arrived
