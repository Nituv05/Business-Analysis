"""Data Engineer seam: raw source loading and a fictional Kaggle-shaped fixture.

`generate_demo_raw` lets CI and teammates run the real pipeline without the
Kaggle file. Its values are fictional; the churn relationship is a plumbing
assumption so models have something to learn, not an estimate of real behaviour.
"""
import numpy as np
import pandas as pd

RAW_COLUMNS = (
    "customer_id", "credit_score", "country", "gender", "age", "tenure", "balance",
    "products_number", "credit_card", "active_member", "estimated_salary", "churn",
)


def generate_demo_raw(seed: int = 42, n_customers: int = 600) -> pd.DataFrame:
    """Return a fictional table with the Kaggle source header and value domains."""
    if n_customers < 50:
        raise ValueError("At least 50 customers required for stratified splits")
    rng = np.random.default_rng(seed)
    age = np.clip(rng.normal(39, 10, n_customers).round(), 18, 92).astype(int)
    country = rng.choice(["France", "Germany", "Spain"], n_customers, p=[0.5, 0.25, 0.25])
    products = rng.choice([1, 2, 3, 4], n_customers, p=[0.5, 0.46, 0.03, 0.01])
    active = rng.binomial(1, 0.52, n_customers)
    has_balance = rng.random(n_customers) < 0.64
    balance = np.where(has_balance, rng.normal(120000, 30000, n_customers).clip(1000), 0.0)
    logit = (-1.6 + 0.07 * (age - 39) - 0.9 * active + 0.7 * (country == "Germany")
             + 1.8 * (products >= 3) - 0.5 * (products == 2))
    churn = rng.binomial(1, 1 / (1 + np.exp(-logit)))
    return pd.DataFrame({
        "customer_id": [f"DEMO{i:05d}" for i in range(n_customers)],
        "credit_score": np.clip(rng.normal(650, 96, n_customers).round(), 350, 850).astype(int),
        "country": country,
        "gender": rng.choice(["Female", "Male"], n_customers, p=[0.45, 0.55]),
        "age": age,
        "tenure": rng.integers(0, 11, n_customers),
        "balance": balance.round(2),
        "products_number": products,
        "credit_card": rng.binomial(1, 0.7, n_customers),
        "active_member": active,
        "estimated_salary": rng.uniform(1000, 200000, n_customers).round(2),
        "churn": churn,
    }).loc[:, list(RAW_COLUMNS)]
