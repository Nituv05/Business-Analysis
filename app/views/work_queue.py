"""Retention team: work this week's call list case by case and log what happened."""
from datetime import datetime

import httpx
import pandas as pd
import streamlit as st

from common import (INK, MUTED, api_error_text, app_bar, context, esc, html_block, payload,
                    play_card, predict, profile_card, score_card, suggested_play, trait_chips)

OUTCOMES = {
    "accepted": ("Accepted", ":material/check_circle:"),
    "declined": ("Declined", ":material/cancel:"),
    "no_answer": ("No answer", ":material/phone_missed:"),
    "not_suitable": ("Not suitable", ":material/block:"),
}


def _log(customer_id, outcome, order):
    """Record an outcome and move to the next open case (clears the table selection)."""
    st.session_state.outcomes[customer_id] = {
        "outcome": outcome, "logged_at": datetime.now().strftime("%H:%M:%S"),
        "note": st.session_state.get(f"note_{customer_id}", "")}
    remaining = [c for c in order if c not in st.session_state.outcomes]
    st.session_state.current_case = remaining[0] if remaining else customer_id
    st.session_state.table_version += 1
    st.toast(f"{customer_id}: {OUTCOMES[outcome][0]}", icon=OUTCOMES[outcome][1])


def _undo(customer_id):
    st.session_state.outcomes.pop(customer_id, None)


def _step(order, offset):
    current = st.session_state.current_case
    index = order.index(current) if current in order else 0
    st.session_state.current_case = order[(index + offset) % len(order)]
    st.session_state.table_version += 1


