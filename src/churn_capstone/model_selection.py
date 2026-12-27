"""Churn classifier comparison and locked test evaluation (owner: ML Classification).

Protocol, in this order:

1. Candidates (dummy prior, Logistic Regression, Random Forest, histogram
   gradient boosting and XGBoost when installed) are trained on the training split only, for three feature
   sets: the 10 Kaggle profile columns, the same columns plus 7 derived
   features (``feature_engineering``), and profile + 14 synthetic behaviour
   columns. Each kind has a small parameter grid.
2. Every candidate is scored on the validation split. The selected model is
   the one with the highest validation PR-AUC (ranking quality on the minority
   class is what a contact list needs). Its F1 threshold is chosen on
   validation too.
3. Only then are the selected model and the Logistic Regression baseline
   scored once on the untouched test split. Test numbers are reported, never
   used to choose anything.

Business metrics follow the course's "technical metrics are not business
evaluation": precision, recall (capture) and lift when the bank can contact a
fixed share of customers, plus calibration (Brier) and subgroup checks.

Run after ``churn run``::

    python -m churn_capstone.model_selection --artifacts artifacts/project --out reports/classification
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.calibration import calibration_curve
from sklearn.inspection import permutation_importance
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from . import classification
from .contracts import FeatureRow, LabelRow, SplitRow, feature_frame, read_table
from .features import subset
from .integration import write_json

FEATURE_SETS = classification.FEATURE_SETS
GRID = {
    "dummy": [{}],
    "logistic_regression": [{"class_weight": "balanced"}, {"class_weight": None}],
    "random_forest": [{"min_samples_leaf": leaf, "max_features": share}
                      for leaf in (5, 10, 20) for share in ("sqrt", 0.5)],
    "hist_gradient_boosting": [{"learning_rate": rate, "max_leaf_nodes": leaves, "max_iter": rounds,
                                "min_samples_leaf": 20, "l2_regularization": 1.0}
                               for rate in (0.03, 0.1) for leaves in (15, 31) for rounds in (150, 300)],
}
if importlib.util.find_spec("xgboost") is not None:
    # scale_pos_weight ~ negatives/positives (4.0) is XGBoost's class-imbalance weighting.
    GRID["xgboost"] = [{"learning_rate": rate, "max_depth": depth, "scale_pos_weight": weight}
                       for rate in (0.03, 0.1) for depth in (3, 5) for weight in (1.0, 4.0)]
CONTACT_SHARES = (0.05, 0.10, 0.20, 0.30)
LABELS = {"dummy": "Dummy (prior)", "logistic_regression": "Logistic Regression",
          "random_forest": "Random Forest", "hist_gradient_boosting": "Gradient boosting",
          "xgboost": "XGBoost"}
SET_LABELS = {"profile": "profile", "profile_derived": "profile + derived",
              "profile_behaviour": "profile + behaviour"}
MIN_SUBGROUP_ROWS = 100


def contact_metrics(y, scores, shares=CONTACT_SHARES):
    """Precision, capture (recall) and lift when the top ``share`` of customers is contacted."""
    y = np.asarray(y)
    order = np.argsort(-np.asarray(scores), kind="stable")
    base = y.mean()
    out = {}
    for share in shares:
        k = max(1, int(round(share * len(y))))
        hits = int(y[order[:k]].sum())
        tag = f"{int(round(share * 100))}"
        out[f"contacted_{tag}"] = k
        out[f"precision_at_{tag}"] = hits / k
        out[f"capture_at_{tag}"] = hits / max(1, int(y.sum()))
        out[f"lift_at_{tag}"] = (hits / k) / base if base else 0.0
    return out


def full_metrics(y, scores, threshold):
    metrics = classification.evaluate(y, scores, threshold)
    metrics["brier"] = float(brier_score_loss(y, scores))
    metrics["mean_score"] = float(np.mean(scores))
    metrics["base_rate"] = float(np.mean(y))
    metrics.update(contact_metrics(y, scores))
    return metrics


def threshold_table(y, scores, thresholds=np.round(np.arange(0.20, 0.71, 0.05), 2)):
    rows = []
    for t in thresholds:
        m = classification.evaluate(y, scores, float(t))
        rows.append({"threshold": float(t), "flagged_share": float(np.mean(scores >= t)),
                     "precision": m["precision"], "recall": m["recall"], "f1": m["f1"]})
    return rows


def subgroup_table(frame, y, scores, threshold, segments=None):
    data = frame[["customer_id", "country", "gender", "age"]].assign(y=y, score=scores)
    data["age_band"] = pd.cut(data.age, [0, 29, 39, 49, 59, 200], labels=["<30", "30-39", "40-49", "50-59", "60+"])
    if segments is not None:
        data = data.merge(segments, on="customer_id", how="left")
    rows = []
    for column in ("country", "gender", "age_band", "segment_id"):
        if column not in data:
            continue
        for value, group in data.groupby(column, observed=True):
            flagged = group.score >= threshold
            positives = int(group.y.sum())
            row = {"group": column, "value": str(value), "rows": int(len(group)), "churn_rate": float(group.y.mean()),
                   "flagged_share": float(flagged.mean())}
            if len(group) >= MIN_SUBGROUP_ROWS and positives:
                row["recall"] = float((flagged & group.y.eq(1)).sum() / positives)
                row["precision"] = float(group.y[flagged].mean()) if flagged.any() else 0.0
                row["roc_auc"] = float(roc_auc_score(group.y, group.score)) if group.y.nunique() == 2 else None
            else:
                row["note"] = f"fewer than {MIN_SUBGROUP_ROWS} rows; not evaluated"
            rows.append(row)
    return rows


def compare(train, valid, labels, seed):
    """Fit every candidate on train and score it on validation. Returns all rows and fitted best models."""
    y_valid = classification._aligned_labels(valid, labels)
    rows, fitted = [], {}
    for set_name, columns in FEATURE_SETS.items():
        for kind, grid in GRID.items():
            for params in grid:
                model = classification.train_model(train, labels, kind, params, columns, seed,
                                                   set_name in classification.DERIVED_FEATURE_SETS)
                scores = model.predict_proba(feature_frame(valid, columns))[:, 1]
                row = {"kind": kind, "feature_set": set_name, "params": json.dumps(params, sort_keys=True),
                       "val_roc_auc": float(roc_auc_score(y_valid, scores)),
                       "val_pr_auc": float(average_precision_score(y_valid, scores)),
                       "val_brier": float(brier_score_loss(y_valid, scores)),
                       **{f"val_{k}": v for k, v in contact_metrics(y_valid, scores, (0.10, 0.20)).items()
                          if not k.startswith("contacted")}}
                rows.append(row)
                key = (kind, set_name)
                if key not in fitted or row["val_pr_auc"] > fitted[key][1]["val_pr_auc"]:
                    fitted[key] = (model, row, params, columns)
    return pd.DataFrame(rows), fitted


def _figures(out, curves, calibration, importance):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    colours = {"selected": "#257de0", "baseline": "#f47230"}
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})

    fig, ax = plt.subplots(figsize=(6.2, 4.2))
    for key, (label, share, capture) in curves.items():
        ax.plot(share, capture, color=colours[key], lw=2, label=label)
    ax.plot([0, 1], [0, 1], color="#9a9a9a", lw=1.2, ls="--", label="Random contact")
    for x in (0.10, 0.20):
        ax.axvline(x, color="#d0d0d0", lw=0.8, zorder=0)
    ax.set_xlabel("Share of customers contacted (highest risk first)")
    ax.set_ylabel("Share of churners reached")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.grid(axis="y", color="#ececec")
    ax.legend(frameon=False, loc="lower right")
    ax.set_title("Cumulative gains on the test split", loc="left", fontsize=11)
    fig.tight_layout()
    fig.savefig(out / "gains_test.png", dpi=200)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(5.2, 4.2))
    for key, (label, predicted, observed) in calibration.items():
        ax.plot(predicted, observed, color=colours[key], lw=2, marker="o", ms=4, label=label)
    ax.plot([0, 1], [0, 1], color="#9a9a9a", lw=1.2, ls="--", label="Perfect calibration")
    ax.set_xlabel("Mean predicted score (decile)")
    ax.set_ylabel("Observed churn rate")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.grid(axis="y", color="#ececec")
    ax.legend(frameon=False, loc="upper left")
    ax.set_title("Calibration on the test split", loc="left", fontsize=11)
    fig.tight_layout()
    fig.savefig(out / "calibration_test.png", dpi=200)
    plt.close(fig)

    top = importance.head(12).iloc[::-1]
    fig, ax = plt.subplots(figsize=(6.2, 4.2))
    ax.barh(top.feature, top.importance, color=colours["selected"], height=0.6)
    ax.set_xlabel("Drop in validation PR-AUC when the feature is shuffled")
    ax.grid(axis="x", color="#ececec")
    ax.set_title("Permutation importance, selected model", loc="left", fontsize=11)
    fig.tight_layout()
    fig.savefig(out / "importance_validation.png", dpi=200)
    plt.close(fig)


def _latex(out, best_rows, test):
    def pct(x):
        return f"{100 * x:.1f}\\%"

    lines = [
        "\\begin{tabular}{llrrrr}", "\\toprule",
        "Model & Features & ROC-AUC & PR-AUC & Brier & Lift@10\\% \\\\", "\\midrule",
    ]
    for row in best_rows.itertuples():
        features = SET_LABELS[row.feature_set]
        lines.append(f"{LABELS[row.kind]} & {features} & {row.val_roc_auc:.3f} & {row.val_pr_auc:.3f} & "
                     f"{row.val_brier:.3f} & {row.val_lift_at_10:.2f} \\\\")
    lines += ["\\bottomrule", "\\end{tabular}"]
    (out / "comparison_table.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")

    sel, base = test["selected"]["metrics"], test["baseline"]["metrics"]
    names = (LABELS[test["selected"]["kind"]], LABELS["logistic_regression"])
    rows = [
        ("ROC-AUC", f"{sel['roc_auc']:.3f}", f"{base['roc_auc']:.3f}"),
        ("PR-AUC", f"{sel['pr_auc']:.3f}", f"{base['pr_auc']:.3f}"),
        ("Brier score (lower is better)", f"{sel['brier']:.3f}", f"{base['brier']:.3f}"),
        ("Mean score vs. churn rate", f"{sel['mean_score']:.3f} vs {sel['base_rate']:.3f}",
         f"{base['mean_score']:.3f} vs {base['base_rate']:.3f}"),
        ("Threshold (chosen on validation)", f"{sel['threshold']:.2f}", f"{base['threshold']:.2f}"),
        ("Precision / recall at threshold", f"{pct(sel['precision'])} / {pct(sel['recall'])}",
         f"{pct(base['precision'])} / {pct(base['recall'])}"),
        ("Contact top 10\\%: precision, capture, lift",
         f"{pct(sel['precision_at_10'])}, {pct(sel['capture_at_10'])}, {sel['lift_at_10']:.2f}$\\times$",
         f"{pct(base['precision_at_10'])}, {pct(base['capture_at_10'])}, {base['lift_at_10']:.2f}$\\times$"),
        ("Contact top 20\\%: precision, capture, lift",
         f"{pct(sel['precision_at_20'])}, {pct(sel['capture_at_20'])}, {sel['lift_at_20']:.2f}$\\times$",
         f"{pct(base['precision_at_20'])}, {pct(base['capture_at_20'])}, {base['lift_at_20']:.2f}$\\times$"),
    ]
    lines = ["\\begin{tabular}{lll}", "\\toprule",
             f"Test split ({sel['rows']:,} customers, {sel['positives']} churners) & {names[0]} & {names[1]} \\\\",
             "\\midrule"]
    lines += [f"{a} & {b} & {c} \\\\" for a, b, c in rows]
    lines += ["\\bottomrule", "\\end{tabular}"]
    (out / "test_table.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(artifacts, out, seed=42):
    artifacts, out = Path(artifacts), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    frame = read_table(artifacts / "features.csv", FeatureRow)
    labels = read_table(artifacts / "labels_clean.csv", LabelRow)
    split = read_table(artifacts / "split.csv", SplitRow)
    train, valid, test = (subset(frame, split, name) for name in ("train", "validation", "test"))

    table, fitted = compare(train, valid, labels, seed)
    table.sort_values(["val_pr_auc", "val_roc_auc"], ascending=False).to_csv(out / "model_comparison.csv", index=False)
    best_rows = pd.DataFrame([row for (_, _), (_, row, _, _) in fitted.items()])
    best_rows = best_rows.assign(_order=best_rows.feature_set.map(list(SET_LABELS).index)).sort_values(
        ["_order", "val_pr_auc"], ascending=[True, False]).drop(columns="_order")
    candidates = best_rows[best_rows.kind.ne("dummy")]
    chosen = candidates.sort_values("val_pr_auc", ascending=False).iloc[0]
    sel_model, _, sel_params, sel_columns = fitted[(chosen.kind, chosen.feature_set)]
    base_model, _, base_params, base_columns = fitted[("logistic_regression", "profile_behaviour")]

    y_valid = classification._aligned_labels(valid, labels)
    y_test = classification._aligned_labels(test, labels)
    segments = None
    if (artifacts / "predictions.csv").exists():
        segments = pd.read_csv(artifacts / "predictions.csv", dtype={"customer_id": str})[["customer_id", "segment_id"]]

    test_result, curves, calib = {}, {}, {}
    for key, kind, model, params, columns in (
        ("selected", chosen.kind, sel_model, sel_params, sel_columns),
        ("baseline", "logistic_regression", base_model, base_params, base_columns),
    ):
        val_scores = model.predict_proba(feature_frame(valid, columns))[:, 1]
        threshold = classification.choose_threshold(y_valid, val_scores)
        scores = model.predict_proba(feature_frame(test, columns))[:, 1]
        test_result[key] = {
            "kind": kind, "params": params, "feature_columns": list(columns),
            "validation": full_metrics(y_valid, val_scores, threshold),
            "metrics": full_metrics(y_test, scores, threshold),
            "threshold_sensitivity": threshold_table(y_test, scores),
            "subgroups": subgroup_table(test, y_test, scores, threshold, segments),
        }
        order = np.argsort(-scores, kind="stable")
        capture = np.concatenate([[0], np.cumsum(y_test[order]) / y_test.sum()])
        share = np.arange(len(capture)) / len(y_test)
        label = f"{LABELS[kind]} (selected)" if key == "selected" else f"{LABELS[kind]} (baseline)"
        curves[key] = (label, share, capture)
        observed, predicted = calibration_curve(y_test, scores, n_bins=10, strategy="quantile")
        calib[key] = (label, predicted, observed)

    importance = permutation_importance(sel_model, feature_frame(valid, sel_columns), y_valid,
                                        scoring="average_precision", n_repeats=10, random_state=seed)
    importance = pd.DataFrame({"feature": list(sel_columns), "importance": importance.importances_mean,
                               "std": importance.importances_std}).sort_values("importance", ascending=False)
    importance.to_csv(out / "permutation_importance.csv", index=False)

    profile_best = best_rows[(best_rows.feature_set == "profile") & best_rows.kind.eq(chosen.kind)].iloc[0]
    both_best = best_rows[(best_rows.feature_set == "profile_behaviour") & best_rows.kind.eq(chosen.kind)].iloc[0]
    derived_ablation = {}
    for kind in best_rows.kind.unique():
        if kind == "dummy":
            continue
        pick = {name: best_rows[(best_rows.feature_set == name) & best_rows.kind.eq(kind)].iloc[0]
                for name in FEATURE_SETS}
        derived_ablation[kind] = {name: {"pr_auc": float(r.val_pr_auc), "roc_auc": float(r.val_roc_auc)}
                                  for name, r in pick.items()}
    summary = {
        "protocol": "Train on the training split; choose kind, parameters, feature set and F1 threshold on "
                    "validation by PR-AUC; score the selected model and the Logistic Regression baseline once "
                    "on the untouched test split.",
        "selected": {"kind": chosen.kind, "feature_set": chosen.feature_set, "params": sel_params},
        "candidates_evaluated": int(len(table)),
        "behaviour_ablation_validation": {
            "kind": chosen.kind,
            "profile_pr_auc": float(profile_best.val_pr_auc), "profile_roc_auc": float(profile_best.val_roc_auc),
            "profile_behaviour_pr_auc": float(both_best.val_pr_auc),
            "profile_behaviour_roc_auc": float(both_best.val_roc_auc),
        },
        "feature_set_ablation_validation": derived_ablation,
        "test": test_result,
        "limitations": [
            "The Kaggle label is static with no time window: scores rank customers by risk; they are not "
            "next-quarter probabilities.",
            "14 behaviour features are synthetic (seeded v3 generator), so their importance is not evidence "
            "about real customer behaviour.",
            "Hyper-parameters were chosen on one validation split; the test split was used once, afterwards.",
        ],
    }
    write_json(out / "test_evaluation.json", summary)
    _figures(out, curves, calib, importance)
    _latex(out, best_rows, test_result)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--artifacts", default="artifacts/project")
    parser.add_argument("--out", default="reports/classification")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    summary = run(args.artifacts, args.out, args.seed)
    sel = summary["test"]["selected"]
    print(f"selected: {summary['selected']['kind']} on {summary['selected']['feature_set']}")
    print(f"test ROC-AUC {sel['metrics']['roc_auc']:.3f}  PR-AUC {sel['metrics']['pr_auc']:.3f}  "
          f"lift@10 {sel['metrics']['lift_at_10']:.2f}")


if __name__ == "__main__":
    main()
