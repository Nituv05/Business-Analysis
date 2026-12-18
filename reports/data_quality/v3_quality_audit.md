# V3 behaviour data-quality audit (v3-quality-1, seed 20261219)

Injected defects are simulated for a cleaning exercise; they are not observed data-quality findings.

| Table | Issue | Injected | Detected before | Remaining after | Cleaning rule |
| --- | --- | ---: | ---: | ---: | --- |
| product_holding | duplicate_rows | 150 | 150 | 0 | drop exact repeats of the table key, keep the first |
| customer_snapshot | customer_id_format | 600 | 600 | 0 | strip spaces and a trailing ".0" before any join |
| customer_snapshot | duplicate_rows | 900 | 900 | 0 | drop exact repeats of the table key, keep the first |
| customer_snapshot | missing_inflow | 600 | 600 | 0 | impute the customer's median inflow in the other months |
| transaction_month | category_format | 3,600 | 3,600 | 0 | lower-case, strip and snake_case, then check the allowed set |
| transaction_month | customer_id_format | 1,800 | 1,800 | 0 | strip spaces and a trailing ".0" before any join |
| transaction_month | duplicate_rows | 2,700 | 2,700 | 0 | drop exact repeats of the table key, keep the first |
| transaction_month | missing_amount | 1,800 | 1,800 | 0 | impute count x median ticket of that transaction type; 0 when count is 0 |
| transaction_month | negative_amount | 655 | 655 | 0 | take the absolute value |
| transaction_month | orphan_customer | 360 | 360 | 0 | quarantine (drop) rows whose ID has no profile |
| transaction_month | out_of_window_month | 720 | 720 | 0 | drop rows outside month_index 1..6 |
| transaction_month | unit_error | 540 | 540 | 0 | divide by 100 when the ticket is over 20x the type median |
| digital_month | app_days_out_of_range | 300 | 300 | 0 | set to missing, then impute the customer's median of valid months |
| digital_month | customer_id_format | 600 | 600 | 0 | strip spaces and a trailing ".0" before any join |
| digital_month | duplicate_rows | 900 | 900 | 0 | drop exact repeats of the table key, keep the first |
| digital_month | missing_sessions | 600 | 600 | 0 | impute app_active_days + the customer's median extra sessions |
| digital_month | orphan_customer | 120 | 120 | 0 | quarantine (drop) rows whose ID has no profile |
| digital_month | out_of_window_month | 240 | 240 | 0 | drop rows outside month_index 1..6 |
| digital_month | sessions_below_days | 300 | 300 | 0 | raise app_sessions to app_active_days |
| service_case | category_format | 105 | 105 | 0 | lower-case, strip and snake_case, then check the allowed set |
| service_case | duplicate_case_id | 157 | 157 | 0 | drop repeats of service_case_id, keep the first |
| service_case | resolved_before_opened | 157 | 157 | 0 | set resolved_month_index to opened_month_index |

| Table | Original rows | Dirty rows | Clean rows |
| --- | ---: | ---: | ---: |
| product_holding | 10,000 | 10,150 | 10,000 |
| customer_snapshot | 60,000 | 60,900 | 60,000 |
| transaction_month | 180,000 | 183,780 | 180,000 |
| digital_month | 60,000 | 61,260 | 60,000 |
| service_case | 5,236 | 5,393 | 5,236 |

Feature snapshot after cleaning: 7,673 of 10,000 customers identical to the uncorrupted data (tolerance 0.01).

| Feature | Customers changed | Max abs difference |
| --- | ---: | ---: |
| transaction_count_6m | 0 | 0.0 |
| transaction_amount_6m | 1,213 | 539.77 |
| digital_transaction_share | 0 | 0.0 |
| cash_withdrawal_share | 0 | 0.0 |
| app_active_days_6m | 255 | 15.0 |
| app_sessions_6m | 752 | 7.0 |
| failed_payments_6m | 0 | 0.0 |
| inflow_6m | 388 | 17843.09 |
| inflow_months | 149 | 2.0 |
| outflow_6m | 0 | 0.0 |
| service_cases_6m | 0 | 0.0 |
| unresolved_cases_6m | 0 | 0.0 |
| inflow_trend_ratio | 349 | 8.6404 |
| unresolved_case_share | 0 | 0.0 |
