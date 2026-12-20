# Monitoring

Deliverables: `notebooks/monitoring_report.ipynb` (executed) and the Evidently HTML reports in `deploy/artifacts/monitoring/`. The dashboard's Monitoring tab shows the same history.

## How it works

1. **Frozen reference.** Training the classifier (`churn classifier`) writes `reference_features.csv`, which holds the training customers' features, together with `reference_manifest.json` (model version and SHA-256). Monitoring refuses a reference that changed or belongs to another model version. Batches never overwrite it.
2. **Incoming batches** live in `<artifacts>/batches/<batch_id>/features.csv`. Labels arrive later as a separate `labels.csv`. `churn monitor` writes three simulated batches from held-out test customers:
   - `batch_01_stable`: unchanged customers.
   - `batch_02_shifted`: a disengagement scenario. Age +8, app activity −45%, two fewer inflow months, 40% of active members become inactive.
   - `batch_03_invalid`: out-of-range age, an unknown country and a missing column.
3. **Per batch:** validate the contract, score, record the score mean, flagged share and segment mix, compute PSI for every feature (reference deciles for numeric columns, level frequencies for categorical ones), and evaluate ROC-AUC, PR-AUC, precision, recall and F1 when labels exist. An Evidently `DataDriftPreset` HTML report is written for each scored batch.
4. **History** goes to `monitoring/monitoring_history.json`. Each entry lists alerts and the recommended action.

The batch labels are the static source labels of the same customers. They simulate delayed outcomes to exercise the performance path; they are not live performance.

## Retraining policy

Values come from `configs/project.json` → `monitoring`. Baselines are the classifier's validation metrics in its manifest.

| Alert | Rule | Action |
| --- | --- | --- |
| schema_or_value_violation | batch fails FeatureRow validation | reject, fix the feed, do not score |
| feature_drift | any feature PSI ≥ 0.20 | investigate the drifted features; keep serving |
| broad_drift | ≥ 25% of features drifted | investigate now; retraining review if labelled performance confirms impact |
| sustained_drift | drift in two consecutive batches | schedule a retraining review |
| recall_below_guardrail | labelled batch ≥ 200 rows and recall < validation recall − 0.10 | retraining review |
| roc_auc_below_guardrail | labelled batch ≥ 200 rows and ROC-AUC < validation ROC-AUC − 0.05 | retraining review |

A retraining review means: retrain offline on refreshed data, compare with the current champion on held-out data, have the leader approve, and then:

1. Rebuild `deploy/artifacts` with `scripts/build_deploy_bundle.py`.
2. Commit it as one change.
3. Keep the previous commit for rollback.

Nothing retrains automatically. Drift alone does not prove performance loss.

## Current results (real run, 2026-12-20, gradient boosting model)

| Batch | Drifted features | ROC-AUC | Recall | Action |
| --- | --- | --- | --- | --- |
| validation baseline | — | 0.851 | 0.651 | — |
| stable | 0 | 0.880 | 0.712 | none |
| shifted | 5 of 24 (age, app days, app sessions, inflow amount, inflow months) | 0.818 | 0.774 | investigate; precision fell to 0.356 as 43% were flagged instead of 25% |
| invalid | — | — | — | rejected: missing `tenure`, invalid values |

## Limits before real use

- The batches are simulated and the labels are static, so the label horizon is undefined.
- Minimum sample sizes and the tolerances above are planning values. Agree them from real volumes and outcome delays.
- Public deployments serve only the public Kaggle test customers plus synthetic behaviour, and never private customer data.
