"""Model operations: the full monitoring history with drift detail and Evidently reports."""
import altair as alt
import pandas as pd
import streamlit as st

from common import (ACCENT, BRAND, CRITICAL, GOOD, INK, NEUTRAL, ROUTE_FILL, ROUTES, WARN, app_bar,
                    chart, context, esc, html_block, label_batch, pct)


def render():
    ctx = context()
    app_bar("Monitoring reports", "Every scored batch: validation, OOD, drift and performance.",
            ctx)
    history = ctx.history
    if not history:
        st.info("No monitoring run yet. Run `churn monitor`.")
        return
    reference, policy = history.get("reference", {}), history.get("policy", {})
    st.caption(f"Each batch is validated, checked for unusual customers, scored and compared with "
               f"the training reference ({pct(reference.get('flagged_share'))} flagged, "
               f"{pct(reference.get('churn_rate'))} churn). Batches are simulated arrivals of "
               "held-out customers.")
    cards = []
    for batch in history["batches"]:
        alerts = batch.get("alerts", [])
        if batch["status"] != "scored":
            icon, tone, state = "✕", CRITICAL, "Rejected"
        elif alerts:
            icon, tone, state = "!", WARN, f"{len(alerts)} alert{'s' if len(alerts) > 1 else ''}"
        else:
            icon, tone, state = "✓", GOOD, "Healthy"
        stats = (f"{batch.get('rows') or 0:,} rows · {pct(batch.get('flagged_share'), 0)} flagged · "
                 f"{pct(batch.get('ood_share'))} OOD" if batch["status"] == "scored"
                 else f"{batch.get('rows') or 0:,} rows")
        chips = "".join(f'<span class="chip up">{esc(a.replace("_", " "))}</span>' for a in alerts)
        cards.append(f"""<div class="batch"><span class="pill" style="color:{tone};
background:{tone}14">{icon} {state}</span><div class="name">{label_batch(batch['batch_id'])}</div>
<div class="stats">{stats}</div>{chips}<div class="action">{esc(batch.get('action') or '')}</div></div>""")
    html_block('<div class="batches">' + "".join(cards) + "</div>")
    scored = [b for b in history["batches"] if b["status"] == "scored"]
    if not scored:
        return
    frame = pd.DataFrame([{"batch": label_batch(b["batch_id"]), "flagged": b.get("flagged_share"),
                           "ood": b.get("ood_share"), **(b.get("routes") or {})} for b in scored])
    order = frame.batch.tolist()
    st.markdown("")
    f_col, o_col, r_col = st.columns(3, gap="large")
    with f_col:
        tol, ref = policy.get("flagged_share_tolerance", .1), reference.get("flagged_share", 0)
        bars = alt.Chart(frame).mark_bar(cornerRadiusEnd=4, height=18).encode(
            y=alt.Y("batch:N", sort=order, title=None, axis=alt.Axis(labelColor=INK)),
            x=alt.X("flagged:Q", title=None, axis=alt.Axis(format="%")),
            color=alt.condition(f"abs(datum.flagged - {ref}) > {tol}", alt.value(ACCENT),
                                alt.value(BRAND)),
            tooltip=[alt.Tooltip("batch:N"), alt.Tooltip("flagged:Q", format=".1%")])
        rule = alt.Chart(pd.DataFrame({"x": [ref]})).mark_rule(color=INK, strokeDash=[4, 3]).encode(x="x:Q")
        chart(alt.layer(bars, rule).properties(title="Prediction shift: share flagged"), height=190)
        st.caption(f"Dashed: reference {pct(ref)}; orange = beyond ±{tol:.0%}.")
    with o_col:
        limit = policy.get("ood_share_alert", .05)
        bars = alt.Chart(frame).mark_bar(cornerRadiusEnd=4, height=18).encode(
            y=alt.Y("batch:N", sort=order, title=None, axis=alt.Axis(labelColor=INK)),
            x=alt.X("ood:Q", title=None, axis=alt.Axis(format="%")),
            color=alt.condition(f"datum.ood >= {limit}", alt.value(CRITICAL), alt.value(BRAND)),
            tooltip=[alt.Tooltip("batch:N"), alt.Tooltip("ood:Q", format=".1%")])
        rule = alt.Chart(pd.DataFrame({"x": [limit]})).mark_rule(color=INK, strokeDash=[4, 3]).encode(x="x:Q")
        chart(alt.layer(bars, rule).properties(title="Out-of-distribution share"), height=190)
        st.caption(f"Dashed: alert at {limit:.0%} of a batch.")
    with r_col:
        route_cols = [c for c in ROUTES if c in frame]
        routes = frame.melt(id_vars="batch", value_vars=route_cols, var_name="route",
                            value_name="customers").fillna(0)
        routes["route"] = routes.route.map(lambda r: ROUTES[r][0])
        bars = alt.Chart(routes).mark_bar(height=18, stroke="#fff", strokeWidth=2).encode(
            y=alt.Y("batch:N", sort=order, title=None, axis=alt.Axis(labelColor=INK)),
            x=alt.X("customers:Q", stack="normalize", title=None, axis=alt.Axis(format="%")),
            color=alt.Color("route:N", title=None, legend=alt.Legend(orient="bottom", columns=3),
                            scale=alt.Scale(domain=list(ROUTE_FILL), range=list(ROUTE_FILL.values()))),
            tooltip=[alt.Tooltip("batch:N"), alt.Tooltip("route:N"), alt.Tooltip("customers:Q")])
        chart(bars.properties(title="Where customers were routed"), height=190)

    p_col, e_col = st.columns([2, 1], gap="large")
    with p_col:
        name = st.selectbox("Feature drift (PSI) for batch", [b["batch_id"] for b in scored],
                            format_func=label_batch, index=min(1, len(scored) - 1))
        batch = next(b for b in scored if b["batch_id"] == name)
        psi = pd.DataFrame({"feature": list(batch["drift"]["psi"]),
                            "psi": list(batch["drift"]["psi"].values())}).nlargest(12, "psi")
        limit = policy.get("psi_threshold", .2)
        bars = alt.Chart(psi).mark_bar(cornerRadiusEnd=3, height=14).encode(
            y=alt.Y("feature:N", sort="-x", title=None, axis=alt.Axis(labelColor=INK)),
            x=alt.X("psi:Q", title="Population stability index"),
            color=alt.condition(f"datum.psi >= {limit}", alt.value(ACCENT), alt.value(NEUTRAL)),
            tooltip=[alt.Tooltip("feature:N"), alt.Tooltip("psi:Q", format=".3f")])
        rule = alt.Chart(pd.DataFrame({"x": [limit]})).mark_rule(color=INK, strokeDash=[4, 3]).encode(x="x:Q")
        chart(alt.layer(bars, rule), height=24 * len(psi) + 20)
        st.caption(f"Twelve largest PSI values; dashed line = alert at {limit}.")
    with e_col:
        perf = (batch.get("performance") or {}).get("metrics") or {}
        st.metric("Rows", f"{batch.get('rows', 0):,}", border=True)
        st.metric("Drifted features", len(batch.get("drift", {}).get("drifted_features", [])),
                  border=True)
        if perf:
            st.metric("ROC-AUC / recall", f"{perf['roc_auc']:.2f} / {perf['recall']:.2f}", border=True)
        report = ctx.directory / "monitoring" / batch.get("evidently_report", "missing")
        if report.exists():
            st.download_button("Evidently drift report (HTML)", report.read_bytes(),
                               file_name=report.name, mime="text/html", icon=":material/download:")
