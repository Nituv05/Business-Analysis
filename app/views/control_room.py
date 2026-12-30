"""Model operations: replay the model lifecycle week by week and act on what it raises.

Every number comes from committed artifacts: the monitoring run
(monitoring/monitoring_history.json) and the precomputed retraining episode
(lifecycle_demo.json, scripts/build_lifecycle_demo.py). Actions only change this
browser session; the served model changes only through a pull request.
"""
import copy
import os
import re
import time
from datetime import datetime

import altair as alt
import pandas as pd
import streamlit as st

from churn_capstone.lifecycle import GATES
from common import (ACCENT, BRAND, CRITICAL, INK, MUTED, NEUTRAL, WARN, app_bar, chart, context,
                    esc, html_block, label_batch, pct, short_version)

STAGES = ["Serve", "Monitor", "Alert", "Retraining review", "Train challenger", "Gate",
          "Approve", "Promote"]
ICONS = {"ok": ":material/check_circle:", "warn": ":material/warning:",
         "fail": ":material/cancel:", "info": ":material/schedule:"}


def delay():
    return float(os.getenv("CHURN_DEMO_DELAY", "0.35"))


# ---------------------------------------------------------------- state
def fresh_state(ctx):
    production = next((e for e in ctx.registry if e.get("status") == "production"), {})
    return {"week": 0, "served": production.get("model_version") or
            (ctx.health.get("model_versions") or {}).get("classifier", ""),
            "registry": copy.deepcopy(ctx.registry), "incidents": {}, "events": [],
            "review": False, "challenger": None, "animate": None}


def log(state, text, actor="You"):
    state["events"].append({"time": datetime.now().strftime("%H:%M:%S"),
                            "week": state["week"], "actor": actor, "event": text})


def stage_index(state):
    open_incidents = any(i["status"] == "open" for i in state["incidents"].values())
    challenger = state["challenger"]
    if challenger == "promoted":
        return len(STAGES)
    if challenger == "gated":
        return 6
    if challenger == "trained":
        return 5
    if state["review"]:
        return 4 if challenger is None else 3
    if open_incidents:
        return 2
    return 1 if state["week"] else 0


def stepper(state):
    now = stage_index(state)
    items = []
    for i, name in enumerate(STAGES):
        css = "done" if i < now else "now" if i == now else ""
        items.append(f'<div class="stage {css}"><span class="n">{"✓" if i < now else i + 1}'
                     f'</span>{esc(name)}</div>')
    html_block('<div class="stepper">' + "".join(items) + "</div>")


# ---------------------------------------------------------------- reading a batch
def guardrails(history):
    base, policy = history["baseline_validation"], history["policy"]
    return (base["val_roc_auc"] - policy["roc_auc_tolerance"],
            base["val_recall"] - policy["recall_tolerance"])


def describe(code, batch, history):
    """(severity, title, detail) for one alert code of the monitoring policy."""
    policy, reference = history["policy"], history["reference"]
    perf = (batch.get("performance") or {}).get("metrics") or {}
    roc_guard, recall_guard = guardrails(history)
    drifted = batch.get("drift", {}).get("drifted_features", [])
    table = {
        "schema_or_value_violation": ("critical", "Feed rejected by the data contract",
                                      batch.get("error", "")),
        "feature_drift": ("warning", "Input drift",
                          f"{len(drifted)} features with PSI ≥ {policy['psi_threshold']}: "
                          + ", ".join(drifted)),
        "broad_drift": ("warning", "Broad drift", "A large share of features drifted."),
        "sustained_drift": ("warning", "Drift two batches in a row", "Schedule a review."),
        "prediction_shift": ("warning", "Prediction shift",
                             f"{pct(batch.get('flagged_share'))} flagged vs "
                             f"{pct(reference['flagged_share'])} in the training reference"),
        "ood_share_high": ("critical", "Many customers outside the training data",
                           f"{pct(batch.get('ood_share'), 0)} of the batch → manual review"),
        "label_shift": ("warning", "Churn rate changed",
                        f"{pct(perf.get('positives', 0) / max(perf.get('rows', 1), 1))} churned vs "
                        f"{pct(reference['churn_rate'])} in training"),
        "recall_below_guardrail": ("critical", "Recall below guardrail",
                                   f"{perf.get('recall', 0):.2f} < {recall_guard:.2f}: churners are "
                                   "being missed"),
        "roc_auc_below_guardrail": ("critical", "Ranking quality below guardrail",
                                    f"ROC-AUC {perf.get('roc_auc', 0):.2f} < {roc_guard:.2f}"),
        "concept_drift_suspected": ("critical", "Concept drift suspected",
                                    "Performance fell while the inputs look like the training data."),
    }
    return table.get(code, ("warning", code.replace("_", " ").capitalize(), ""))


