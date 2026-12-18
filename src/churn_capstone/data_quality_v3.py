"""Realistic data-quality issues for the v3 behaviour tables, and their cleaning.

The v3 generator (``synthetic_v3.generate_bank_tables``) emits perfectly clean
tables, and the Kaggle base needs no repair (0 nulls, 0 duplicates). That leaves
nothing to demonstrate about cleaning. This module simulates the defects a bank
data feed typically delivers, then cleans them with documented, *blind* rules:

* ``inject_quality_issues`` corrupts a copy of clean tables with a fixed seed and
  returns a ground-truth log of what it changed.
* ``clean_bank_tables`` repairs the dirty tables without reading that log. It
  only knows the customer list and the simulated window.
* ``profile_issues`` counts every issue type; it runs before and after cleaning.
* ``build_quality_audit`` compares the three, plus the feature snapshot of the
  original and the cleaned tables, so the report can show what was restored
  exactly and what was only repaired approximately.

All injected defects are simulated. They are an exercise in cleaning design, not
evidence about the quality of any real bank's data.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .synthetic_v3 import MONTHS, build_feature_snapshot, generate_bank_tables, validate_bank_tables

QUALITY_VERSION = "v3-quality-1"
TABLES = ("product_holding", "customer_snapshot", "transaction_month", "digital_month", "service_case")
KEYS = {
    "product_holding": ["customer_id"],
    "customer_snapshot": ["customer_id", "month_index"],
    "transaction_month": ["customer_id", "month_index", "transaction_type"],
    "digital_month": ["customer_id", "month_index"],
    "service_case": ["service_case_id"],
}
CHANNELS = {"mobile", "atm"}
TRANSACTION_TYPES = {"card_purchase", "cash_withdrawal", "bill_payment"}
CASE_CATEGORIES = {"payment_support", "digital_help", "account_query"}
UNIT_ERROR_FACTOR = 100.0
# A ticket (amount / count) this many times the type median is treated as a unit error.
UNIT_ERROR_RATIO = 20.0

# Share of each table's rows affected by each issue. Kept small, as in a real feed.
DEFAULT_RATES: dict[str, float] = {
    "duplicate_rows": 0.015,
    "customer_id_format": 0.01,
    "orphan_customer": 0.002,
    "out_of_window_month": 0.004,
    "category_format": 0.02,
    "missing_amount": 0.01,
    "negative_amount": 0.005,
    "unit_error": 0.003,
    "missing_inflow": 0.01,
    "app_days_out_of_range": 0.005,
    "missing_sessions": 0.01,
    "sessions_below_days": 0.005,
    "duplicate_case_id": 0.03,
    "resolved_before_opened": 0.03,
}

ISSUES: dict[str, dict[str, str]] = {
    "duplicate_rows": {
        "tables": "product_holding, customer_snapshot, transaction_month, digital_month",
        "story": "a batch re-delivered by the source system",
        "rule": "drop exact repeats of the table key, keep the first",
    },
    "customer_id_format": {
        "tables": "customer_snapshot, transaction_month, digital_month",
        "story": "IDs exported with padding spaces or read as floats (\"15634602.0\")",
        "rule": "strip spaces and a trailing \".0\" before any join",
    },
    "orphan_customer": {
        "tables": "transaction_month, digital_month",
        "story": "events for a customer absent from the profile table",
        "rule": "quarantine (drop) rows whose ID has no profile",
    },
    "out_of_window_month": {
        "tables": "transaction_month, digital_month",
        "story": "late-arriving rows for month 0 or month 7, outside the window",
        "rule": "drop rows outside month_index 1..6",
    },
    "category_format": {
        "tables": "transaction_month, service_case",
        "story": "inconsistent case in channel, type and case category (\"MOBILE\", \"Mobile \")",
        "rule": "lower-case, strip and snake_case, then check the allowed set",
    },
    "missing_amount": {
        "tables": "transaction_month",
        "story": "transaction_amount missing in the extract",
        "rule": "impute count x median ticket of that transaction type; 0 when count is 0",
    },
    "negative_amount": {
        "tables": "transaction_month",
        "story": "reversal feed stores debits with a minus sign",
        "rule": "take the absolute value",
    },
    "unit_error": {
        "tables": "transaction_month",
        "story": "amounts sent in cents instead of currency units",
        "rule": "divide by 100 when the ticket is over 20x the type median",
    },
    "missing_inflow": {
        "tables": "customer_snapshot",
        "story": "inbound_flow_amount missing for a customer-month",
        "rule": "impute the customer's median inflow in the other months",
    },
    "app_days_out_of_range": {
        "tables": "digital_month",
        "story": "app_active_days outside 0..31 from a logging fault",
        "rule": "set to missing, then impute the customer's median of valid months",
    },
    "missing_sessions": {
        "tables": "digital_month",
        "story": "app_sessions missing",
        "rule": "impute app_active_days + the customer's median extra sessions",
    },
    "sessions_below_days": {
        "tables": "digital_month",
        "story": "truncated session counter (sessions < active days)",
        "rule": "raise app_sessions to app_active_days",
    },
    "duplicate_case_id": {
        "tables": "service_case",
        "story": "a case exported twice by the CRM",
        "rule": "drop repeats of service_case_id, keep the first",
    },
    "resolved_before_opened": {
        "tables": "service_case",
        "story": "resolution month keyed before the opening month",
        "rule": "set resolved_month_index to opened_month_index",
    },
}


def _copy(tables: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    return {name: tables[name].copy().reset_index(drop=True) for name in TABLES}


def _take(pool: list[int], rate: float, n_rows: int) -> list[int]:
    """Remove and return a disjoint slice of row positions from ``pool``."""
    size = min(len(pool), int(round(rate * n_rows)))
    taken, pool[:] = pool[:size], pool[size:]
    return taken


def inject_quality_issues(
    tables: dict[str, pd.DataFrame], *, seed: int, rates: dict[str, float] | None = None
) -> tuple[dict[str, pd.DataFrame], dict[str, dict[str, int]]]:
    """Return corrupted copies of ``tables`` and a ground-truth log of injected issues.

    Each issue hits a disjoint set of original rows, so one row carries at most one
    defect and the log counts are exact.
    """
    rates = {**DEFAULT_RATES, **(rates or {})}
    rng = np.random.default_rng(seed)
    dirty = _copy(tables)
    log: dict[str, dict[str, int]] = {name: {} for name in TABLES}

    def record(table: str, issue: str, count: int) -> None:
        if count:
            log[table][issue] = log[table].get(issue, 0) + int(count)

    def pool_for(frame: pd.DataFrame) -> list[int]:
        return list(rng.permutation(len(frame)))

    def format_ids(frame: pd.DataFrame, rows: list[int]) -> None:
        ids = frame.customer_id.astype("object")
        for row in rows:
            value = str(ids.iat[row])
            ids.iat[row] = f"{value}.0" if value.isdigit() and rng.random() < 0.5 else f" {value} "
        frame["customer_id"] = ids

    # product_holding: duplicates only (one row per customer).
    frame = dirty["product_holding"]
    pool = pool_for(frame)
    rows = _take(pool, rates["duplicate_rows"], len(frame))
    dirty["product_holding"] = pd.concat([frame, frame.iloc[rows]], ignore_index=True)
    record("product_holding", "duplicate_rows", len(rows))

    # customer_snapshot: ID format, missing inflow, duplicates.
    frame = dirty["customer_snapshot"]
    pool = pool_for(frame)
    id_rows = _take(pool, rates["customer_id_format"], len(frame))
    null_rows = _take(pool, rates["missing_inflow"], len(frame))
    dup_rows = _take(pool, rates["duplicate_rows"], len(frame))
    format_ids(frame, id_rows)
    frame.loc[null_rows, "inbound_flow_amount"] = np.nan
    dirty["customer_snapshot"] = pd.concat([frame, frame.iloc[dup_rows]], ignore_index=True)
    record("customer_snapshot", "customer_id_format", len(id_rows))
    record("customer_snapshot", "missing_inflow", len(null_rows))
    record("customer_snapshot", "duplicate_rows", len(dup_rows))

    # transaction_month: the richest set of issues.
    frame = dirty["transaction_month"]
    n = len(frame)
    pool = pool_for(frame)
    id_rows = _take(pool, rates["customer_id_format"], n)
    fmt_rows = _take(pool, rates["category_format"], n)
    null_rows = _take(pool, rates["missing_amount"], n)
    neg_rows = _take(pool, rates["negative_amount"], n)
    positive = [row for row in pool if frame.transaction_amount.iat[row] > 0]
    unit_rows = _take(positive, rates["unit_error"], n)
    used = set(unit_rows)
    pool = [row for row in pool if row not in used]
    dup_rows = _take(pool, rates["duplicate_rows"], n)
    orphan_rows = _take(pool, rates["orphan_customer"], n)
    window_rows = _take(pool, rates["out_of_window_month"], n)
    format_ids(frame, id_rows)
    variants = (str.upper, str.title, lambda text: f"{text} ")
    columns = rng.choice(["channel", "transaction_type"], len(fmt_rows))
    styles = rng.integers(len(variants), size=len(fmt_rows))
    for column in ("channel", "transaction_type"):
        values = frame[column].to_numpy(dtype=object).copy()
        for row, chosen, style in zip(fmt_rows, columns, styles):
            if chosen == column:
                values[row] = variants[style](values[row])
        frame[column] = values
    frame["transaction_amount"] = frame.transaction_amount.astype(float)
    frame.loc[null_rows, "transaction_amount"] = np.nan
    frame.loc[neg_rows, "transaction_amount"] *= -1
    frame.loc[unit_rows, "transaction_amount"] *= UNIT_ERROR_FACTOR
    orphans = frame.iloc[orphan_rows].assign(customer_id=[f"ORPHAN{i:05d}" for i in range(len(orphan_rows))])
    late = frame.iloc[window_rows].assign(month_index=rng.choice([0, MONTHS + 1], len(window_rows)))
    dirty["transaction_month"] = pd.concat([frame, frame.iloc[dup_rows], orphans, late], ignore_index=True)
    # Negative zero-amount rows are not detectable; count only rows that really changed.
    record("transaction_month", "negative_amount", int((frame.loc[neg_rows, "transaction_amount"] < 0).sum()))
    for issue, rows in (("customer_id_format", id_rows), ("category_format", fmt_rows),
                        ("missing_amount", null_rows), ("unit_error", unit_rows),
                        ("duplicate_rows", dup_rows), ("orphan_customer", orphan_rows),
                        ("out_of_window_month", window_rows)):
        record("transaction_month", issue, len(rows))

    # digital_month: ranges, missing sessions, counter truncation, duplicates, orphans.
    frame = dirty["digital_month"]
    n = len(frame)
    pool = pool_for(frame)
    id_rows = _take(pool, rates["customer_id_format"], n)
    days_rows = _take(pool, rates["app_days_out_of_range"], n)
    null_rows = _take(pool, rates["missing_sessions"], n)
    active = [row for row in pool if frame.app_active_days.iat[row] > 0]
    trunc_rows = _take(active, rates["sessions_below_days"], n)
    used = set(trunc_rows)
    pool = [row for row in pool if row not in used]
    dup_rows = _take(pool, rates["duplicate_rows"], n)
    orphan_rows = _take(pool, rates["orphan_customer"], n)
    window_rows = _take(pool, rates["out_of_window_month"], n)
    format_ids(frame, id_rows)
    frame.loc[days_rows, "app_active_days"] = rng.choice([-1, 32, 45, 99], len(days_rows))
    frame["app_sessions"] = frame.app_sessions.astype(float)
    frame.loc[null_rows, "app_sessions"] = np.nan
    frame.loc[trunc_rows, "app_sessions"] = (frame.loc[trunc_rows, "app_active_days"] - 1).clip(lower=0)
    orphans = frame.iloc[orphan_rows].assign(customer_id=[f"ORPHAN{i:05d}" for i in range(len(orphan_rows))])
    late = frame.iloc[window_rows].assign(month_index=rng.choice([0, MONTHS + 1], len(window_rows)))
    dirty["digital_month"] = pd.concat([frame, frame.iloc[dup_rows], orphans, late], ignore_index=True)
    for issue, rows in (("customer_id_format", id_rows), ("app_days_out_of_range", days_rows),
                        ("missing_sessions", null_rows), ("sessions_below_days", trunc_rows),
                        ("duplicate_rows", dup_rows), ("orphan_customer", orphan_rows),
                        ("out_of_window_month", window_rows)):
        record("digital_month", issue, len(rows))

    # service_case: duplicate IDs, impossible timeline, category format.
    frame = dirty["service_case"]
    if not frame.empty:
        n = len(frame)
        pool = pool_for(frame)
        later = [row for row in pool if frame.opened_month_index.iat[row] > 1 and frame.resolved_month_index.iat[row] > 0]
        time_rows = _take(later, rates["resolved_before_opened"], n)
        used = set(time_rows)
        pool = [row for row in pool if row not in used]
        fmt_rows = _take(pool, rates["category_format"], n)
        dup_rows = _take(pool, rates["duplicate_case_id"], n)
        frame.loc[time_rows, "resolved_month_index"] = frame.loc[time_rows, "opened_month_index"] - 1
        frame.loc[fmt_rows, "category"] = frame.loc[fmt_rows, "category"].str.replace("_", " ").str.title()
        dirty["service_case"] = pd.concat([frame, frame.iloc[dup_rows]], ignore_index=True)
        record("service_case", "resolved_before_opened", len(time_rows))
        record("service_case", "category_format", len(fmt_rows))
        record("service_case", "duplicate_case_id", len(dup_rows))
    return dirty, log


def _normalise_ids(series: pd.Series) -> pd.Series:
    return series.astype("string").str.strip().str.replace(r"\.0$", "", regex=True)


def _normalise_category(series: pd.Series) -> pd.Series:
    return series.astype("string").str.strip().str.lower().str.replace(r"\s+", "_", regex=True)


def _id_format_mask(series: pd.Series) -> pd.Series:
    text = series.astype("string")
    return text.ne(_normalise_ids(text)).fillna(False)


def profile_issues(
    tables: dict[str, pd.DataFrame], customer_ids: set[str], *, months: int = MONTHS
) -> dict[str, dict[str, int]]:
    """Count detectable issues per table. Uses only the tables and their contracts."""
    counts: dict[str, dict[str, int]] = {name: {} for name in TABLES}
    window = range(1, months + 1)
    for name in TABLES:
        frame = tables[name]
        found = counts[name]
        if name != "service_case":
            ids = _normalise_ids(frame.customer_id)
            if name != "product_holding":
                found["customer_id_format"] = int(_id_format_mask(frame.customer_id).sum())
            normalised = frame.assign(customer_id=ids)
            for column in ("channel", "transaction_type"):
                if column in normalised:
                    normalised[column] = _normalise_category(normalised[column])
            if "month_index" in normalised:
                normalised = normalised.loc[normalised.month_index.isin(window)]
            found["duplicate_rows"] = int(normalised.duplicated(KEYS[name]).sum())
            if name in ("transaction_month", "digital_month"):
                found["orphan_customer"] = int((~ids.isin(customer_ids)).sum())
                found["out_of_window_month"] = int((~frame.month_index.isin(window)).sum())
        if name == "customer_snapshot":
            found["missing_inflow"] = int(frame.inbound_flow_amount.isna().sum())
        if name == "transaction_month":
            bad = frame.channel.ne(_normalise_category(frame.channel)) | frame.transaction_type.ne(
                _normalise_category(frame.transaction_type))
            found["category_format"] = int(bad.fillna(False).sum())
            amount = frame.transaction_amount
            found["missing_amount"] = int(amount.isna().sum())
            found["negative_amount"] = int((amount < 0).sum())
            found["unit_error"] = int(_unit_error_mask(frame).sum())
        if name == "digital_month":
            found["app_days_out_of_range"] = int((~frame.app_active_days.between(0, 31)).sum())
            found["missing_sessions"] = int(frame.app_sessions.isna().sum())
            valid_days = frame.app_active_days.between(0, 31)
            found["sessions_below_days"] = int((valid_days & (frame.app_sessions < frame.app_active_days)).sum())
        if name == "service_case" and not frame.empty:
            found["duplicate_case_id"] = int(frame.service_case_id.duplicated().sum())
            found["resolved_before_opened"] = int(
                (frame.resolved_month_index.ne(0) & (frame.resolved_month_index < frame.opened_month_index)).sum())
            found["category_format"] = int(frame.category.ne(_normalise_category(frame.category)).sum())
    return counts


def _type_median_ticket(frame: pd.DataFrame) -> pd.Series:
    """Median amount per transaction for each type, from usable rows only."""
    usable = frame.loc[frame.transaction_count.gt(0) & frame.transaction_amount.gt(0)]
    ticket = usable.transaction_amount.div(usable.transaction_count)
    return ticket.groupby(_normalise_category(usable.transaction_type)).median()


def _unit_error_mask(frame: pd.DataFrame) -> pd.Series:
    median = _type_median_ticket(frame)
    types = _normalise_category(frame.transaction_type)
    ticket = frame.transaction_amount.abs().div(frame.transaction_count.where(frame.transaction_count > 0))
    return ticket.gt(types.map(median).astype(float) * UNIT_ERROR_RATIO).fillna(False)


def _customer_median_fill(frame: pd.DataFrame, column: str) -> pd.Series:
    """Fill missing values with the customer's median of the other months, else the column median."""
    by_customer = frame.groupby("customer_id")[column].transform("median")
    return frame[column].fillna(by_customer).fillna(frame[column].median())


