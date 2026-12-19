# Data dictionary: contract tables

Field rules for the contract tables. The full dictionary of the synthetic behaviour fact tables (`product_holding`, `customer_snapshot`, `transaction_month`, `digital_month`, `service_case`) is owed by the Data Engineer. It must give name, type, unit, valid range and generation logic, as `docs/data_dictionary_v2.md` does for v2. Static source fields are documented in the report appendix.

## Feature snapshot (FeatureRow, one row per customer)

Profile fields are copied from the cleaned Kaggle base. The behaviour window covers six simulated months (`month_index` 1–6, not calendar dates), and the cutoff is month 6.

| Column | Type | Unit | Valid range | Derivation |
| --- | --- | --- | --- | --- |
| transaction_count_6m | integer | transactions | ≥ 0 | sum of card, cash and bill transactions |
| transaction_amount_6m | float | source currency (unspecified) | ≥ 0 | sum of transaction amounts |
| digital_transaction_share | float | proportion | [0, 1] | mobile-channel transactions / all transactions (0 if none) |
| cash_withdrawal_share | float | proportion | [0, 1] | ATM cash withdrawals / all transactions (0 if none) |
| app_active_days_6m | integer | days | 0–186 | sum of monthly app-active days |
| app_sessions_6m | integer | sessions | ≥ 0 | sum of monthly sessions |
| failed_payments_6m | integer | events | ≥ 0 | sum of failed payments |
| inflow_6m | float | source currency | ≥ 0 | sum of simulated inbound flows |
| inflow_months | integer | months | 0–6 | months with an inbound flow |
| outflow_6m | float | source currency | ≥ 0 | sum of simulated outbound flows |
| service_cases_6m | integer | cases | ≥ 0 | cases opened up to the cutoff |
| unresolved_cases_6m | integer | cases | 0 to service_cases_6m | opened cases without resolution |
| inflow_trend_ratio | float | log ratio | finite | log1p(mean inflow, months 4–6) − log1p(mean inflow, months 1–3) |
| unresolved_case_share | float | proportion | [0, 1] | unresolved / opened cases (0 if none) |

Generation is label-free: `generate_bank_tables` rejects input containing `churn`. Behaviour depends on profile fields (active member, products, age, salary) and seeded noise. Because the Kaggle active-member flag is associated with churn, behaviour is indirectly associated with the label. That association is a design consequence, not evidence.

## Demo fixture (`churn demo`)

`data.generate_demo_raw` writes a fictional table with the Kaggle header (600 customers, seed 42), so CI and teammates can run every stage without the source file. Its churn relationship (age, inactivity, Germany, 3+ products) is a plumbing assumption. Demo bundles carry `mode: demo` and cannot be deployed.
