import json
import shutil

import pytest
from fastapi.testclient import TestClient

from churn_capstone.api import create_app
from churn_capstone.integration import load_runtime
from churn_capstone.monitoring import drift_report, load_reference, performance_report, run_monitoring


@pytest.fixture
def client(demo_dir):
    with TestClient(create_app(demo_dir)) as test_client:
        yield test_client


def _payload(features, n=2):
    return {"contract_version": "2.0",
            "customers": json.loads(features.head(n).to_json(orient="records"))}


def test_root_lists_endpoints(client):
    body = client.get("/").json()
    assert body["endpoints"]["health"] == "/health"


def test_health_shows_mode_versions_threshold(client):
    body = client.get("/health").json()
    assert body["status"] == "ready" and body["mode"] == "demo"
    assert set(body["model_versions"]) == {"classifier", "segmenter"}
    assert 0 < body["threshold"] < 1


def test_predict_roundtrip(client, features):
    body = client.post("/predict", json=_payload(features)).json()
    assert [p["customer_id"] for p in body["predictions"]] == features.customer_id.head(2).tolist()
    first = body["predictions"][0]
    assert first["at_risk"] == (first["risk_score"] >= body["threshold"])
    assert first["segment_name"]


@pytest.mark.parametrize("mutate", [
    lambda p: p.update(contract_version="1.0"),
    lambda p: p["customers"][0].update(age=150),
    lambda p: p["customers"][0].pop("tenure"),
    lambda p: p["customers"][0].update(churn=1),
    lambda p: p["customers"].append(dict(p["customers"][0])),
    lambda p: p.update(customers=[]),
])
def test_invalid_requests_are_422(client, features, mutate):
    payload = _payload(features)
    mutate(payload)
    assert client.post("/predict", json=payload).status_code == 422


def test_missing_artifacts_fail_startup(tmp_path):
    with pytest.raises(FileNotFoundError):
        with TestClient(create_app(tmp_path)):
            pass


def test_monitoring_history_covers_three_batch_types(demo_dir):
    history = json.loads((demo_dir / "monitoring/monitoring_history.json").read_text())
    status = {b["batch_id"]: b for b in history["batches"]}
    assert status["batch_03_invalid"]["status"] == "rejected_invalid_input"
    shifted = status["batch_02_shifted"]
    assert {"age", "app_active_days_6m", "inflow_months"} <= set(shifted["drift"]["drifted_features"])
    assert shifted["performance"]["status"] == "evaluated"
    assert "feature_drift" in shifted["alerts"]


def test_reference_is_frozen(demo_dir, tmp_path):
    copy = tmp_path / "run"
    shutil.copytree(demo_dir, copy)
    runtime = load_runtime(copy)
    with open(copy / "reference_features.csv", "a") as handle:
        handle.write("\n")
    with pytest.raises(ValueError, match="changed"):
        load_reference(copy, runtime["versions"]["classifier"])
    with pytest.raises(ValueError, match="different model"):
        load_reference(demo_dir, "other-version")


def test_identical_batch_has_no_drift(features):
    report = drift_report(features, features)
    assert not report["investigation_required"]


def test_performance_waits_for_labels(demo_dir, labels):
    import pandas as pd
    predictions = pd.read_csv(demo_dir / "predictions.csv", dtype={"customer_id": "string"})
    assert performance_report(predictions)["status"] == "waiting_for_labels"
    result = performance_report(predictions, labels, 0.5)
    assert result["status"] == "evaluated" and 0 <= result["metrics"]["recall"] <= 1
    with pytest.raises(ValueError):
        performance_report(predictions, labels.head(10), 0.5)


def test_guardrail_breach_recommends_retraining(demo_dir, tmp_path):
    copy = tmp_path / "run"
    shutil.copytree(demo_dir, copy)
    runtime = load_runtime(copy)
    runtime["manifests"]["classifier"]["metrics"]["val_recall"] = 1.5
    summary = run_monitoring(copy, runtime, {"min_labeled_rows": 1}, with_evidently=False)
    stable = next(b for b in summary["batches"] if b["batch_id"] == "batch_01_stable")
    assert "recall_below_guardrail" in stable["alerts"]
    assert stable["action"].startswith("Retraining review")
