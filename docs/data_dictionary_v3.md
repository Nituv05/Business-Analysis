# Data dictionary - synthetic behaviour tables V3

V3 extends the cleaned static Kaggle base (`customers_clean.csv`, see `docs/data_dictionary_v1.md`) with five label-free behaviour tables. They are produced by `synthetic_v3.generate_bank_tables(customers, seed)`; the pipeline uses `behavior_seed` = 20261026 from `configs/project.json` (`churn behavior --config configs/project.json`). They are a teaching simulation, not observed banking history.

General rules for every table:

- **Time:** `month_index` 1..6 is a simulated month counter, not a calendar date. The feature cutoff is month 6.
- **Currency:** all amounts share the unspecified source currency of the Kaggle base. They are rounded to 2 decimals.
- **Label:** `generate_bank_tables` rejects input that contains `churn`. No column below is derived from the label.
- **Indirect label association:** behaviour is driven by `active_member`, `products_number`, `age` and `estimated_salary`, which are associated with churn in the source. Behaviour is therefore indirectly associated with the label by design. This is a design consequence, not evidence.
- **Validation:** `validate_bank_tables` checks the grain, non-negative amounts, app-day ranges and case timelines. Any violation raises an error.
- **Provenance:** `source_tag` is `SYNTHETIC_BEHAVIOR` on every row.

Latent per-customer terms (not stored, used to generate the fields):

| Term | Formula (clipped) | Range |
| --- | --- | --- |
| digital_affinity | 0.25 + 0.55 x active_member - 0.006 x (age - 40) + N(0, 0.12) | 0.05-0.95 |
| cashflow_regularity | 0.20 + 0.60 x active_member + 0.06 x [products_number > 1] + N(0, 0.14) | 0.05-0.95 |
| service_propensity | 0.04 + 0.10 x (1 - active_member) + N(0, 0.035) | 0.005-0.35 |

## product_holding (one row per customer)

| Field | Type | Unit / valid values | Generation logic | Validation rule |
| --- | --- | --- | --- | --- |
| customer_id | string | Kaggle customer ID | copied from the cleaned profile | unique; exists in profiles |
| product_type | category | `synthetic_installment_loan`, `synthetic_deposit_relationship` | loan if products_number >= 3 and a 45% draw succeeds; otherwise deposit | allowed value |
| source_tag | string | `SYNTHETIC_BEHAVIOR` | constant | exact value |

## customer_snapshot (one row per customer x month)

| Field | Type | Unit / valid values | Generation logic | Validation rule |
| --- | --- | --- | --- | --- |
| customer_id | string | Kaggle customer ID | copied | in profiles |
| month_index | integer | 1..6 | simulated month counter | every customer has every month once |
| inbound_flow_amount | float | currency, >= 0 | with probability cashflow_regularity: estimated_salary / 12 x LogNormal(0, 0.12); else 0. A synthetic cash-flow event, not a verified salary payment | non-negative |
| outbound_flow_amount | float | currency, >= 0 | card + cash + bill + loan-repayment amounts of the same month | non-negative |
| source_tag | string | `SYNTHETIC_BEHAVIOR` | constant | exact value |

## transaction_month (one row per customer x month x transaction type)

Three rows per customer and month, so 18 rows per customer.

| Field | Type | Unit / valid values | Generation logic | Validation rule |
| --- | --- | --- | --- | --- |
| customer_id | string | Kaggle customer ID | copied | in profiles |
| month_index | integer | 1..6 | simulated month counter | in window |
| typical_day_of_month | integer | 1..28 | uniform draw; illustrative only, not used by features | in range |
| channel | category | `mobile`, `atm` | `mobile` for card_purchase and bill_payment; `atm` for cash_withdrawal | allowed value |
| transaction_type | category | `card_purchase`, `cash_withdrawal`, `bill_payment` | one row per type | allowed value |
| transaction_count | integer | transactions, >= 0 | card: Poisson(1 + 4 x digital_affinity + active_member); cash: Poisson(0.4 + 2 x (1 - digital_affinity)); bill: Poisson(0.5 + 0.5 x active_member) | non-negative |
| transaction_amount | float | currency, >= 0 | count x ticket; ticket ~ LogNormal(3.4, 0.45) card, (3.2, 0.40) cash, (3.7, 0.35) bill | non-negative |
| source_tag | string | `SYNTHETIC_BEHAVIOR` | constant | exact value |

## digital_month (one row per customer x month)