NEXT_STEP = {
    "Feed blocked": "Nothing was scored; notify the data owner in the incident below.",
    "Inputs drifted": "The model keeps serving; investigate the drifted features below.",
    "Model failing": "Customers look the same but the model misses churners: open the "
                     "retraining review below.",
    "Unusual customers": "Every customer goes to manual review; check the feed below.",
}
STATUS_ICON = {"ok": "✓", "warn": "!", "fail": "✕", "wait": "◷", "skip": "–", "pending": "…"}


def week_verdict(batch):
    """(status, short label) of one weekly batch, for the week strip."""
    alerts = set(batch.get("alerts") or [])
    if batch["status"] != "scored":
        return "fail", "Feed blocked"
    if "concept_drift_suspected" in alerts:
        return "fail", "Model failing"
    if "ood_share_high" in alerts:
        return "warn", "Unusual customers"
    if alerts:
        return "warn", "Inputs drifted"
    return "ok", "Healthy"


def week_strip(state, history):
    """Five weekly cards: what each received batch came to, and which week is open."""
    cards = []
    for week, batch in enumerate(history["batches"], start=1):
        if week > state["week"]:
            cards.append(f'<div class="wk future"><div class="t">Week {week}</div>'
                         '<div class="s">Not received</div></div>')
            continue
        status, label = week_verdict(batch)
        now = " now" if week == state["week"] else ""
        cards.append(f'<div class="wk {status}{now}"><div class="t">Week {week} · '
                     f'{batch.get("rows") or 0:,} rows</div><div class="s"><span class="wi">'
                     f'{STATUS_ICON[status]}</span>{esc(label)}</div></div>')
    html_block('<div class="weeks">' + "".join(cards) + "</div>")


def pipeline_steps(batch, history):
    """The five checks a weekly batch passes through, as (name, status, value, detail)."""
    policy, reference = history["policy"], history["reference"]
    if batch["status"] != "scored":
        error = str(batch.get("error", "invalid input"))
        missing = re.search(r"missing columns \[([^\]]+)\]", error)
        reason = ("missing column: " + missing.group(1).replace("'", "")) if missing \
            else error.split(": ", 1)[-1]
        blocked = "not run: the batch was blocked"
        return [("Data check", "fail", "Rejected", reason),
                ("Unusual customers", "skip", "Skipped", blocked),
                ("Scoring", "skip", "Skipped", "nobody added to the call list"),
                ("Input drift", "skip", "Skipped", blocked),
                ("Model accuracy", "skip", "Skipped", blocked)]
    routes = batch.get("routes") or {}
    ood_alert = batch["ood_share"] >= policy["ood_share_alert"]
    shifted = abs(batch["flagged_share"] - reference["flagged_share"]) >= policy["flagged_share_tolerance"]
    drifted = batch.get("drift", {}).get("drifted_features", [])
    steps = [
        ("Data check", "ok", f"{batch['rows']:,} rows valid", "every column present, values in range"),
        ("Unusual customers", "warn" if ood_alert else "ok",
         f"{routes.get('manual_review', 0):,} to manual review",
         f"{pct(batch['ood_share'], 1)} outside the training data (alert at "
         f"{policy['ood_share_alert']:.0%})"),
        ("Scoring", "warn" if shifted else "ok", f"{pct(batch['flagged_share'], 0)} flagged",
         f"normal {pct(reference['flagged_share'], 0)} · {routes.get('retention_queue', 0):,} "
         "added to the call list"),
        ("Input drift", "warn" if drifted else "ok", f"{len(drifted)} features drifted",
         (", ".join(drifted[:3]) + ("…" if len(drifted) > 3 else "")) if drifted
         else "customers look like the training data"),
    ]
    perf = (batch.get("performance") or {}).get("metrics")
    if perf:
        roc_guard, recall_guard = guardrails(history)
        low = perf["roc_auc"] < roc_guard or perf["recall"] < recall_guard
        steps.append(("Model accuracy", "fail" if low else "ok", f"ROC-AUC {perf['roc_auc']:.2f}",
                      f"recall {perf['recall']:.2f} · minimum {roc_guard:.2f} / {recall_guard:.2f}"))
    else:
        steps.append(("Model accuracy", "wait", "Labels pending",
                      "churn outcomes arrive 60–90 days later"))
    return steps


