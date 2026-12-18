import json
from pathlib import Path

from churn_capstone.api import PredictRequest, PredictResponse
from churn_capstone.contracts import FeatureRow, RiskRow, SegmentProfile, SegmentRow, read_table

EXAMPLES = Path("examples")


def test_example_tables_validate():
    read_table(EXAMPLES / "features.csv", FeatureRow)
    read_table(EXAMPLES / "risk_output.csv", RiskRow)
    read_table(EXAMPLES / "segment_output.csv", SegmentRow)
    read_table(EXAMPLES / "segment_profiles.csv", SegmentProfile)


def test_example_http_payloads_validate():
    PredictRequest.model_validate_json((EXAMPLES / "predict_request.json").read_text())
    PredictResponse.model_validate_json((EXAMPLES / "predict_response.json").read_text())


def test_schemas_are_current():
    assert json.loads((EXAMPLES / "predict_request.schema.json").read_text()) == \
        PredictRequest.model_json_schema()
    assert json.loads((EXAMPLES / "predict_response.schema.json").read_text()) == \
        PredictResponse.model_json_schema()
