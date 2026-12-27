"""Out-of-distribution (OOD) check for every scored customer (owner: MLOps).

The contract rejects *impossible* inputs (age 150, an unknown country) with
HTTP 422. This module handles inputs that are *valid but unlike the training
customers*, where a model still returns a number but the number is not
trustworthy: tree ensembles such as XGBoost cannot extrapolate, so a balance of
5 million and one of 50 million get exactly the same score as the largest
training balance.

Two checks, both fitted on the training split only and frozen with the model
version (``ood_profile.json``, plain JSON, no executable state):

1. Range: a numeric value below the training minimum or above the training
   maximum, or a category never seen in training.
2. Combination: each value may be in range while the combination is rare.
   The Mahalanobis distance of the customer from the training customers
   (numeric features standardised, skewed ones log-transformed, a small ridge
   on the covariance) is compared with the 99.5th percentile of the training
   customers' own distances, so by construction about 0.5% of in-distribution
   customers are flagged.

Policy (applied by the API and the dashboard): an OOD customer still gets a
score, but it is marked ``ood`` with readable reasons and routed to
``manual_review`` instead of the automatic retention queue. Monitoring raises
an alert when the share of OOD customers in a batch exceeds the policy limit.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .contracts import CATEGORICAL_COLUMNS, FEATURE_COLUMNS, FeatureRow, validate_table

OOD_QUANTILE = 0.995
RIDGE = 1e-3
SKEW_FOR_LOG = 1.0


def _matrix(frame, profile):
    numeric = profile["numeric_columns"]
    values = frame[numeric].to_numpy(float).copy()
    for i, column in enumerate(numeric):
        if column in profile["log_columns"]:
            values[:, i] = np.log1p(np.clip(values[:, i], 0, None))
    return (values - np.asarray(profile["mean"])) / np.asarray(profile["scale"])


def _distance(frame, profile):
    z = _matrix(frame, profile)
    inverse = np.asarray(profile["inverse_covariance"])
    return np.sqrt(np.einsum("ij,jk,ik->i", z, inverse, z))


def fit_ood_profile(train, model_version, columns=FEATURE_COLUMNS, quantile=OOD_QUANTILE) -> dict:
    """Describe the training customers: ranges, seen categories and a distance threshold."""
    validate_table(train, FeatureRow)
    categorical = [c for c in columns if c in CATEGORICAL_COLUMNS]
    numeric = [c for c in columns if c not in CATEGORICAL_COLUMNS
               and train[c].nunique() > 1]
    log_columns = [c for c in numeric if train[c].min() >= 0 and train[c].skew() > SKEW_FOR_LOG]
    profile = {
        "model_version": model_version, "rows": int(len(train)), "quantile": quantile,
        "ranges": {c: {"min": float(train[c].min()), "max": float(train[c].max())}
                   for c in columns if c not in CATEGORICAL_COLUMNS},
        "levels": {c: sorted(map(str, train[c].unique())) for c in categorical},
        "numeric_columns": numeric, "log_columns": log_columns,
    }
    raw = train[numeric].to_numpy(float).copy()
    for i, column in enumerate(numeric):
        if column in log_columns:
            raw[:, i] = np.log1p(raw[:, i])
    mean, scale = raw.mean(axis=0), raw.std(axis=0)
    z = (raw - mean) / scale
    covariance = np.cov(z, rowvar=False) + RIDGE * np.eye(len(numeric))
    profile.update(mean=mean.tolist(), scale=scale.tolist(),
                   inverse_covariance=np.linalg.inv(covariance).tolist())
    profile["distance_threshold"] = float(np.quantile(_distance(train, profile), quantile))
    return profile


def save_ood_profile(directory, profile):
    path = Path(directory) / "ood_profile.json"
    path.write_text(json.dumps(profile, indent=1) + "\n", encoding="utf-8")
    return path


def load_ood_profile(directory, model_version):
    profile = json.loads((Path(directory) / "ood_profile.json").read_text(encoding="utf-8"))
    if profile["model_version"] != model_version:
        raise ValueError("OOD profile belongs to a different model version")
    return profile


def _number(value):
    return f"{value:,.0f}" if abs(value) >= 1000 else f"{value:g}"


def check_ood(frame, profile) -> pd.DataFrame:
    """One row per customer: ``ood`` flag, readable ``ood_reasons`` and the distance."""
    reasons = [[] for _ in range(len(frame))]
    for column, bounds in profile["ranges"].items():
        values = frame[column].to_numpy(float)
        for i in np.flatnonzero(values < bounds["min"]):
            reasons[i].append(f"{column}={_number(values[i])} below training minimum {_number(bounds['min'])}")
        for i in np.flatnonzero(values > bounds["max"]):
            reasons[i].append(f"{column}={_number(values[i])} above training maximum {_number(bounds['max'])}")
    for column, levels in profile["levels"].items():
        for i, value in enumerate(frame[column].astype(str)):
            if value not in levels:
                reasons[i].append(f"{column}={value} not seen in training")
    distance = _distance(frame, profile)
    limit = profile["distance_threshold"]
    for i in np.flatnonzero(distance > limit):
        reasons[i].append(f"unusual combination of values (distance {distance[i]:.1f} > {limit:.1f})")
    return pd.DataFrame({"customer_id": frame.customer_id.to_numpy(),
                         "ood": [bool(r) for r in reasons], "ood_reasons": reasons,
                         "ood_distance": distance.round(3)})


def route(at_risk: bool, ood: bool) -> str:
    """Decision policy: OOD customers are never queued automatically."""
    if ood:
        return "manual_review"
    return "retention_queue" if at_risk else "no_action"