def pipeline_html(steps, shown):
    """The checks as connected cards; checks beyond `shown` are still pending."""
    cards = []
    for i, (name, status, value, detail) in enumerate(steps):
        if i >= shown:
            status, value, detail = "pending", "Waiting", ""
        cards.append(f'<div class="pstep {status}"><div class="ph"><span class="pi">'
                     f'{STATUS_ICON[status]}</span>{i + 1} · {esc(name)}</div>'
                     f'<div class="pv">{esc(value)}</div><div class="pd">{esc(detail)}</div></div>')
    return '<div class="pipe">' + '<div class="parrow">→</div>'.join(cards) + "</div>"


def show_run(state, history):
    """This week's batch: the five checks, revealed one by one when it arrives, then the verdict."""
    week = state["week"]
    batch = history["batches"][week - 1]
    steps = pipeline_steps(batch, history)
    status, label = week_verdict(batch)
    st.markdown(f"#### Week {week} batch · {batch.get('rows') or 0:,} customers")
    box = st.empty()
    if state["animate"] == ("week", week):
        for shown in range(len(steps) + 1):
            box.markdown(pipeline_html(steps, shown), unsafe_allow_html=True)
            time.sleep(delay())
        state["animate"] = None
    box.markdown(pipeline_html(steps, len(steps)), unsafe_allow_html=True)
    if status == "ok":
        st.success("**All five checks passed.** The model keeps serving; nobody needs to act.",
                   icon=":material/check_circle:")
    else:
        (st.error if status == "fail" else st.warning)(
            f"**{label}: incident opened.** {NEXT_STEP[label]}", icon=":material/warning:")


# ---------------------------------------------------------------- actions (callbacks)
def receive(ctx):
    state = st.session_state.lifecycle
    history = ctx.history
    state["week"] += 1
    week = state["week"]
    batch = history["batches"][week - 1]
    state["animate"] = ("week", week)
    log(state, f"Week {week} batch received: {label_batch(batch['batch_id']).lower()}", "Pipeline")
    if batch.get("alerts"):
        state["incidents"][week] = {"week": week, "status": "open", "alerts": batch["alerts"],
                                    "action": batch.get("action", "")}
        log(state, f"Incident opened: {len(batch['alerts'])} alerts", "Monitor")


def acknowledge(week, text):
    state = st.session_state.lifecycle
    state["incidents"][week]["status"] = "acknowledged"
    log(state, f"Week {week} incident: {text}")


def open_review(week):
    state = st.session_state.lifecycle
    state["incidents"][week]["status"] = "in review"
    state["review"] = True
    log(state, f"Retraining review opened from the week {week} incident")


def train(ctx):
    state = st.session_state.lifecycle
    demo = ctx.lifecycle
    challenger = demo["challenger"]
    metrics = demo["gate"]["challenger_metrics"]
    state["challenger"] = "trained"
    state["animate"] = ("train",)
    state["registry"].append({
        "model_version": "-".join(state["served"].split("-")[:3] + [challenger["model_version"]]),
        "estimator": challenger["estimator"], "threshold": challenger["threshold"],
        "val_pr_auc": metrics["pr_auc"], "val_roc_auc": metrics["roc_auc"],
        "metric_label": "Follow-up labels:", "status": "candidate", "commit": None,
        "deployed_at": f"Week {state['week']}",
        "note": f"Same settings refit on {challenger['train_rows']:,} training + "
                f"{challenger['recent_rows']:,} recent customers (recent ×{challenger['recent_weight']:g})"})
    log(state, f"Challenger {challenger['model_version']} trained and registered as candidate",
        "Training job")