def clean_bank_tables(
    dirty: dict[str, pd.DataFrame], customers: pd.DataFrame, *, months: int = MONTHS
) -> tuple[dict[str, pd.DataFrame], dict[str, dict[str, int]]]:
    """Apply the documented cleaning rules. Return cleaned tables and actions taken.

    The function does not see the injection log. It fails if the cleaned tables do
    not satisfy ``validate_bank_tables``.
    """
    customer_ids = set(customers.customer_id.astype("string"))
    clean = _copy(dirty)
    actions: dict[str, dict[str, int]] = {name: {} for name in TABLES}
    window = range(1, months + 1)

    for name in TABLES:
        frame = clean[name].copy()
        done = actions[name]
        if name != "service_case":
            done["ids_normalised"] = int(_id_format_mask(frame.customer_id).sum())
            frame["customer_id"] = _normalise_ids(frame.customer_id)
        if name in ("transaction_month", "digital_month"):
            orphan = ~frame.customer_id.isin(customer_ids)
            out_of_window = ~frame.month_index.isin(window)
            done["orphan_rows_quarantined"] = int(orphan.sum())
            done["out_of_window_rows_dropped"] = int((out_of_window & ~orphan).sum())
            frame = frame.loc[~orphan & ~out_of_window].copy()
        if name == "transaction_month":
            for column in ("channel", "transaction_type"):
                done[f"{column}_normalised"] = int(frame[column].ne(_normalise_category(frame[column])).sum())
                frame[column] = _normalise_category(frame[column]).astype(object)
        if name == "service_case" and not frame.empty:
            done["category_normalised"] = int(frame.category.ne(_normalise_category(frame.category)).sum())
            frame["category"] = _normalise_category(frame.category).astype(object)
        before = len(frame)
        frame = frame.drop_duplicates(KEYS[name], keep="first").reset_index(drop=True)
        done["duplicates_dropped"] = before - len(frame)
        clean[name] = frame

    frame = clean["transaction_month"]
    negative = frame.transaction_amount < 0
    frame.loc[negative, "transaction_amount"] = frame.loc[negative, "transaction_amount"].abs()
    unit = _unit_error_mask(frame)
    frame.loc[unit, "transaction_amount"] = frame.loc[unit, "transaction_amount"] / UNIT_ERROR_FACTOR
    missing = frame.transaction_amount.isna()
    ticket = frame.transaction_type.map(_type_median_ticket(frame)).astype(float)
    frame.loc[missing, "transaction_amount"] = (frame.transaction_count * ticket).where(frame.transaction_count > 0, 0.0)[missing]
    frame["transaction_amount"] = frame.transaction_amount.round(2)
    actions["transaction_month"].update(
        negative_amounts_sign_fixed=int(negative.sum()), unit_errors_rescaled=int(unit.sum()),
        missing_amounts_imputed=int(missing.sum()))

    frame = clean["customer_snapshot"]
    missing = frame.inbound_flow_amount.isna()
    frame["inbound_flow_amount"] = _customer_median_fill(frame, "inbound_flow_amount").round(2)
    actions["customer_snapshot"]["missing_inflows_imputed"] = int(missing.sum())

    frame = clean["digital_month"]
    out_of_range = ~frame.app_active_days.between(0, 31)
    frame["app_active_days"] = frame.app_active_days.where(~out_of_range)
    frame["app_active_days"] = _customer_median_fill(frame, "app_active_days").round().astype("int64")
    missing = frame.app_sessions.isna()
    extra = (frame.app_sessions - frame.app_active_days).clip(lower=0)
    extra = extra.groupby(frame.customer_id).transform("median").fillna(extra.median())
    frame["app_sessions"] = frame.app_sessions.fillna(frame.app_active_days + extra.round())
    truncated = frame.app_sessions < frame.app_active_days
    frame["app_sessions"] = frame.app_sessions.where(~truncated, frame.app_active_days).astype("int64")
    actions["digital_month"].update(
        app_days_out_of_range_imputed=int(out_of_range.sum()), missing_sessions_imputed=int(missing.sum()),
        sessions_raised_to_active_days=int((truncated & ~missing).sum()))

    frame = clean["service_case"]
    if not frame.empty:
        bad = frame.resolved_month_index.ne(0) & (frame.resolved_month_index < frame.opened_month_index)
        frame.loc[bad, "resolved_month_index"] = frame.loc[bad, "opened_month_index"]
        actions["service_case"]["timelines_repaired"] = int(bad.sum())

    for name in TABLES:
        actions[name] = {key: value for key, value in actions[name].items() if value}
        if "month_index" in clean[name]:
            clean[name] = clean[name].sort_values(KEYS[name], kind="stable").reset_index(drop=True)
    ordered = customers.assign(customer_id=customers.customer_id.astype("string"))
    validate_bank_tables(ordered, clean, months)
    return clean, actions


