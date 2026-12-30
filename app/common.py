"""Shared look, data access and building blocks for every page of the Retention Console."""
import html
import json
import os
from pathlib import Path
from types import SimpleNamespace

import altair as alt
import httpx
import pandas as pd
import streamlit as st

from churn_capstone.contracts import CONTRACT_VERSION, FeatureRow, SegmentProfile, _plain, read_table
from churn_capstone.ood import check_ood

# Palette: one dominant brand teal, one risk accent, reserved status colours, quiet neutrals.
BRAND, BRAND_DARK, ACCENT = "#0B5D7A", "#0B3C5D", "#D9622B"
INK, MUTED, GRID, NEUTRAL = "#0F2537", "#5B6B7F", "#EEF2F6", "#A9B6C4"
GOOD, WARN, CRITICAL = "#067647", "#B54708", "#B42318"
SEGMENT_COLORS = {"segment_high_digital": BRAND, "segment_lower_digital": ACCENT}
ROUTES = {
    "retention_queue": ("Retention queue", WARN, "#FEF0C7"),
    "manual_review": ("Manual review", CRITICAL, "#FEE4E2"),
    "no_action": ("No action", GOOD, "#DCFAE6"),
}
ROUTE_FILL = {"Retention queue": "#E9A23B", "Manual review": CRITICAL, "No action": "#9FB7C4"}
KIND_LABELS = {"xgboost": "XGBoost", "hist_gradient_boosting": "Gradient boosting (HGB)",
               "random_forest": "Random Forest", "logistic_regression": "Logistic Regression"}
SET_LABELS = {"profile": "Profile", "profile_derived": "+ derived",
              "profile_behaviour": "+ behaviour"}