def run_gate():
    state = st.session_state.lifecycle
    state["challenger"] = "gated"
    log(state, "Champion/challenger gate run on the follow-up labelled sample", "Gate")


def decide(approve):
    state = st.session_state.lifecycle
    candidate = state["registry"][-1]
    if approve:
        for entry in state["registry"]:
            if entry["status"] == "production":
                entry.update(status="retired", retired_at=f"Week {state['week']} (sandbox)")
        candidate.update(status="production", deployed_at=f"Week {state['week']} (sandbox)")
        state["served"] = candidate["model_version"]
        state["challenger"] = "promoted"
        log(state, f"Approved and promoted {short_version(candidate['model_version'])}")
    else:
        candidate.update(status="rejected")
        state["challenger"] = "rejected"
        state["review"] = False
        log(state, "Challenger rejected: champion keeps serving")
    for incident in state["incidents"].values():
        if incident["status"] == "in review":
            incident["status"] = "resolved"


def rollback(ctx):
    state = st.session_state.lifecycle
    original = fresh_state(ctx)["served"]
    for entry in state["registry"]:
        if entry["model_version"] == state["served"]:
            entry.update(status="rolled back", retired_at=f"Week {state['week']} (sandbox)")
        elif entry["model_version"] == original:
            entry.update(status="production", retired_at=None)
    state["served"] = original
    state["challenger"] = "rolled_back"
    state["review"] = False
    log(state, f"Rolled back to {short_version(original)}")


def reset(ctx):
    st.session_state.lifecycle = fresh_state(ctx)