def build_quality_audit(
    original: dict[str, pd.DataFrame],
    dirty: dict[str, pd.DataFrame],
    clean: dict[str, pd.DataFrame],
    injected: dict[str, dict[str, int]],
    actions: dict[str, dict[str, int]],
    customers: pd.DataFrame,
    *,
    seed: int,
) -> dict[str, Any]:
    """Aggregate-only before/after audit. Contains no customer-level values."""
    ids = set(customers.customer_id.astype("string"))
    before, after = profile_issues(dirty, ids), profile_issues(clean, ids)
    issue_rows = []
    for table in TABLES:
        for issue in sorted(set(injected[table]) | {key for key, value in before[table].items() if value}):
            issue_rows.append({
                "table": table, "issue": issue, "injected": injected[table].get(issue, 0),
                "detected_before": before[table].get(issue, 0), "remaining_after": after[table].get(issue, 0),
                "rule": ISSUES[issue]["rule"],
            })
    reference = build_feature_snapshot(original).set_index("customer_id").sort_index()
    repaired = build_feature_snapshot(clean).set_index("customer_id").sort_index()
    difference = (repaired - reference).abs()
    tolerance = 0.01
    columns = {
        column: {
            "customers_changed": int((difference[column] > tolerance).sum()),
            "max_abs_difference": round(float(difference[column].max()), 4),
        }
        for column in reference.columns
    }
    return {
        "quality_version": QUALITY_VERSION,
        "injection_seed": seed,
        "simulated": True,
        "note": "Injected defects are simulated for a cleaning exercise; they are not observed data-quality findings.",
        "customers": len(ids),
        "rows": {table: {"original": len(original[table]), "dirty": len(dirty[table]), "clean": len(clean[table])}
                 for table in TABLES},
        "row_counts_restored": all(len(original[t]) == len(clean[t]) for t in TABLES),
        "issues": issue_rows,
        "actions": actions,
        "feature_snapshot_vs_original": {
            "customers_identical": int((difference.max(axis=1) <= tolerance).sum()),
            "customers_compared": len(reference),
            "tolerance": tolerance,
            "columns": columns,
        },
    }