def render():
    ctx = context()
    app_bar("Today's work queue", "Who to call this week, what to offer, and what happened.", ctx)
    state = st.session_state
    state.setdefault("outcomes", {})
    state.setdefault("table_version", 0)
    portfolio = ctx.portfolio
    if "risk_score" not in portfolio:
        st.info("Precomputed scores not found: run the pipeline first.")
        return

    with st.popover("Queue settings", icon=":material/tune:"):
        capacity = st.slider("Calls the team can make this week", 25, 400, 150, 25)
        chosen = st.multiselect("Segments", list(ctx.segment_names), default=list(ctx.segment_names),
                                format_func=ctx.segment_names.get)
        countries = sorted(portfolio.country.unique())
        picked = st.multiselect("Countries", countries, default=countries)
    pool = portfolio.loc[portfolio.segment_id.isin(chosen) & portfolio.country.isin(picked)]
    flagged = pool.loc[pool.risk_score >= ctx.threshold]
    review = flagged.loc[flagged.ood].sort_values("risk_score", ascending=False)
    calls = flagged.loc[~flagged.ood].sort_values("risk_score", ascending=False).head(capacity)
    cases = pd.concat([calls.assign(lane="Call"), review.assign(lane="Manual review")])
    order = cases.customer_id.tolist()
    if not order:
        st.info("No customers above the threshold for this selection.")
        return

    logged = {c: o for c, o in state.outcomes.items() if c in set(order)}
    accepted = sum(o["outcome"] == "accepted" for o in logged.values())
    reached = sum(o["outcome"] in ("accepted", "declined") for o in logged.values())
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Cases this week", f"{len(order):,}", f"{len(review)} manual review",
              delta_color="off", delta_arrow="off", border=True)
    k2.metric("Worked", f"{len(logged):,}", f"{len(order) - len(logged):,} open",
              delta_color="off", delta_arrow="off", border=True)
    k3.metric("Reached", f"{reached:,}", f"{reached / max(len(logged), 1):.0%} of worked",
              delta_color="off", delta_arrow="off", border=True)
    k4.metric("Offers accepted", f"{accepted:,}", f"{accepted / max(reached, 1):.0%} of reached",
              delta_color="off", delta_arrow="off", border=True)
    k5.metric("Expected churner look-alikes", f"{calls.risk_score.sum():,.0f}",
              "sum of scores on the call list", delta_color="off", delta_arrow="off", border=True)
    st.progress(len(logged) / len(order), text=f"Week progress: {len(logged)} of {len(order)} cases")

    if state.get("current_case") not in order:
        state.current_case = next((c for c in order if c not in state.outcomes), order[0])

    left, right = st.columns([1.05, 1], gap="large")
    with left:
        hide_done = st.toggle("Hide worked cases", value=False)
        table = cases.assign(
            status=cases.customer_id.map(lambda c: "✓ " + OUTCOMES[state.outcomes[c]["outcome"]][0]
                                         if c in state.outcomes else "Open"),
            segment=cases.segment_id.map(ctx.segment_names),
            note=[("Unusual profile" if o else "Open service case" if u > 0 else "")
                  for o, u in zip(cases.ood, cases.unresolved_cases_6m)])
        if hide_done:
            table = table.loc[~table.customer_id.isin(state.outcomes)]
        columns = ["customer_id", "risk_score", "lane", "status", "segment", "country", "age",
                   "products_number", "note"]
        event = st.dataframe(
            table[columns], hide_index=True, height=760, on_select="rerun",
            selection_mode="single-row", key=f"queue_table_{state.table_version}",
            column_config={
                "customer_id": "Customer",
                "risk_score": st.column_config.ProgressColumn("Risk", min_value=0, max_value=1,
                                                              format="%.2f", width="small"),
                "lane": "Lane", "status": "Status", "segment": "Segment", "country": "Country",
                "age": st.column_config.NumberColumn("Age", width="small"),
                "products_number": st.column_config.NumberColumn("Prod.", width="small"),
                "note": "Flag"})
        rows = event.selection.rows if event else []
        if rows and table.customer_id.iloc[rows[0]] != state.get("last_pick"):
            state.current_case = state.last_pick = table.customer_id.iloc[rows[0]]
        st.caption("Click a row to open the case. Calls are ranked by risk; unusual profiles go "
                   "to manual review instead of the automatic list.")

    customer_id = state.current_case
    record = cases.set_index("customer_id").loc[customer_id]
    with right:
        nav_prev, title, nav_next = st.columns([1, 3, 1], vertical_alignment="center")
        nav_prev.button("Prev", icon=":material/chevron_left:", key="prev_case", on_click=_step,
                        args=(order, -1), width="stretch")
        nav_next.button("Next", icon=":material/chevron_right:", key="next_case", on_click=_step,
                        args=(order, 1), width="stretch")
        position = order.index(customer_id) + 1
        title.markdown(f"<div style='text-align:center'><b style='color:{INK};font-size:1.1rem'>"
                       f"Case {position} of {len(order)} · customer {esc(customer_id)}</b><br>"
                       f"<span style='color:{MUTED};font-size:.85rem'>{esc(record.lane)} lane"
                       f"</span></div>", unsafe_allow_html=True)
        frame = ctx.features.loc[ctx.features.customer_id == customer_id]
        source = "live score from the API"
        try:
            prediction = predict(ctx.url, payload(frame))["predictions"][0]
        except (httpx.HTTPError, KeyError, ValueError, IndexError) as error:
            st.warning(f"Live scoring unavailable, showing the score from the last batch run. "
                       f"{api_error_text(error)}")
            st.button("Retry live scoring", on_click=predict.clear, icon=":material/refresh:")
            prediction = {"risk_score": float(record.risk_score), "segment_id": record.segment_id,
                          "route": "manual_review" if record.ood else "retention_queue",
                          "at_risk": True, "ood": bool(record.ood),
                          "ood_reasons": reasons if isinstance(reasons := record.get("ood_reasons"),
                                                               list) else []}
            source = "last batch score"
        score_card(prediction, ctx, source)
        if prediction.get("ood") and prediction.get("ood_reasons"):
            st.error("**Outside the training data**: " + "; ".join(prediction["ood_reasons"][:3]))
        description = ""
        if prediction.get("segment_id") in set(ctx.profiles.segment_id):
            description = ctx.profiles.set_index("segment_id").loc[prediction["segment_id"],
                                                                   "description"]
        play_card(suggested_play(record, prediction, description))
        st.markdown("")
        tab_profile, tab_behaviour = st.tabs(["Profile", "Behaviour (6 months, simulated)"])
        with tab_profile:
            profile_card(record, "Customer profile", "Kaggle base fields")
            trait_chips(record, ctx)
        with tab_behaviour:
            tiles = [("App-active days", "app_active_days_6m"), ("Months with inflow", "inflow_months"),
                     ("Transactions", "transaction_count_6m"),
                     ("Failed payments", "failed_payments_6m"),
                     ("Open service cases", "unresolved_cases_6m"),
                     ("Digital share", "digital_transaction_share")]
            fields = "".join(f'<div class="field"><div class="k">{name}</div><div class="v">'
                             f'{float(record[key]):.2g}</div></div>' for name, key in tiles)
            html_block(f'<div class="card"><div class="grid3">{fields}</div></div>')

        st.markdown("**Log the call outcome**")
        done = state.outcomes.get(customer_id)
        if done:
            label, icon = OUTCOMES[done["outcome"]]
            st.success(f"Logged **{label}** at {done['logged_at']}"
                       + (f" · note: {done['note']}" if done.get("note") else ""), icon=icon)
            st.button("Undo", on_click=_undo, args=(customer_id,), icon=":material/undo:")
        else:
            st.text_input("Note (optional)", key=f"note_{customer_id}",
                          placeholder="e.g. wants a call back on Friday")
            for column, (key, (label, icon)) in zip(st.columns(4), OUTCOMES.items()):
                column.button(label, icon=icon, key=f"log_{key}", width="stretch",
                              type="primary" if key == "accepted" else "secondary",
                              on_click=_log, args=(customer_id, key, order))

    if state.outcomes:
        with st.expander(f"Outcome log ({len(state.outcomes)} calls) · feeds model monitoring",
                         icon=":material/fact_check:"):
            log = pd.DataFrame([{"customer_id": c, **o} for c, o in state.outcomes.items()])
            log["outcome"] = log.outcome.map(lambda o: OUTCOMES[o][0])
            st.dataframe(log, hide_index=True, width="stretch")
            st.download_button("Download outcome log (CSV)", log.to_csv(index=False),
                               file_name="retention_outcomes.csv", mime="text/csv",
                               icon=":material/download:")
            st.caption("In production these outcomes, and whether the customer left 60–90 days "
                       "later, are the labels monitoring needs to check recall and trigger a "
                       "retraining review. Here they live only in this browser session.")
