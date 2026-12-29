"""Retention team: score a new customer or a whole file through the production API."""
import io
import json

import altair as alt
import httpx
import pandas as pd
import streamlit as st

from churn_capstone.contracts import BEHAVIOR_COLUMNS, CONTRACT_VERSION, FeatureRow, read_table
from common import (INK, ROUTE_FILL, ROUTES, api_error_text, app_bar, chart, context, payload,
                    play_card, predict, score_card, suggested_play)

INT_FIELDS = {name for name, field in FeatureRow.model_fields.items() if field.annotation is int}
BEHAVIOUR_LABELS = {
    "transaction_count_6m": "Transactions", "transaction_amount_6m": "Transaction amount",
    "digital_transaction_share": "Digital share", "cash_withdrawal_share": "Cash share",
    "app_active_days_6m": "App-active days", "app_sessions_6m": "App sessions",
    "failed_payments_6m": "Failed payments", "inflow_6m": "Inflow", "inflow_months": "Inflow months",
    "outflow_6m": "Outflow", "service_cases_6m": "Service cases",
    "unresolved_cases_6m": "Unresolved cases", "inflow_trend_ratio": "Inflow trend ratio",
    "unresolved_case_share": "Unresolved share"}


def _templates(ctx):
    """Starting points for the form, taken from held-out customers."""
    scored = ctx.portfolio.dropna(subset=["risk_score"]) if "risk_score" in ctx.portfolio \
        else ctx.portfolio.assign(risk_score=0.5)
    typical = scored.iloc[(scored.risk_score - scored.risk_score.median()).abs().argsort()[:1]]
    risky = scored.loc[~scored.ood].nlargest(1, "risk_score")
    unusual = typical.copy()
    unusual["balance"] = 4_500_000.0
    unusual["age"] = 97
    return {"Typical customer": typical, "High-risk profile": risky,
            "Unusual profile (outside training data)": unusual}


def _single(ctx):
    templates = _templates(ctx)
    choice = st.segmented_control("Start from", list(templates), default=list(templates)[0],
                                  key="template") or list(templates)[0]
    base = templates[choice].iloc[0]
    with st.form("new_customer"):
        st.markdown("**Profile**")
        c = st.columns(5)
        values = {
            "customer_id": c[0].text_input("Customer ID", "NEW-0001"),
            "country": c[1].selectbox("Country", ["France", "Germany", "Spain"],
                                      index=["France", "Germany", "Spain"].index(base.country)),
            "gender": c[2].selectbox("Gender", ["Female", "Male"],
                                     index=["Female", "Male"].index(base.gender)),
            "age": c[3].number_input("Age", 18, 100, int(base.age)),
            "tenure": c[4].number_input("Tenure (years)", 0, 10, int(base.tenure)),
        }
        c = st.columns(5)
        values |= {
            "credit_score": c[0].number_input("Credit score", 300, 850, int(base.credit_score)),
            "balance": c[1].number_input("Balance", 0.0, 1e9, float(base.balance), step=10_000.0,
                                       format="%.0f"),
            "estimated_salary": c[2].number_input("Estimated salary", 0.0, 1e9,
                                                  float(base.estimated_salary), step=1_000.0,
                                                  format="%.0f"),
            "products_number": c[3].selectbox("Products", [1, 2, 3, 4],
                                              index=int(base.products_number) - 1),
            "active_member": int(c[4].toggle("Active member", bool(base.active_member))),
        }
        values["credit_card"] = int(st.toggle("Has credit card", bool(base.credit_card)))
        with st.expander("Behaviour, last 6 months (prefilled from the template)"):
            cols = st.columns(4)
            for i, name in enumerate(BEHAVIOR_COLUMNS):
                current = base[name]
                if name in INT_FIELDS:
                    values[name] = cols[i % 4].number_input(BEHAVIOUR_LABELS.get(name, name), 0,
                                                            100_000, int(current), key=f"b_{name}")
                else:
                    values[name] = cols[i % 4].number_input(BEHAVIOUR_LABELS.get(name, name),
                                                            value=float(current), key=f"b_{name}")
        submitted = st.form_submit_button("Score customer", type="primary",
                                          icon=":material/bolt:")
    if not submitted and "single_result" not in st.session_state:
        st.caption("The form posts one record to `POST /predict`; the API validates it against "
                   f"data contract {CONTRACT_VERSION}, checks whether it is inside the training "
                   "data, then scores and routes it.")
        return
    if submitted:
        frame = pd.DataFrame([values])
        try:
            response = predict(ctx.url, payload(frame))
        except (httpx.HTTPError, ValueError) as error:
            st.session_state.pop("single_result", None)
            st.error(api_error_text(error))
            st.button("Retry", on_click=predict.clear, icon=":material/refresh:")
            return
        st.session_state.single_result = (values, response)
    values, response = st.session_state.single_result
    prediction = response["predictions"][0]
    left, right = st.columns([1, 1], gap="large")
    with left:
        score_card(prediction, ctx)
        if prediction["ood"]:
            st.error("**Outside the training data.** Tree models cannot extrapolate, so the score "
                     "is not used; the customer goes to manual review.\n\n- "
                     + "\n- ".join(prediction["ood_reasons"]))
    with right:
        play_card(suggested_play(pd.Series(values), prediction))
        with st.expander("API response (JSON)", icon=":material/data_object:"):
            st.json(response)
        with st.expander("Call the same API from code", icon=":material/terminal:"):
            body = {"contract_version": CONTRACT_VERSION, "customers": [values]}
            st.code(f"curl -X POST {ctx.url}/predict \\\n  -H 'Content-Type: application/json' "
                    f"\\\n  -d '{json.dumps(body)}'", language="bash", wrap_lines=True)


