# Model lifecycle, data shift and out-of-distribution handling

This page is the operating manual for the churn classifier once it is in
production. The report (`reports/hust`, chapter 6) has the same content with
results.

## 1. Lifecycle stages

```
1 Data -> 2 Train & select -> 3 Evaluate -> 4 Register -> 5 Challenger gate
                                                              | promote      | keep champion
                                                              v              |
             8 Retraining review <- 7 Serve & monitor <- 6 Deploy <----------+
                    | retrain                     
                    +-> back to 1            9 Rollback / retire (any time)
```

| Stage | What happens | Gate to pass | Record | Owner |
|---|---|---|---|---|
| 1 Data | Clean the extract, build the 24-column feature table, freeze the split | Contract validation and data-quality audit pass | `manifest.json` data version | Data engineer |
| 2 Train & select | 75 candidates (5 kinds x 3 feature sets) on the training split | Highest validation PR-AUC; threshold maximises validation F1 | `reports/classification/model_comparison.csv` | ML owner |
| 3 Evaluate | Selected model and LR baseline scored once on the locked test split | Beats the baseline; subgroup ROC-AUC reported | `test_evaluation.json` | ML owner |
| 4 Register | Bundle = joblib + manifest (SHA-256, contract, feature columns, threshold, metrics, data version); frozen training reference and OOD profile for the same version | Loader verifies checksum, contract and library version | `classifier.json`, `deploy/model_registry.json` | MLOps |
| 5 Challenger gate | New model vs production model on the same recent labelled batch | All gates in `lifecycle.GATES` (below) | `challenger_check.json` | MLOps; approval by Retention and Risk |
| 6 Deploy | `scripts/build_deploy_bundle.py`, PR, CI, merge; Render rebuilds | CI green; `/health` shows the new version | merge commit | MLOps |
| 7 Serve & monitor | Every batch: contract, OOD, PSI, prediction share; labels when they arrive | Triggers in section 2 | `monitoring/monitoring_history.json` | MLOps |
| 8 Retraining review | Decide whether to retrain | Any retraining trigger, or 6 months since training | review note | ML owner |
| 9 Rollback / retire | Previous version marked `retired` in the registry | Production incident or failed guardrail | registry + `git revert` | MLOps |

Nothing retrains or deploys automatically.

### Challenger gate (`src/churn_capstone/lifecycle.py`)

The challenger replaces the champion only if **all** of these hold on the same
labelled customers:

- PR-AUC gain >= 0.005 **and** the paired-bootstrap 95% lower bound of the gain > 0;
- ROC-AUC loss <= 0.01;
- Brier score increase <= 0.01;
- no country or gender group (>= 100 customers) loses more than 0.03 ROC-AUC.

```
python scripts/challenger_check.py --champion deploy/artifacts \
    --challenger artifacts/project --batch artifacts/project/batches/batch_01_stable
```

### Lifecycle replay in the dashboard

The console's *Lifecycle control room* replays the committed monitoring run one
weekly batch at a time and lets a reviewer act on it: incidents per batch, a
retraining review for the concept-drift week, a challenger, the gate above and
a human approval before promotion, then rollback. The retraining episode is
precomputed by `scripts/build_lifecycle_demo.py` (aggregates only, in
`deploy/artifacts/lifecycle_demo.json`) with a protocol fixed before the result
was seen: same XGBoost settings refit on the training split plus the 1,000
labelled week-4 customers (recent rows weighted 3x), gated on 1,000 follow-up
customers relabelled with the same simulated drift rule. Result: all gates pass
with a thin margin (PR-AUC +0.015, bootstrap lower bound +0.0015), while on the
pre-drift labels the challenger is slightly worse (PR-AUC 0.713 -> 0.698).
Promotion in the console is a session sandbox; a real promotion is a pull
request that rebuilds `deploy/artifacts`.

### Registry and rollback

`deploy/model_registry.json` lists every production version with its data
version, metrics, deploy date and commit. To roll back:

```
git log -- deploy/artifacts/classifier.json      # find the commit in the registry
git checkout <commit> -- deploy/artifacts        # restore that bundle
# update the registry entry, open a PR; Render redeploys on merge
```

## 2. Data shift: types, detection and triggers

| Shift | What changes | Detection | Trigger (configs/project.json) | Response |
|---|---|---|---|---|
| Covariate shift | Who the customers are | PSI per feature; Evidently report | PSI >= 0.2 (alert); >= 25% of features or two batches in a row (retraining review) | Investigate the cause |
| Out of distribution | Values never seen in training | Range + Mahalanobis check per customer | OOD share >= 5% | Manual review; check the feed |
| Prediction shift | Model output | Share flagged vs the training reference | change >= 10 points | Recalibrate the threshold to capacity |
| Label (prior) shift | The churn rate itself | Labelled churn rate vs validation base rate | change >= 5 points | Recalibrate scores |
| Concept drift | Input-outcome relationship | Recall / ROC-AUC fall while inputs show no broad drift | recall -0.10 or ROC-AUC -0.05 on >= 200 labelled customers | Retrain on recent labels |

`churn monitor` writes five simulated batches that exercise each path:
`batch_01_stable`, `batch_02_shifted` (covariate), `batch_03_invalid`,
`batch_04_concept_drift`, `batch_05_out_of_distribution`.

## 3. Out-of-distribution (OOD) inputs

The contract rejects *impossible* values with HTTP 422. A *valid but
unfamiliar* customer is still scored, but:

1. **Range check**: any numeric value outside the training min/max, or an
   unseen category.
2. **Combination check**: Mahalanobis distance (skewed fields log-transformed)
   above the 99.5th percentile of training customers' own distances.

If either fires, the API returns `ood: true`, readable `ood_reasons`, and
`route: "manual_review"` instead of `"retention_queue"`. A batch with more than
5% OOD customers returns a warning. Why it matters: XGBoost cannot
extrapolate, so a balance of 5 million and one of 50 million get the same score.

## 4. Features

- Inputs: 10 Kaggle profile fields + 14 synthetic behaviour features
  (`docs/data_dictionary_v3.md`).
- Derived (`src/churn_capstone/feature_engineering.py`, computed inside the
  pipeline, no API change): `log_balance_to_salary`, `zero_balance`,
  `single_product`, `many_products`, `inactive_single_product`,
  `tenure_share_of_adult_life`, `age_squared`. They lift Logistic Regression
  from PR-AUC 0.443 to 0.643 but do not help the tree ensembles, so the served
  XGBoost uses the 10 profile fields.
- Candidates for a real bank (not in the data): salary credit stopped or moved,
  days since last login, products closed recently, complaints and resolution
  time, rate or fee changes, life events.
