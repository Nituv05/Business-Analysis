"""Copy the serving artifact set from a pipeline run into deploy/artifacts.

Usage: python scripts/build_deploy_bundle.py [artifacts/project]

The hosted app needs no raw data: it serves the verified bundles and a lookup
table of held-out test customers (public Kaggle profiles + synthetic behaviour).
Rebuild after every retrain, only once the challenger gate has passed
(scripts/challenger_check.py), and commit the result together with the model
change. deploy/model_registry.json records the production version; the
previous one is marked retired and stays recoverable from git history.
"""
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from churn_capstone.contracts import FeatureRow, SplitRow, read_table
from churn_capstone.features import subset
from churn_capstone.integration import load_runtime
from churn_capstone.lifecycle import update_registry

FILES = ("classifier.json", "classifier.joblib", "segmenter.json", "segmenter.joblib",
         "segment_profiles.csv", "segment_summary.csv", "classifier_metrics.json",
         "prediction_metadata.json", "eda_summary.json", "ood_profile.json")


def main(source="artifacts/project", target="deploy/artifacts", note=""):
    source, target = Path(source), Path(target)
    runtime = load_runtime(source)
    if runtime["mode"] != "real":
        raise SystemExit("Refusing to deploy demo-mode bundles")
    if target.exists():
        shutil.rmtree(target)
    (target / "monitoring").mkdir(parents=True)
    for name in FILES:
        shutil.copy2(source / name, target / name)
    for report in (source / "monitoring").glob("*"):
        shutil.copy2(report, target / "monitoring" / report.name)
    features = read_table(source / "features.csv", FeatureRow)
    split = read_table(source / "split.csv", SplitRow)
    lookup = subset(features, split, "test")
    lookup.to_csv(target / "lookup_features.csv", index=False)
    predictions = (source / "predictions.csv")
    scored = pd.read_csv(predictions, dtype={"customer_id": "string"})
    scored.loc[scored.customer_id.isin(lookup.customer_id)].to_csv(
        target / "predictions.csv", index=False)
    write_model_card(source, target, split)
    served = load_runtime(target)  # the copied set must load on its own
    registry = update_registry(target.parent / "model_registry.json", served["manifests"]["classifier"],
                               note=note)
    print(f"Deploy bundle ready: {target} ({len(lookup)} lookup customers); "
          f"production model {registry[-1]['model_version']}")


def write_model_card(source, target, split, reports=Path("reports/classification")):
    """Aggregate test-split evidence for the dashboard: no customer-level labels leave here."""
    evaluation = json.loads((reports / "test_evaluation.json").read_text(encoding="utf-8"))
    scores = pd.read_csv(source / "predictions.csv", dtype={"customer_id": "string"})
    labels = pd.read_csv(source / "labels_clean.csv", dtype={"customer_id": "string"})
    test = scores.merge(labels, on="customer_id").merge(split, on="customer_id")
    test = test.loc[test.split == "test"].sort_values("risk_score", ascending=False)
    captured = test.churn.cumsum().to_numpy() / test.churn.sum()
    steps = np.arange(1, 101)
    gains = [{"contacted": int(k), "captured": round(float(captured[len(test) * k // 100 - 1]), 4)}
             for k in steps]
    comparison = pd.read_csv(reports / "model_comparison.csv")
    best = (comparison.sort_values("val_pr_auc", ascending=False)
            .groupby(["kind", "feature_set"], as_index=False).first())
    importance = pd.read_csv(reports / "permutation_importance.csv")
    selected, baseline = evaluation["test"]["selected"], evaluation["test"]["baseline"]
    card = {
        "selected": {"kind": selected["kind"], "params": selected["params"],
                     "test": selected["metrics"], "validation": selected["validation"],
                     "subgroups": selected["subgroups"],
                     "threshold_sensitivity": selected["threshold_sensitivity"]},
        "baseline": {"kind": baseline["kind"], "test": baseline["metrics"]},
        "candidates_evaluated": evaluation["candidates_evaluated"],
        "gains_test": gains,
        "comparison": best[["kind", "feature_set", "val_roc_auc", "val_pr_auc"]].to_dict("records"),
        "importance": importance.to_dict("records"),
        "limitations": evaluation["limitations"],
    }
    (target / "model_card.json").write_text(json.dumps(card, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
