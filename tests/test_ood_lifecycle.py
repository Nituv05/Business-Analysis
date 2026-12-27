import json
import shutil

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from churn_capstone import classification
from churn_capstone.api import create_app
from churn_capstone.contracts import SplitRow, read_table
from churn_capstone.feature_engineering import DERIVED_COLUMNS, ProfileDeriver
from churn_capstone.features import subset
from churn_capstone.integration import load_runtime, score_with_policy
from churn_capstone.lifecycle import challenger_check, update_registry
from churn_capstone.ood import check_ood, fit_ood_profile, load_ood_profile, route


@pytest.fixture
def train(demo_dir, features):
    return subset(features, read_table(demo_dir / "split.csv", SplitRow), "train")


def test_training_customers_are_mostly_in_distribution(train):
    profile = fit_ood_profile(train, "v")
    flags = check_ood(train, profile)
    assert flags.ood.mean() <= 0.02  # only the 0.5% distance tail by construction


def test_out_of_range_values_are_flagged_with_reasons(train):
    profile = fit_ood_profile(train, "v")
    rows = train.head(3).copy()
    rows.loc[rows.index[0], "balance"] = train.balance.max() * 20 + 1
    rows.loc[rows.index[1], "age"] = 100 if train.age.max() < 100 else rows.age.iloc[1]
    result = check_ood(rows, profile)
    assert bool(result.ood.iloc[0])
    assert any("balance" in reason and "above training maximum" in reason for reason in result.ood_reasons.iloc[0])
    if train.age.max() < 100:
        assert any("age" in reason for reason in result.ood_reasons.iloc[1])


def test_unusual_combination_is_flagged(train):
    profile = fit_ood_profile(train, "v")
    row = train.head(1).copy()
    # Each value in range, but many app days with almost no sessions or transactions.
    row["app_active_days_6m"] = int(train.app_active_days_6m.max())
    row["app_sessions_6m"] = int(train.app_sessions_6m.min())
    row["transaction_count_6m"] = int(train.transaction_count_6m.min())
    row["inflow_months"] = int(train.inflow_months.min())
    row["inflow_6m"] = float(train.inflow_6m.max())
    assert bool(check_ood(row, profile).ood.iloc[0])


def test_route_policy():
    assert route(True, True) == "manual_review"
    assert route(True, False) == "retention_queue"
    assert route(False, False) == "no_action"


def test_ood_profile_is_tied_to_model_version(demo_dir):
    runtime = load_runtime(demo_dir)
    assert load_ood_profile(demo_dir, runtime["versions"]["classifier"])["rows"] > 0
    with pytest.raises(ValueError, match="different model"):
        load_ood_profile(demo_dir, "other-version")


def test_api_marks_ood_customer_for_manual_review(demo_dir, features):
    rows = json.loads(features.head(2).to_json(orient="records"))
    rows[1]["balance"] = float(features.balance.max() * 50 + 1)
    with TestClient(create_app(demo_dir)) as client:
        body = client.post("/predict", json={"contract_version": "2.0", "customers": rows}).json()
        health = client.get("/health").json()
    second = body["predictions"][1]
    assert second["ood"] and second["route"] == "manual_review" and second["ood_reasons"]
    assert 0 <= second["risk_score"] <= 1  # still scored, but not queued automatically
    assert body["ood_share"] >= 0.5 and body["warnings"]
    assert health["ood_check"]["distance_threshold"] > 0 and health["trained_at"]


def test_monitoring_covers_shift_types(demo_dir):
    history = json.loads((demo_dir / "monitoring/monitoring_history.json").read_text())
    batches = {b["batch_id"]: b for b in history["batches"]}
    assert {"batch_04_concept_drift", "batch_05_out_of_distribution"} <= set(batches)
    ood_batch = batches["batch_05_out_of_distribution"]
    assert ood_batch["ood_share"] >= history["policy"]["ood_share_alert"]
    assert "ood_share_high" in ood_batch["alerts"] and ood_batch["routes"].get("manual_review")
    assert ood_batch["performance"]["status"] == "waiting_for_labels"
    concept = batches["batch_04_concept_drift"]
    assert "broad_drift" not in concept["alerts"]  # inputs unchanged; only outcomes moved
    assert batches["batch_01_stable"]["ood_share"] < ood_batch["ood_share"]
    assert set(history["reference"]) == {"score_mean", "flagged_share", "churn_rate"}


def test_concept_drift_is_named_when_performance_falls_without_input_drift(demo_dir, tmp_path):
    from churn_capstone.monitoring import run_monitoring

    copy = tmp_path / "run"
    shutil.copytree(demo_dir, copy)
    runtime = load_runtime(copy)
    runtime["manifests"]["classifier"]["metrics"]["val_roc_auc"] = 1.5
    summary = run_monitoring(copy, runtime, {"min_labeled_rows": 1}, with_evidently=False)
    stable = next(b for b in summary["batches"] if b["batch_id"] == "batch_01_stable")
    assert "concept_drift_suspected" in stable["alerts"]


def test_derived_features_are_stateless_and_train(train, labels):
    deriver = ProfileDeriver().fit(train)
    out = deriver.transform(train.head(5))
    assert set(DERIVED_COLUMNS) <= set(out.columns)
    assert np.isfinite(out[list(DERIVED_COLUMNS)].to_numpy(float)).all()
    model = classification.train_model(train, labels, "logistic_regression", None,
                                       classification.FEATURE_SETS["profile_derived"], derived=True)
    assert model.predict_proba(train[list(classification.PROFILE_COLUMNS)].head(3)).shape == (3, 2)


def test_challenger_gate_keeps_champion_without_real_gain(demo_dir, features, labels):
    runtime = load_runtime(demo_dir)
    result = challenger_check(runtime, runtime, features, labels)
    assert result["gates"]["pr_auc_gain"]["value"] == pytest.approx(0)
    assert result["decision"] == "keep_champion"
    assert not result["gates"]["pr_auc_gain_significant"]["passed"]  # no gain beyond noise
    assert all(g["passed"] for name, g in result["gates"].items() if not name.startswith("pr_auc_gain"))


def test_registry_retires_previous_production(tmp_path):
    path = tmp_path / "registry.json"
    base = {"estimator": "X", "data_version": "d", "trained_at": "t", "threshold": 0.3,
            "metrics": {"val_roc_auc": 0.8, "val_pr_auc": 0.6}}
    update_registry(path, {**base, "model_version": "a"})
    update_registry(path, {**base, "model_version": "a"})  # idempotent
    registry = update_registry(path, {**base, "model_version": "b"})
    assert [(e["model_version"], e["status"]) for e in registry] == [("a", "retired"), ("b", "production")]


def test_score_with_policy_routes_every_customer(demo_dir, features):
    output = score_with_policy(features.head(20), load_runtime(demo_dir))
    assert set(output.route) <= {"retention_queue", "manual_review", "no_action"}
    assert (output.loc[~output.ood, "route"].eq("retention_queue") == output.loc[~output.ood, "at_risk"]).all()
    assert isinstance(output.ood_reasons.iloc[0], list) and pd.api.types.is_bool_dtype(output.ood)
