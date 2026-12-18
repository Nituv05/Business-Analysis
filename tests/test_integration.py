import json
import shutil

import pandas as pd
import pytest

from churn_capstone.bundles import load_bundle
from churn_capstone.integration import load_runtime, predict


def test_pipeline_artifacts_and_versions(demo_dir):
    for name in ["features.csv", "split.csv", "classifier.json", "classifier.joblib",
                 "segmenter.json", "segment_profiles.csv", "predictions.csv",
                 "reference_features.csv", "monitoring/monitoring_history.json"]:
        assert (demo_dir / name).exists(), name
    manifest = json.loads((demo_dir / "classifier.json").read_text())
    assert manifest["mode"] == "demo" and manifest["contract_version"] == "2.0"
    assert 0 < manifest["threshold"] < 1 and "val_roc_auc" in manifest["metrics"]


def test_predict_returns_each_customer_once_in_any_order(demo_dir, features):
    runtime = load_runtime(demo_dir)
    shuffled = features.sample(frac=1, random_state=1).reset_index(drop=True)
    output = predict(shuffled, runtime["classifier"], runtime["segmenter"], runtime["profiles"])
    assert sorted(output.customer_id) == sorted(features.customer_id)
    assert output.risk_score.between(0, 1).all()
    assert set(output.segment_id) <= set(runtime["profiles"].segment_id)


def test_segmentation_ignores_label_and_demographics(demo_dir):
    manifest = json.loads((demo_dir / "segmenter.json").read_text())
    assert not {"churn", "age", "gender", "country"} & set(manifest["feature_columns"])


def test_tampered_artifact_is_rejected(demo_dir, tmp_path):
    copy = tmp_path / "bundle"
    shutil.copytree(demo_dir, copy)
    with open(copy / "classifier.joblib", "ab") as handle:
        handle.write(b"tamper")
    with pytest.raises(ValueError, match="checksum"):
        load_bundle(copy, "classifier")


def test_wrong_contract_or_library_version_is_rejected(demo_dir, tmp_path):
    copy = tmp_path / "bundle"
    shutil.copytree(demo_dir, copy)
    manifest = json.loads((copy / "segmenter.json").read_text())
    (copy / "segmenter.json").write_text(json.dumps({**manifest, "sklearn_version": "0.1.0"}))
    with pytest.raises(ValueError, match="scikit-learn"):
        load_bundle(copy, "segmenter")
    (copy / "segmenter.json").write_text(json.dumps({**manifest, "contract_version": "1.0"}))
    with pytest.raises(ValueError, match="contract"):
        load_bundle(copy, "segmenter")


def test_unknown_segment_fails_integration(demo_dir, features):
    runtime = load_runtime(demo_dir)
    profiles = runtime["profiles"].head(1)
    with pytest.raises(ValueError, match="Unknown segment"):
        predict(features, runtime["classifier"], runtime["segmenter"], profiles)


def test_broken_classifier_output_rejected(demo_dir, features):
    runtime = load_runtime(demo_dir)

    class Broken:
        def predict_risk(self, frame):
            return pd.DataFrame({"customer_id": frame.customer_id[:-1], "risk_score": 0.5})

    with pytest.raises(ValueError):
        predict(features, Broken(), runtime["segmenter"], runtime["profiles"])


def test_training_never_sees_validation_or_test(demo_dir):
    split = pd.read_csv(demo_dir / "split.csv", dtype={"customer_id": "string"})
    reference = pd.read_csv(demo_dir / "reference_features.csv", dtype={"customer_id": "string"})
    train_ids = set(split.loc[split.split.eq("train"), "customer_id"])
    assert set(reference.customer_id) == train_ids