CSS = f"""<style>
.block-container {{padding-top: 4.2rem; padding-bottom: 3rem; max-width: 1400px;}}
.appbar {{display: flex; justify-content: space-between; align-items: center; gap: 16px;
  margin: 0 0 14px; padding-bottom: 12px; border-bottom: 1px solid #E3E9F0;}}
.appbar h2 {{margin: 0; padding: 0; font-size: 1.45rem; color: {INK}; font-weight: 700;}}
.appbar .sub {{color: {MUTED}; font-size: .88rem; margin-top: 2px;}}
.appbar .right {{display: flex; gap: 8px; flex-wrap: wrap; justify-content: flex-end;}}
.pill {{display: inline-block; padding: 3px 11px; border-radius: 999px; font-size: .78rem;
  font-weight: 600; white-space: nowrap; background: {GRID}; color: {MUTED};}}
.pill.ok {{background: #DCFAE6; color: {GOOD};}}
.pill.bad {{background: #FEE4E2; color: {CRITICAL};}}
.pill.warn {{background: #FEF0C7; color: {WARN};}}
.pill.brand {{background: #E2EEF3; color: {BRAND_DARK};}}
.card {{background: #fff; border: 1px solid #E3E9F0; border-radius: 14px; padding: 16px 18px;
  box-shadow: 0 1px 3px rgba(15, 37, 55, .06); margin-bottom: 12px;}}
.card h4 {{margin: 0 0 4px; color: {INK}; font-size: 1.05rem; padding: 0;}}
.card .muted, .muted {{color: {MUTED}; font-size: .85rem;}}
.card.tint {{background: #F2F7FA; border-color: #D5E3EA;}}
.card.alert-critical {{background: #FFF6F5; border-color: #F7C8C3;}}
.card.alert-warning {{background: #FFFAEB; border-color: #F5DDA8;}}
.card.alert-done {{background: #F8FAFC; border-color: #E3E9F0; opacity: .75;}}
.grid2 {{display: grid; grid-template-columns: 1fr 1fr; gap: 6px 18px; margin-top: 8px;}}
.grid3 {{display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px 18px; margin-top: 8px;}}
.field .k {{color: {MUTED}; font-size: .7rem; text-transform: uppercase; letter-spacing: .05em;}}
.field .v {{color: {INK}; font-size: .98rem; font-weight: 600;}}
.chip {{display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: .78rem;
  font-weight: 600; margin: 0 6px 6px 0; border: 1px solid transparent;}}
.chip.up {{background: #FEF0E7; color: #A3401A; border-color: #F9D3BF;}}
.chip.down {{background: #E7F4EE; color: {GOOD}; border-color: #BFE3D0;}}
.chip.flat {{background: {GRID}; color: {MUTED};}}
.score {{font-size: 2.8rem; font-weight: 800; line-height: 1; color: {INK};}}
.route {{display: inline-block; padding: 6px 14px; border-radius: 10px; font-weight: 700;
  font-size: .9rem;}}
.dot {{display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 6px;
  vertical-align: middle;}}
.play {{border-radius: 12px; padding: 14px 16px; background: #F2F7FA; border: 1px solid #D5E3EA;}}
.play .t {{font-weight: 700; color: {BRAND_DARK}; font-size: 1rem;}}
.play ul {{margin: 6px 0 0 18px; padding: 0; color: {INK}; font-size: .88rem;}}
.stepper {{display: flex; gap: 0; margin: 4px 0 16px; flex-wrap: wrap;}}
.stage {{flex: 1; min-width: 110px; text-align: center; position: relative; padding-top: 30px;
  font-size: .78rem; color: {MUTED}; font-weight: 600;}}
.stage:before {{content: ""; position: absolute; top: 11px; left: 0; right: 0; height: 3px;
  background: #DCE4EC;}}
.stage:first-child:before {{left: 50%;}} .stage:last-child:before {{right: 50%;}}
.stage .n {{position: absolute; top: 0; left: calc(50% - 12px); width: 24px; height: 24px;
  border-radius: 50%; background: #fff; border: 2px solid #C5D1DC; color: {MUTED};
  font-size: .72rem; line-height: 20px; z-index: 1;}}
.stage.done {{color: {INK};}} .stage.done:before {{background: {BRAND};}}
.stage.done .n {{background: {BRAND}; border-color: {BRAND}; color: #fff;}}
.stage.now {{color: {BRAND_DARK};}}
.stage.now .n {{border-color: {ACCENT}; background: {ACCENT}; color: #fff;
  box-shadow: 0 0 0 4px #FBE1D3;}}
.version {{background: #fff; border: 1px solid #E3E9F0; border-radius: 14px; padding: 12px 14px;
  margin-bottom: 10px;}}
.version.live {{border: 2px solid {BRAND};}}
.version.candidate {{border: 2px dashed {ACCENT};}}
.gate {{display: grid; grid-template-columns: 26px 1.6fr 1fr 1fr; gap: 8px; align-items: center;
  padding: 9px 4px; border-bottom: 1px solid {GRID}; font-size: .9rem; color: {INK};}}
.gate.head {{color: {MUTED}; font-size: .72rem; text-transform: uppercase; letter-spacing: .05em;
  font-weight: 700;}}
.ok-i {{color: {GOOD}; font-weight: 800;}} .bad-i {{color: {CRITICAL}; font-weight: 800;}}
.batches {{display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px;}}
.batch {{background: #fff; border: 1px solid #E3E9F0; border-radius: 14px; padding: 14px 16px;}}
.batch .name {{font-weight: 700; color: {INK}; font-size: .95rem; margin: 6px 0 2px;}}
.batch .stats {{color: {MUTED}; font-size: .8rem; margin-bottom: 8px;}}
.batch .action {{color: {INK}; font-size: .8rem; margin-top: 6px;}}
div[data-testid="stMetric"] {{background: #fff;}}
.weeks {{display: grid; grid-template-columns: repeat(5, 1fr); gap: 10px; margin: 2px 0 18px;}}
.wk {{border: 1px solid #E3E9F0; border-radius: 12px; padding: 10px 12px; background: #fff;}}
.wk .t {{color: {MUTED}; font-size: .72rem; text-transform: uppercase; letter-spacing: .05em;
  font-weight: 700;}}
.wk .s {{color: {INK}; font-weight: 700; font-size: .95rem; margin-top: 2px;}}
.wk .wi {{display: inline-block; width: 20px; height: 20px; border-radius: 50%; color: #fff;
  text-align: center; line-height: 20px; font-size: .72rem; margin-right: 7px;}}
.wk.ok {{background: #F3FBF6; border-color: #BFE3D0;}} .wk.ok .wi {{background: {GOOD};}}
.wk.warn {{background: #FFFAEB; border-color: #F5DDA8;}} .wk.warn .wi {{background: {WARN};}}
.wk.fail {{background: #FFF6F5; border-color: #F7C8C3;}} .wk.fail .wi {{background: {CRITICAL};}}
.wk.future {{background: #F8FAFC; border-style: dashed;}} .wk.future .s {{color: {NEUTRAL};}}
.wk.now {{box-shadow: 0 0 0 2px {BRAND};}}
.pipe {{display: flex; align-items: stretch; margin: 4px 0 12px;}}
.parrow {{display: flex; align-items: center; padding: 0 8px; color: {NEUTRAL}; font-size: 1.3rem;}}
.pstep {{flex: 1; min-width: 0; border: 1px solid #E3E9F0; border-radius: 12px; padding: 12px 14px;
  background: #fff;}}
.pstep .ph {{display: flex; align-items: center; gap: 8px; color: {MUTED}; font-size: .74rem;
  font-weight: 700; text-transform: uppercase; letter-spacing: .04em;}}
.pstep .pi {{flex: none; width: 24px; height: 24px; border-radius: 50%; color: #fff;
  text-align: center; line-height: 24px; font-size: .8rem; background: {NEUTRAL};}}
.pstep .pv {{color: {INK}; font-size: 1.12rem; font-weight: 800; margin-top: 8px;}}
.pstep .pd {{color: {MUTED}; font-size: .8rem; margin-top: 2px; min-height: 1.2em;}}
.pstep.ok {{background: #F3FBF6; border-color: #BFE3D0;}} .pstep.ok .pi {{background: {GOOD};}}
.pstep.warn {{background: #FFFAEB; border-color: #F5DDA8;}} .pstep.warn .pi {{background: {WARN};}}
.pstep.fail {{background: #FFF6F5; border-color: #F7C8C3;}}
.pstep.fail .pi {{background: {CRITICAL};}}
.pstep.wait .pi {{background: {BRAND};}}
.pstep.skip, .pstep.pending {{background: #F8FAFC; opacity: .65;}}
.pstep.skip .pv, .pstep.pending .pv {{color: {NEUTRAL};}}
@media (max-width: 1100px) {{ .pipe {{flex-wrap: wrap; gap: 8px;}} .parrow {{display: none;}}
  .pstep {{flex: 1 1 30%;}} }}
@media (max-width: 1100px) {{ .grid3 {{grid-template-columns: 1fr 1fr;}} }}
</style>"""


