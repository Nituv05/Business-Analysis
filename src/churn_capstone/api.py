"""API startup loads verified bundles once; failures stop startup visibly."""
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

import pandas as pd
from fastapi import FastAPI, HTTPException, Request
from pydantic import Field, model_validator

from .contracts import CONTRACT_VERSION, FeatureRow, RiskRow, Row
from .integration import load_runtime, score_with_policy


class PredictRequest(Row):
    contract_version: Literal["2.0"]
    customers: Annotated[list[FeatureRow], Field(min_length=1, max_length=1000)]

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [row.customer_id for row in self.customers]
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate customer IDs")
        return self


class Prediction(RiskRow):
    at_risk: bool
    segment_id: str
    segment_name: str
    ood: bool
    ood_reasons: list[str]
    route: Literal["retention_queue", "manual_review", "no_action"]


class PredictResponse(Row):
    mode: Literal["demo", "real"]
    contract_version: str
    model_versions: dict[str, str]
    threshold: float
    ood_share: float
    warnings: list[str]
    predictions: list[Prediction]


OOD_SHARE_WARNING = 0.05  # same limit as the monitoring policy


def default_artifact_dir():
    return Path(os.getenv("CHURN_ARTIFACT_DIR", "artifacts/project"))


def create_app(artifact_dir=None):
    directory = Path(artifact_dir or default_artifact_dir())

    @asynccontextmanager
    async def lifespan(app):
        app.state.runtime = load_runtime(directory)
        yield

    app = FastAPI(title="Digital bank churn and segmentation API", version="2.0.0",
                  lifespan=lifespan)

    @app.get("/")
    def index():
        # Landing page for people who open the bare URL; the dashboard is the human UI.
        return {"service": "Digital bank churn and segmentation API",
                "endpoints": {"health": "/health", "predict": "POST /predict", "docs": "/docs"}}

    @app.get("/health")
    def health(request: Request):
        runtime = request.app.state.runtime
        manifest = runtime["manifests"]["classifier"]
        ood = runtime["ood_profile"]
        return dict(status="ready", mode=runtime["mode"], contract_version=CONTRACT_VERSION,
                    model_versions=runtime["versions"], threshold=runtime["threshold"],
                    trained_at=manifest["trained_at"], data_version=manifest["data_version"],
                    ood_check={"training_rows": ood["rows"], "range_columns": len(ood["ranges"]),
                               "distance_threshold": round(ood["distance_threshold"], 3),
                               "policy": "OOD customers are scored but routed to manual review"})

    @app.post("/predict", response_model=PredictResponse)
    def predict_batch(body: PredictRequest, request: Request):
        runtime = request.app.state.runtime
        frame = pd.DataFrame([row.model_dump() for row in body.customers])
        frame["customer_id"] = frame.customer_id.astype("string")
        try:
            output = score_with_policy(frame, runtime)
        except ValueError as error:
            # Input was validated; this indicates a broken model/contract, not a user error.
            raise HTTPException(500, "Model output violated the integration contract") from error
        names = runtime["profiles"].set_index("segment_id").segment_name
        output["segment_name"] = output.segment_id.map(names)
        ood_share = float(output.ood.mean())
        warnings = []
        if ood_share > OOD_SHARE_WARNING:
            warnings.append(f"{ood_share:.0%} of customers are outside the training data; "
                            "check the feed before acting on this batch.")
        return dict(mode=runtime["mode"], contract_version=CONTRACT_VERSION,
                    model_versions=runtime["versions"], threshold=runtime["threshold"],
                    ood_share=ood_share, warnings=warnings,
                    predictions=output.drop(columns="ood_distance").to_dict("records"))

    return app


def __getattr__(name):
    # Lazy module-level app so importing this module (tests, docs) needs no artifacts.
    if name == "app":
        return create_app()
    raise AttributeError(name)