# ---------------------------------------------------------------- views
def health_charts(state, history):
    rows = []
    roc_guard, recall_guard = guardrails(history)
    for week, batch in enumerate(history["batches"][:state["week"]], start=1):
        perf = (batch.get("performance") or {}).get("metrics") or {}
        rows.append({"week": week, "flagged": batch.get("flagged_share"), "ood": batch.get("ood_share"),
                     "ROC-AUC": perf.get("roc_auc"), "Recall": perf.get("recall"),
                     "drifted": len(batch.get("drift", {}).get("drifted_features", []))
                     if batch["status"] == "scored" else None,
                     "status": "rejected" if batch["status"] != "scored" else "scored"})
    frame = pd.DataFrame(rows)
    x = alt.X("week:Q", title=None, scale=alt.Scale(domain=[0.6, len(history["batches"]) + .4]),
              axis=alt.Axis(values=list(range(1, len(history["batches"]) + 1)), grid=False,
                            labelExpr="'W' + datum.value"))
    reference, policy = history["reference"], history["policy"]
    columns = st.columns(4, gap="medium")

    ref, tol = reference["flagged_share"], policy["flagged_share_tolerance"]
    band = alt.Chart(pd.DataFrame({"lo": [ref - tol], "hi": [ref + tol]})).mark_rect(
        color="#E6EEF3").encode(y="lo:Q", y2="hi:Q")
    flagged = frame.dropna(subset=["flagged"])
    line = alt.Chart(flagged).mark_line(color=BRAND, strokeWidth=2, point=alt.OverlayMarkDef(
        size=70, filled=True)).encode(
        x=x, y=alt.Y("flagged:Q", title=None, axis=alt.Axis(format="%"), scale=alt.Scale(domain=[0, .6])),
        tooltip=[alt.Tooltip("week:Q", title="Week"), alt.Tooltip("flagged:Q", format=".1%")])
    with columns[0]:
        chart(alt.layer(band, line).properties(title="Share flagged (band = normal range)"), 170)

    limit = policy["ood_share_alert"]
    ood = frame.dropna(subset=["ood"])
    bars = alt.Chart(ood).mark_bar(width=14, cornerRadiusEnd=3).encode(
        x=x, y=alt.Y("ood:Q", title=None, axis=alt.Axis(format="%"), scale=alt.Scale(domain=[0, 1])),
        color=alt.condition(f"datum.ood >= {limit}", alt.value(CRITICAL), alt.value(BRAND)),
        tooltip=[alt.Tooltip("week:Q", title="Week"), alt.Tooltip("ood:Q", format=".1%")])
    rule = alt.Chart(pd.DataFrame({"y": [limit]})).mark_rule(color=INK, strokeDash=[4, 3]).encode(y="y:Q")
    with columns[1]:
        chart(alt.layer(bars, rule).properties(title=f"Outside training data (alert {limit:.0%})"), 170)

    perf = frame.melt(id_vars="week", value_vars=["ROC-AUC", "Recall"], var_name="metric").dropna()
    guards = pd.DataFrame({"metric": ["ROC-AUC", "Recall"], "y": [roc_guard, recall_guard]})
    colors = alt.Scale(domain=["ROC-AUC", "Recall"], range=[BRAND, ACCENT])
    lines = alt.Chart(perf).mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=70, filled=True)).encode(
        x=x, y=alt.Y("value:Q", title=None, scale=alt.Scale(domain=[.3, 1])),
        color=alt.Color("metric:N", title=None, scale=colors),
        tooltip=[alt.Tooltip("week:Q", title="Week"), "metric:N", alt.Tooltip("value:Q", format=".3f")])
    guard = alt.Chart(guards).mark_rule(strokeDash=[4, 3]).encode(
        y="y:Q", color=alt.Color("metric:N", scale=colors, legend=None))
    with columns[2]:
        chart(alt.layer(guard, lines).properties(title="Performance on delayed labels"), 170)

    drift = frame.dropna(subset=["drifted"])
    bars = alt.Chart(drift).mark_bar(width=14, cornerRadiusEnd=3).encode(
        x=x, y=alt.Y("drifted:Q", title=None, scale=alt.Scale(domain=[0, 8])),
        color=alt.condition("datum.drifted > 0", alt.value(WARN), alt.value(NEUTRAL)),
        tooltip=[alt.Tooltip("week:Q", title="Week"), alt.Tooltip("drifted:Q", title="Drifted features")])
    with columns[3]:
        chart(bars.properties(title="Drifted features (PSI ≥ 0.2)"), 170)
    st.caption("Dashed lines are the alert policy's guardrails. Week 3 has no points: the batch "
               "was rejected before scoring. Labels arrive with delay, so week 5 has no "
               "performance yet.")


def incident_inbox(state, history):
    incidents = sorted(state["incidents"].values(), key=lambda i: (i["status"] != "open", -i["week"]))
    if not incidents:
        st.caption("No incidents. Healthy weeks raise nothing; you only get pulled in when a "
                   "policy fires.")
        return
    for incident in incidents:
        week = incident["week"]
        batch = history["batches"][week - 1]
        described = [describe(code, batch, history) for code in incident["alerts"]]
        critical = any(severity == "critical" for severity, _, _ in described)
        css = ("alert-done" if incident["status"] in ("acknowledged", "resolved")
               else "alert-critical" if critical else "alert-warning")
        tone = CRITICAL if critical else WARN
        items = "".join(f'<li><b>{esc(title)}</b>{" · " + esc(detail) if detail else ""}</li>'
                        for _, title, detail in described)
        html_block(f"""<div class="card {css}"><div style="display:flex;justify-content:space-between">
<b style="color:{tone}">{'Critical' if critical else 'Warning'} · week {week}</b>
<span class="pill">{esc(incident['status'])}</span></div>
<ul style="margin:6px 0 6px 18px;padding:0;font-size:.88rem;color:{INK}">{items}</ul>
<div class="muted">Policy action: {esc(incident['action'])}</div></div>""")
        if incident["status"] == "open":
            a, b = st.columns(2)
            if "concept_drift_suspected" in incident["alerts"]:
                a.button("Open retraining review", key=f"review_{week}", type="primary",
                         icon=":material/model_training:", on_click=open_review, args=(week,),
                         width="stretch", disabled=not st.session_state.lifecycle_ready)
            elif "schema_or_value_violation" in incident["alerts"]:
                a.button("Notify data owner", key=f"notify_{week}", icon=":material/mail:",
                         on_click=acknowledge, args=(week, "data owner notified; batch stays quarantined"),
                         width="stretch")
            else:
                a.button("Investigate & keep serving", key=f"inv_{week}", icon=":material/search:",
                         on_click=acknowledge, args=(week, "investigated; model keeps serving"),
                         width="stretch")
            b.button("Acknowledge", key=f"ack_{week}", on_click=acknowledge,
                     args=(week, "acknowledged"), width="stretch")


