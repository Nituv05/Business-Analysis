"""Bank-staff retention workbench. Run from repository root: streamlit run app/streamlit_app.py."""
import json
import os
from pathlib import Path

import httpx
import pandas as pd
import streamlit as st

from churn_capstone.contracts import CONTRACT_VERSION, FeatureRow, SegmentProfile, read_table

st.set_page_config(page_title="Customer retention workbench", layout="wide")
base_url = os.getenv("CHURN_API_URL", "http://127.0.0.1:8000").rstrip("/")
directory = Path(os.getenv("CHURN_ARTIFACT_DIR", "artifacts/project"))


@st.cache_data
def load_tables(path: str):
    root = Path(path)
    lookup = root / "lookup_features.csv"
    features = read_table(lookup if lookup.exists() else root / "features.csv", FeatureRow)
    profiles = read_table(root / "segment_profiles.csv", SegmentProfile)
    return features, profiles


def read_json(name):
    try:
        return json.loads((directory / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def read_csv(name):
    try:
        return pd.read_csv(directory / name)
    except OSError:
        return None


@st.cache_data(ttl=60)
def api_health(url):
    try:
        response = httpx.get(f"{url}/health", timeout=60)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPError as error:
        return {"status": f"unreachable: {error}"}


try:
    features, profiles = load_tables(str(directory))
except (OSError, ValueError) as error:
    st.error(f"Artifacts unavailable in {directory}. Run `churn run` or `churn demo` first. {error}")
    st.stop()

health = api_health(base_url)
mode = health.get("mode", "unknown")
st.title("Customer retention workbench")
st.caption("Churn risk from a static historical label and behaviour segments from a synthetic "
           "six-month extension. Scores rank customers for review; they are not next-quarter "
           "probabilities and do not measure treatment effects.")
if mode == "demo":
    st.warning("Demo mode: fictional data and fixture models.")
with st.sidebar:
    st.subheader("Service status")
    st.write(f"API: `{health.get('status')}`")
    if health.get("model_versions"):
        st.write("Mode:", mode)
        st.json(health["model_versions"])
        st.write("Decision threshold:", health.get("threshold"))
    st.caption(f"API URL: {base_url}")

ROUTES = {"retention_queue": "Retention queue", "manual_review": "Manual review",
          "no_action": "No action"}

lookup_tab, portfolio_tab, model_tab, monitor_tab = st.tabs(
    ["Customer lookup", "Segments & portfolio", "Model", "Monitoring"])

with lookup_tab:
    selected_id = st.selectbox("Customer ID", features.customer_id.tolist())
    selected = features.loc[features.customer_id == selected_id]
    left, right = st.columns(2)
    record = selected.iloc[0]
    left.markdown("**Profile (Kaggle base)**")
    left.dataframe(record[["credit_score", "country", "gender", "age", "tenure", "balance",
                           "products_number", "credit_card", "active_member",
                           "estimated_salary"]].astype(str), width="stretch")
    right.markdown("**Behaviour, last 6 months (synthetic)**")
    right.dataframe(record[["transaction_count_6m", "transaction_amount_6m",
                            "app_active_days_6m", "inflow_months", "failed_payments_6m",
                            "service_cases_6m", "unresolved_cases_6m"]].astype(str),
                    width="stretch")
    with st.expander("What-if: edit the profile (try values outside the training data)"):
        e1, e2, e3, e4 = st.columns(4)
        edited = {
            "balance": e1.number_input("Balance", 0.0, 1e9, float(record.balance), step=10000.0),
            "age": e2.number_input("Age", 18, 100, int(record.age)),
            "credit_score": e3.number_input("Credit score", 300, 850, int(record.credit_score)),
            "estimated_salary": e4.number_input("Estimated salary", 0.0, 1e9,
                                                float(record.estimated_salary), step=1000.0),
        }
        score_edited = st.button("Score edited customer")
    score_original = st.button("Score customer", type="primary")
    if score_original or score_edited:
        row = selected.copy()
        if score_edited:
            for column, value in edited.items():
                row[column] = value
        try:
            payload = row.astype(object).to_dict("records")
            response = httpx.post(f"{base_url}/predict", timeout=60, json={
                "contract_version": CONTRACT_VERSION, "customers": payload})
            response.raise_for_status()
            prediction = response.json()["predictions"][0]
        except (httpx.HTTPError, KeyError, ValueError, IndexError) as error:
            st.error(f"Scoring unavailable. Check API health and artifact versions. {error}")
        else:
            a, b, c = st.columns(3)
            a.metric("Churn risk score", f"{prediction['risk_score']:.3f}")
            b.metric("Route", ROUTES.get(prediction.get("route"), "At risk" if prediction["at_risk"]
                                         else "Not flagged"))
            c.metric("Segment", prediction["segment_name"])
            profile = profiles.set_index("segment_id").loc[prediction["segment_id"]]
            st.info(profile.description)
            if prediction.get("ood"):
                st.error("Outside the training data: the score is not reliable, so this customer "
                         "goes to manual review, not the automatic queue.\n\n- "
                         + "\n- ".join(prediction["ood_reasons"]))
            elif record.unresolved_cases_6m > 0:
                st.warning("Open service issue: resolve it before any retention offer.")
            elif prediction["at_risk"]:
                st.success("Eligible for the segment's retention experiment "
                           "(check consent and contact cap first).")

with portfolio_tab:
    st.subheader("Segment profiles")
    st.dataframe(profiles, hide_index=True, width="stretch")
    summary = read_csv("segment_summary.csv")
    if summary is not None:
        st.subheader("Static churn by segment (training customers)")
        st.caption("Descriptive cross-tab joined after clustering; denominators shown.")
        st.dataframe(summary[["segment_id", "customers", "churned", "churn_rate"]],
                     hide_index=True, width="stretch")
        st.bar_chart(summary.set_index("segment_id").churn_rate)
    predictions = read_csv("predictions.csv")
    if predictions is not None:
        st.subheader("Risk score distribution (all customers)")
        bins = pd.cut(predictions.risk_score, [0, .2, .4, .6, .8, 1.0], include_lowest=True)
        st.bar_chart(bins.value_counts().sort_index().rename(index=str))

with model_tab:
    metrics = read_json("classifier_metrics.json")
    if metrics:
        st.write("Model version:", metrics["model_version"])
        m = metrics["metrics"]
        cols = st.columns(5)
        for col, key in zip(cols, ["roc_auc", "pr_auc", "precision", "recall", "f1"]):
            col.metric(key.upper().replace("_", "-"), f"{m[key]:.3f}")
        st.write("Confusion matrix (validation, threshold "
                 f"{m['threshold']:.2f})")
        st.dataframe(pd.DataFrame([[m["tn"], m["fp"]], [m["fn"], m["tp"]]],
                                  index=["actual 0", "actual 1"],
                                  columns=["predicted 0", "predicted 1"]))
        st.caption(metrics["note"])
    else:
        st.info("Classifier metrics not found.")

with monitor_tab:
    history = read_json("monitoring/monitoring_history.json")
    if not history:
        st.info("No monitoring run yet. Run `churn monitor`.")
    else:
        rows = []
        for batch in history["batches"]:
            perf = (batch.get("performance") or {}).get("metrics") or {}
            rows.append({
                "batch": batch["batch_id"], "status": batch["status"], "rows": batch.get("rows"),
                "drifted features": len(batch.get("drift", {}).get("drifted_features", [])),
                "OOD share": batch.get("ood_share"), "flagged share": batch.get("flagged_share"),
                "ROC-AUC": perf.get("roc_auc"), "recall": perf.get("recall"),
                "alerts": ", ".join(batch.get("alerts", [])), "action": batch.get("action"),
            })
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption("Batch labels are simulated arrivals of static source labels, used to "
                   "demonstrate the performance path; they are not live outcomes.")
        st.write("Retraining policy", history["policy"])
        scored = [b for b in history["batches"] if b["status"] == "scored"]
        if scored:
            name = st.selectbox("Batch PSI detail", [b["batch_id"] for b in scored])
            batch = next(b for b in scored if b["batch_id"] == name)
            psi = pd.Series(batch["drift"]["psi"], name="PSI").sort_values(ascending=False)
            st.bar_chart(psi)
            report = directory / "monitoring" / batch.get("evidently_report", "missing")
            if report.exists():
                st.download_button("Download Evidently drift report (HTML)",
                                   report.read_bytes(), file_name=report.name, mime="text/html")
