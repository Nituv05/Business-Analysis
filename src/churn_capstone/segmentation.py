"""Segmentation seam (owner: ML Segmentation).

Packages the selected v3 method (log1p on skewed counts/amounts, standardisation,
K-Means k=2; see `segmentation_v3.py` and the report) as one fitted sklearn
pipeline so the API can assign unseen customers. Fitted on training customers
only, behaviour features only: never churn, risk scores or demographics.
"""
from dataclasses import dataclass
from typing import Protocol

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.compose import ColumnTransformer
from sklearn.metrics import silhouette_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler

from .contracts import SegmentProfile, SegmentRow, feature_frame, validate_table
from .segmentation_v3 import FEATURES as SEGMENT_FEATURES

LOG_COLUMNS = ("transaction_count_6m", "transaction_amount_6m", "app_active_days_6m",
               "failed_payments_6m", "inflow_6m")
HIGH, LOWER = "segment_high_digital", "segment_lower_digital"
PERSONAS = {
    HIGH: ("Established digital routine",
           "Uses the app regularly, receives inflows in more months and completes more payments. "
           "Test contextual help (Digital Concierge) versus an opt-in value review."),
    LOWER: ("Thin digital relationship",
            "Opens the app less, mainly checks balances, has fewer inflow months and more "
            "failed-payment and unresolved-service signals. Service recovery comes before offers."),
}


class Segmenter(Protocol):
    version: str

    def assign_segments(self, features: pd.DataFrame) -> pd.DataFrame: ...


@dataclass
class SklearnSegmenter:
    model: object
    feature_columns: list
    segment_map: dict
    version: str

    def assign_segments(self, features):
        raw = self.model.predict(feature_frame(features, self.feature_columns))
        segment = [self.segment_map[str(int(label))] for label in raw]
        return validate_table(
            pd.DataFrame({"customer_id": features.customer_id.to_numpy(), "segment_id": segment}),
            SegmentRow,
        )


def train_segmenter(train_features, seed=20261026, clusters=2):
    """Fit the v3 pipeline and name raw clusters by mean app activity."""
    columns = list(SEGMENT_FEATURES)
    log_columns = [c for c in columns if c in LOG_COLUMNS]
    other = [c for c in columns if c not in LOG_COLUMNS]
    model = Pipeline([
        ("transform", ColumnTransformer([
            ("log1p", FunctionTransformer(np.log1p, feature_names_out="one-to-one"), log_columns),
            ("pass", "passthrough", other),
        ])),
        ("scale", StandardScaler()),
        ("model", KMeans(n_clusters=clusters, n_init=30, random_state=seed)),
    ])
    matrix = feature_frame(train_features, columns)
    labels = model.fit_predict(matrix)
    activity = pd.Series(train_features.app_active_days_6m.to_numpy()).groupby(labels).mean()
    high = int(activity.idxmax())
    segment_map = {str(label): HIGH if label == high else LOWER for label in range(clusters)}
    scaled = model[:-1].transform(matrix)
    sample = min(2000, len(scaled))
    metrics = {"silhouette": float(silhouette_score(scaled, labels, sample_size=sample,
                                                    random_state=seed)),
               "train_rows": int(len(matrix))}
    return model, segment_map, columns, metrics


def describe_segments(assignments):
    """One profile per segment; counts describe the profiling (training) dataset."""
    counts = assignments.segment_id.value_counts()
    rows = [dict(segment_id=key, segment_name=PERSONAS[key][0], description=PERSONAS[key][1],
                 customer_count=int(counts.get(key, 0))) for key in (HIGH, LOWER)]
    return validate_table(pd.DataFrame(rows), SegmentProfile)


def segment_summary(features, assignments, labels):
    """Descriptive feature means and static churn by segment, with denominators.

    Static labels are joined only after clustering. This is a cross-tab, not a
    risk estimate or treatment effect.
    """
    joined = features.merge(assignments, on="customer_id", validate="one_to_one")
    joined = joined.merge(labels, on="customer_id", validate="one_to_one")
    summary = joined.groupby("segment_id").agg(
        customers=("customer_id", "size"), churned=("churn", "sum"), churn_rate=("churn", "mean"),
        **{f"mean_{c}": (c, "mean") for c in SEGMENT_FEATURES},
    ).reset_index()
    return summary
