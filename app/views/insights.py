"""Retention team: where churn concentrates, how much capacity buys, and the two segments."""
import altair as alt
import streamlit as st

from common import (INK, SEGMENT_COLORS, app_bar, chart, context, driver_chart, esc, gains_chart,
                    pct)


def render():
    ctx = context()
    app_bar("Portfolio insights", "Plan the campaign: who churns, how many calls, which segment.",
            ctx)
    eda, card = ctx.eda, ctx.card or {}
    gains = card.get("gains_test")
    planner, drivers = st.columns([1.15, 1], gap="large")
    with planner:
        st.markdown("#### Contact capacity planner")
        if gains:
            share = st.slider("Share of customers the team can contact", 5, 50, 10, 5,
                              format="%d%%")
            reached = gains[share - 1]["captured"]
            customers = eda.get("customers", 10000)
            churners = round(customers * ctx.overall_churn)
            a, b, c = st.columns(3)
            a.metric("Calls", f"{customers * share // 100:,}", border=True)
            b.metric("Past churners reached", pct(reached, 0),
                     f"≈ {round(reached * churners):,} of {churners:,}", delta_color="off",
                     delta_arrow="off", border=True)
            c.metric("Lift vs random calling", f"{reached / (share / 100):.1f}×",
                     f"random reaches {share}%", delta_color="off", delta_arrow="off", border=True)
            gains_chart(gains, share, height=320)
            st.caption("Measured on 2,000 held-out test customers never used for training or "
                       "model choice; projected to the full portfolio.")
        else:
            st.info("Model card not found: run `scripts/build_deploy_bundle.py`.")
    with drivers:
        st.markdown("#### Where churn concentrates")
        st.caption(f"Historical churn by group; dashed line = average {pct(ctx.overall_churn)}. "
                   "Orange groups are above average.")
        if eda.get("churn_rate_by_country"):
            driver_chart(eda["churn_rate_by_country"], ctx.overall_churn, "Country")
        if eda.get("churn_rate_by_products"):
            products = {f"{k} product{'s' if k != '1' else ''}": v
                        for k, v in eda["churn_rate_by_products"].items()}
            driver_chart(products, ctx.overall_churn, "Products held", order=list(products))
        if eda.get("churn_rate_by_active_member"):
            active = {"Inactive member" if k == "0" else "Active member": v
                      for k, v in eda["churn_rate_by_active_member"].items()}
            driver_chart(active, ctx.overall_churn, "Activity")

    summary = ctx.summary
    if summary is None:
        return
    st.divider()
    st.markdown("#### Two behaviour segments")
    merged = summary.merge(ctx.profiles, on="segment_id")
    for column, (_, seg) in zip(st.columns(len(merged), gap="large"), merged.iterrows()):
        color = SEGMENT_COLORS.get(seg.segment_id, INK)
        column.markdown(f"""<div class="card"><div class="muted"><span class="dot"
style="background:{color}"></span>{seg.customers:,} training customers ·
{seg.customers / merged.customers.sum():.0%}</div>
<h4 style="font-size:1.25rem;margin-top:6px">{esc(seg.segment_name)}</h4>
<div style="display:flex;gap:28px;margin:6px 0 8px">
<div><div class="muted">Historical churn</div><div class="score" style="font-size:2.1rem;
color:{color}">{seg.churn_rate:.1%}</div></div>
<div><div class="muted">App-active days</div><div class="score" style="font-size:2.1rem">
{seg.mean_app_active_days_6m:.0f}</div></div></div>
<div class="muted" style="color:{INK}">{esc(seg.description)}</div></div>""",
                        unsafe_allow_html=True)
    measures = {"mean_app_active_days_6m": "App-active days", "mean_inflow_months": "Inflow months",
                "mean_transaction_count_6m": "Transactions",
                "mean_failed_payments_6m": "Failed payments",
                "mean_cash_withdrawal_share": "Cash share",
                "mean_unresolved_case_share": "Unresolved cases"}
    long = merged.melt(id_vars=["segment_id", "segment_name"], value_vars=list(measures),
                       var_name="measure", value_name="value")
    long["measure"] = long.measure.map(measures)
    names = merged.segment_name.tolist()
    base = alt.Chart().encode(
        x=alt.X("segment_name:N", title=None, axis=None, sort=names),
        y=alt.Y("value:Q", title=None, axis=alt.Axis(labels=False, ticks=False, grid=False,
                                                     domain=False)))
    bars = base.mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, width=40).encode(
        color=alt.Color("segment_name:N", title=None, sort=names, scale=alt.Scale(
            domain=names, range=[SEGMENT_COLORS.get(s, INK) for s in merged.segment_id])),
        tooltip=[alt.Tooltip("segment_name:N", title="Segment"),
                 alt.Tooltip("measure:N", title="Measure"),
                 alt.Tooltip("value:Q", title="Average", format=".2f")])
    labels = base.mark_text(dy=-8, fontSize=12, color=INK).encode(
        text=alt.Text("value:Q", format=".2~f"))
    chart(alt.layer(bars, labels, data=long).properties(width=165, height=170).facet(
        column=alt.Column("measure:N", title=None, sort=list(measures.values()),
                          header=alt.Header(labelFontWeight=600))
    ).resolve_scale(y="independent"))
    st.caption("Six-month averages of the simulated behaviour behind the K-Means segments; the "
               "churn label was joined afterwards. Segments overlap with the active-member flag, "
               "so they guide journey design more than they add risk signal.")
