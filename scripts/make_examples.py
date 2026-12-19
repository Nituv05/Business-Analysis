"""Regenerate examples/ from the fictional demo pipeline: python scripts/make_examples.py"""
import json
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from churn_capstone.api import PredictRequest, PredictResponse, create_app
from churn_capstone.cli import STAGES, run_stage
from churn_capstone.contracts import FeatureRow, read_table

EXAMPLES = Path("examples")


def main():
    config = json.loads(Path("configs/demo.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        for stage in STAGES:
            run_stage(stage, tmp, config)
        features = read_table(Path(tmp) / "features.csv", FeatureRow).head(3)
        features.to_csv(EXAMPLES / "features.csv", index=False)
        request = {"contract_version": "2.0",
                   "customers": json.loads(features.to_json(orient="records"))}
        with TestClient(create_app(tmp)) as client:
            response = client.post("/predict", json=request).json()
        predictions = response["predictions"]
        import pandas as pd
        frame = pd.DataFrame(predictions)
        frame[["customer_id", "risk_score"]].to_csv(EXAMPLES / "risk_output.csv", index=False)
        frame[["customer_id", "segment_id"]].to_csv(EXAMPLES / "segment_output.csv", index=False)
        (Path(tmp) / "segment_profiles.csv").replace(EXAMPLES / "segment_profiles.csv")
    for name, value in {"predict_request.json": request, "predict_response.json": response,
                        "predict_request.schema.json": PredictRequest.model_json_schema(),
                        "predict_response.schema.json": PredictResponse.model_json_schema()}.items():
        (EXAMPLES / name).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