def _sample(ctx, rows=60):
    sample = ctx.features.sample(rows, random_state=7).reset_index(drop=True)
    sample.loc[:2, "balance"] = sample.loc[:2, "balance"].clip(lower=50_000) * 25
    return sample


def _batch(ctx):
    st.markdown("Upload a CSV with the 25 contract columns (one row per customer, up to 5,000 rows). "
                "The file is sent to the API in chunks of 1,000; nothing is stored.")
    a, b = st.columns([1, 1])
    a.download_button("Download a sample file (60 customers)", _sample(ctx).to_csv(index=False),
                      file_name="sample_customers.csv", mime="text/csv", icon=":material/download:")
    use_sample = b.toggle("Use the sample file instead of uploading", value=False)
    upload = st.file_uploader("Customer file", type="csv", label_visibility="collapsed")
    source = io.StringIO(_sample(ctx).to_csv(index=False)) if use_sample else upload
    if source is None:
        return
    try:
        frame = read_table(source, FeatureRow)
    except (ValueError, KeyError) as error:
        st.error(f"File rejected before scoring (data contract {CONTRACT_VERSION}): {error}")
        return
    if len(frame) > 5000:
        st.error(f"{len(frame):,} rows: the demo accepts at most 5,000.")
        return
    results, warnings = [], []
    with st.spinner(f"Scoring {len(frame):,} customers…"):
        try:
            for start in range(0, len(frame), 1000):
                response = predict(ctx.url, payload(frame.iloc[start:start + 1000]))
                results += response["predictions"]
                warnings += response.get("warnings", [])
        except (httpx.HTTPError, ValueError) as error:
            st.error(api_error_text(error))
            st.button("Retry", on_click=predict.clear, icon=":material/refresh:")
            return
    scored = frame.merge(pd.DataFrame(results), on="customer_id")
    for warning in dict.fromkeys(warnings):
        st.warning(warning)
    counts = scored.route.value_counts()
    m = st.columns(4)
    m[0].metric("Customers scored", f"{len(scored):,}",
                f"{-(-len(frame) // 1000)} API call{'s' if len(frame) > 1000 else ''}",
                delta_color="off", delta_arrow="off", border=True)
    m[1].metric("Retention queue", f"{counts.get('retention_queue', 0):,}",
                f"{counts.get('retention_queue', 0) / len(scored):.0%}", delta_color="off",
                delta_arrow="off", border=True)
    m[2].metric("Manual review", f"{counts.get('manual_review', 0):,}", "outside training data",
                delta_color="off", delta_arrow="off", border=True)
    m[3].metric("No action", f"{counts.get('no_action', 0):,}", "below the threshold",
                delta_color="off", delta_arrow="off", border=True)
    left, right = st.columns([2.4, 1], gap="large")
    with left:
        shown = scored.sort_values("risk_score", ascending=False).assign(
            route=lambda d: d.route.map(lambda r: ROUTES[r][0]),
            ood_reasons=lambda d: d.ood_reasons.map("; ".join))
        columns = ["customer_id", "risk_score", "route", "segment_name", "country", "age",
                   "products_number", "balance", "ood_reasons"]
        st.dataframe(shown[columns], hide_index=True, height=380, column_config={
            "customer_id": "Customer",
            "risk_score": st.column_config.ProgressColumn("Risk", min_value=0, max_value=1,
                                                          format="%.2f"),
            "route": "Route", "segment_name": "Segment", "country": "Country", "age": "Age",
            "products_number": "Products",
            "balance": st.column_config.NumberColumn("Balance", format="%,.0f"),
            "ood_reasons": "Why manual review"})
        st.download_button("Download scored file (CSV)", shown.to_csv(index=False),
                           file_name="scored_customers.csv", mime="text/csv",
                           icon=":material/download:", type="primary")
    with right:
        routes = counts.rename(index=lambda r: ROUTES[r][0]).reset_index()
        routes.columns = ["route", "customers"]
        bars = alt.Chart(routes).mark_bar(cornerRadiusEnd=4, height=26).encode(
            y=alt.Y("route:N", title=None, sort=list(ROUTE_FILL), axis=alt.Axis(labelColor=INK)),
            x=alt.X("customers:Q", title="Customers"),
            color=alt.Color("route:N", legend=None, scale=alt.Scale(
                domain=list(ROUTE_FILL), range=list(ROUTE_FILL.values()))),
            tooltip=["route:N", "customers:Q"])
        labels = bars.mark_text(align="left", dx=5, color=INK).encode(text="customers:Q",
                                                                      color=alt.value(INK))
        chart(alt.layer(bars, labels).properties(title="Where the file was routed"), height=170)


def render():
    ctx = context()
    app_bar("Score customers", "Run new customers through the production model API.", ctx)
    if not ctx.api_ok:
        st.warning("The API is not answering yet (Render's free tier sleeps when idle). "
                   "The first request wakes it; it can take about a minute.")
    one, many = st.tabs(["One customer", "Batch file"])
    with one:
        _single(ctx)
    with many:
        _batch(ctx)