def retraining_review(ctx, state):
    demo, history = ctx.lifecycle, ctx.history
    batch = next(b for b in history["batches"] if b["batch_id"] == demo["trigger_batch"])
    perf = batch["performance"]["metrics"]
    roc_guard, recall_guard = guardrails(history)
    challenger, gate = demo["challenger"], demo["gate"]
    with st.container(border=True):
        st.markdown("### Retraining review")
        st.caption(f"Triggered by the {label_batch(demo['trigger_batch']).lower()} incident. "
                   "Every number below was computed by `scripts/build_lifecycle_demo.py`; the "
                   "labels are simulated outcomes.")
        d1, d2, d3 = st.columns(3)
        d1.metric("Inputs", f"{len(batch['drift']['drifted_features'])} drifted features",
                  "customers look like the training data", delta_color="off", delta_arrow="off",
                  border=True)
        d2.metric("Outcomes", pct(perf["positives"] / perf["rows"]) + " churned",
                  f"training reference {pct(history['reference']['churn_rate'])}", delta_color="off",
                  delta_arrow="off", border=True)
        d3.metric("Performance", f"ROC-AUC {perf['roc_auc']:.2f}",
                  f"guardrail {roc_guard:.2f}; recall {perf['recall']:.2f} < {recall_guard:.2f}",
                  delta_color="off", delta_arrow="off", border=True)
        st.markdown(f"**Diagnosis: concept drift.** Same kind of customers, different outcomes, so "
                    f"retraining on recent labels is the remedy (not fixing the feed). **Plan:** refit "
                    f"the same XGBoost settings, no new search, on {challenger['train_rows']:,} "
                    f"training customers plus the {challenger['recent_rows']:,} labelled week-4 "
                    f"customers, recent rows weighted ×{challenger['recent_weight']:g}. Then gate it "
                    f"against the champion on {demo['gate_data']['rows']:,} follow-up customers "
                    "neither model has seen.")
        if state["challenger"] is None:
            st.button("Train challenger", type="primary", icon=":material/play_arrow:",
                      on_click=train, args=(ctx,))
            return
        if state["challenger"] in ("trained", "gated", "promoted", "rejected", "rolled_back"):
            animate = state["animate"] == ("train",)
            steps = [f"Assembled {challenger['train_rows'] + challenger['recent_rows']:,} labelled "
                     f"rows ({pct(challenger['recent_churn_rate'])} churn in the recent rows)",
                     f"Refit {challenger['estimator']} with {challenger['params']}",
                     "Saved bundle with checksum, training reference and OOD profile",
                     f"Registered {challenger['model_version']} as candidate"]
            with st.status("Training challenger…" if animate else
                           f"Challenger {challenger['model_version']} trained",
                           state="running" if animate else "complete", expanded=animate) as box:
                for step in steps:
                    if animate:
                        time.sleep(delay())
                    st.markdown(f"{ICONS['ok']} {step}")
                if animate:
                    box.update(label=f"Challenger {challenger['model_version']} trained",
                               state="complete", expanded=False)
            if animate:
                state["animate"] = None
        if state["challenger"] == "trained":
            st.button("Run champion / challenger gate", type="primary", icon=":material/rule:",
                      on_click=run_gate)
            return
        gate_view(demo, gate)
        if state["challenger"] == "gated":
            st.markdown("**Approval**")
            agreed = st.checkbox("I reviewed the gate results, the subgroup losses and the "
                                 "old-labels trade-off above.")
            a, b, _ = st.columns([1, 1, 2])
            a.button("Approve & promote", type="primary", icon=":material/rocket_launch:",
                     on_click=decide, args=(True,), width="stretch",
                     disabled=not agreed or gate["decision"] != "promote_challenger")
            b.button("Reject, keep champion", icon=":material/block:", on_click=decide,
                     args=(False,), width="stretch")
        elif state["challenger"] == "promoted":
            st.success(f"**{challenger['model_version']} promoted in this sandbox.** In production "
                       "this step is a pull request that rebuilds `deploy/artifacts` with the "
                       "challenger bundle and appends it to `deploy/model_registry.json`; CI runs "
                       "the tests and Render redeploys on merge. The live API keeps serving "
                       f"{short_version(fresh_state(ctx)['served'])}.",
                       icon=":material/rocket_launch:")
            st.button("Roll back to the previous model", icon=":material/history:",
                      on_click=rollback, args=(ctx,))


