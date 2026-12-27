"""Leader-owned drift and delayed-label performance monitoring.

Reference = the classifier's training features, frozen with a checksum when the
model is trained. Incoming batches never overwrite it. Each batch is validated,
scored, compared with the reference (PSI) and, once labels arrive, evaluated.
Triggers recommend investigation or a retraining review; nothing retrains
automatically.

Shift types and how each is detected (see docs/model_lifecycle.md):

- covariate shift (who the customers are changes): feature PSI, Evidently;
- out-of-distribution inputs (values never seen in training): OOD share;
- prediction shift (the model's output changes): flagged share vs reference;
- label / prior shift (the churn rate itself changes): labelled churn rate vs
  the validation base rate, once labels arrive;
- concept drift (same inputs, different outcome): labelled performance drops
  while the inputs show no broad drift.
"""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .classification import evaluate
from .contracts import CATEGORICAL_COLUMNS, FEATURE_COLUMNS, FeatureRow, LabelRow, read_table, validate_table
from .integration import predict, score_with_policy, write_json

DEFAULT_POLICY = {
    "psi_threshold": 0.2,          # feature-level investigation trigger (common PSI convention)
    "drifted_share_for_review": 0.25,  # share of features over threshold that escalates drift
    "min_labeled_rows": 200,       # do not judge performance on smaller labelled batches
    "recall_tolerance": 0.10,      # absolute drop below validation recall
    "roc_auc_tolerance": 0.05,     # absolute drop below validation ROC-AUC
    "ood_share_alert": 0.05,       # OOD customers in a batch (about 0.5% expected by design)
    "flagged_share_tolerance": 0.10,  # absolute change in the share flagged at the threshold
    "churn_rate_tolerance": 0.05,  # absolute change in the labelled churn rate (label shift)
}


def _sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def freeze_reference(directory, train_features, model_version):
    """Write the training reference once per model version, with its checksum."""
    directory = Path(directory)
    path = directory / "reference_features.csv"
    validate_table(train_features, FeatureRow)
    train_features.to_csv(path, index=False)
    write_json(directory / "reference_manifest.json", {
        "model_version": model_version, "rows": len(train_features), "sha256": _sha256(path),
        "rule": "Frozen training reference. Regenerate only when a new model version is trained.",
    })


def load_reference(directory, model_version):
    directory = Path(directory)
    manifest = json.loads((directory / "reference_manifest.json").read_text(encoding="utf-8"))
    if manifest["model_version"] != model_version:
        raise ValueError("Reference belongs to a different model version")
    if _sha256(directory / "reference_features.csv") != manifest["sha256"]:
        raise ValueError("Reference features changed after freezing")
    return read_table(directory / "reference_features.csv", FeatureRow)


def _psi(p, q):
    p, q = np.maximum(p, 1e-6), np.maximum(q, 1e-6)
    return float(np.sum((q - p) * np.log(q / p)))


def feature_psi(reference: pd.Series, current: pd.Series, categorical: bool) -> float:
    if categorical:
        levels = sorted(set(reference) | set(current))
        p = reference.value_counts(normalize=True).reindex(levels, fill_value=0).to_numpy()
        q = current.value_counts(normalize=True).reindex(levels, fill_value=0).to_numpy()
        return _psi(p, q)
    ref, cur = reference.to_numpy(float), current.to_numpy(float)
    # Reference deciles only; constant references get a small finite band.
    inner = np.unique(np.quantile(ref, np.linspace(0.1, 0.9, 9)))
    if ref.min() == ref.max():
        v = ref[0]
        inner = np.array([v - max(abs(v) * 0.01, 0.5), v + max(abs(v) * 0.01, 0.5)])
    edges = np.r_[-np.inf, inner, np.inf]
    return _psi(np.histogram(ref, edges)[0] / len(ref), np.histogram(cur, edges)[0] / len(cur))


def drift_report(reference, current, threshold=0.2, columns=FEATURE_COLUMNS):
    validate_table(reference, FeatureRow)
    validate_table(current, FeatureRow)
    if threshold <= 0:
        raise ValueError("PSI threshold must be positive")
    metrics = {}
    for column in columns:
        psi = feature_psi(reference[column], current[column], column in CATEGORICAL_COLUMNS)
        metrics[column] = {"psi": psi, "investigate": psi >= threshold}
    drifted = [c for c, m in metrics.items() if m["investigate"]]
    return dict(threshold=threshold, features=metrics, drifted_features=drifted,
                drifted_share=len(drifted) / len(columns),
                investigation_required=bool(drifted))


def performance_report(predictions, labels=None, threshold=0.5):
    if not 0 <= threshold <= 1:
        raise ValueError("Decision threshold must be within [0, 1]")
    if labels is None:
        return {"status": "waiting_for_labels", "metrics": None}
    validate_table(labels, LabelRow)
    joined = predictions[["customer_id", "risk_score"]].merge(labels, on="customer_id",
                                                               validate="one_to_one")
    if len(joined) != len(predictions) or len(joined) != len(labels):
        raise ValueError("Labels must cover exactly the predicted customers")
    if joined.churn.nunique() < 2:
        return {"status": "single_class_labels", "metrics": None}
    return {"status": "evaluated",
            "metrics": evaluate(joined.churn.to_numpy(), joined.risk_score.to_numpy(), threshold)}


