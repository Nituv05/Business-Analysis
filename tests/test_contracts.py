import pandas as pd
import pytest

from churn_capstone.contracts import (
    BEHAVIOR_COLUMNS, FEATURE_COLUMNS, PROFILE_COLUMNS, FeatureRow, LabelRow, SplitRow,
    feature_frame, read_table, validate_table,
)
from churn_capstone.features import make_split


def test_feature_columns_are_profile_plus_behavior():
    assert FEATURE_COLUMNS == PROFILE_COLUMNS + BEHAVIOR_COLUMNS
    assert "customer_id" not in FEATURE_COLUMNS and "churn" not in FEATURE_COLUMNS


def test_features_roundtrip_with_string_ids(features, tmp_path):
    path = tmp_path / "f.csv"
    features.assign(customer_id="00" + features.customer_id).to_csv(path, index=False)
    assert read_table(path, FeatureRow).customer_id.str.startswith("00").all()


@pytest.mark.parametrize("column, value", [
    ("age", 150), ("country", "Atlantis"), ("digital_transaction_share", 1.5),
    ("products_number", 0), ("balance", float("inf")),
])
def test_invalid_values_rejected(features, column, value):
    broken = features.head(3).copy()
    broken[column] = broken[column].astype(object)
    broken.loc[broken.index[0], column] = value
    with pytest.raises(ValueError):
        validate_table(broken, FeatureRow)


def test_missing_extra_null_and_duplicate_rejected(features):
    with pytest.raises(ValueError, match="missing columns"):
        validate_table(features.drop(columns="tenure"), FeatureRow)
    with pytest.raises(ValueError, match="unexpected"):
        validate_table(features.assign(churn=0), FeatureRow)
    with pytest.raises(ValueError, match="missing values"):
        validate_table(features.assign(age=None), FeatureRow)
    with pytest.raises(ValueError, match="duplicate"):
        validate_table(pd.concat([features.head(2), features.head(1)]), FeatureRow)


def test_unresolved_cannot_exceed_cases(features):
    broken = features.head(2).copy()
    broken["unresolved_cases_6m"] = broken.service_cases_6m + 1
    with pytest.raises(ValueError, match="unresolved"):
        validate_table(broken, FeatureRow)


def test_feature_frame_rejects_unknown_columns(features):
    with pytest.raises(ValueError, match="Unknown feature"):
        feature_frame(features, ["age", "churn"])


def test_split_is_stratified_disjoint_and_deterministic(labels):
    first, second = make_split(labels, 7), make_split(labels, 7)
    pd.testing.assert_frame_equal(first, second)
    validate_table(first, SplitRow)
    assert set(first.customer_id) == set(labels.customer_id)
    rates = first.merge(labels).groupby("split").churn.mean()
    assert rates.max() - rates.min() < 0.05
    assert first.split.value_counts(normalize=True)["train"] == pytest.approx(0.6, abs=0.02)


def test_labels_schema(labels):
    validate_table(labels, LabelRow)
    assert set(labels.churn) == {0, 1}
