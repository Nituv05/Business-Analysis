"""Shared contract v2. Changes require leader review and coordinated migration.

v2 replaces the v1 demo schema with the real project tables: the cleaned Kaggle
customer profile plus the label-free synthetic behaviour snapshot (v3 generator).
One feature table serves both models; each model bundle declares the subset of
FEATURE_COLUMNS it uses, so owners can change feature selection without a
contract change.
"""
from typing import Annotated, Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

CONTRACT_VERSION = "2.0"
CustomerId = Annotated[str, StringConstraints(strict=True, min_length=1, pattern=r"^\S+$")]
Count = Annotated[int, Field(strict=True, ge=0)]
Flag = Annotated[int, Field(strict=True, ge=0, le=1)]
Money = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
Share = Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)]
Real = Annotated[float, Field(strict=True, allow_inf_nan=False)]
Country = Literal["France", "Germany", "Spain"]
Gender = Literal["Female", "Male"]


class Row(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CustomerProfile(Row):
    """Cleaned Kaggle base attributes (no label, no lineage column)."""

    customer_id: CustomerId
    credit_score: Annotated[int, Field(strict=True, ge=300, le=850)]
    country: Country
    gender: Gender
    age: Annotated[int, Field(strict=True, ge=18, le=100)]
    tenure: Annotated[int, Field(strict=True, ge=0, le=10)]
    balance: Money
    products_number: Annotated[int, Field(strict=True, ge=1, le=4)]
    credit_card: Flag
    active_member: Flag
    estimated_salary: Money


class BehaviorFeatures(Row):
    """Six-month synthetic behaviour snapshot, one row per customer."""

    customer_id: CustomerId
    transaction_count_6m: Count
    transaction_amount_6m: Money
    digital_transaction_share: Share
    cash_withdrawal_share: Share
    app_active_days_6m: Annotated[int, Field(strict=True, ge=0, le=186)]
    app_sessions_6m: Count
    failed_payments_6m: Count
    inflow_6m: Money
    inflow_months: Annotated[int, Field(strict=True, ge=0, le=6)]
    outflow_6m: Money
    service_cases_6m: Count
    unresolved_cases_6m: Count
    inflow_trend_ratio: Real
    unresolved_case_share: Share


class FeatureRow(CustomerProfile, BehaviorFeatures):
    """Model input: profile attributes plus behaviour snapshot."""


PROFILE_COLUMNS = tuple(name for name in CustomerProfile.model_fields if name != "customer_id")
BEHAVIOR_COLUMNS = tuple(name for name in BehaviorFeatures.model_fields if name != "customer_id")
FEATURE_COLUMNS = PROFILE_COLUMNS + BEHAVIOR_COLUMNS
CATEGORICAL_COLUMNS = ("country", "gender")
NUMERIC_COLUMNS = tuple(name for name in FEATURE_COLUMNS if name not in CATEGORICAL_COLUMNS)


class LabelRow(Row):
    customer_id: CustomerId
    churn: Flag


class SplitRow(Row):
    customer_id: CustomerId
    split: Literal["train", "validation", "test"]


class RiskRow(Row):
    customer_id: CustomerId
    risk_score: Share


class SegmentRow(Row):
    customer_id: CustomerId
    segment_id: Annotated[str, StringConstraints(min_length=1)]


class SegmentProfile(Row):
    segment_id: Annotated[str, StringConstraints(min_length=1)]
    segment_name: Annotated[str, StringConstraints(min_length=1)]
    description: Annotated[str, StringConstraints(min_length=1)]
    customer_count: Count


class BundleManifest(Row):
    """JSON manifest written next to every fitted model artifact."""

    contract_version: Literal["2.0"]
    kind: Literal["classifier", "segmenter"]
    model_version: Annotated[str, StringConstraints(min_length=1)]
    mode: Literal["demo", "real"]
    estimator: Annotated[str, StringConstraints(min_length=1)]
    feature_columns: Annotated[list[str], Field(min_length=1)]
    artifact: Annotated[str, StringConstraints(pattern=r"^[\w.-]+\.joblib$")]
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    sklearn_version: str
    data_version: str
    trained_at: str
    threshold: Share | None = None
    segment_map: dict[str, str] | None = None
    metrics: dict[str, float | int | None] = {}


KEYS = {SegmentProfile: ["segment_id"]}


def validate_table(frame: pd.DataFrame, schema: type[Row], *, allow_empty=False) -> pd.DataFrame:
    """Reject missing/extra columns, nulls, invalid values and duplicate keys."""
    expected = set(schema.model_fields)
    if set(frame.columns) != expected:
        missing, extra = sorted(expected - set(frame.columns)), sorted(set(frame.columns) - expected)
        raise ValueError(f"{schema.__name__}: missing columns {missing}, unexpected {extra}")
    if frame.empty and not allow_empty:
        raise ValueError(f"{schema.__name__}: table must not be empty")
    if frame.isna().any().any():
        raise ValueError(f"{schema.__name__}: missing values are not allowed")
    for record in frame.to_dict("records"):
        schema.model_validate(_plain(record))
    keys = KEYS.get(schema, ["customer_id"])
    if frame.duplicated(keys).any():
        raise ValueError(f"{schema.__name__}: duplicate keys {keys}")
    if schema in (BehaviorFeatures, FeatureRow):
        if (frame.unresolved_cases_6m > frame.service_cases_6m).any():
            raise ValueError("unresolved_cases_6m cannot exceed service_cases_6m")
    return frame


def _plain(record: dict) -> dict:
    """Convert numpy/pandas scalars so strict pydantic types accept CSV-read values."""
    result = {}
    for key, value in record.items():
        if isinstance(value, np.integer):
            value = int(value)
        elif isinstance(value, np.floating):
            value = float(value)
        result[key] = value
    return result


DTYPES = {"customer_id": "string", "segment_id": "string", "country": "string", "gender": "string"}


def read_table(path, schema: type[Row]) -> pd.DataFrame:
    # Keep string IDs, including leading zeroes. Never infer them as numeric.
    frame = pd.read_csv(path, dtype={k: v for k, v in DTYPES.items()})
    for name, field in schema.model_fields.items():
        if name in frame and field.annotation is float:
            frame[name] = frame[name].astype(float)
    return validate_table(frame, schema)


def same_customers(expected: pd.DataFrame, actual: pd.DataFrame) -> None:
    if actual.customer_id.duplicated().any() or set(expected.customer_id) != set(actual.customer_id):
        raise ValueError("Output customer IDs must match input exactly once")


def feature_frame(frame: pd.DataFrame, columns) -> pd.DataFrame:
    """Validate a FeatureRow table and return the declared model columns in order."""
    validate_table(frame, FeatureRow)
    unknown = sorted(set(columns) - set(FEATURE_COLUMNS))
    if unknown:
        raise ValueError(f"Unknown feature columns: {unknown}")
    return frame.loc[:, list(columns)]