def audit_markdown(audit: dict[str, Any]) -> str:
    """Before/after table ready for the report and slides."""
    lines = [
        f"# V3 behaviour data-quality audit ({audit['quality_version']}, seed {audit['injection_seed']})",
        "",
        audit["note"],
        "",
        "| Table | Issue | Injected | Detected before | Remaining after | Cleaning rule |",
        "| --- | --- | ---: | ---: | ---: | --- |",
    ]
    lines += [f"| {row['table']} | {row['issue']} | {row['injected']:,} | {row['detected_before']:,} | "
              f"{row['remaining_after']:,} | {row['rule']} |" for row in audit["issues"]]
    lines += ["", "| Table | Original rows | Dirty rows | Clean rows |", "| --- | ---: | ---: | ---: |"]
    lines += [f"| {table} | {row['original']:,} | {row['dirty']:,} | {row['clean']:,} |"
              for table, row in audit["rows"].items()]
    snapshot = audit["feature_snapshot_vs_original"]
    lines += ["", f"Feature snapshot after cleaning: {snapshot['customers_identical']:,} of "
              f"{snapshot['customers_compared']:,} customers identical to the uncorrupted data "
              f"(tolerance {snapshot['tolerance']}).", "",
              "| Feature | Customers changed | Max abs difference |", "| --- | ---: | ---: |"]
    lines += [f"| {column} | {row['customers_changed']:,} | {row['max_abs_difference']} |"
              for column, row in snapshot["columns"].items()]
    return "\n".join(lines) + "\n"


