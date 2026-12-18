# V3 numbers after the generator fix (2026-12-18)

The v3 generator had two bugs: the channel shares were constant (they counted fact rows instead of transactions), and case resolution used one scalar draw per month. Both are fixed in `synthetic_v3.py` and covered by tests. `python -m churn_capstone.run_v3`, `decision_v3` and `visualize_v3` were rerun; the summary CSVs and the three report figures are regenerated.

**Report owners (Segmentation, Report): replace the old numbers in `reports/final/main.tex` and `sections.tex` with the new ones below.** Also delete the sentence that calls the cash-withdrawal share an artefact: it now varies (Cohen's d below).

| Measure | High digital: old | High digital: new | Lower digital: old | Lower digital: new |
| --- | --- | --- | --- | --- |
| Customers; share | 5,285; 52.85% | 5,244; 52.44% | 4,715; 47.15% | 4,756; 47.56% |
| App-active days 6m (mean) | 67.17 | 67.49 | 24.42 | 24.38 |
| Inflow months 6m (mean) | 4.83 | 4.82 | 1.35 | 1.38 |
| Transaction count 6m (mean) | 41.71 | 41.68 | 26.35 | 26.43 |
| Transaction amount 6m (mean) | 1,415.51 | 1,406.78 | 824.41 | 826.54 |
| Failed payments 6m (mean) | 0.25 | 0.25 | 0.64 | 0.64 |
| Unresolved-case share (mean) | 7.28% | 4.86% | 20.91% | 14.22% |
| Cash-withdrawal share (mean) | 33.3% (constant, bug) | 12.2% | 33.3% (constant, bug) | 43.2% |
| Static churn label | 751/5,285 = 14.21% | 753/5,244 = 14.36% | 1,286/4,715 = 27.27% | 1,284/4,756 = 27.00% |
| 95% Wilson CI | 13.29%–15.18% | 13.44%–15.33% | 26.02%–28.56% | 25.75%–28.28% |
| Mean age | 39.6 | 39.6 | 38.2 | 38.1 |
| Mean credit score | 653.2 | 653.1 | 647.5 | 647.7 |
| Recorded female | 44.4% | 44.3% | 46.6% | 46.6% |
| Active-member flag | 97.0% | 98.0% | 0.5% | 0.2% |
| Mean products | 1.54 | 1.54 | 1.52 | 1.52 |
| France / Spain / Germany | 50.3 / 25.5 / 24.2% | 50.4 / 25.5 / 24.1% | 50.0 / 23.9 / 26.1% | 49.9 / 24.0 / 26.1% |
| Median estimated salary | 100,240 | 100,314 | 100,138 | 100,134 |
| Median balance | 95,984 | 96,257 | 98,438 | 98,315 |
| Main app feature (customer-months) | transfers_and_bill_pay 26,472; balance_and_card_controls 4,308 | transfers_and_bill_pay 26,496; balance_and_card_controls 4,356; account_status_check 612 | account_status_check 28,134 | account_status_check 28,452; balance_and_card_controls 48; transfers_and_bill_pay 36 |

| Portfolio measure | Old | New |
| --- | --- | --- |
| Silhouette (seed 20261026) | 0.373 | 0.384 |
| High-digital share across seeds 11–71 | 52.46%–52.70% | 52.17%–52.43% |
| ARI vs seed 11 (other four seeds) | 0.875–0.885 | 0.922–0.928 |
| Churn-rate gap, lower minus high (pp) | 13.06 | 12.64 |
| Rate ratio, lower / high | 1.92 | 1.88 |
| Lower-digital gap vs portfolio 20.37% (pp) | 6.9 | 6.6 |

| Cohen's d (high minus lower) | Old | New |
| --- | --- | --- |
| app_active_days_6m | 4.24 | 4.51 |
| cash_withdrawal_share | distorted (constant) | -3.08 |
| inflow_months | 2.93 | 2.82 |
| transaction_count_6m | 2.60 | 2.55 |
| transaction_amount_6m | 2.18 | 2.19 |
| inflow_6m | — | 1.37 |
| failed_payments_6m | -0.59 | -0.58 |
| unresolved_case_share | -0.44 | -0.35 |
| inflow_trend_ratio | — | -0.00 |

The deployed segmenter (`churn run`) is fitted on the 6,000 training customers only, so its counts (3,136 / 2,864; churn 14.4% / 27.0%) differ slightly from this full-cohort analysis. Both views agree on direction and size.