def gate_view(demo, gate):
    champion, challenger = gate["champion_metrics"], gate["challenger_metrics"]
    gates = gate["gates"]
    m = st.columns(3)
    m[0].metric("PR-AUC (challenger)", f"{challenger['pr_auc']:.3f}",
                f"{challenger['pr_auc'] - champion['pr_auc']:+.3f} vs champion", border=True)
    m[1].metric("ROC-AUC (challenger)", f"{challenger['roc_auc']:.3f}",
                f"{challenger['roc_auc'] - champion['roc_auc']:+.3f} vs champion", border=True)
    m[2].metric("Brier (challenger)", f"{challenger['brier']:.3f}",
                f"{challenger['brier'] - champion['brier']:+.3f} vs champion",
                delta_color="inverse", border=True)
    low, high = gates["pr_auc_gain_significant"].get("interval_95", [None, None])
    rows = [("PR-AUC gain", f"≥ +{GATES['min_pr_auc_gain']}", f"{gates['pr_auc_gain']['value']:+.4f}",
             gates["pr_auc_gain"]["passed"]),
            ("Gain larger than noise (bootstrap 95%)", "lower bound > 0",
             f"[{low:+.4f}, {high:+.4f}]", gates["pr_auc_gain_significant"]["passed"]),
            ("ROC-AUC loss", f"≤ {GATES['max_roc_auc_loss']}", f"{gates['roc_auc_loss']['value']:+.4f}",
             gates["roc_auc_loss"]["passed"]),
            ("Brier increase", f"≤ {GATES['max_brier_increase']}",
             f"{gates['brier_increase']['value']:+.4f}", gates["brier_increase"]["passed"]),
            ("Worst country/gender ROC-AUC loss", f"≤ {GATES['max_subgroup_auc_loss']}",
             f"{gates['subgroup_auc_loss']['value']:+.4f}", gates["subgroup_auc_loss"]["passed"])]
    body = "".join(f'<div class="gate"><span class="{"ok-i" if ok else "bad-i"}">{"✓" if ok else "✕"}'
                   f'</span><span>{esc(name)}</span><span class="muted">{esc(rule)}</span>'
                   f'<b>{esc(value)}</b></div>' for name, rule, value, ok in rows)
    html_block('<div class="card"><div class="gate head"><span></span><span>Gate</span>'
               f'<span>Rule</span><span>Result</span></div>{body}</div>')
    passed = gate["decision"] == "promote_challenger"
    if passed:
        st.success(f"All {len(rows)} gates passed on {demo['gate_data']['rows']:,} follow-up "
                   f"customers ({demo['gate_data']['positives']} churners). The margin is thin: the "
                   f"bootstrap lower bound is only {low:+.4f}. Promotion still needs a person.")
    else:
        st.warning("At least one gate failed: the champion keeps serving. Collect more labels and "
                   "retry.")
    group, old = demo["changed_group"], demo["old_concept"]
    a, b = st.columns(2, gap="large")
    a.markdown(f"""<div class="card tint"><h4>What changed, and did the challenger learn it?</h4>
<div style="color:{INK};font-size:.9rem">{esc(group['name'])} ({group['rows']} customers): churn
<b>{pct(group['churn_rate_before'], 0)} → {pct(group['churn_rate_after'], 0)}</b>.
Average score champion <b>{group['champion_mean_score']:.2f}</b> → challenger
<b>{group['challenger_mean_score']:.2f}</b>; flagged <b>{pct(group['champion_flagged'], 0)} →
{pct(group['challenger_flagged'], 0)}</b>. It adapts, but only partly: 1,000 recent labels are a
small sample.</div></div>""", unsafe_allow_html=True)
    b.markdown(f"""<div class="card tint"><h4>Trade-off on the old labels</h4>
<div style="color:{INK};font-size:.9rem">On the same customers with their pre-drift labels the
challenger is slightly worse: PR-AUC <b>{old['champion_metrics']['pr_auc']:.3f} →
{old['challenger_metrics']['pr_auc']:.3f}</b>, ROC-AUC <b>{old['champion_metrics']['roc_auc']:.3f} →
{old['challenger_metrics']['roc_auc']:.3f}</b>. Promote only if the change in behaviour is expected
to last.</div></div>""", unsafe_allow_html=True)