def _tex(text: str) -> str:
    return text.replace("\\", "/").replace("_", "\\_").replace("%", "\\%").replace("&", "\\&").replace("\"", "''")


def audit_latex(audit: dict[str, Any]) -> str:
    """Before/after table for ``reports/final/main.tex`` (``\\input{data_quality_table}``)."""
    snapshot = audit["feature_snapshot_vs_original"]
    rows = "\n".join(
        f"\\texttt{{{_tex(row['table'])}}} & \\texttt{{{_tex(row['issue'])}}} & {row['injected']:,} & "
        f"{row['detected_before']:,} & {row['remaining_after']:,} & {_tex(row['rule'])}\\\\"
        for row in audit["issues"])
    sizes = "; ".join(f"\\texttt{{{_tex(table)}}} {row['dirty']:,}$\\to${row['clean']:,}"
                      for table, row in audit["rows"].items())
    return (
        "% Generated by `python -m churn_capstone.data_quality_v3`. Do not edit by hand.\n"
        "\\begin{longtable}{P{0.16\\textwidth}P{0.20\\textwidth}rrrP{0.30\\textwidth}}\n"
        f"\\caption{{Simulated data-quality defects and cleaning result, seed {audit['injection_seed']} "
        "[\\synthetic].}\\label{tab:quality-audit}\\\\\n"
        "\\toprule\n\\textbf{Table} & \\textbf{Issue} & \\textbf{Injected} & \\textbf{Before} & "
        "\\textbf{After} & \\textbf{Cleaning rule}\\\\\n\\midrule\n\\endfirsthead\n"
        "\\toprule\n\\textbf{Table} & \\textbf{Issue} & \\textbf{Injected} & \\textbf{Before} & "
        "\\textbf{After} & \\textbf{Cleaning rule}\\\\\n\\midrule\n\\endhead\n"
        f"{rows}\n\\bottomrule\n\\end{{longtable}}\n\n"
        f"Row counts, dirty$\\to$clean: {sizes}. Every table returns to its original row count. "
        f"After cleaning, {snapshot['customers_identical']:,} of {snapshot['customers_compared']:,} customers "
        f"have a feature snapshot identical to the uncorrupted data (tolerance {snapshot['tolerance']}); "
        "the rest differ only through the approximate imputations.\n"
    )


