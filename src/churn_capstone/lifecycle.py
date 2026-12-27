"""Model lifecycle: registry of served versions and the champion/challenger gate.

Stages (docs/model_lifecycle.md has the full table with owners and gates):

    data -> train -> validate -> register -> challenger gate -> deploy
         -> monitor -> retraining review -> (train again) ... -> retire

* Every trained model is a versioned bundle (joblib + manifest with SHA-256,
  data version, feature columns, threshold, validation metrics) plus a frozen
  training reference and OOD profile tied to the same version.
* ``challenger_check`` compares a newly trained model (challenger) with the
  served one (champion) on the same labelled customers neither was selected on.
  It promotes only if every gate passes, including a paired-bootstrap check
  that the PR-AUC gain is larger than sampling noise; otherwise the champion
  keeps serving. Equivalent models therefore never replace each other, in
  either direction, which avoids churning the served model on noise.
* ``update_registry`` records what is in production. The previous version is
  marked ``retired`` but its bundle stays in git history, so rollback is a
  revert of ``deploy/artifacts`` to the commit named in the registry.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from .bundles import load_bundle
from .classification import SklearnClassifier, _aligned_labels

GATES = {
    "min_pr_auc_gain": 0.005,       # challenger must beat the champion's PR-AUC by this much
    "bootstrap_resamples": 1000,    # ...and the paired-bootstrap 95% lower bound of the gain
    "bootstrap_seed": 2026,         #    must be above zero (a gain larger than noise)
    "max_roc_auc_loss": 0.01,       # ...without losing more ROC-AUC than this
    "max_brier_increase": 0.01,     # ...or getting worse calibrated
    "max_subgroup_auc_loss": 0.03,  # ...or hurting any country/gender group of >= 100 customers
    "min_subgroup_rows": 100,
}


def load_classifier(directory) -> dict:
    """Verified classifier bundle only, so retired versions from git history can be compared."""
    model, manifest = load_bundle(directory, "classifier")
    classifier = SklearnClassifier(model, manifest["feature_columns"], manifest["model_version"])
    return {"classifier": classifier, "versions": {"classifier": manifest["model_version"]}}


def _scores(runtime, features):
    return runtime["classifier"].predict_risk(features).set_index("customer_id").risk_score.reindex(
        features.customer_id).to_numpy()


def _summary(y, scores):
    return {"pr_auc": float(average_precision_score(y, scores)), "roc_auc": float(roc_auc_score(y, scores)),
            "brier": float(brier_score_loss(y, scores))}


def challenger_check(champion, challenger, features, labels, gates=None) -> dict:
    """Score both runtimes on the same labelled customers and apply every gate."""
    gates = {**GATES, **(gates or {})}
    y = _aligned_labels(features, labels)
    old, new = _scores(champion, features), _scores(challenger, features)
    a, b = _summary(y, old), _summary(y, new)
    rng = np.random.default_rng(gates["bootstrap_seed"])
    gains = []
    for _ in range(gates["bootstrap_resamples"]):
        idx = rng.integers(0, len(y), len(y))
        if y[idx].min() == y[idx].max():
            continue
        gains.append(average_precision_score(y[idx], new[idx]) - average_precision_score(y[idx], old[idx]))
    low, high = (float(v) for v in np.quantile(gains, [0.025, 0.975]))
    gain = b["pr_auc"] - a["pr_auc"]
    results = {
        "pr_auc_gain": {"value": gain, "passed": gain >= gates["min_pr_auc_gain"]},
        "pr_auc_gain_significant": {"value": low, "interval_95": [low, high], "passed": low > 0},
        "roc_auc_loss": {"value": a["roc_auc"] - b["roc_auc"],
                         "passed": a["roc_auc"] - b["roc_auc"] <= gates["max_roc_auc_loss"]},
        "brier_increase": {"value": b["brier"] - a["brier"],
                           "passed": b["brier"] - a["brier"] <= gates["max_brier_increase"]},
    }
    worst = 0.0
    groups = {}
    for column in ("country", "gender"):
        for value in sorted(features[column].unique()):
            mask = features[column].eq(value).to_numpy()
            if mask.sum() < gates["min_subgroup_rows"] or len(np.unique(y[mask])) < 2:
                continue
            loss = roc_auc_score(y[mask], old[mask]) - roc_auc_score(y[mask], new[mask])
            groups[f"{column}={value}"] = float(loss)
            worst = max(worst, loss)
    results["subgroup_auc_loss"] = {"value": worst, "passed": worst <= gates["max_subgroup_auc_loss"],
                                    "groups": groups}
    promote = all(gate["passed"] for gate in results.values())
    return {
        "champion": champion["versions"]["classifier"], "challenger": challenger["versions"]["classifier"],
        "rows": int(len(y)), "positives": int(y.sum()), "champion_metrics": a, "challenger_metrics": b,
        "gates": results, "gate_policy": gates,
        "decision": "promote_challenger" if promote else "keep_champion",
    }


def update_registry(path, manifest, *, commit=None, note="") -> list:
    """Record ``manifest`` as the production classifier; retire the previous one."""
    path = Path(path)
    registry = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    if registry and registry[-1]["model_version"] == manifest["model_version"] \
            and registry[-1]["status"] == "production":
        return registry
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for entry in registry:
        if entry["status"] == "production":
            entry.update(status="retired", retired_at=now)
    metrics = manifest.get("metrics", {})
    registry.append({
        "model_version": manifest["model_version"], "estimator": manifest["estimator"],
        "data_version": manifest["data_version"], "trained_at": manifest["trained_at"],
        "threshold": manifest["threshold"],
        "val_roc_auc": round(metrics.get("val_roc_auc", float("nan")), 3),
        "val_pr_auc": round(metrics.get("val_pr_auc", float("nan")), 3),
        "status": "production", "deployed_at": now, "commit": commit, "note": note,
    })
    path.write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")
    return registry
