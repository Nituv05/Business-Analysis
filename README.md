# Digital Bank Customer Churn — Prediction, Segmentation and Monitoring

Business question: which customers are at risk of leaving, and which behavioural segment do they belong to, so retention work can be targeted?

The project combines the Kaggle **Bank Customer Churn** dataset (10,000 customers, static churn label) with a **Python-generated, label-free six-month behaviour extension**:

- transactions, app activity, inflows, failed payments and service cases (`src/churn_capstone/synthetic_v3.py`);
- a churn classifier and a behavioural K-Means segmentation;
- both models served by a FastAPI service and a Streamlit **Retention Console** with two roles: the retention team works a call list case by case (live scoring, suggested play, outcome logging) and scores new customers or CSV files through the API; model operations replays the lifecycle week by week (monitoring, incidents, retraining review, challenger gate, approval, promotion, rollback);
- an out-of-distribution check on every request (out-of-range or unusual customers are scored but routed to manual review);
- monitoring with a frozen reference that separates covariate shift, OOD inputs, prediction shift, label shift and concept drift, with retraining triggers;
- a model registry (`deploy/model_registry.json`) and a champion/challenger gate (`scripts/challenger_check.py`); see `docs/model_lifecycle.md`.

> The source churn label has no date or horizon. Scores rank customers for review; they are not validated next-quarter probabilities. Behaviour is simulated and supports design and rehearsal, not causal claims.

## Setup

Python 3.12 (3.11 also tested). From the repository root:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
pytest -q
churn demo            # whole pipeline on a fictional Kaggle-shaped fixture, no data needed
```

Real data: place the Kaggle file at `data/raw/Bank Customer Churn Prediction.csv`.

- Source: https://www.kaggle.com/datasets/gauravtopre/bank-customer-churn-dataset
- SHA-256: `90f6625c31bdfcb0cde3b94c4f3004e43795e382921d0a5be67c4bd490b38818`
- Licence on Kaggle: "Other". Raw data is not committed.

Then run:

```bash
churn run --config configs/project.json     # writes artifacts/project/
python scripts/build_deploy_bundle.py       # refreshes deploy/artifacts/ for the hosted app
python scripts/build_lifecycle_demo.py      # precomputes the retraining episode the console replays
```

Stages can run one at a time: `churn <stage> --config configs/project.json`, where stage is one of data, behavior, features, split, eda, classifier, segmentation, predict, monitor.

## Run the application locally

```bash
CHURN_ARTIFACT_DIR=deploy/artifacts uvicorn churn_capstone.api:app --port 8000
CHURN_ARTIFACT_DIR=deploy/artifacts streamlit run app/streamlit_app.py
```

- API docs: http://127.0.0.1:8000/docs
- Dashboard: http://localhost:8501
- `CHURN_API_URL` points the dashboard to the API.

Hosting: see [Deployment](docs/backbone/DEPLOY.md) (Docker image plus Render blueprint).

Live links (Render free plan; the first request after 15 idle minutes takes about a minute):

- Dashboard: https://bank-churn-dashboard-uswx.onrender.com
- API: https://bank-churn-api-6hi8.onrender.com (`/health`, `POST /predict`, interactive docs at `/docs`)

## Current results (validation split, real data)

| Component | Result |
| --- | --- |
| Classifier: XGBoost (`XGBClassifier`) on the 10 profile columns, selected from 5 model kinds (dummy, Logistic Regression, Random Forest, HistGradientBoosting, XGBoost) × 3 feature sets (profile, profile + 7 derived, profile + behaviour), 75 candidates | validation: ROC-AUC 0.852, PR-AUC 0.686; locked test: ROC-AUC 0.865, PR-AUC 0.696; contacting the top 10% reaches 40% of churners at 82% precision (lift 4.0×) |
| Segmenter: K-Means k=2 on behaviour only | silhouette 0.384 on all 10,000 customers (0.40 for the served model fitted on the 6,000 training customers); static churn 14.4% (Established digital routine) vs 27.0% (Thin digital relationship) |
| Monitoring | stable batch: no alerts; shifted batch: 5 of 24 features drifted; invalid batch rejected |

Model comparison and locked test evaluation: `python -m churn_capstone.model_selection` (after `churn run`) writes `reports/classification/`. The 14 synthetic behaviour columns do not improve the classifier (XGBoost validation PR-AUC 0.673 with them, 0.686 without), so the served model uses the profile columns only. XGBoost is an optional dependency (`pip install -e '.[xgboost]'`, included in `[dev]`); the Docker image installs `xgboost-cpu`.

## Structure

- `src/churn_capstone/`: contracts (v2), preprocessing, synthetic behaviour, features/split, classification, segmentation, bundles, integration, monitoring, CLI, API.
- `app/`: Streamlit Retention Console: `streamlit_app.py` (navigation), `common.py` (theme, data, API client), `views/` (work queue, score customers, portfolio insights, lifecycle control room, model card & registry, monitoring reports).
- `deploy/`: committed serving artifacts, pinned constraints, start script. Also `Dockerfile` and `render.yaml`.
- `notebooks/monitoring_report.ipynb`: monitoring deliverable.
- `reports/`: segmentation outputs and the LaTeX report.
- `reports/hust/`: the project report in the HUST template (`main.tex`, `main.pdf`). `python scripts/export_overleaf.py <dir>` refreshes its figures and tables and writes an Overleaf upload zip.
- `docs/backbone/`: contracts, monitoring, deployment, assignments, decisions.
- `examples/`: contract v2 I/O fixtures (`python scripts/make_examples.py`).

## Team workflow

Use one branch per task, run `ruff check src app tests scripts` and `pytest -q`, and open a PR against `main`. Shared contract changes need leader review. See [Team assignments](docs/backbone/TEAM_ASSIGNMENTS.md) and [GitHub workflow](docs/backbone/GITHUB_WORKFLOW.md).

Course rules require student-authored work. AI-assisted scaffolding and integration code are disclosed here, and each owner must understand and present their own part.