# ---------------------------------------------------------------- data access
def base_url():
    return os.getenv("CHURN_API_URL", "http://127.0.0.1:8000").rstrip("/")


def artifact_dir():
    return Path(os.getenv("CHURN_ARTIFACT_DIR", "artifacts/project"))


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def read_csv(directory, name):
    try:
        return pd.read_csv(Path(directory) / name, dtype={"customer_id": "string"})
    except OSError:
        return None


@st.cache_data(show_spinner=False)
def load_static(path: str):
    """Everything read from the artifact folder, loaded once per folder."""
    root = Path(path)
    lookup = root / "lookup_features.csv"
    features = read_table(lookup if lookup.exists() else root / "features.csv", FeatureRow)
    profiles = read_table(root / "segment_profiles.csv", SegmentProfile)
    predictions = read_csv(root, "predictions.csv")
    ood_profile = read_json(root / "ood_profile.json")
    portfolio = features.copy()
    if predictions is not None:
        portfolio = portfolio.merge(predictions[["customer_id", "risk_score", "segment_id"]],
                                    on="customer_id", how="left")
    portfolio["ood"] = False
    if ood_profile:
        try:
            flags = check_ood(features, ood_profile).set_index("customer_id")
            portfolio["ood"] = portfolio.customer_id.map(flags.ood).fillna(False).astype(bool)
            portfolio["ood_reasons"] = portfolio.customer_id.map(flags.ood_reasons)
        except (KeyError, ValueError, AttributeError):
            pass
    return dict(
        features=features, profiles=profiles, portfolio=portfolio, predictions=predictions,
        ood_profile=ood_profile, eda=read_json(root / "eda_summary.json") or {},
        card=read_json(root / "model_card.json"), metrics=read_json(root / "classifier_metrics.json"),
        history=read_json(root / "monitoring" / "monitoring_history.json"),
        registry=read_json(root.parent / "model_registry.json") or [],
        lifecycle=read_json(root / "lifecycle_demo.json"),
        summary=read_csv(root, "segment_summary.csv"),
    )


@st.cache_data(ttl=120, show_spinner=False)
def api_health(url):
    try:
        response = httpx.get(f"{url}/health", timeout=12)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPError as error:
        return {"status": f"unreachable: {error}"}


def payload(frame):
    """JSON body rows; strict contract types (ints stay ints)."""
    return json.dumps([_plain(record) for record in frame.to_dict("records")], default=str)