def render():
    ctx = context()
    app_bar("Lifecycle control room",
            "Each week a new batch of customers passes five checks; a failing model is retrained "
            "and a person approves the switch.",
            ctx)
    history = ctx.history
    if not history:
        st.info("No monitoring history: run `churn monitor` first.")
        return
    state = st.session_state.setdefault("lifecycle", fresh_state(ctx))
    st.session_state.lifecycle_ready = bool(ctx.lifecycle)
    stepper(state)
    weeks = len(history["batches"])
    model_col, control_col = st.columns([1.4, 1], gap="large", vertical_alignment="center")
    with model_col:
        served = next((e for e in state["registry"] if e["model_version"] == state["served"]), {})
        html_block(f"""<div class="card"><div class="muted">Serving now{' (sandbox)' if
        state['challenger'] == 'promoted' else ''}</div><h4>{esc(short_version(state['served']))}</h4>
<div class="muted">{esc(served.get('estimator', ''))} · threshold {served.get('threshold', ctx.threshold)}
· PR-AUC {served.get('val_pr_auc', 0):.3f} · ROC-AUC {served.get('val_roc_auc', 0):.3f} ·
{esc(served.get('note', ''))}</div></div>""")
    with control_col:
        a, b = st.columns([1.6, 1])
        a.button(f"Receive week {state['week'] + 1} batch" if state["week"] < weeks
                 else "All weeks received", type="primary", icon=":material/inbox:",
                 disabled=state["week"] >= weeks, on_click=receive, args=(ctx,), width="stretch")
        b.button("Reset demo", icon=":material/restart_alt:", on_click=reset, args=(ctx,),
                 width="stretch")
        st.caption(f"Week {state['week']} of {weeks} · replay of the committed monitoring run. "
                   "Actions change this session only.")
    week_strip(state, history)
    if state["week"]:
        show_run(state, history)
    if state["incidents"]:
        open_count = sum(i["status"] == "open" for i in state["incidents"].values())
        st.markdown(f"#### Incidents {'· ' + str(open_count) + ' open' if open_count else ''}")
        with st.container(height=520 if len(state["incidents"]) > 2 else "content", border=False):
            incident_inbox(state, history)
    if state["review"] or state["challenger"] in ("promoted", "rolled_back"):
        if ctx.lifecycle:
            retraining_review(ctx, state)
        else:
            st.info("Retraining episode not built: run `scripts/build_lifecycle_demo.py`.")
    if state["week"]:
        st.markdown("#### Model health, week by week")
        health_charts(state, history)
    if state["events"]:
        with st.expander(f"Audit trail ({len(state['events'])} events)", icon=":material/history:"):
            st.dataframe(pd.DataFrame(state["events"][::-1]), hide_index=True, width="stretch")
    st.caption(f"<span style='color:{MUTED}'>No automatic retraining or promotion: every alert "
               "goes to a person, and the served model changes only through a reviewed pull "
               "request.</span>", unsafe_allow_html=True)