def make_batches(directory, test_features, test_labels, seed=7):
    """Write three incoming batches from held-out customers (simulated scenarios).

    stable: unchanged held-out customers. shifted: older, less digitally active
    customers with fewer inflow months (a plausible disengagement scenario).
    invalid: broken values a real feed could send. concept_drift: the second
    half's customers *unchanged*, but 35% of the active two-product
    non-churners now leave (for example a competitor targets loyal customers),
    so inputs look normal while outcomes change. out_of_distribution: valid
    values outside the training ranges (very large balances, credit scores
    below 350, ages above 92, zero salary), with no labels yet. Labels are the
    static source labels of the same customers (altered only in the concept
    drift scenario), written separately to model delayed arrival; they are
    simulated monitoring outcomes, not live performance.
    """
    rng = np.random.default_rng(seed)
    order = rng.permutation(len(test_features))
    half = len(order) // 2
    root = Path(directory) / "batches"
    stable = test_features.iloc[order[:half]].reset_index(drop=True)
    shifted = test_features.iloc[order[half:]].reset_index(drop=True).copy()
    shifted["age"] = (shifted.age + 8).clip(upper=100)
    shifted["app_active_days_6m"] = (shifted.app_active_days_6m * 0.55).round().astype("int64")
    shifted["app_sessions_6m"] = np.maximum(shifted.app_sessions_6m * 0.55, shifted.app_active_days_6m).round().astype("int64")
    shifted["inflow_months"] = (shifted.inflow_months - 2).clip(lower=0)
    shifted["inflow_6m"] = shifted.inflow_6m * shifted.inflow_months / 6
    flip = shifted.active_member.eq(1) & (rng.random(len(shifted)) < 0.4)
    shifted.loc[flip, "active_member"] = 0
    invalid = stable.head(20).copy()
    invalid.loc[invalid.index[:5], "age"] = 150
    invalid.loc[invalid.index[5:10], "country"] = "Atlantis"
    invalid = invalid.drop(columns="tenure")
    for name, frame in {"batch_01_stable": stable, "batch_02_shifted": shifted}.items():
        folder = root / name
        folder.mkdir(parents=True, exist_ok=True)
        validate_table(frame, FeatureRow).to_csv(folder / "features.csv", index=False)
        labels = test_labels.loc[test_labels.customer_id.isin(frame.customer_id)]
        labels.to_csv(folder / "labels.csv", index=False)
    folder = root / "batch_03_invalid"
    folder.mkdir(parents=True, exist_ok=True)
    invalid.to_csv(folder / "features.csv", index=False)

    concept = test_features.iloc[order[half:]].reset_index(drop=True)
    concept_labels = concept[["customer_id"]].merge(test_labels, on="customer_id", validate="one_to_one")
    loyal = concept.active_member.eq(1).to_numpy() & concept.products_number.eq(2).to_numpy()
    newly_lost = loyal & concept_labels.churn.eq(0).to_numpy() & (rng.random(len(concept)) < 0.35)
    concept_labels.loc[newly_lost, "churn"] = 1
    folder = root / "batch_04_concept_drift"
    folder.mkdir(parents=True, exist_ok=True)
    validate_table(concept, FeatureRow).to_csv(folder / "features.csv", index=False)
    concept_labels.to_csv(folder / "labels.csv", index=False)

    unusual = stable.head(200).copy()
    blocks = np.array_split(np.arange(len(unusual)), 4)
    unusual.loc[blocks[0], "balance"] = unusual.loc[blocks[0], "balance"].clip(lower=50_000) * 20
    unusual.loc[blocks[1], "credit_score"] = 300 + (unusual.loc[blocks[1], "credit_score"] % 50)
    unusual.loc[blocks[2], "age"] = 93 + (unusual.loc[blocks[2], "age"] % 8)
    unusual.loc[blocks[3], "estimated_salary"] = 0.0
    folder = root / "batch_05_out_of_distribution"
    folder.mkdir(parents=True, exist_ok=True)
    validate_table(unusual, FeatureRow).to_csv(folder / "features.csv", index=False)


def evidently_report(reference, current, path):
    """Save an Evidently data-drift HTML report for one batch."""
    from evidently import Report
    from evidently.presets import DataDriftPreset

    columns = list(FEATURE_COLUMNS)
    report = Report([DataDriftPreset()])
    report.run(current[columns], reference[columns]).save_html(str(path))


