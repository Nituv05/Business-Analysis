"""Analyst seam: descriptive summary only, no intervention-effect claims.

The Data Analyst extends this with the EDA notebook/report; this function keeps
the KPI definitions explicit so the dashboard and report use the same numbers.
"""
from .contracts import FeatureRow, LabelRow, validate_table


def summarize(features, labels):
    validate_table(features, FeatureRow)
    validate_table(labels, LabelRow)
    joined = features.merge(labels, on="customer_id", validate="one_to_one")
    churned = int(joined.churn.sum())
    return {
        "customers": len(joined),
        "kpis": {
            "churn_rate": {
                "value": churned / len(joined), "numerator": churned, "denominator": len(joined),
                "definition": "customers with static source churn=1 / all customers; no time window",
            },
            "clv": {"value": None, "status": "unavailable: no margin or lifetime data"},
            "retention_cost": {"value": None, "status": "unavailable: no campaign cost data"},
        },
        "churn_rate_by_country": joined.groupby("country").churn.mean().round(4).to_dict(),
        "churn_rate_by_products": {str(k): v for k, v in
                                   joined.groupby("products_number").churn.mean().round(4).items()},
        "churn_rate_by_active_member": {str(k): v for k, v in
                                        joined.groupby("active_member").churn.mean().round(4).items()},
    }
