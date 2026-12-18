# Digital Bank Customer Churn — Prediction, Segmentation and Monitoring

Business question: which customers are at risk of leaving, and which behavioural segment do they belong to, so retention work can be targeted?

The project combines the Kaggle **Bank Customer Churn** dataset (10,000 customers, static churn label) with a **Python-generated, label-free six-month behaviour extension**:

- transactions, app activity, inflows, failed payments and service cases (`src/churn_capstone/synthetic_v3.py`);
- a churn classifier and a behavioural K-Means segmentation;
- both models served by a FastAPI service and a Streamlit bank-staff workbench;
- monitoring with a frozen reference, PSI and Evidently drift reports, delayed-label performance and retraining triggers.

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

Hosting: see [Deployment](docs/backbone/DEPLOY.md) (Docker image plus Render blueprint). Live links: _add after the Render deploy_.

## Current results (validation split, real data)

| Component | Result |
| --- | --- |
| Classifier: class-weighted Logistic Regression (reference baseline) | ROC-AUC 0.767, PR-AUC 0.488, recall 0.656, precision 0.405 at threshold 0.51 |
| Segmenter: K-Means k=2 on behaviour only | silhouette 0.40; static churn 14.4% (Established digital routine) vs 27.0% (Thin digital relationship) |
| Monitoring | stable batch: no alerts; shifted batch: 5 features drifted; invalid batch rejected |

The Random Forest / XGBoost comparison and the final held-out test evaluation belong to the Classification workstream. Ship the selected model through `bundles.save_bundle`.

## Structure

- `src/churn_capstone/`: contracts (v2), preprocessing, synthetic behaviour, features/split, classification, segmentation, bundles, integration, monitoring, CLI, API.
- `app/`: Streamlit workbench (lookup, segments, model, monitoring).
- `deploy/`: committed serving artifacts, pinned constraints, start script. Also `Dockerfile` and `render.yaml`.
- `notebooks/monitoring_report.ipynb`: monitoring deliverable.
- `reports/`: segmentation outputs and the LaTeX report.
- `docs/backbone/`: contracts, monitoring, deployment, assignments, decisions.
- `examples/`: contract v2 I/O fixtures (`python scripts/make_examples.py`).

## Team workflow

Use one branch per task, run `ruff check src app tests scripts` and `pytest -q`, and open a PR against `main`. Shared contract changes need leader review. See [Team assignments](docs/backbone/TEAM_ASSIGNMENTS.md) and [GitHub workflow](docs/backbone/GITHUB_WORKFLOW.md).

Course rules require student-authored work. AI-assisted scaffolding and integration code are disclosed here, and each owner must understand and present their own part.