def run_monitoring(directory, runtime, policy=None, *, with_evidently=True):
    """Process every batch in `<directory>/batches`, write history and triggers."""
    directory = Path(directory)
    policy = {**DEFAULT_POLICY, **(policy or {})}
    versions = runtime["versions"]
    reference = load_reference(directory, versions["classifier"])
    baseline = runtime["manifests"]["classifier"]["metrics"]
    threshold = runtime["threshold"]
    reference_scores = predict(reference, runtime["classifier"], runtime["segmenter"], runtime["profiles"])
    reference_stats = {"score_mean": float(reference_scores.risk_score.mean()),
                       "flagged_share": float((reference_scores.risk_score >= threshold).mean()),
                       "churn_rate": baseline["val_positives"] / baseline["val_rows"]}
    out = directory / "monitoring"
    out.mkdir(parents=True, exist_ok=True)
    history = []
    for folder in sorted((directory / "batches").iterdir()):
        if not folder.is_dir():
            continue
        entry = {"batch_id": folder.name, "model_versions": versions}
        try:
            current = read_table(folder / "features.csv", FeatureRow)
        except ValueError as error:
            rows = len(pd.read_csv(folder / "features.csv"))
            entry.update(status="rejected_invalid_input", rows=rows, error=str(error)[:300],
                         alerts=["schema_or_value_violation"], action="Fix the feed; batch not scored.")
            history.append(entry)
            continue
        predictions = score_with_policy(current, runtime)
        drift = drift_report(reference, current, policy["psi_threshold"])
        labels_path = folder / "labels.csv"
        labels = read_table(labels_path, LabelRow) if labels_path.exists() else None
        performance = performance_report(predictions, labels, threshold)
        flagged_share = float((predictions.risk_score >= threshold).mean())
        ood_share = float(predictions.ood.mean())
        signals = {"ood_share": ood_share, "flagged_share": flagged_share}
        alerts, action = _triggers(drift, performance, baseline, policy, signals, reference_stats)
        entry.update(
            status="scored", rows=len(current),
            score_mean=float(predictions.risk_score.mean()),
            flagged_share=flagged_share, ood_share=ood_share,
            ood_examples=[r for reasons in predictions.ood_reasons for r in reasons][:5],
            routes=predictions.route.value_counts().to_dict(),
            segment_share=predictions.segment_id.value_counts(normalize=True).round(4).to_dict(),
            drift={"drifted_features": drift["drifted_features"],
                   "drifted_share": drift["drifted_share"],
                   "psi": {c: round(m["psi"], 4) for c, m in drift["features"].items()}},
            performance=performance, alerts=alerts, action=action,
        )
        if with_evidently:
            report = out / f"evidently_{folder.name}.html"
            evidently_report(reference, current, report)
            entry["evidently_report"] = report.name
        history.append(entry)
    _escalate_consecutive_drift(history)
    summary = {"policy": policy, "baseline_validation": baseline, "reference_rows": len(reference),
               "reference": reference_stats, "batches": history}
    write_json(out / "monitoring_history.json", summary)
    return summary


def _triggers(drift, performance, baseline, policy, signals=None, reference=None):
    alerts = []
    signals, reference = signals or {}, reference or {}
    if drift["investigation_required"]:
        alerts.append("feature_drift")
    if drift["drifted_share"] >= policy["drifted_share_for_review"]:
        alerts.append("broad_drift")
    if signals.get("ood_share", 0) >= policy["ood_share_alert"]:
        alerts.append("ood_share_high")
    if ("flagged_share" in signals and "flagged_share" in reference
            and abs(signals["flagged_share"] - reference["flagged_share"]) >= policy["flagged_share_tolerance"]):
        alerts.append("prediction_shift")
    metrics = performance.get("metrics")
    if metrics and metrics["rows"] >= policy["min_labeled_rows"]:
        if ("churn_rate" in reference and abs(metrics["positives"] / metrics["rows"] - reference["churn_rate"])
                >= policy["churn_rate_tolerance"]):
            alerts.append("label_shift")
        if metrics["recall"] < baseline.get("val_recall", 0) - policy["recall_tolerance"]:
            alerts.append("recall_below_guardrail")
        if metrics["roc_auc"] < baseline.get("val_roc_auc", 0) - policy["roc_auc_tolerance"]:
            alerts.append("roc_auc_below_guardrail")
    breached = {"recall_below_guardrail", "roc_auc_below_guardrail"} & set(alerts)
    if breached and "broad_drift" not in alerts:
        alerts.append("concept_drift_suspected")
        action = ("Retraining review: performance fell while the inputs look like the training data, "
                  "so the input-outcome relationship has changed (concept drift). Retrain on recent "
                  "labelled customers and re-select the threshold.")
    elif breached:
        action = "Retraining review: performance guardrail breached on a sufficiently large labelled batch."
    elif "ood_share_high" in alerts:
        action = ("Check the feed and the customer base: many customers are outside the training data; "
                  "they are routed to manual review, not to the automatic queue.")
    elif "broad_drift" in alerts:
        action = "Investigate drift now; retraining review if labelled performance confirms impact."
    elif alerts:
        action = "Investigate drifted features; keep serving the current model."
    else:
        action = "No action."
    return alerts, action


def _escalate_consecutive_drift(history):
    previous = False
    for entry in history:
        drifted = "feature_drift" in entry.get("alerts", [])
        if drifted and previous and "sustained_drift" not in entry["alerts"]:
            entry["alerts"].append("sustained_drift")
            entry["action"] += " Two consecutive drifted batches: schedule a retraining review."
        previous = drifted