@st.cache_data(ttl=600, show_spinner=False)
def predict(url, payload_json):
    """POST /predict. Errors are raised, so a cold start is retried, never cached."""
    response = httpx.post(f"{url}/predict", timeout=90, json={
        "contract_version": CONTRACT_VERSION, "customers": json.loads(payload_json)})
    response.raise_for_status()
    return response.json()


def api_error_text(error):
    if isinstance(error, httpx.HTTPStatusError):
        try:
            detail = error.response.json().get("detail")
        except ValueError:
            detail = error.response.text[:300]
        if isinstance(detail, list):
            detail = "; ".join(f"{'.'.join(str(p) for p in item.get('loc', [])[-2:])}: "
                               f"{item.get('msg')}" for item in detail[:4])
        return f"API answered {error.response.status_code}: {detail}"
    return f"API unreachable ({type(error).__name__}). On Render's free tier the first call can take a minute."


def context():
    """Static artifacts + live API health, as one namespace for the pages."""
    directory = artifact_dir()
    try:
        data = load_static(str(directory))
    except (OSError, ValueError) as error:
        st.error(f"Artifacts unavailable in {directory}. Run `churn run` or `churn demo` first. {error}")
        st.stop()
    url = base_url()
    health = api_health(url)
    metrics = data["metrics"] or {}
    threshold = health.get("threshold") or metrics.get("metrics", {}).get("threshold", 0.5)
    summary = data["summary"]
    overall = (data["eda"].get("kpis", {}).get("churn_rate", {}).get("value")
               or (summary.churned.sum() / summary.customers.sum() if summary is not None else 0.2))
    return SimpleNamespace(**data, directory=directory, url=url, health=health,
                           api_ok=health.get("status") == "ready", threshold=threshold,
                           overall_churn=overall,
                           segment_names=dict(zip(data["profiles"].segment_id,
                                                  data["profiles"].segment_name)))


# ---------------------------------------------------------------- formatting
def pct(value, digits=1):
    return "–" if value is None else f"{100 * value:.{digits}f}%"


def money(value):
    return f"{value:,.0f}"


def esc(value):
    return html.escape(str(value))


def html_block(markup):
    st.markdown(markup, unsafe_allow_html=True)


def short_version(version):
    return version.split("-", 3)[-1] if version else "unknown"


def label_batch(batch_id):
    return batch_id.split("_", 2)[-1].replace("_", " ").capitalize()


def route_badge(route):
    name, color, background = ROUTES.get(route, (route, INK, GRID))
    return f'<span class="route" style="color:{color};background:{background}">{esc(name)}</span>'


def app_bar(title, subtitle, ctx):
    """Page title on the left; on the right, only a warning when something needs attention."""
    pills = []
    if not ctx.api_ok:
        pills.append('<span class="pill bad" title="Render free tier sleeps when idle; the first '
                     'scoring request wakes it">● API asleep / offline</span>')
    if ctx.health.get("mode") == "demo":
        pills.append('<span class="pill warn">demo data</span>')
    html_block(f'<div class="appbar"><div><h2>{esc(title)}</h2><div class="sub">{esc(subtitle)}'
               f'</div></div><div class="right">{"".join(pills)}</div></div>')


# ---------------------------------------------------------------- customer building blocks
def profile_card(record, title="Customer profile", note="Kaggle base fields used by the model"):
    fields = [("Country", record.country), ("Gender", record.gender), ("Age", int(record.age)),
              ("Tenure", f"{int(record.tenure)} years"), ("Products", int(record.products_number)),
              ("Active member", "Yes" if record.active_member else "No"),
              ("Balance", money(record.balance)), ("Est. salary", money(record.estimated_salary)),
              ("Credit score", int(record.credit_score)),
              ("Credit card", "Yes" if record.credit_card else "No")]
    html_block(f'<div class="card"><h4>{esc(title)}</h4><div class="muted">{esc(note)}</div>'
               '<div class="grid2">' + "".join(
                   f'<div class="field"><div class="k">{k}</div><div class="v">{esc(v)}</div></div>'
                   for k, v in fields) + "</div></div>")