| Field | Type | Unit / valid values | Generation logic | Validation rule |
| --- | --- | --- | --- | --- |
| customer_id | string | Kaggle customer ID | copied | in profiles |
| month_index | integer | 1..6 | simulated month counter | every customer has every month once |
| app_active_days | integer | days, 0..30 (rule allows 0..31) | min(30, Poisson(2 + 8 x digital_affinity + 3 x active_member)) | 0..31 |
| app_sessions | integer | sessions, >= app_active_days | app_active_days + Poisson(2) | sessions >= active days |
| primary_app_feature | category | `transfers_and_bill_pay`, `balance_and_card_controls`, `account_status_check` | transfers if digital_affinity > 0.65; else balance/card if active member; else status check | allowed value |
| failed_payment_count | integer | events, >= 0 | Poisson(0.03 + 0.25 x service_propensity + 0.04 x (1 - active_member)) | non-negative |
| source_tag | string | `SYNTHETIC_BEHAVIOR` | constant | exact value |

## service_case (one row per simulated case)

| Field | Type | Unit / valid values | Generation logic | Validation rule |
| --- | --- | --- | --- | --- |
| service_case_id | string | `SIM-<month>-<n>` | sequential within the opening month | unique |
| customer_id | string | Kaggle customer ID | customers whose Bernoulli(service_propensity) draw opens a case that month | in profiles |
| opened_month_index | integer | 1..6 | month of the draw | in window |
| resolved_month_index | integer | 0 = unresolved, else 1..6 | equal to the opening month with probability 0.76 per case; else 0 | 0 or >= opened_month_index |
| category | category | `payment_support`, `digital_help`, `account_query` | uniform draw | allowed value |
| severity | category | `low`, `medium`, `high` | draw with p = 0.65 / 0.28 / 0.07 | allowed value |
| source_tag | string | `SYNTHETIC_BEHAVIOR` | constant | exact value |

At most one case per customer per month; a customer can have up to six cases.

## Simulated data-quality layer (`data_quality_v3`)

The generator output is clean, and the Kaggle base needs no repair. To demonstrate cleaning, `python -m churn_capstone.data_quality_v3 --config configs/project.json` corrupts a copy of the v3 tables with seed 20261219, cleans it with the blind rules below and writes an aggregate audit to `reports/data_quality/v3_quality_audit.{json,md}`. The cleaning code never reads the injection log. The main pipeline (`churn run`) still uses the uncorrupted tables. All defects are simulated, not findings about real data.

| Issue | Tables | Simulated cause | Share of rows | Cleaning rule | Exact recovery? |
| --- | --- | --- | --- | --- | --- |
| duplicate_rows | holding, snapshot, transaction, digital | batch re-delivered | 1.5% | drop repeats of the table key, keep first | yes |
| customer_id_format | snapshot, transaction, digital | spaces or float export (`15634602.0`) | 1% | strip spaces and trailing `.0` | yes |
| orphan_customer | transaction, digital | events for an unknown customer | 0.2% | quarantine rows without a profile | yes |
| out_of_window_month | transaction, digital | late rows for month 0 or 7 | 0.4% | drop rows outside 1..6 | yes |
| category_format | transaction, service_case | `MOBILE`, `Mobile `, `Payment Support` | 2% | lower-case, strip, snake_case | yes |
| missing_amount | transaction | null amount | 1% | count x median ticket of the type | approximate |
| negative_amount | transaction | reversal feed sign | 0.5% | absolute value | yes |
| unit_error | transaction | amount sent in cents | 0.3% | divide by 100 when ticket > 20x type median | yes, up to rounding |
| missing_inflow | snapshot | null inflow | 1% | customer's median inflow of other months | approximate |
| app_days_out_of_range | digital | logging fault (-1, 32, 45, 99) | 0.5% | null, then customer's median of valid months | approximate |
| missing_sessions | digital | null sessions | 1% | active days + customer's median extra sessions | approximate |
| sessions_below_days | digital | truncated counter | 0.5% | raise sessions to active days | approximate |
| duplicate_case_id | service_case | CRM double export | 3% | drop repeats of case ID, keep first | yes |
| resolved_before_opened | service_case | resolution month keyed one month early | 3% | set resolved to opened month | yes (generator resolves in the opening month) |

The audit reports, per issue, the injected count, the count detected before cleaning and the count remaining after cleaning (0 for every issue). It also compares the cleaned feature snapshot with the uncorrupted one, showing how many customers changed because of approximate imputations.
