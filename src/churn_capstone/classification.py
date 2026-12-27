"""Classification seam (owner: ML Classification).

`build_model` makes one of the candidate pipelines (dummy prior, class-weighted
Logistic Regression, Random Forest, histogram gradient boosting and, when the
optional ``xgboost`` package is installed, XGBoost). The model
comparison in `model_selection` picks one on the validation split; the pipeline
stage trains the kind and parameters named in the config (`classifier_model`).
`train_baseline` keeps the Logistic Regression reference. Anything with
`predict_proba` on a DataFrame of `feature_columns` works with the bundle loader.
"""
from dataclasses import dataclass
from typing import Protocol

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score, confusion_matrix, f1_score, precision_score, recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from .feature_engineering import DERIVED_COLUMNS, ProfileDeriver
from .contracts import (
    CATEGORICAL_COLUMNS, FEATURE_COLUMNS, PROFILE_COLUMNS, RiskRow, feature_frame, validate_table,
)

CLASSIFIER_FEATURES = FEATURE_COLUMNS
# Feature sets name the *input* columns. "profile_derived" sends the same 10
# profile fields through ProfileDeriver inside the pipeline.
FEATURE_SETS = {"profile": PROFILE_COLUMNS, "profile_derived": PROFILE_COLUMNS,
                "profile_behaviour": FEATURE_COLUMNS}
DERIVED_FEATURE_SETS = frozenset({"profile_derived"})


class Classifier(Protocol):
    version: str

    def predict_risk(self, features: pd.DataFrame) -> pd.DataFrame: ...


@dataclass
class SklearnClassifier:
    model: object
    feature_columns: list
    version: str

    def predict_risk(self, features):
        matrix = feature_frame(features, self.feature_columns)
        score = np.clip(self.model.predict_proba(matrix)[:, 1], 0, 1).astype(float)
        return validate_table(
            pd.DataFrame({"customer_id": features.customer_id.to_numpy(), "risk_score": score}),
            RiskRow,
        )


def _preprocessor(columns):
    categorical = [c for c in columns if c in CATEGORICAL_COLUMNS]
    numeric = [c for c in columns if c not in CATEGORICAL_COLUMNS]
    # Fitted on training rows only, inside the pipeline, so no validation/test leakage.
    return ColumnTransformer([
        ("categorical", OneHotEncoder(handle_unknown="ignore"), categorical),
        ("numeric", StandardScaler(), numeric),
    ])


MODEL_KINDS = ("dummy", "logistic_regression", "random_forest", "hist_gradient_boosting", "xgboost")


def _estimator(kind, params, seed):
    params = dict(params or {})
    if kind == "dummy":
        return DummyClassifier(strategy="prior")
    if kind == "logistic_regression":
        return LogisticRegression(**{"class_weight": "balanced", "max_iter": 2000, "random_state": seed, **params})
    if kind == "random_forest":
        return RandomForestClassifier(**{"n_estimators": 400, "class_weight": "balanced_subsample",
                                         "n_jobs": -1, "random_state": seed, **params})
    if kind == "hist_gradient_boosting":
        return HistGradientBoostingClassifier(**{"random_state": seed, **params})
    if kind == "xgboost":
        # Optional dependency: only the model comparison needs it, not the served model.
        from xgboost import XGBClassifier
        return XGBClassifier(**{"n_estimators": 300, "subsample": 0.8, "colsample_bytree": 0.8,
                                "eval_metric": "aucpr", "n_jobs": 1, "random_state": seed, **params})
    raise ValueError(f"Unknown classifier kind {kind!r}; expected one of {MODEL_KINDS}")


def build_model(kind="logistic_regression", params=None, columns=CLASSIFIER_FEATURES, seed=42,
                derived=False):
    """Unfitted pipeline: optional derived features, train-only preprocessing, then the estimator."""
    steps = []
    if derived:
        steps.append(("derive", ProfileDeriver()))
        columns = tuple(columns) + DERIVED_COLUMNS
    steps += [("preprocess", _preprocessor(columns)), ("model", _estimator(kind, params, seed))]
    return Pipeline(steps)


def train_model(train_features, train_labels, kind="logistic_regression", params=None,
                columns=CLASSIFIER_FEATURES, seed=42, derived=False):
    """Fit a candidate on training rows; labels are aligned by customer ID."""
    y = _aligned_labels(train_features, train_labels)
    model = build_model(kind, params, columns, seed, derived)
    model.fit(feature_frame(train_features, columns), y)
    return model


def train_baseline(train_features, train_labels, columns=CLASSIFIER_FEATURES, seed=42):
    """Fit the reference Logistic Regression."""
    return train_model(train_features, train_labels, "logistic_regression", None, columns, seed)


def _aligned_labels(features, labels):
    joined = features[["customer_id"]].merge(labels, on="customer_id", how="left",
                                             validate="one_to_one")
    if joined.churn.isna().any():
        raise ValueError("Every feature row needs a label")
    return joined.churn.astype(int).to_numpy()


def choose_threshold(y_true, scores):
    """Validation-only threshold maximising F1; documented in the bundle manifest."""
    candidates = np.round(np.arange(0.05, 0.96, 0.01), 2)
    best = max(candidates, key=lambda t: (f1_score(y_true, scores >= t, zero_division=0), -t))
    return float(best)


def evaluate(y_true, scores, threshold):
    predicted = scores >= threshold
    tn, fp, fn, tp = confusion_matrix(y_true, predicted, labels=[0, 1]).ravel()
    return {
        "rows": int(len(y_true)), "positives": int(np.sum(y_true)), "threshold": float(threshold),
        "roc_auc": float(roc_auc_score(y_true, scores)),
        "pr_auc": float(average_precision_score(y_true, scores)),
        "precision": float(precision_score(y_true, predicted, zero_division=0)),
        "recall": float(recall_score(y_true, predicted, zero_division=0)),
        "f1": float(f1_score(y_true, predicted, zero_division=0)),
        "tp": int(tp), "fp": int(fp), "fn": int(fn), "tn": int(tn),
    }


def score(model, features, columns=CLASSIFIER_FEATURES):
    return model.predict_proba(feature_frame(features, columns))[:, 1]
