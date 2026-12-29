"""Model operations: the production model's card, the registry and the promotion gate."""
import altair as alt
import pandas as pd
import streamlit as st

from churn_capstone.lifecycle import GATES
from common import (ACCENT, BRAND, BRAND_DARK, GOOD, INK, KIND_LABELS, MUTED, NEUTRAL, SET_LABELS,
                    app_bar, chart, context, esc, gains_chart, html_block)


def registry_cards(registry, candidate=None):
    """One card per registered version, newest first; production outlined."""
    for entry in reversed(registry):
        status = entry.get("status", "")
        css = {"production": "live", "candidate": "candidate"}.get(status, "")
        tone = {"production": f"background:#DCFAE6;color:{GOOD}",
                "candidate": "background:#FBE1D3;color:#A3401A"}.get(status, "")
        html_block(f"""<div class="version {css}"><span class="pill" style="{tone}">{esc(status)}</span>
<b style="color:{INK};margin-left:6px">{esc(entry['model_version'].split('-', 3)[-1])}</b>
<span class="muted"> · {esc(entry.get('estimator', ''))} · commit
{f"<code>{esc(entry['commit'])}</code>" if entry.get('commit') else 'not committed yet'}</span>
<div style="margin-top:6px;color:{INK};font-size:.9rem">{esc(entry.get('metric_label', 'Validation'))}
PR-AUC <b>{entry.get('val_pr_auc', 0):.3f}</b> · ROC-AUC <b>{entry.get('val_roc_auc', 0):.3f}</b>
· threshold {entry.get('threshold')}</div>
<div class="muted" style="margin-top:4px">{esc(entry.get('deployed_at', ''))}
{('→ ' + esc(entry['retired_at'])) if entry.get('retired_at') else ('→ now' if status == 'production' else '')}
· {esc(entry.get('note', ''))}</div></div>""")


def gate_policy():
    st.markdown(
        f"- PR-AUC gain ≥ **{GATES['min_pr_auc_gain']}**, and the paired-bootstrap 95% lower "
        f"bound ({GATES['bootstrap_resamples']} resamples) above 0\n"
        f"- ROC-AUC loss ≤ **{GATES['max_roc_auc_loss']}**, Brier increase ≤ "
        f"**{GATES['max_brier_increase']}**\n"
        f"- No country or gender group (≥ {GATES['min_subgroup_rows']} customers) loses more "
        f"than **{GATES['max_subgroup_auc_loss']}** ROC-AUC\n"
        "- A person approves the promotion; nothing is promoted automatically")


