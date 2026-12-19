import json
from pathlib import Path

import pytest
import sklearn

from churn_capstone.contracts import FeatureRow, read_table
from churn_capstone.integration import load_runtime, predict

BUNDLE = Path("deploy/artifacts")


def test_committed_deploy_bundle_loads_and_scores():
    manifest = json.loads((BUNDLE / "classifier.json").read_text())
    if manifest["sklearn_version"].split(".")[:2] != sklearn.__version__.split(".")[:2]:
        pytest.skip("Runtime scikit-learn differs from the deploy pin (deploy/constraints.txt)")
    runtime = load_runtime(BUNDLE)
    assert runtime["mode"] == "real"
    lookup = read_table(BUNDLE / "lookup_features.csv", FeatureRow)
    output = predict(lookup.head(50), runtime["classifier"], runtime["segmenter"], runtime["profiles"])
    assert len(output) == 50
    history = json.loads((BUNDLE / "monitoring/monitoring_history.json").read_text())
    assert history["batches"][0]["model_versions"] == runtime["versions"]


def test_constraints_pin_training_sklearn():
    manifest = json.loads((BUNDLE / "classifier.json").read_text())
    pins = (Path("deploy/constraints.txt")).read_text()
    assert f"scikit-learn=={manifest['sklearn_version']}" in pins
