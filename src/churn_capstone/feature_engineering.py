"""Derived profile features (owner: ML Classification).

Each derived column is a fixed formula of one customer's own profile fields,
so the step learns nothing from data (no fit state, no leakage across splits)
and the API contract is unchanged: callers send the 10 profile fields and the
model pipeline derives the rest. The formulas encode ideas from the EDA that a
linear model cannot discover on its own (a non-linear age effect, the
single-product/inactive interaction, a zero balance as its own state).
"""
import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin

DERIVED_COLUMNS = (
    "log_balance_to_salary",       # balance relative to declared income
    "zero_balance",                # empty account (a mass of 36% of customers)
    "single_product",              # one product only
    "many_products",               # three or four products
    "inactive_single_product",     # one product and not an active member
    "tenure_share_of_adult_life",  # tenure / (age - 17): loyalty relative to age
    "age_squared",                 # ((age - 40) / 10)^2: lets a linear model bend
)


class ProfileDeriver(BaseEstimator, TransformerMixin):
    """Stateless transformer: returns the input frame plus DERIVED_COLUMNS."""

    def fit(self, X, y=None):
        return self

    def transform(self, X):
        frame = pd.DataFrame(X).copy()
        frame["log_balance_to_salary"] = np.log1p(frame.balance / (frame.estimated_salary + 1.0))
        frame["zero_balance"] = frame.balance.eq(0).astype(int)
        frame["single_product"] = frame.products_number.eq(1).astype(int)
        frame["many_products"] = frame.products_number.ge(3).astype(int)
        frame["inactive_single_product"] = (frame.products_number.eq(1)
                                            & frame.active_member.eq(0)).astype(int)
        frame["tenure_share_of_adult_life"] = frame.tenure / (frame.age - 17).clip(lower=1)
        frame["age_squared"] = ((frame.age - 40) / 10) ** 2
        return frame
