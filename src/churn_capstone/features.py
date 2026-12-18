"""Feature table and frozen split. Classification owner coordinates with Data Engineer."""
import numpy as np
import pandas as pd

from .contracts import (
    BEHAVIOR_COLUMNS, PROFILE_COLUMNS, FeatureRow, LabelRow, SplitRow, validate_table,
)
from .synthetic_v3 import MONTHS, build_feature_snapshot

INTEGER_BEHAVIOR = (
    "transaction_count_6m", "app_active_days_6m", "app_sessions_6m", "failed_payments_6m",
    "inflow_months", "service_cases_6m", "unresolved_cases_6m",
)


def build_features(customers: pd.DataFrame, tables: dict, cutoff_month: int = MONTHS) -> pd.DataFrame:
    """Join cleaned profiles (no label, no lineage) to the cutoff-safe behaviour snapshot.

    Every customer must have behaviour rows: the v3 generator emits all months for
    every customer, so a missing snapshot indicates a broken join, not zero activity.
    """
    if "churn" in customers:
        raise ValueError("Profiles passed to feature building must not contain churn")
    behavior = build_feature_snapshot(tables, cutoff_month=cutoff_month)
    profile = customers.loc[:, ["customer_id", *PROFILE_COLUMNS]]
    result = profile.merge(behavior, on="customer_id", how="left", validate="one_to_one")
    if result[list(BEHAVIOR_COLUMNS)].isna().any().any():
        raise ValueError("Every customer needs a behaviour snapshot")
    for column in INTEGER_BEHAVIOR:
        result[column] = result[column].astype("int64")
    for column in ("balance", "estimated_salary"):
        result[column] = result[column].astype(float)
    result["customer_id"] = result.customer_id.astype("string")
    return validate_table(result.loc[:, list(FeatureRow.model_fields)], FeatureRow)


def make_split(labels: pd.DataFrame, seed: int, validation: float = 0.2, test: float = 0.2):
    """Stratified customer-level train/validation/test assignment.

    The source label is static, so a customer-level split (not a temporal split) is
    used. Freeze the written split; never resplit to chase a better test score.
    """
    validate_table(labels, LabelRow)
    if not (0 < validation < 1 and 0 < test < 1 and validation + test < 1):
        raise ValueError("validation and test fractions must be in (0, 1) and sum below 1")
    rng = np.random.default_rng(seed)
    parts = []
    for _, group in labels.groupby("churn"):
        ids = group.customer_id.to_numpy().copy()
        rng.shuffle(ids)
        n_test, n_val = round(len(ids) * test), round(len(ids) * validation)
        names = np.array(["test"] * n_test + ["validation"] * n_val
                         + ["train"] * (len(ids) - n_test - n_val))
        parts.append(pd.DataFrame({"customer_id": ids, "split": names}))
    split = pd.concat(parts, ignore_index=True).sort_values("customer_id", ignore_index=True)
    split["customer_id"] = split.customer_id.astype("string")
    return validate_table(split, SplitRow)


def subset(frame: pd.DataFrame, split: pd.DataFrame, name: str) -> pd.DataFrame:
    ids = set(split.loc[split.split.eq(name), "customer_id"])
    return frame.loc[frame.customer_id.isin(ids)].reset_index(drop=True)
