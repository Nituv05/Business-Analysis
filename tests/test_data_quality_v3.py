import json

import pandas as pd
import pytest

from churn_capstone.data import generate_demo_raw
from churn_capstone.data_quality_v3 import (
    ISSUES, TABLES, audit_latex, audit_markdown, clean_bank_tables, inject_quality_issues, main, profile_issues,
    run_quality_audit,
)
from churn_capstone.preprocessing import clean_kaggle_churn
from churn_capstone.synthetic_v3 import generate_bank_tables, validate_bank_tables


@pytest.fixture(scope="module")
def customers():
    frame, _labels, _audit = clean_kaggle_churn(generate_demo_raw(42, 300))
    return frame.drop(columns="source_type")


@pytest.fixture(scope="module")
def tables(customers):
    return generate_bank_tables(customers, seed=7)


def test_clean_generator_output_has_no_detectable_issues(customers, tables):
    counts = profile_issues(tables, set(customers.customer_id))
    assert all(value == 0 for table in counts.values() for value in table.values())


def test_injection_is_seeded_and_leaves_input_untouched(tables):
    before = {name: frame.copy() for name, frame in tables.items()}
    first, log_a = inject_quality_issues(tables, seed=1)
    second, log_b = inject_quality_issues(tables, seed=1)
    assert log_a == log_b
    for name in TABLES:
        pd.testing.assert_frame_equal(first[name], second[name])
        pd.testing.assert_frame_equal(tables[name], before[name])
    assert sum(sum(table.values()) for table in log_a.values()) > 0
    assert {issue for table in log_a.values() for issue in table} <= set(ISSUES)


def test_dirty_tables_fail_contract_validation(customers, tables):
    dirty, _log = inject_quality_issues(tables, seed=1)
    with pytest.raises(ValueError):
        validate_bank_tables(customers, dirty, 6)


def test_every_injected_issue_is_detected_and_removed(customers, tables):
    dirty, log = inject_quality_issues(tables, seed=3)
    ids = set(customers.customer_id)
    before = profile_issues(dirty, ids)
    clean, actions = clean_bank_tables(dirty, customers)
    after = profile_issues(clean, ids)
    for table, issues in log.items():
        for issue, count in issues.items():
            assert before[table][issue] == count, (table, issue)
    assert all(value == 0 for table in after.values() for value in table.values())
    assert actions["transaction_month"]["duplicates_dropped"] == log["transaction_month"]["duplicate_rows"]


def test_cleaning_restores_grain_and_exact_values_where_recoverable(customers, tables):
    dirty, _log = inject_quality_issues(tables, seed=5)
    clean, _actions = clean_bank_tables(dirty, customers)
    for name in TABLES:
        assert len(clean[name]) == len(tables[name]), name
    original = tables["transaction_month"].sort_values(["customer_id", "month_index", "transaction_type"])
    repaired = clean["transaction_month"].sort_values(["customer_id", "month_index", "transaction_type"])
    assert (original.transaction_count.to_numpy() == repaired.transaction_count.to_numpy()).all()
    assert set(repaired.channel) <= {"mobile", "atm"}
    assert "churn" not in clean["customer_snapshot"]


def test_audit_is_aggregate_only_and_json_safe(customers):
    audit, _dirty, _clean = run_quality_audit(customers, behavior_seed=7, injection_seed=11)
    text = json.dumps(audit)
    assert audit["row_counts_restored"] is True
    assert all(row["remaining_after"] == 0 for row in audit["issues"])
    assert not any(customer_id in text for customer_id in customers.customer_id.head(20))
    assert "| Table | Issue |" in audit_markdown(audit)
    latex = audit_latex(audit)
    assert "\\label{tab:quality-audit}" in latex and "customer\\_snapshot" in latex


def test_cli_writes_demo_audit(tmp_path):
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"seed": 42, "behavior_seed": 7}))
    main(["--config", str(config), "--demo", "--report-dir", str(tmp_path / "out")])
    assert json.loads((tmp_path / "out" / "v3_quality_audit_demo.json").read_text())["simulated"] is True
