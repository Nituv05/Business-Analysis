import json

import numpy as np
import pytest

from churn_capstone import classification, model_selection
from churn_capstone.bundles import load_bundle


def test_contact_metrics_counts_top_share():
    y = np.array([1, 0, 1, 0, 0, 0, 0, 0, 0, 1])
    scores = np.array([0.9, 0.8, 0.7, 0.1, 0.2, 0.3, 0.05, 0.15, 0.25, 0.6])
    m = model_selection.contact_metrics(y, scores, shares=(0.2, 0.5))
    assert m["contacted_20"] == 2 and m["precision_at_20"] == 0.5
    assert m["capture_at_50"] == 1.0
    assert m["lift_at_50"] == pytest.approx(0.6 / 0.3)


def test_unknown_kind_is_rejected():
    with pytest.raises(ValueError):
        classification.build_model("unknown_model")


def test_comparison_selects_on_validation_and_scores_test_once(demo_dir, tmp_path, monkeypatch):
    monkeypatch.setattr(model_selection, "GRID", {
        "dummy": [{}],
        "logistic_regression": [{"class_weight": "balanced"}],
        "random_forest": [{"min_samples_leaf": 10, "n_estimators": 50}],
        "hist_gradient_boosting": [{"max_iter": 50}],
    })
    summary = model_selection.run(demo_dir, tmp_path)
    assert summary["selected"]["kind"] != "dummy"
    assert summary["test"]["baseline"]["kind"] == "logistic_regression"
    selected = summary["test"]["selected"]
    for split in ("validation", "metrics"):
        assert 0 <= selected[split]["roc_auc"] <= 1
        assert selected[split]["threshold"] == selected["validation"]["threshold"]
    for name in ("model_comparison.csv", "test_evaluation.json", "permutation_importance.csv",
                 "comparison_table.tex", "test_table.tex", "gains_test.png", "calibration_test.png"):
        assert (tmp_path / name).exists(), name
    json.loads((tmp_path / "test_evaluation.json").read_text())


def test_pipeline_ships_the_configured_model(demo_dir, config):
    model, manifest = load_bundle(demo_dir, "classifier")
    spec = config["classifier_model"]
    assert manifest["estimator"] == "HistGradientBoostingClassifier"
    assert manifest["feature_columns"] == list(classification.FEATURE_SETS[spec["feature_set"]])
    assert manifest["model_version"].endswith(config["classifier_tag"])