def run_quality_audit(customers: pd.DataFrame, *, behavior_seed: int, injection_seed: int) -> tuple[dict, dict, dict]:
    """Generate clean v3 tables, corrupt, clean and audit. Returns (audit, dirty, clean)."""
    original = generate_bank_tables(customers, seed=behavior_seed)
    dirty, injected = inject_quality_issues(original, seed=injection_seed)
    clean, actions = clean_bank_tables(dirty, customers)
    audit = build_quality_audit(original, dirty, clean, injected, actions, customers, seed=injection_seed)
    return audit, dirty, clean


def main(argv: list[str] | None = None) -> None:
    from .data import generate_demo_raw
    from .preprocessing import clean_kaggle_churn

    parser = argparse.ArgumentParser(description="Inject, clean and audit v3 behaviour data-quality issues")
    parser.add_argument("--config", default="configs/project.json")
    parser.add_argument("--demo", action="store_true", help="use the fictional demo fixture instead of the Kaggle file")
    parser.add_argument("--injection-seed", type=int, default=20261219)
    parser.add_argument("--report-dir", default="reports/data_quality")
    parser.add_argument("--latex", default=None, help="optional path for the report table, e.g. reports/final/data_quality_table.tex")
    parser.add_argument("--tables-dir", default=None, help="optional, gitignored folder for dirty/clean CSVs")
    args = parser.parse_args(argv)
    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    raw = generate_demo_raw(config.get("seed", 42)) if args.demo else pd.read_csv(config["raw_path"])
    customers, _labels, _audit = clean_kaggle_churn(raw)
    customers = customers.drop(columns="source_type", errors="ignore")
    audit, dirty, clean = run_quality_audit(customers, behavior_seed=config["behavior_seed"],
                                            injection_seed=args.injection_seed)
    suffix = "_demo" if args.demo else ""
    report_dir = Path(args.report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / f"v3_quality_audit{suffix}.json").write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    (report_dir / f"v3_quality_audit{suffix}.md").write_text(audit_markdown(audit), encoding="utf-8")
    if args.latex:
        Path(args.latex).write_text(audit_latex(audit), encoding="utf-8")
    if args.tables_dir:
        for stage, tables in (("dirty", dirty), ("clean", clean)):
            folder = Path(args.tables_dir) / stage
            folder.mkdir(parents=True, exist_ok=True)
            for name, frame in tables.items():
                frame.to_csv(folder / f"{name}.csv", index=False)
    print(audit_markdown(audit))


if __name__ == "__main__":
    main()