def render():
    ctx = context()
    app_bar("Model card & registry", "What is in production, how good it is, and what it replaced.",
            ctx)
    card = ctx.card
    if not card:
        st.info("Model card not found: run `scripts/build_deploy_bundle.py`.")
        return
    selected, baseline = card["selected"], card["baseline"]
    test, base = selected["test"], baseline["test"]
    main, side = st.columns([2.3, 1], gap="large")
    with main:
        st.markdown(f"#### {KIND_LABELS.get(selected['kind'], selected['kind'])} chosen from "
                    f"{card['candidates_evaluated']} candidates")
        st.caption("Chosen on validation PR-AUC; threshold set on validation F1; the test split "
                   "was scored once, afterwards. Deltas compare with the Logistic Regression "
                   "baseline on the same test customers.")
        tiles = [("ROC-AUC", "roc_auc", "normal"), ("PR-AUC", "pr_auc", "normal"),
                 ("Precision, top 10%", "precision_at_10", "normal"),
                 ("Recall at threshold", "recall", "normal"), ("Brier score", "brier", "inverse")]
        for column, (name, key, direction) in zip(st.columns(len(tiles)), tiles):
            column.metric(name, f"{test[key]:.3f}", f"{test[key] - base[key]:+.3f} vs LR",
                          delta_color=direction, border=True)
        g_col, i_col = st.columns(2, gap="large")
        with g_col:
            st.markdown("**Cumulative gains (test)**")
            gains_chart(card["gains_test"], 10, height=280)
        with i_col:
            st.markdown("**What the ranking relies on**")
            imp = pd.DataFrame(card["importance"]).sort_values("importance", ascending=False)
            imp["material"] = imp.importance > .005
            bars = alt.Chart(imp).mark_bar(cornerRadiusEnd=4, height=16).encode(
                y=alt.Y("feature:N", sort="-x", title=None,
                        axis=alt.Axis(labelColor=INK, ticks=False)),
                x=alt.X("importance:Q", title="Drop in validation PR-AUC when shuffled"),
                color=alt.condition("datum.material", alt.value(BRAND), alt.value(NEUTRAL)),
                tooltip=[alt.Tooltip("feature:N", title="Feature"),
                         alt.Tooltip("importance:Q", title="Importance", format=".3f")])
            chart(bars, height=280)
            st.caption("Permutation importance: associations, not causes. Grey = no measurable "
                       "contribution.")
    with side:
        st.markdown("#### Registry")
        registry_cards(ctx.registry)
        with st.expander("Promotion gate", icon=":material/rule:"):
            gate_policy()

    h_col, t_col, f_col = st.columns(3, gap="large")
    with h_col:
        st.markdown("**Model comparison (validation PR-AUC)**")
        grid = pd.DataFrame(card["comparison"]).query("kind != 'dummy'")
        grid = grid.assign(model=grid.kind.map(KIND_LABELS).fillna(grid.kind),
                           features=grid.feature_set.map(SET_LABELS).fillna(grid.feature_set))
        heat = alt.Chart(grid).mark_rect(cornerRadius=4, stroke="#fff", strokeWidth=3).encode(
            x=alt.X("features:N", title=None, sort=list(SET_LABELS.values()),
                    axis=alt.Axis(orient="top", labelAngle=0, labelColor=INK, labelLimit=110)),
            y=alt.Y("model:N", title=None, sort=list(KIND_LABELS.values()),
                    axis=alt.Axis(labelColor=INK)),
            color=alt.Color("val_pr_auc:Q", legend=None,
                            scale=alt.Scale(domain=[.4, .7], range=["#E6F0F4", BRAND_DARK])),
            tooltip=[alt.Tooltip("model:N"), alt.Tooltip("features:N"),
                     alt.Tooltip("val_pr_auc:Q", title="PR-AUC", format=".3f"),
                     alt.Tooltip("val_roc_auc:Q", title="ROC-AUC", format=".3f")])
        text = heat.mark_text(fontSize=12, fontWeight=600).encode(
            text=alt.Text("val_pr_auc:Q", format=".3f"),
            color=alt.condition("datum.val_pr_auc > 0.6", alt.value("#fff"), alt.value(INK)))
        chart(alt.layer(heat, text), height=210)
        st.caption("Random baseline = churn rate 0.204. The top cells differ by less than the "
                   "validation noise.")
    with t_col:
        st.markdown("**Choosing the threshold (test)**")
        sens = pd.DataFrame(selected["threshold_sensitivity"])
        sens_long = sens.melt(id_vars=["threshold", "flagged_share"],
                              value_vars=["precision", "recall"], var_name="metric")
        lines = alt.Chart(sens_long).mark_line(strokeWidth=2, point=alt.OverlayMarkDef(
            size=50, filled=True)).encode(
            x=alt.X("threshold:Q", title="Decision threshold"),
            y=alt.Y("value:Q", title=None, scale=alt.Scale(domain=[0, 1]), axis=alt.Axis(format="%")),
            color=alt.Color("metric:N", title=None, scale=alt.Scale(
                domain=["precision", "recall"], range=[BRAND, ACCENT])),
            tooltip=[alt.Tooltip("threshold:Q"), alt.Tooltip("metric:N"),
                     alt.Tooltip("value:Q", format=".1%"),
                     alt.Tooltip("flagged_share:Q", title="Flagged", format=".1%")])
        rule = alt.Chart(pd.DataFrame({"t": [ctx.threshold]})).mark_rule(
            color=INK, strokeDash=[4, 3]).encode(x="t:Q")
        chart(alt.layer(lines, rule), height=210)
        st.caption(f"Dashed: served threshold {ctx.threshold:.2f}.")
    with f_col:
        st.markdown("**Fairness: ROC-AUC by group (test)**")
        sub = pd.DataFrame(selected["subgroups"]).dropna(subset=["roc_auc"])
        sub["label"] = (sub.group.str.replace("_id", "").str.replace("_", " ").str.capitalize()
                        + ": " + sub.value.astype(str).map(lambda v: ctx.segment_names.get(v, v)))
        scale = alt.Scale(domain=[.65, 1], zero=False)
        dots = alt.Chart(sub).mark_circle(size=100, color=BRAND, opacity=1).encode(
            x=alt.X("roc_auc:Q", title="ROC-AUC", scale=scale),
            y=alt.Y("label:N", title=None, sort=None, axis=alt.Axis(labelColor=INK, labelLimit=220)),
            tooltip=[alt.Tooltip("label:N", title="Group"), alt.Tooltip("rows:Q"),
                     alt.Tooltip("roc_auc:Q", format=".3f"),
                     alt.Tooltip("churn_rate:Q", format=".1%")])
        overall = alt.Chart(pd.DataFrame({"x": [test["roc_auc"]]})).mark_rule(
            color=NEUTRAL, strokeDash=[4, 3]).encode(x=alt.X("x:Q", scale=scale))
        chart(alt.layer(overall, dots), height=20 * len(sub) + 20)
        st.caption("Country and gender are model inputs: Risk and Compliance must approve them "
                   "before operational use.")
    if card.get("limitations"):
        with st.expander("Known limitations", icon=":material/warning:"):
            for item in card["limitations"]:
                st.markdown(f"- {item}")
    st.caption(f"<span style='color:{MUTED}'>Rollback = restore `deploy/artifacts` from the "
               "commit named in the registry; Render redeploys on merge to main.</span>",
               unsafe_allow_html=True)
