"""Precompute the retraining episode replayed by the dashboard's lifecycle control room.

Usage (after `churn run` and scripts/build_deploy_bundle.py):
    python scripts/build_lifecycle_demo.py

Protocol, fixed before the result was seen:

* Trigger: week 4 (``batch_04_concept_drift``) raised concept-drift alerts.
* Challenger: the champion's estimator and hyper-parameters (no new search),
  refit on the training split plus the 1,000 labelled week-4 customers, with
  the recent rows weighted 3x so the new input-outcome relation is not drowned
  out by 6,000 older rows.
* Gate data: a follow-up labelled sample that neither model saw. It is the
  other held-out half (the week-1 customers) relabelled with the same
  simulated drift rule as week 4 (35% of active two-product non-churners now
  leave; seed 2027). The champion/challenger gate of churn_capstone.lifecycle
  runs on it unchanged.
* Also reported: both models on the original week-1 labels (the old concept),
  so the cost of adapting is visible.

Only aggregates are written (metrics, gate results, group averages), never
customer rows. The labels are simulated outcomes, not live bank data.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from churn_capstone.classification import SklearnClassifier, _aligned_labels, build_model, feature_frame
from churn_capstone.contracts import FeatureRow, LabelRow, SplitRow, read_table
from churn_capstone.lifecycle import GATES, challenger_check, load_classifier

RECENT_WEIGHT = 3.0
DRIFT_SHARE = 0.35
FOLLOW_UP_SEED = 2027
CHALLENGER_VERSION = "xgb-profile-v2-recent"


def follow_up_labels(features, labels, seed=FOLLOW_UP_SEED):
    """Same drift rule as monitoring.make_batches, applied to customers neither model trained on."""
    rng = np.random.default_rng(seed)
    out = features[["customer_id"]].merge(labels, on="customer_id", validate="one_to_one")
    loyal = features.active_member.eq(1).to_numpy() & features.products_number.eq(2).to_numpy()
    lost = loyal & out.churn.eq(0).to_numpy() & (rng.random(len(features)) < DRIFT_SHARE)
    out.loc[lost, "churn"] = 1
    return out, loyal


def rounded(value, digits=4):
    if isinstance(value, dict):
        return {key: rounded(item, digits) for key, item in value.items()}
    if isinstance(value, list):
        return [rounded(item, digits) for item in value]
    if isinstance(value, float):
        return round(value, digits)
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--source", default="artifacts/project")
    parser.add_argument("--champion", default="deploy/artifacts")
    parser.add_argument("--out", default="deploy/artifacts/lifecycle_demo.json")
    args = parser.parse_args(argv)
    source, batches = Path(args.source), Path(args.source) / "batches"

    features = read_table(source / "features.csv", FeatureRow)
    labels = read_table(source / "labels_clean.csv", LabelRow)
    split = read_table(source / "split.csv", SplitRow)
    train = features.merge(split, on="customer_id").query("split == 'train'").drop(columns="split")
    recent = read_table(batches / "batch_04_concept_drift" / "features.csv", FeatureRow)
    recent_labels = read_table(batches / "batch_04_concept_drift" / "labels.csv", LabelRow)
    holdout = read_table(batches / "batch_01_stable" / "features.csv", FeatureRow)
    holdout_labels = read_table(batches / "batch_01_stable" / "labels.csv", LabelRow)
    gate_labels, loyal = follow_up_labels(holdout, holdout_labels)

    champion = load_classifier(args.champion)
    manifest = json.loads((Path(args.champion) / "classifier.json").read_text(encoding="utf-8"))
    columns = manifest["feature_columns"]
    card = json.loads((Path(args.champion) / "model_card.json").read_text(encoding="utf-8"))
    params = card["selected"]["params"]

    rows = pd.concat([train, recent], ignore_index=True)
    all_labels = pd.concat([labels, recent_labels]).drop_duplicates("customer_id", keep="last")
    weights = np.r_[np.ones(len(train)), np.full(len(recent), RECENT_WEIGHT)]
    model = build_model("xgboost", params, columns)
    model.fit(feature_frame(rows, columns), _aligned_labels(rows, all_labels), model__sample_weight=weights)
    challenger = {"classifier": SklearnClassifier(model, columns, CHALLENGER_VERSION),
                  "versions": {"classifier": CHALLENGER_VERSION}}

    gate = challenger_check(champion, challenger, holdout, gate_labels)
    old_concept = challenger_check(champion, challenger, holdout, holdout_labels)

    old_scores = champion["classifier"].predict_risk(holdout).set_index("customer_id").risk_score
    new_scores = challenger["classifier"].predict_risk(holdout).set_index("customer_id").risk_score
    ids = holdout.customer_id
    group = {
        "name": "Active members with two products",
        "rows": int(loyal.sum()),
        "churn_rate_before": float(holdout_labels.set_index("customer_id").churn.reindex(ids)[loyal].mean()),
        "churn_rate_after": float(gate_labels.set_index("customer_id").churn.reindex(ids)[loyal].mean()),
        "champion_mean_score": float(old_scores.reindex(ids)[loyal].mean()),
        "challenger_mean_score": float(new_scores.reindex(ids)[loyal].mean()),
        "champion_flagged": float((old_scores.reindex(ids)[loyal] >= manifest["threshold"]).mean()),
        "challenger_flagged": float((new_scores.reindex(ids)[loyal] >= manifest["threshold"]).mean()),
    }
    result = {
        "note": "Replayed retraining episode. Labels are simulated outcomes; see the script docstring.",
        "trigger_batch": "batch_04_concept_drift",
        "champion": {"model_version": manifest["model_version"], "estimator": manifest["estimator"],
                     "params": params, "threshold": manifest["threshold"],
                     "train_rows": int(len(train))},
        "challenger": {"model_version": CHALLENGER_VERSION, "estimator": manifest["estimator"],
                       "params": params, "threshold": manifest["threshold"],
                       "train_rows": int(len(train)), "recent_rows": int(len(recent)),
                       "recent_weight": RECENT_WEIGHT,
                       "recent_churn_rate": float(recent_labels.churn.mean())},
        "gate_data": {"rows": gate["rows"], "positives": gate["positives"],
                      "description": "Follow-up labelled sample: 1,000 held-out customers relabelled "
                                     "with the week-4 drift rule; neither model trained on them."},
        "gate": {"decision": gate["decision"], "champion_metrics": gate["champion_metrics"],
                 "challenger_metrics": gate["challenger_metrics"], "gates": gate["gates"],
                 "policy": GATES},
        "old_concept": {"decision": old_concept["decision"],
                        "champion_metrics": old_concept["champion_metrics"],
                        "challenger_metrics": old_concept["challenger_metrics"]},
        "changed_group": group,
    }
    out = Path(args.out)
    out.write_text(json.dumps(rounded(result), indent=2) + "\n", encoding="utf-8")
    for name, item in gate["gates"].items():
        print(f"{name:24s} {item['value']:+.4f}  {'pass' if item['passed'] else 'FAIL'}")
    print(f"decision: {gate['decision']} -> {out}")


if __name__ == "__main__":
    main()
