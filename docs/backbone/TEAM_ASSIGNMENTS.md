# Five-person work assignment and handoff

Use [Four-week delivery plan](FOUR_WEEK_PLAN.md) for weekly tasks, deadlines, acceptance gates and the compressed three-week schedule. This page defines the stable role boundaries.

Names are assigned in the section below. Each member begins with `churn demo` and their test commands. Existing fixtures let everyone work in parallel. Code and documentation are English. Leader: @Nituv05.

## Current assignment and schedule to the 24 December presentation

Agreed 2026-12-16 and updated 2026-12-18. The presentation is on **Thursday 24 December**. Everything is frozen on the evening of **23 December**.

| Member | Role | Owns | Remaining deliverables |
| --- | --- | --- | --- |
| @Nituv05 | Leader / MLOps | contracts, bundles, integration, CLI, API, monitoring, app, configs, deploy, CI | merge #4 (Dung's #3 with CI fixes) and the contract v2 PR; Render deploy and live links; monitoring section of the report; final checklist and clean-clone check |
| @DucDung-1107 | ML Segmentation | segmentation*.py, run/decision/visualize_v3, reports/segmentation | update report numbers from `docs/v3_rerun_numbers.md`; persona slides; review that the packaged segmenter (`segmentation.train_segmenter`) matches the v3 method |
| @dduhC | Data Engineer | preprocessing.py, data.py, synthetic_v3.py, data dictionaries | full dictionary for the v3 behaviour tables; realistic data-quality issues injected into the synthetic layer and cleaned with a before/after audit log (slides 4.1–4.2); data section of the report |
| @nldahust | ML Classification | classification.py, features.py (with Data Engineer) | Random Forest and XGBoost against the Logistic Regression baseline on the frozen split; imbalance and feature-selection decisions; threshold rationale; one final test evaluation; ship the selected model with `bundles.save_bundle` |
| @tantanpbc | Data Analyst + report | analysis.py, EDA notebook, reports/final, slides | KPI tree (slide Week 3); EDA notebook with finding log (slide 3.2); retention action matrix with Dung; assemble the report PDF and slides PPTX |

| Date | Milestone |
| --- | --- |
| Fri 18/12 | contract v2 merged; everyone pulls `main`, runs `pip install -e '.[dev]'`, `pytest -q`, `churn demo` |
| Sat 19/12 | classifier comparison done and model selected (nldahust); v3 dictionary and cleaning audit draft (dduhC); KPI tree and first EDA figures (tantanpbc) |
| Sun 20/12 | **live links** (Nituv05); selected classifier rebuilt into `deploy/artifacts` if it beats the baseline |
| Mon 21/12 | each owner's report section and 2–3 slides; churn-by-segment and action matrix |
| Tue 22/12 | report PDF and slides assembled; rehearsal 1 |
| Wed 23/12 | freeze; record backup demo video; links checked from another machine; rehearsal 2 |
| Thu 24/12 | presentation: each member presents their own part |

Rules: push to a branch and open a draft PR the same day you start. Report blockers in the group chat the same day. If you slip by a day, the backup takes over: Dung covers data, Nituv05 covers modelling.

## Role boundaries

| Role | Own modules | Prerequisite | Required deliverables |
| --- | --- | --- | --- |
| Data Engineer | data.py; raw/synthetic generation and validation | contracts and source audit | reproducible generator, integration/cleaning code, quality report, full dictionary, assumptions |
| Data Analyst | analysis.py; EDA notebooks/reports | customer + behavior + feature examples | executable EDA, plots, insights, KPI definitions, data-quality findings |
| ML Classification | classification.py; features.py with Data Engineer | features, separate labels, target decision | classifier/preprocessing bundle, evaluation report, allowed features and threshold rationale |
| ML Segmentation | segmentation.py | unlabeled features | clusterer/preprocessing bundle, profiles, stability/quality report, persona evidence |
| Leader / MLOps | contracts.py, integration.py, cli.py, api.py, monitoring.py; app, config, CI | all validated artifacts | integration, API/UI, monitoring, deployment instructions and review |

## Task 1 — Data Engineer

Input: official source data once audited; contract v1 and `examples/customers.csv` / `monthly_behavior.csv`. Do not reuse old assignment outputs as project data.

