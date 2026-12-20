# Integration contract v2.0

`src/churn_capstone/contracts.py` is the executable source of truth. Unknown columns, missing values, invalid ranges and duplicate keys are rejected. Use `validate_table` at every handoff. CSV readers keep `customer_id` as a string, including leading zeroes.

v2 replaces the v1 demo schema (age, balance, monthly demo behaviour) with the real project tables. Breaking change: v1 bundles, requests and examples are no longer accepted.

## Data flow

```mermaid
flowchart LR
    R[Raw Kaggle CSV, immutable] --> P[preprocessing: customers_clean + labels_clean + manifest]
    P --> B[synthetic_v3: six-month label-free behaviour tables]
    P --> F[features: profile + behaviour snapshot]
    B --> F
    P --> S[split: frozen stratified train/validation/test]
    F --> C[Classifier bundle, fit on train, threshold on validation]
    F --> G[Segmenter bundle, fit on train, behaviour only]
    S --> C
    S --> G
    C --> I[integration: verified load + join by customer_id]
    G --> I
    I --> API[FastAPI /predict] --> UI[Streamlit workbench]
    C --> M[monitoring: frozen reference, batches, PSI, delayed labels]
```

## Tables

| Boundary | Schema | Key | Producer |
| --- | --- | --- | --- |
| Clean profiles | `customers_clean.csv`: CustomerProfile fields + `source_type` | customer_id | preprocessing (Data Engineer) |
| Labels | `LabelRow`: customer_id, churn (0/1, static source label) | customer_id | preprocessing; never joined into features |
| Behaviour facts | `behavior/*.csv`: product_holding, customer_snapshot, transaction_month, digital_month, service_case | per table grain | synthetic_v3 (Data Engineer) |
| Model features | `FeatureRow` = CustomerProfile + BehaviorFeatures (24 columns: 10 profile + 14 behaviour, plus customer_id) | customer_id | features.build_features |
| Split | `SplitRow`: customer_id, split ∈ train/validation/test | customer_id | features.make_split (seeded, stratified, frozen) |
| Classifier output | `RiskRow`: customer_id, risk_score ∈ [0, 1] | customer_id | classifier bundle |
| Segmenter output | `SegmentRow`: customer_id, segment_id | customer_id | segmenter bundle |
| Segment profiles | `SegmentProfile`: segment_id, segment_name, description, customer_count | segment_id | segmentation (training customers) |
| Integrated output | customer_id, risk_score, segment_id | customer_id | integration.predict |

`FeatureRow` columns:

- **Profile** (Kaggle base): credit_score 300–850, country France/Germany/Spain, gender Female/Male, age 18–100, tenure 0–10, balance ≥ 0, products_number 1–4, credit_card 0/1, active_member 0/1, estimated_salary ≥ 0.
- **Behaviour** (synthetic, six simulated months): transaction_count_6m, transaction_amount_6m, digital_transaction_share [0,1], cash_withdrawal_share [0,1], app_active_days_6m 0–186, app_sessions_6m, failed_payments_6m, inflow_6m, inflow_months 0–6, outflow_6m, service_cases_6m, unresolved_cases_6m (≤ service_cases_6m), inflow_trend_ratio (finite), unresolved_case_share [0,1].

Each bundle declares the subset of these columns it uses (`feature_columns` in its manifest). Owners can change feature selection without a contract change. Adding a new column is a contract change.

## Model bundles

Each model is two files in the artifact directory: `<kind>.joblib` (a fitted scikit-learn-compatible pipeline that includes its preprocessing) and `<kind>.json` (`BundleManifest`). Write them only with `bundles.save_bundle`.

| Manifest field | Meaning |
| --- | --- |
| contract_version | must be `2.0` |
| kind, model_version, mode | `classifier`/`segmenter`; unique version string; `demo` (fictional fixture) or `real` (Kaggle) |
| feature_columns | ordered subset of FeatureRow columns passed to the pipeline as a DataFrame |
| artifact, sha256 | joblib file name and checksum; the loader refuses any mismatch |
| sklearn_version | training version; the loader refuses a different major.minor at runtime |
| data_version | preprocessing manifest version of the training data |
| threshold | classifier only: decision threshold chosen on validation |
| segment_map | segmenter only: raw cluster label → stable segment_id |
| metrics | classifier: `val_*` validation metrics (used as monitoring baselines); segmenter: silhouette |

Owner requirements:

- **Classifier:** the pipeline has `predict_proba`. Fit it on `split == train` only. Choose the threshold on validation. Keep the test split for one final locked evaluation.
- **Segmenter:** the pipeline has `predict`. It uses behaviour features only, never churn, risk or demographics. `segment_map` covers every cluster, and every mapped segment has a profile row.

joblib can execute code when loaded. Only load bundles produced by this pipeline from the team repository; the checksum check guards against accidental or tampered files, not against untrusted authors.

## Python seams

| Module / owner | Entry point | Return value |
| --- | --- | --- |
| preprocessing / Data Engineer | `preprocess_kaggle_churn(raw_path, output_dir, config)` | clean profiles, labels, manifest |
| data / Data Engineer | `generate_demo_raw(seed, n)` | fictional Kaggle-shaped raw table for CI |
| synthetic_v3 / Data Engineer (from Segmentation) | `generate_bank_tables(customers, seed)` | dict of behaviour tables |
| features / Classification + Data Engineer | `build_features(customers, tables)`, `make_split(labels, seed)` | FeatureRow, SplitRow |
| classification / Classification | `train_model(kind, params, columns)`, `train_baseline`, `choose_threshold`, `evaluate`, `SklearnClassifier` | fitted pipeline, threshold, metrics |
| segmentation / Segmentation | `train_segmenter(train)`, `describe_segments`, `segment_summary`, `SklearnSegmenter` | pipeline + map, profiles |
| analysis / Analyst | `summarize(features, labels)` | KPI summary with numerators and denominators |
| bundles / Leader | `save_bundle`, `load_bundle` | manifest; verified model |
| integration / Leader | `load_runtime(dir)`, `predict(...)` | runtime dict; integrated dataframe |
| monitoring / Leader | `freeze_reference`, `make_batches`, `run_monitoring` | history with alerts and actions |

## HTTP interface

- `GET /health`: status, `mode`, contract version, both model versions, decision threshold.
- `POST /predict`: exact envelope `{contract_version: "2.0", customers: [FeatureRow, ...]}`, 1–1000 rows, unique IDs. The response contains `mode`, `contract_version`, `model_versions`, `threshold` and `predictions` (customer_id, risk_score, at_risk, segment_id, segment_name).
- Invalid input returns HTTP 422. Broken model output returns HTTP 500. Missing or incompatible artifacts make startup fail.
- See `examples/predict_request.json` and `examples/predict_response.json`, and `/docs` for OpenAPI.

## Contract changes

Propose the schema change in a PR and identify every producer and consumer. In the same PR, update validators, `scripts/make_examples.py` output, docs and tests. A breaking change increments the major version. Config `contract_version`, request version and manifests must agree.