def trait_chips(record, ctx):
    eda = ctx.eda
    groups = [(eda.get("churn_rate_by_country", {}).get(record.country), record.country),
              (eda.get("churn_rate_by_products", {}).get(str(int(record.products_number))),
               f"{int(record.products_number)} product(s)"),
              (eda.get("churn_rate_by_active_member", {}).get(str(int(record.active_member))),
               "active" if record.active_member else "inactive")]
    chips = []
    for rate, name in groups:
        if rate is None:
            continue
        kind = ("up" if rate > ctx.overall_churn * 1.15 else
                "down" if rate < ctx.overall_churn * .85 else "flat")
        chips.append(f'<span class="chip {kind}">{esc(name)} · {rate:.0%} churn</span>')
    if chips:
        html_block('<div class="muted" style="margin:2px 0 6px">Historical churn of customers '
                   'sharing each trait (context, not the model\'s explanation)</div>' + "".join(chips))


def suggested_play(record, prediction, segment_description=""):
    """Rule-based next best action. Transparent rules, not a measured uplift model."""
    if prediction.get("ood"):
        return ("Manual review", "Profile is outside the training data, so the score is unreliable.",
                ["Verify the record with the branch (data-entry error?)",
                 "Decide contact by hand; do not use the automatic offer"])
    if int(record.unresolved_cases_6m) > 0:
        return ("Service recovery first", "An open service case is the first thing to fix.",
                ["Resolve the open case and confirm with the customer",
                 "Offer retention only after the case is closed"])
    if not prediction.get("at_risk"):
        return ("No action", "Below the decision threshold: keep in the normal journey.",
                ["No outbound call this week", "Re-scored with next week's batch"])
    if int(record.products_number) >= 3:
        return ("Product review call", "Holders of 3–4 products churned most in history.",
                ["Check for overlapping products or fees the customer does not use",
                 "Offer to consolidate products; record the reason if they decline"])
    if not int(record.active_member):
        return ("Re-activation", "Inactive members churn about twice as often as active ones.",
                ["Walk through the mobile app and set up a regular payment",
                 "Offer a fee waiver for three months of activity"])
    if float(record.balance) >= 100_000:
        return ("Relationship manager call", "High balance at risk: personal contact first.",
                ["Book a review with a relationship manager",
                 "Discuss savings rate and fee package"])
    return ("Loyalty check-in", segment_description or "Short satisfaction call.",
            ["Ask about recent experience and open needs", "Offer the segment's retention pilot"])


def play_card(play):
    title, why, steps = play
    html_block(f'<div class="play"><div class="muted">Suggested play · rule-based, not a measured '
               f'uplift</div><div class="t">{esc(title)}</div><div class="muted" style="color:{INK}">'
               f'{esc(why)}</div><ul>' + "".join(f"<li>{esc(s)}</li>" for s in steps) + "</ul></div>")


# ---------------------------------------------------------------- charts
def chart(spec, height=None):
    """Shared chart styling: recessive axes, light grid, no frame, text in text inks."""
    if height:
        spec = spec.properties(height=height)
    spec = (spec.configure(background="transparent", font="Source Sans Pro, sans-serif")
            .configure_view(stroke=None)
            .configure_axis(labelColor=MUTED, titleColor=MUTED, gridColor=GRID,
                            domainColor="#D0D7E2", tickColor="#D0D7E2", labelFontSize=12,
                            titleFontSize=12, titleFontWeight="normal")
            .configure_legend(labelColor=INK, titleColor=MUTED, labelFontSize=12,
                              orient="top", symbolType="circle")
            .configure_header(labelColor=INK, titleColor=MUTED, labelFontSize=12)
            .configure_title(color=INK, fontSize=13, fontWeight=600, anchor="start"))
    st.altair_chart(spec, width="stretch", theme=None)


def gains_chart(gains, marker, height=300):
    data = pd.DataFrame(gains).assign(captured=lambda d: 100 * d.captured)
    data = pd.concat([pd.DataFrame({"contacted": [0], "captured": [0.0]}), data])
    x = alt.X("contacted:Q", title="Customers contacted, highest score first (%)",
              scale=alt.Scale(domain=[0, 100]))
    y = alt.Y("captured:Q", title="Past churners reached (%)", scale=alt.Scale(domain=[0, 100]))
    tips = [alt.Tooltip("contacted:Q", title="Contacted (%)"),
            alt.Tooltip("captured:Q", title="Churners reached (%)", format=".1f")]
    model = alt.Chart(data).mark_line(color=BRAND, strokeWidth=2.5).encode(x=x, y=y)
    hover = alt.Chart(data).mark_point(size=120, opacity=0).encode(x=x, y=y, tooltip=tips)
    diagonal = pd.DataFrame({"contacted": [0, 100], "captured": [0, 100]})
    random = alt.Chart(diagonal).mark_line(color=NEUTRAL, strokeDash=[5, 4],
                                           strokeWidth=1.5).encode(x="contacted:Q", y="captured:Q")
    picked = data.loc[data.contacted == marker]
    rule = alt.Chart(picked).mark_rule(color=ACCENT, strokeWidth=1.5).encode(x="contacted:Q")
    point = alt.Chart(picked).mark_point(filled=True, size=110, color=ACCENT, stroke="#fff",
                                         strokeWidth=2).encode(x=x, y=y, tooltip=tips)
    notes = pd.DataFrame({"contacted": [52, 72], "captured": [78, 64],
                          "text": ["Model ranking", "Random contact"]})
    text = alt.Chart(notes).mark_text(align="left", fontSize=12, color=INK).encode(
        x="contacted:Q", y="captured:Q", text="text:N")
    chart(alt.layer(random, model, hover, rule, point, text), height)