Deliver: profile and monthly tables passing `validate_inputs`; a seeded Python generator, documented joins/cleaning, and a before/after quality report. Extend the data dictionary for every synthetic field. Keep immutable raw sources out of public commits unless deliberately approved and suitable for publication.

Acceptance: `pytest -q tests/test_contracts.py`, `churn data`, `churn features`, then the full checks below. Provide a small generated fixture and exact run command. Changing schema requires leader review before downstream work changes.

## Task 2 — Data Analyst

Input: validated profiles, monthly behavior and snapshot features. Read source artifacts; write reports to a separate output destination.

Deliver: reproducible EDA with distributions, outliers, correlations, behavior and coverage summaries; churn comparisons only once legitimate labels exist. Give each chart a business interpretation and limitation. Document churn rate numerator/denominator/time period, CLV data needs, and retention-cost assumptions. Unsupported KPIs stay unavailable rather than invented.

Acceptance: `churn eda`; summary is JSON-safe, contains sample counts and unavailable KPI statuses; notebook/report runs from a clean environment using documented inputs. Include quality issues for Data Engineer and evidence for both model owners. Add charts and a written report as substantive work; the initial summary stub alone is not a completed EDA.

## Task 3 — Classification owner

Input: features; separate labels and agreed target/split specification for actual training. Interface examples are in `examples/features.csv` and `risk_output.csv`.

Deliver: target definition (unit, observation window, horizon, provenance), reproducible training and validation protocol, model bundle including fitted preprocessing, `predict_risk(features)` output, and evaluation report. Compare dummy/logistic baselines before complexity; report ROC-AUC, precision, recall, F1 and threshold choice. Do not train until target feasibility is resolved. Only training data may fit preprocessing and sampling.

Acceptance: `pytest -q tests/test_contracts.py tests/test_integration.py`; all input customer IDs returned exactly once; scores finite in [0,1]; calibration assessed before calling them probabilities. Coordinate changes to real-bundle persistence/loading with leader. A real estimator and its dependencies need additional tests; current demo manifests are not general model serialization.

## Task 4 — Segmentation owner

Input: unlabeled features, never churn or predicted risk. Interface examples are `examples/segment_output.csv` and `segment_profiles.csv`.

Deliver: reproducible clustering and transform/assignment code, fitted preprocessing in bundle, `assign_segments(features)`, profiles and persona rationale based on feature summaries. Assess silhouette where appropriate, stability and interpretability; do not predetermine the final personas. Analyze churn by segment only after clustering independently.

Acceptance: `pytest -q tests/test_integration.py`; every customer assigned once; every segment ID maps to a profile; profiles document dataset-level counts. Same fitted preprocessing and model support unseen customers at inference time. Coordinate bundle loading with leader.

## Task 5 — Leader / MLOps

Own integration contracts, strict ID joins and CI. Review cross-module changes. Configure branch protection as described in GITHUB_WORKFLOW.md. Ensure API, dashboard and monitor use compatible artifacts. Replace demo loaders with versioned real loaders only when both owners supply validated bundles. Never unpickle untrusted artifacts.

Deliver: working API/UI, deployment documentation and live-link task, frozen training reference and incoming batch monitoring, delayed-label performance workflow, retraining criteria and final integration checklist. Cloud publication remains a later phase; this repository provides a local runnable service and app.

Acceptance: `pytest -q`, `ruff check src app tests`, `churn demo`; start API and Streamlit from README. Test API outage in dashboard; validate artifacts fail startup when missing or incompatible.

## Definition of done for every handoff

1. PR names owner, contract version, exact commands and produced files.
2. Code imports through the package; no hardcoded user paths, notebook-only functions or manual cell-order dependencies.
3. Examples and docs match actual input/output; new contract behavior has meaningful tests.
4. Full CI and demo pass. Generated artifacts, private data and virtualenvs are absent from the diff.
5. Leader reviews shared-interface changes; teammate can reproduce the handoff from README.
6. Limitations distinguish observed, simulated and assumed information.

## Recommended handoff order

Agree target/source feasibility and schema first. Data Engineer and Analyst refine data/EDA while both model owners develop against fixtures. Accept validated data before training; accept independently evaluated model bundles before deployment. Business understanding and final interpretation remain shared responsibilities.
