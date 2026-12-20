# Deployment

One Docker image (`Dockerfile`) runs either the API or the dashboard: `deploy/start.sh api|dashboard`, on the `$PORT` the host provides. The image serves `deploy/artifacts/`, a committed, verified artifact set:

- both model bundles;
- segment profiles;
- validation metrics;
- monitoring history and the Evidently reports;
- a lookup table of the 2,000 held-out test customers.

Raw data is not included. Dependency versions are pinned in `deploy/constraints.txt`. scikit-learn there must equal the version in the manifests, and a test enforces it.

## Render (free plan), about 15 minutes

Live since 2026-12-21: dashboard https://bank-churn-dashboard-uswx.onrender.com, API https://bank-churn-api-6hi8.onrender.com.

1. Sign in at render.com with GitHub. Choose **New → Blueprint**, select `Nituv05/Business-Analysis` on branch `main`, and apply. `render.yaml` creates two web services: `bank-churn-api` and `bank-churn-dashboard`.
2. When `bank-churn-api` is live, open `https://<api>.onrender.com/health`. It should show `"mode": "real"` and both model versions.
3. In `bank-churn-dashboard` → **Environment**, set `CHURN_API_URL=https://<api>.onrender.com` (no trailing slash), save, and redeploy.
4. Open the dashboard URL. In **Customer lookup**, pick a customer and press **Score customer**.
5. Put both URLs in the README, the report and the slides.

Free instances sleep after about 15 minutes idle; the first request then takes about a minute. Before presenting, open both URLs about two minutes ahead. The dashboard waits up to 60 seconds for the API. Keep the recorded demo as a backup.

Hugging Face Spaces and other Docker hosts work with the same image. Use command `dashboard` for the UI and set `CHURN_API_URL` to a reachable API.

## Local check

```bash
docker build -t bank-churn .
docker network create churnnet
docker run -d --name churn-api --network churnnet -p 8000:8000 bank-churn
docker run -d --name churn-ui --network churnnet -p 8501:8501 \
  -e CHURN_API_URL=http://churn-api:8000 bank-churn dashboard
curl localhost:8000/health
```

Verified on 2026-12-18:

- `/health` reports mode `real`.
- `/predict` with `examples/predict_request.json` succeeds.
- An empty request returns 422.
- The dashboard scores a customer through the API.

## Releasing a new model

1. Train and evaluate (`churn run --config configs/project.json`, or the owner's training code writing bundles with `save_bundle`).
2. Run `python scripts/build_deploy_bundle.py`. It refuses demo bundles and checks that the copied set loads.
3. Run `pytest -q`. `tests/test_deploy_bundle.py` checks the committed bundle.
4. Open a PR with the bundle, metrics and the regenerated notebook. Render redeploys after merge.
5. Roll back by reverting the commit.