def driver_chart(rates, overall, title, order=None):
    data = pd.DataFrame({"group": list(rates), "rate": list(rates.values())})
    data["above"] = data.rate > overall
    bars = alt.Chart(data).mark_bar(cornerRadiusEnd=4, height=22).encode(
        y=alt.Y("group:N", title=None, sort=order or "-x",
                axis=alt.Axis(labelColor=INK, ticks=False, domain=False)),
        x=alt.X("rate:Q", title=None, axis=alt.Axis(format="%", tickCount=4)),
        color=alt.condition("datum.above", alt.value(ACCENT), alt.value(NEUTRAL)),
        tooltip=[alt.Tooltip("group:N", title=title),
                 alt.Tooltip("rate:Q", title="Historical churn", format=".1%")])
    labels = bars.mark_text(align="left", dx=5, fontSize=12, color=INK).encode(
        text=alt.Text("rate:Q", format=".0%"), color=alt.value(INK))
    average = alt.Chart(pd.DataFrame({"rate": [overall]})).mark_rule(
        color=INK, strokeDash=[3, 3], strokeWidth=1).encode(x="rate:Q")
    chart(alt.layer(bars, labels, average).properties(title=title), height=34 * len(data) + 30)


def risk_bar(value, threshold):
    bands = pd.DataFrame({"start": [0, threshold], "end": [threshold, 1],
                          "band": ["Below threshold", "At risk"]})
    background = alt.Chart(bands).mark_bar(height=22, cornerRadius=6).encode(
        x=alt.X("start:Q", scale=alt.Scale(domain=[0, 1]), title=None,
                axis=alt.Axis(format="%", values=[0, .25, .5, .75, 1], grid=False)),
        x2="end:Q",
        color=alt.Color("band:N", scale=alt.Scale(domain=["Below threshold", "At risk"],
                                                  range=["#E6EEF3", "#FBE1D3"]), legend=None),
        tooltip=[alt.Tooltip("band:N", title="Zone")])
    bar = alt.Chart(pd.DataFrame({"start": [0], "score": [value]})).mark_bar(
        height=10, cornerRadius=4, color=ACCENT if value >= threshold else BRAND).encode(
        x="start:Q", x2="score:Q", tooltip=[alt.Tooltip("score:Q", title="Risk", format=".3f")])
    tick = alt.Chart(pd.DataFrame({"t": [threshold]})).mark_rule(color=INK, strokeWidth=2).encode(
        x="t:Q", tooltip=[alt.Tooltip("t:Q", title="Decision threshold")])
    chart(alt.layer(background, bar, tick), height=64)


def score_card(prediction, ctx, source="Live score from the API"):
    color = SEGMENT_COLORS.get(prediction.get("segment_id"), BRAND)
    segment = prediction.get("segment_name") or ctx.segment_names.get(prediction.get("segment_id"), "")
    html_block(f"""<div class="card"><div style="display:flex;justify-content:space-between;
align-items:flex-start;gap:12px"><div><div class="muted">Churn risk score</div>
<div class="score">{prediction['risk_score']:.2f}</div></div>
<div style="text-align:right"><div class="muted" style="margin-bottom:6px">Route</div>
{route_badge(prediction.get('route'))}</div></div>
<div class="muted" style="margin-top:10px"><span class="dot" style="background:{color}"></span>
<b style="color:{INK}">{esc(segment)}</b> segment · {esc(source)}</div></div>""")
    risk_bar(prediction["risk_score"], ctx.threshold)
    st.caption(f"Black tick = decision threshold {ctx.threshold:.2f}. The score ranks customers by "
               "similarity to past churners; it is not a guaranteed probability of leaving.")
