"""Bank-staff retention workbench. Run from repository root: streamlit run app/streamlit_app.py."""
import html
import json
import os
from pathlib import Path

import altair as alt
import httpx
import pandas as pd
import streamlit as st

from churn_capstone.contracts import CONTRACT_VERSION, FeatureRow, SegmentProfile, read_table
from churn_capstone.ood import check_ood

st.set_page_config(page_title="Retention Workbench", page_icon=":material/savings:", layout="wide",
                   initial_sidebar_state="collapsed")
base_url = os.getenv("CHURN_API_URL", "http://127.0.0.1:8000").rstrip("/")
directory = Path(os.getenv("CHURN_ARTIFACT_DIR", "artifacts/project"))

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
KIND_LABELS = {"xgboost": "XGBoost", "hist_gradient_boosting": "Gradient boosting (HGB)",
               "random_forest": "Random Forest", "logistic_regression": "Logistic Regression"}
SET_LABELS = {"profile": "Profile", "profile_derived": "Profile + derived",
              "profile_behaviour": "Profile + behaviour"}

st.markdown(f"""<style>
.block-container {{padding-top: 3.2rem; padding-bottom: 3rem; max-width: 1380px;}}
.hero {{background: linear-gradient(115deg, {BRAND_DARK} 0%, {BRAND} 62%, #17808F 100%);
  border-radius: 18px; padding: 24px 30px; color: #fff; display: flex;
  justify-content: space-between; align-items: center; gap: 24px; margin-bottom: 18px;}}
.hero h1 {{color: #fff; font-size: 2rem; margin: 0; padding: 0; font-weight: 700;}}
.hero p {{color: #D3E5EC; margin: 6px 0 0; font-size: .95rem; max-width: 760px;}}
.hero .status {{text-align: right; white-space: nowrap; font-size: .82rem; color: #D3E5EC; line-height: 1.7;}}
.pill {{display: inline-block; padding: 3px 12px; border-radius: 999px; font-size: .78rem;
  font-weight: 600;}}
.kpis {{display: grid; grid-template-columns: repeat(5, 1fr); gap: 14px; margin-bottom: 8px;}}
.kpi {{background: #fff; border: 1px solid #E3E9F0; border-radius: 14px; padding: 14px 18px;
  box-shadow: 0 1px 3px rgba(15, 37, 55, .06);}}
.kpi .label {{color: {MUTED}; font-size: .72rem; text-transform: uppercase;
  letter-spacing: .06em; font-weight: 700;}}
.kpi .value {{color: {INK}; font-size: 1.75rem; font-weight: 700; line-height: 1.25;}}
.kpi .sub {{color: {MUTED}; font-size: .8rem;}}
.card {{background: #fff; border: 1px solid #E3E9F0; border-radius: 14px; padding: 18px 20px;
  box-shadow: 0 1px 3px rgba(15, 37, 55, .06); height: 100%;}}
.card h4 {{margin: 0 0 6px; color: {INK}; font-size: 1.05rem;}}
.card .muted {{color: {MUTED}; font-size: .85rem;}}
.grid2 {{display: grid; grid-template-columns: 1fr 1fr; gap: 8px 18px; margin-top: 10px;}}
.field .k {{color: {MUTED}; font-size: .72rem; text-transform: uppercase; letter-spacing: .05em;}}
.field .v {{color: {INK}; font-size: 1rem; font-weight: 600;}}
.chip {{display: inline-block; padding: 4px 11px; border-radius: 999px; font-size: .8rem;
  font-weight: 600; margin: 0 6px 6px 0; border: 1px solid transparent;}}
.chip.up {{background: #FEF0E7; color: #A3401A; border-color: #F9D3BF;}}
.chip.down {{background: #E7F4EE; color: {GOOD}; border-color: #BFE3D0;}}
.chip.flat {{background: #EEF2F6; color: {MUTED};}}
.score {{font-size: 3.2rem; font-weight: 800; line-height: 1; color: {INK};}}
.route {{display: inline-block; padding: 7px 16px; border-radius: 10px; font-weight: 700;
  font-size: .95rem;}}
.dot {{display: inline-block; width: 11px; height: 11px; border-radius: 50%;
  margin-right: 7px; vertical-align: middle;}}
.batches {{display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px;}}
.batch {{background: #fff; border: 1px solid #E3E9F0; border-radius: 14px; padding: 14px 16px;}}
.batch .name {{font-weight: 700; color: {INK}; font-size: .95rem; margin: 6px 0 2px;}}
.batch .stats {{color: {MUTED}; font-size: .8rem; margin-bottom: 8px;}}
.batch .action {{color: {INK}; font-size: .8rem; margin-top: 6px;}}
.flow {{display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin: 6px 0 14px;}}
.step {{background: #fff; border: 1px solid #D5E3EA; color: {BRAND_DARK}; border-radius: 10px;
  padding: 8px 12px; font-size: .82rem; font-weight: 600;}}
.step.hot {{background: {BRAND}; color: #fff; border-color: {BRAND};}}
.arrow {{color: {NEUTRAL}; font-weight: 700;}}
.version {{background: #fff; border: 1px solid #E3E9F0; border-radius: 14px; padding: 14px 16px;}}
.version.live {{border: 2px solid {BRAND};}}
div[data-testid="stTabs"] button p {{font-size: .98rem; font-weight: 600;}}
@media (max-width: 1100px) {{ .kpis {{grid-template-columns: repeat(2, 1fr);}} }}
</style>""", unsafe_allow_html=True)


# ---------------------------------------------------------------- data access
@st.cache_data
def load_tables(path: str):
    root = Path(path)
    lookup = root / "lookup_features.csv"
    features = read_table(lookup if lookup.exists() else root / "features.csv", FeatureRow)
    profiles = read_table(root / "segment_profiles.csv", SegmentProfile)
    return features, profiles


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def read_csv(name):
    try:
        return pd.read_csv(directory / name, dtype={"customer_id": "string"})
    except OSError:
        return None


@st.cache_data(ttl=60, show_spinner=False)
def api_health(url):
    try:
        response = httpx.get(f"{url}/health", timeout=60)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPError as error:
        return {"status": f"unreachable: {error}"}


@st.cache_data(ttl=600, show_spinner=False)
def score(url, payload_json):
    """Score through the API. Errors are raised, so a cold start is retried, never cached."""
    response = httpx.post(f"{url}/predict", timeout=60, json={
        "contract_version": CONTRACT_VERSION, "customers": json.loads(payload_json)})
    response.raise_for_status()
    return response.json()["predictions"][0]


def payload(frame):
    return json.dumps(frame.astype(object).to_dict("records"), default=str)


# ---------------------------------------------------------------- formatting helpers
def pct(value, digits=1):
    return "–" if value is None else f"{100 * value:.{digits}f}%"


def money(value):
    return f"{value:,.0f}"


def label_batch(batch_id):
    return batch_id.split("_", 2)[-1].replace("_", " ").capitalize()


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
            .configure_header(labelColor=INK, titleColor=MUTED, labelFontSize=12))
    st.altair_chart(spec, width="stretch", theme=None)


def html_block(markup):
    st.markdown(markup, unsafe_allow_html=True)


def route_badge(route):
    name, color, background = ROUTES.get(route, (route, INK, GRID))
    return f'<span class="route" style="color:{color};background:{background}">{name}</span>'


# ---------------------------------------------------------------- charts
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
    point = alt.Chart(picked).mark_point(filled=True, size=110, color=ACCENT,
                                         stroke="#fff", strokeWidth=2).encode(x=x, y=y,
                                                                              tooltip=tips)
    notes = pd.DataFrame({"contacted": [52, 72], "captured": [78, 64],
                          "text": ["Model ranking", "Random contact"]})
    text = alt.Chart(notes).mark_text(align="left", fontSize=12, color=INK).encode(
        x="contacted:Q", y="captured:Q", text="text:N")
    chart(alt.layer(random, model, hover, rule, point, text), height)


def driver_chart(rates, overall, title, order=None):
    data = pd.DataFrame({"group": list(rates), "rate": list(rates.values())})
    data["above"] = data.rate > overall
    sort = order or "-x"
    bars = alt.Chart(data).mark_bar(cornerRadiusEnd=4, height=22).encode(
        y=alt.Y("group:N", title=None, sort=sort, axis=alt.Axis(labelColor=INK, ticks=False,
                                                                 domain=False)),
        x=alt.X("rate:Q", title=None, axis=alt.Axis(format="%", tickCount=4)),
        color=alt.condition("datum.above", alt.value(ACCENT), alt.value(NEUTRAL)),
        tooltip=[alt.Tooltip("group:N", title=title),
                 alt.Tooltip("rate:Q", title="Historical churn", format=".1%")])
    labels = bars.mark_text(align="left", dx=5, fontSize=12, color=INK).encode(
        text=alt.Text("rate:Q", format=".0%"), color=alt.value(INK))
    average = alt.Chart(pd.DataFrame({"rate": [overall]})).mark_rule(
        color=INK, strokeDash=[3, 3], strokeWidth=1).encode(x="rate:Q")
    chart(alt.layer(bars, labels, average).properties(title=alt.Title(
        title, anchor="start", color=INK, fontSize=14, fontWeight=600)),
        height=34 * len(data) + 30)


def risk_bar(value, threshold):
    bands = pd.DataFrame({"start": [0, threshold], "end": [threshold, 1],
                          "band": ["Below threshold", "At risk"]})
    background = alt.Chart(bands).mark_bar(height=30, cornerRadius=6).encode(
        x=alt.X("start:Q", scale=alt.Scale(domain=[0, 1]), title=None,
                axis=alt.Axis(format="%", values=[0, .25, .5, .75, 1], grid=False)),
        x2="end:Q",
        color=alt.Color("band:N", scale=alt.Scale(domain=["Below threshold", "At risk"],
                                                  range=["#E6EEF3", "#FBE1D3"]), legend=None),
        tooltip=[alt.Tooltip("band:N", title="Zone")])
    bar = alt.Chart(pd.DataFrame({"start": [0], "score": [value]})).mark_bar(
        height=12, cornerRadius=4, color=ACCENT if value >= threshold else BRAND).encode(
        x="start:Q", x2="score:Q", tooltip=[alt.Tooltip("score:Q", title="Risk", format=".3f")])
    tick = alt.Chart(pd.DataFrame({"t": [threshold]})).mark_rule(color=INK, strokeWidth=2).encode(
        x="t:Q", tooltip=[alt.Tooltip("t:Q", title="Decision threshold")])
    chart(alt.layer(background, bar, tick), height=56)
    st.caption(f"Black tick = decision threshold {threshold:.2f}; above it the customer is at "
               "risk.")


# ---------------------------------------------------------------- load everything
try:
    features, profiles = load_tables(str(directory))
except (OSError, ValueError) as error:
    st.error(f"Artifacts unavailable in {directory}. Run `churn run` or `churn demo` first. {error}")
    st.stop()

health = api_health(base_url)
mode = health.get("mode", "unknown")
api_ok = health.get("status") == "ready"
eda = read_json(directory / "eda_summary.json") or {}
card = read_json(directory / "model_card.json")
metrics = read_json(directory / "classifier_metrics.json")
history = read_json(directory / "monitoring" / "monitoring_history.json")
registry = read_json(directory.parent / "model_registry.json")
ood_profile = read_json(directory / "ood_profile.json")
summary = read_csv("segment_summary.csv")
predictions = read_csv("predictions.csv")
threshold = health.get("threshold") or (metrics or {}).get("metrics", {}).get("threshold", 0.5)
overall_churn = (eda.get("kpis", {}).get("churn_rate", {}).get("value")
                 or (summary.churned.sum() / summary.customers.sum() if summary is not None else 0.2))
profile_by_id = profiles.set_index("segment_id")

portfolio = features.copy()
if predictions is not None:
    portfolio = portfolio.merge(predictions[["customer_id", "risk_score", "segment_id"]],
                                on="customer_id", how="left")
if ood_profile and "risk_score" in portfolio:
    try:
        portfolio = portfolio.merge(check_ood(portfolio, ood_profile)[["customer_id", "ood"]],
                                    on="customer_id", how="left")
    except (KeyError, ValueError):
        pass
portfolio["ood"] = portfolio.get("ood", pd.Series(False, index=portfolio.index)).fillna(False) \
    .astype(bool)

# ---------------------------------------------------------------- header
version = (health.get("model_versions") or {}).get("classifier", "")
short_version = version.split("-", 3)[-1] if version else "unknown"
status_pill = (f'<span class="pill" style="background:#DCFAE6;color:{GOOD}">● API live</span>'
               if api_ok else
               f'<span class="pill" style="background:#FEE4E2;color:{CRITICAL}">● API offline</span>')
html_block(f"""<div class="hero"><div>
<h1>Retention Workbench</h1>
<p>Who should the retention team call first, and with what? Risk scores rank customers by their
similarity to past churners; segments describe how they use the bank.</p></div>
<div class="status">{status_pill}<br>model <b>{html.escape(short_version)}</b><br>
threshold <b>{threshold:.2f}</b><br>{'demo data' if mode == 'demo' else 'simulated behaviour'}</div></div>""")
if mode == "demo":
    st.warning("Demo mode: fictional data and fixture models.")

test = (card or {}).get("selected", {}).get("test", {})
gains = (card or {}).get("gains_test")
alerts_last = [b for b in (history or {}).get("batches", []) if b.get("alerts")]
kpis = [
    ("Customers", f"{eda.get('customers', len(features)):,}", "Kaggle bank portfolio"),
    ("Historical churn", pct(overall_churn), "static label, no date"),
    ("Ranking quality", f"{test.get('roc_auc', (metrics or {}).get('metrics', {}).get('roc_auc', 0)):.3f}",
     "ROC-AUC on held-out test" if test else "ROC-AUC on validation"),
    ("Top 10% contacted", pct(test.get("capture_at_10"), 0) if test else "–",
     f"of churners reached · {test.get('lift_at_10', 0):.1f}× random" if test else "run model selection"),
    ("Monitoring", f"{len((history or {}).get('batches', []))} batches",
     f"{len(alerts_last)} raised alerts" if history else "no run yet"),
]
html_block('<div class="kpis">' + "".join(
    f'<div class="kpi"><div class="label">{k}</div><div class="value">{v}</div>'
    f'<div class="sub">{s}</div></div>' for k, v, s in kpis) + "</div>")

with st.sidebar:
    st.subheader("Service status")
    st.write(f"API: `{health.get('status')}` · mode `{mode}`")
    for role, name in (health.get("model_versions") or {}).items():
        st.caption(f"{role}: `{name.split('-', 3)[-1]}`")
    if health.get("trained_at"):
        st.caption(f"trained {health['trained_at'][:10]} · data `{health.get('data_version')}`")
    if health.get("ood_check"):
        st.caption(f"OOD check: {health['ood_check'].get('policy')}")
    st.caption(f"API URL: {base_url}")
    st.divider()
    st.caption("Churn label is static and undated; behaviour fields are simulated. Scores rank "
               "customers for review: they are not next-quarter probabilities and do not measure "
               "the effect of any offer.")

overview_tab, lookup_tab, queue_tab, segment_tab, model_tab, monitor_tab = st.tabs(
    ["Overview", "Customer lookup", "Retention queue", "Segments", "Model",
     "Monitoring & lifecycle"])

# ---------------------------------------------------------------- overview
with overview_tab:
    left, right = st.columns([1, 1.15], gap="large")
    with left:
        st.markdown("#### Where churn concentrates")
        st.caption(f"Historical churn by group; dashed line = portfolio average "
                   f"{pct(overall_churn)}. Orange groups are above average.")
        if eda.get("churn_rate_by_country"):
            driver_chart(eda["churn_rate_by_country"], overall_churn, "Country")
        if eda.get("churn_rate_by_products"):
            products = {f"{k} product{'s' if k != '1' else ''}": v
                        for k, v in eda["churn_rate_by_products"].items()}
            driver_chart(products, overall_churn, "Products held", order=list(products))
        if eda.get("churn_rate_by_active_member"):
            active = {"Inactive member" if k == "0" else "Active member": v
                      for k, v in eda["churn_rate_by_active_member"].items()}
            driver_chart(active, overall_churn, "Activity")
    with right:
        st.markdown("#### Contact capacity planner")
        if gains:
            share = st.slider("Share of customers the team can contact", 5, 50, 10, 5,
                              format="%d%%")
            reached = gains[share - 1]["captured"]
            customers = eda.get("customers", 10000)
            churners = round(customers * overall_churn)
            a, b, c = st.columns(3)
            a.metric("Calls", f"{customers * share // 100:,}", help="Share × portfolio size")
            b.metric("Past churners reached", pct(reached, 0),
                     f"≈ {round(reached * churners):,} of {churners:,}", delta_color="off", delta_arrow="off")
            c.metric("Lift vs random calling", f"{reached / (share / 100):.1f}×",
                     f"random reaches {share}%", delta_color="off", delta_arrow="off")
            gains_chart(gains, share, height=330)
            st.caption("Measured on 2,000 held-out test customers never used for training or "
                       "model choice; projected to the full portfolio.")
        else:
            st.info("Model card not found: run `scripts/build_deploy_bundle.py`.")

# ---------------------------------------------------------------- customer lookup
with lookup_tab:
    filters = {"All customers": portfolio}
    if "risk_score" in portfolio:
        filters = {"Highest risk first": portfolio.sort_values("risk_score", ascending=False),
                   "All customers": portfolio}
        if portfolio.ood.any():
            filters["Unusual profiles"] = portfolio.loc[portfolio.ood]
    view = st.segmented_control("Browse", list(filters), default=list(filters)[0],
                                key="browse") or list(filters)[0]
    pool = filters[view]
    by_id = pool.set_index("customer_id")

    def describe(customer_id):
        row = by_id.loc[customer_id]
        text = f"{customer_id} · {row.country} · {row.gender} · {int(row.age)} y"
        if "risk_score" in by_id and pd.notna(row.risk_score):
            text += f" · risk {row.risk_score:.2f}"
        return text

    selected_id = st.selectbox("Customer", pool.customer_id.tolist(), format_func=describe)
    selected = features.loc[features.customer_id == selected_id]
    record = selected.iloc[0]

    profile_col, score_col = st.columns([1, 1.35], gap="large")
    with profile_col:
        fields = [("Country", record.country), ("Gender", record.gender),
                  ("Age", int(record.age)), ("Tenure", f"{int(record.tenure)} years"),
                  ("Products", int(record.products_number)),
                  ("Active member", "Yes" if record.active_member else "No"),
                  ("Balance", money(record.balance)),
                  ("Estimated salary", money(record.estimated_salary)),
                  ("Credit score", int(record.credit_score)),
                  ("Credit card", "Yes" if record.credit_card else "No")]
        html_block('<div class="card"><h4>Customer profile</h4>'
                   '<div class="muted">Kaggle base fields used by the model</div><div class="grid2">'
                   + "".join(f'<div class="field"><div class="k">{k}</div>'
                             f'<div class="v">{html.escape(str(v))}</div></div>' for k, v in fields)
                   + "</div></div>")
        chips = []
        groups = [(eda.get("churn_rate_by_country", {}).get(record.country), record.country),
                  (eda.get("churn_rate_by_products", {}).get(str(int(record.products_number))),
                   f"{int(record.products_number)} product(s)"),
                  (eda.get("churn_rate_by_active_member", {}).get(str(int(record.active_member))),
                   "active" if record.active_member else "inactive")]
        for rate, name in groups:
            if rate is None:
                continue
            kind = "up" if rate > overall_churn * 1.15 else "down" if rate < overall_churn * .85 \
                else "flat"
            chips.append(f'<span class="chip {kind}">{html.escape(str(name))} · {rate:.0%} churn</span>')
        if chips:
            st.markdown("")
            html_block('<div class="muted" style="font-size:.85rem;margin-bottom:6px">'
                       'Historical churn of customers sharing each trait (context, not the '
                       'model\'s explanation)</div>' + "".join(chips))

    with score_col:
        try:
            prediction = score(base_url, payload(selected))
        except (httpx.HTTPError, KeyError, ValueError, IndexError) as error:
            prediction = None
            st.error(f"Scoring unavailable. Check API health and artifact versions. {error}")
            st.button("Retry scoring", on_click=score.clear)
        if prediction:
            segment = profile_by_id.loc[prediction["segment_id"]]
            color = SEGMENT_COLORS.get(prediction["segment_id"], BRAND)
            html_block(f"""<div class="card"><div style="display:flex;justify-content:space-between;
align-items:flex-start;gap:12px"><div><div class="muted">Churn risk score</div>
<div class="score">{prediction['risk_score']:.2f}</div></div>
<div style="text-align:right"><div class="muted" style="margin-bottom:6px">Route</div>
{route_badge(prediction.get('route'))}</div></div>
<div class="muted" style="margin-top:12px"><span class="dot" style="background:{color}"></span>
<b style="color:{INK}">{html.escape(prediction['segment_name'])}</b> segment</div></div>""")
            risk_bar(prediction["risk_score"], threshold)
            if prediction.get("ood"):
                st.error("**Outside the training data.** Tree models cannot extrapolate, so this "
                         "score is not reliable; the customer goes to manual review, not the "
                         "automatic queue.\n\n- " + "\n- ".join(prediction["ood_reasons"]))
            elif record.unresolved_cases_6m > 0:
                st.warning("**Next step:** resolve the open service case before any retention "
                           "offer.")
            elif prediction["at_risk"]:
                st.success(f"**Next step:** eligible for the segment's retention pilot "
                           f"(check consent and contact cap first). {segment.description}")
            else:
                st.info("**Next step:** no action; keep the customer in the normal journey.")

    st.markdown("##### Behaviour, last 6 months (simulated)")
    if summary is not None:
        weights = summary.customers / summary.customers.sum()
        average = {c: float((summary[f"mean_{c}"] * weights).sum())
                   for c in ("app_active_days_6m", "inflow_months", "transaction_count_6m",
                             "failed_payments_6m")}
    else:
        average = {}
    tiles = [("App-active days", "app_active_days_6m", "normal"),
             ("Months with inflow", "inflow_months", "normal"),
             ("Transactions", "transaction_count_6m", "normal"),
             ("Failed payments", "failed_payments_6m", "inverse"),
             ("Open service cases", "unresolved_cases_6m", "inverse")]
    for column, (name, field, direction) in zip(st.columns(len(tiles)), tiles):
        value = float(record[field])
        delta = f"{value - average[field]:+.1f} vs average" if field in average else None
        column.metric(name, f"{value:g}", delta, delta_color=direction, border=True)

    with st.expander("What-if: edit the profile and rescore (try values outside the training data)",
                     icon=":material/science:"):
        with st.form("what_if", border=False):
            e1, e2, e3, e4 = st.columns(4)
            edited = {
                "balance": e1.number_input("Balance", 0.0, 1e9, float(record.balance),
                                           step=10000.0),
                "age": e2.number_input("Age", 18, 100, int(record.age)),
                "credit_score": e3.number_input("Credit score", 300, 850, int(record.credit_score)),
                "estimated_salary": e4.number_input("Estimated salary", 0.0, 1e9,
                                                    float(record.estimated_salary), step=1000.0),
            }
            submitted = st.form_submit_button("Score edited customer", type="primary")
        if submitted:
            row = selected.copy()
            for column, value in edited.items():
                row[column] = value
            try:
                result = score(base_url, payload(row))
            except (httpx.HTTPError, KeyError, ValueError, IndexError) as error:
                st.error(f"Scoring unavailable. Check API health and artifact versions. {error}")
            else:
                a, b, c = st.columns([1, 1, 2])
                before = prediction["risk_score"] if prediction else None
                a.metric("Edited risk", f"{result['risk_score']:.3f}",
                         f"{result['risk_score'] - before:+.3f} vs original" if before is not None
                         else None, delta_color="inverse")
                b.markdown("Route<br>" + route_badge(result.get("route")), unsafe_allow_html=True)
                if result.get("ood"):
                    c.error("Outside the training data → manual review.\n\n- "
                            + "\n- ".join(result["ood_reasons"]))
                else:
                    c.success("Within the training range: the score can be used as usual.")

# ---------------------------------------------------------------- retention queue
with queue_tab:
    if "risk_score" not in portfolio:
        st.info("Precomputed scores not found.")
    else:
        st.markdown("#### This week's call list")
        st.caption("Scores precomputed by the production model for the 2,000 held-out customers. "
                   "Unusual profiles are kept out of the automatic queue and listed for manual "
                   "review.")
        c1, c2, c3 = st.columns([1.3, 1, 1])
        capacity = c1.slider("Calls the team can make", 25, 500, 200, 25)
        segment_names = dict(zip(profiles.segment_id, profiles.segment_name))
        chosen = c2.multiselect("Segment", list(segment_names), default=list(segment_names),
                                format_func=segment_names.get)
        countries = sorted(portfolio.country.unique())
        picked = c3.multiselect("Country", countries, default=countries)
        candidates = portfolio.loc[portfolio.segment_id.isin(chosen)
                                   & portfolio.country.isin(picked)]
        flagged = candidates.loc[candidates.risk_score >= threshold]
        unusual = flagged.loc[flagged.ood]
        queue = flagged.drop(unusual.index).sort_values("risk_score", ascending=False)
        calls = queue.head(capacity)
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("At risk (above threshold)", f"{len(flagged):,}",
                  f"{len(flagged) / max(len(candidates), 1):.0%} of selection", delta_color="off", delta_arrow="off",
                  border=True)
        m2.metric("On this week's list", f"{len(calls):,}",
                  f"{max(len(queue) - len(calls), 0):,} wait for next week", delta_color="off", delta_arrow="off",
                  border=True)
        m3.metric("Expected past-churner look-alikes", f"{calls.risk_score.sum():,.0f}",
                  "sum of calibrated scores", delta_color="off", delta_arrow="off", border=True)
        m4.metric("Manual review", f"{len(unusual):,}", "outside training data",
                  delta_color="off", delta_arrow="off", border=True)
        table_col, chart_col = st.columns([1.5, 1], gap="large")
        with table_col:
            shown = calls.assign(
                segment=calls.segment_id.map(segment_names),
                service=calls.unresolved_cases_6m.gt(0).map({True: "Fix open case first",
                                                             False: ""}),
                active=calls.active_member.map({1: "Yes", 0: "No"}))
            columns = ["customer_id", "risk_score", "segment", "country", "age",
                       "products_number", "active", "balance", "service"]
            st.dataframe(shown[columns], hide_index=True, height=420, column_config={
                "customer_id": "Customer",
                "risk_score": st.column_config.ProgressColumn("Risk", min_value=0, max_value=1,
                                                              format="%.2f"),
                "segment": "Segment", "country": "Country", "age": "Age",
                "products_number": "Products", "active": "Active",
                "balance": st.column_config.NumberColumn("Balance", format="%,.0f"),
                "service": "Note"})
            st.download_button("Download call list (CSV)", shown[columns].to_csv(index=False),
                               file_name="retention_call_list.csv", mime="text/csv",
                               icon=":material/download:")
        with chart_col:
            st.markdown("**Risk distribution by segment**")
            dist = candidates.assign(segment=candidates.segment_id.map(segment_names),
                                     band=(candidates.risk_score.clip(upper=.999) // .05 * .05)
                                     .round(2))
            counts = dist.groupby(["band", "segment"], as_index=False).size()
            counts["band_end"] = counts.band + .05
            names = [segment_names[s] for s in segment_names]
            bars = alt.Chart(counts).mark_bar(binSpacing=2).encode(
                x=alt.X("band:Q", bin="binned", title="Risk score",
                        scale=alt.Scale(domain=[0, 1])),
                x2="band_end:Q",
                y=alt.Y("size:Q", title="Customers", stack=True),
                color=alt.Color("segment:N", title=None, scale=alt.Scale(
                    domain=names, range=[SEGMENT_COLORS.get(s, BRAND) for s in segment_names])),
                tooltip=[alt.Tooltip("segment:N", title="Segment"),
                         alt.Tooltip("band:Q", title="Score from", format=".2f"),
                         alt.Tooltip("size:Q", title="Customers")])
            rule = alt.Chart(pd.DataFrame({"t": [threshold]})).mark_rule(
                color=INK, strokeDash=[4, 3]).encode(x="t:Q")
            label = alt.Chart(pd.DataFrame({"t": [threshold], "y": [counts["size"].max()]})
                              ).mark_text(align="left", dx=5, color=INK, fontSize=11).encode(
                x="t:Q", y="y:Q", text=alt.value(f"threshold {threshold:.2f}"))
            chart(alt.layer(bars, rule, label), height=380)

# ---------------------------------------------------------------- segments
with segment_tab:
    if summary is None:
        st.info("Segment summary not found.")
    else:
        merged = summary.merge(profiles, on="segment_id")
        cols = st.columns(len(merged), gap="large")
        for column, (_, seg) in zip(cols, merged.iterrows()):
            color = SEGMENT_COLORS.get(seg.segment_id, BRAND)
            column.markdown(f"""<div class="card"><div class="muted"><span class="dot"
style="background:{color}"></span>{seg.customers:,} training customers ·
{seg.customers / merged.customers.sum():.0%}</div>
<h4 style="font-size:1.3rem;margin-top:8px">{html.escape(seg.segment_name)}</h4>
<div style="display:flex;gap:28px;margin:8px 0 10px">
<div><div class="muted">Historical churn</div><div class="score" style="font-size:2.3rem;
color:{color}">{seg.churn_rate:.1%}</div></div>
<div><div class="muted">App-active days</div><div class="score" style="font-size:2.3rem">
{seg.mean_app_active_days_6m:.0f}</div></div></div>
<div class="muted" style="color:{INK}">{html.escape(seg.description)}</div></div>""",
                            unsafe_allow_html=True)
        st.markdown("")
        st.markdown("#### How the two segments behave")
        st.caption("Six-month averages of the simulated behaviour that formed the K-Means "
                   "segments. The churn label never entered the clustering; it is joined "
                   "afterwards for this description.")
        measures = {"mean_app_active_days_6m": "App-active days",
                    "mean_inflow_months": "Months with inflow",
                    "mean_transaction_count_6m": "Transactions",
                    "mean_failed_payments_6m": "Failed payments",
                    "mean_cash_withdrawal_share": "Cash-withdrawal share",
                    "mean_unresolved_case_share": "Unresolved-case share"}
        long = merged.melt(id_vars=["segment_id", "segment_name"], value_vars=list(measures),
                           var_name="measure", value_name="value")
        long["measure"] = long.measure.map(measures)
        names = merged.segment_name.tolist()
        base = alt.Chart().encode(
            x=alt.X("segment_name:N", title=None, axis=None, sort=names),
            y=alt.Y("value:Q", title=None, axis=alt.Axis(labels=False, ticks=False, grid=False,
                                                         domain=False)))
        bars = base.mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, width=46).encode(
            color=alt.Color("segment_name:N", title=None, sort=names, scale=alt.Scale(
                domain=names, range=[SEGMENT_COLORS.get(s, BRAND) for s in merged.segment_id])),
            tooltip=[alt.Tooltip("segment_name:N", title="Segment"),
                     alt.Tooltip("measure:N", title="Measure"),
                     alt.Tooltip("value:Q", title="Average", format=".2f")])
        labels = base.mark_text(dy=-8, fontSize=12, color=INK).encode(
            text=alt.Text("value:Q", format=".2~f"))
        facet = alt.layer(bars, labels, data=long).properties(width=172, height=200).facet(
            column=alt.Column("measure:N", title=None, sort=list(measures.values()),
                              header=alt.Header(labelFontWeight=600))
        ).resolve_scale(y="independent")
        chart(facet)
        st.caption("Segments overlap strongly with the recorded active-member flag: they describe "
                   "how customers use the bank (useful for journey design) rather than adding new "
                   "risk signal.")

# ---------------------------------------------------------------- model
with model_tab:
    if card:
        selected_model, baseline = card["selected"], card["baseline"]
        base = baseline["test"]
        st.markdown(f"#### {KIND_LABELS.get(selected_model['kind'], selected_model['kind'])} "
                    f"chosen from {card['candidates_evaluated']} candidates")
        st.caption("Chosen on validation PR-AUC; threshold set on validation F1; the test split "
                   "was scored once, afterwards. Deltas compare with the Logistic Regression "
                   "baseline on the same test customers.")
        tiles = [("ROC-AUC", "roc_auc", "normal"), ("PR-AUC", "pr_auc", "normal"),
                 ("Precision, top 10%", "precision_at_10", "normal"),
                 ("Recall at threshold", "recall", "normal"),
                 ("Brier score", "brier", "inverse")]
        for column, (name, key, direction) in zip(st.columns(len(tiles)), tiles):
            column.metric(name, f"{test[key]:.3f}", f"{test[key] - base[key]:+.3f} vs LR",
                          delta_color=direction, border=True)
        g_col, i_col = st.columns(2, gap="large")
        with g_col:
            st.markdown("**Cumulative gains (test)**")
            gains_chart(gains, 10, height=300)
        with i_col:
            st.markdown("**What the ranking relies on (permutation importance)**")
            imp = pd.DataFrame(card["importance"]).sort_values("importance", ascending=False)
            imp["material"] = imp.importance > .005
            bars = alt.Chart(imp).mark_bar(cornerRadiusEnd=4, height=18).encode(
                y=alt.Y("feature:N", sort="-x", title=None, axis=alt.Axis(labelColor=INK,
                                                                          ticks=False)),
                x=alt.X("importance:Q", title="Drop in validation PR-AUC when shuffled"),
                color=alt.condition("datum.material", alt.value(BRAND), alt.value(NEUTRAL)),
                tooltip=[alt.Tooltip("feature:N", title="Feature"),
                         alt.Tooltip("importance:Q", title="Importance", format=".3f"),
                         alt.Tooltip("std:Q", title="Std", format=".3f")])
            chart(bars, height=300)
            st.caption("Associations, not causes. Grey features contribute nothing measurable.")
        h_col, t_col = st.columns(2, gap="large")
        with h_col:
            st.markdown("**Model comparison (validation PR-AUC, best settings per cell)**")
            grid = pd.DataFrame(card["comparison"]).query("kind != 'dummy'")
            grid = grid.assign(model=grid.kind.map(KIND_LABELS).fillna(grid.kind),
                               features=grid.feature_set.map(SET_LABELS).fillna(grid.feature_set))
            grid["best"] = grid.val_pr_auc == grid.val_pr_auc.max()
            heat = alt.Chart(grid).mark_rect(cornerRadius=4, stroke="#fff", strokeWidth=3).encode(
                x=alt.X("features:N", title=None, sort=list(SET_LABELS.values()),
                        axis=alt.Axis(orient="top", labelAngle=0, labelColor=INK)),
                y=alt.Y("model:N", title=None, sort=list(KIND_LABELS.values()),
                        axis=alt.Axis(labelColor=INK)),
                color=alt.Color("val_pr_auc:Q", legend=None,
                                scale=alt.Scale(domain=[.4, .7], range=["#E6F0F4", BRAND_DARK])),
                tooltip=[alt.Tooltip("model:N", title="Model"),
                         alt.Tooltip("features:N", title="Feature set"),
                         alt.Tooltip("val_pr_auc:Q", title="PR-AUC", format=".3f"),
                         alt.Tooltip("val_roc_auc:Q", title="ROC-AUC", format=".3f")])
            text = heat.mark_text(fontSize=13, fontWeight=600).encode(
                text=alt.Text("val_pr_auc:Q", format=".3f"),
                color=alt.condition("datum.val_pr_auc > 0.6", alt.value("#fff"), alt.value(INK)))
            chart(alt.layer(heat, text), height=230)
            st.caption("Random baseline PR-AUC = churn rate 0.204. The top two cells differ by "
                       "less than the validation noise.")
        with t_col:
            st.markdown("**Choosing the threshold (test)**")
            sens = pd.DataFrame(selected_model["threshold_sensitivity"])
            sens_long = sens.melt(id_vars=["threshold", "flagged_share"],
                                  value_vars=["precision", "recall"], var_name="metric")
            lines = alt.Chart(sens_long).mark_line(strokeWidth=2.5, point=alt.OverlayMarkDef(
                size=60, filled=True)).encode(
                x=alt.X("threshold:Q", title="Decision threshold"),
                y=alt.Y("value:Q", title=None, scale=alt.Scale(domain=[0, 1]),
                        axis=alt.Axis(format="%")),
                color=alt.Color("metric:N", title=None, scale=alt.Scale(
                    domain=["precision", "recall"], range=[BRAND, ACCENT])),
                tooltip=[alt.Tooltip("threshold:Q", title="Threshold"),
                         alt.Tooltip("metric:N", title="Metric"),
                         alt.Tooltip("value:Q", title="Value", format=".1%"),
                         alt.Tooltip("flagged_share:Q", title="Flagged share", format=".1%")])
            rule = alt.Chart(pd.DataFrame({"t": [threshold]})).mark_rule(
                color=INK, strokeDash=[4, 3]).encode(x="t:Q")
            chart(alt.layer(lines, rule), height=230)
            st.caption(f"Dashed line: the served threshold {threshold:.2f}. Lower thresholds "
                       "reach more churners but put more loyal customers on the list.")
        st.markdown("**Fairness check: ranking quality by group (test)**")
        sub = pd.DataFrame(selected_model["subgroups"]).dropna(subset=["roc_auc"])
        names = dict(zip(profiles.segment_id, profiles.segment_name))
        sub["label"] = (sub.group.str.replace("_id", "").str.replace("_", " ").str.capitalize()
                        + ": " + sub.value.astype(str).map(lambda v: names.get(v, v)))
        dots = alt.Chart(sub).mark_circle(size=120, color=BRAND, opacity=1).encode(
            x=alt.X("roc_auc:Q", title="ROC-AUC", scale=alt.Scale(domain=[.65, 1], zero=False)),
            y=alt.Y("label:N", title=None, sort=None, axis=alt.Axis(labelColor=INK,
                                                                    labelLimit=320)),
            tooltip=[alt.Tooltip("label:N", title="Group"), alt.Tooltip("rows:Q", title="Rows"),
                     alt.Tooltip("roc_auc:Q", title="ROC-AUC", format=".3f"),
                     alt.Tooltip("churn_rate:Q", title="Churn rate", format=".1%"),
                     alt.Tooltip("flagged_share:Q", title="Flagged", format=".1%")])
        overall = alt.Chart(pd.DataFrame({"x": [test["roc_auc"]]})).mark_rule(
            color=NEUTRAL, strokeDash=[4, 3]).encode(
            x=alt.X("x:Q", scale=alt.Scale(domain=[.65, 1], zero=False)))
        chart(alt.layer(overall, dots), height=22 * len(sub) + 20)
        st.caption(f"Dashed line: overall test ROC-AUC {test['roc_auc']:.3f}.")
        st.caption("Country and gender are model inputs: Risk and Compliance must approve them "
                   "before operational use.")
    elif metrics:
        m = metrics["metrics"]
        st.write("Model version:", metrics["model_version"])
        for col, key in zip(st.columns(5), ["roc_auc", "pr_auc", "precision", "recall", "f1"]):
            col.metric(key.upper().replace("_", "-"), f"{m[key]:.3f}")
        st.caption(metrics["note"])
    else:
        st.info("Classifier metrics not found.")

# ---------------------------------------------------------------- monitoring & lifecycle
with monitor_tab:
    if not history:
        st.info("No monitoring run yet. Run `churn monitor`.")
    else:
        reference = history.get("reference", {})
        st.markdown("#### Incoming batches")
        st.caption(f"Each batch is validated, checked for unusual customers, scored and compared "
                   f"with the training reference ({pct(reference.get('flagged_share'))} flagged, "
                   f"{pct(reference.get('churn_rate'))} churn). Batch labels are simulated "
                   f"arrivals of static source labels.")
        cards = []
        for batch in history["batches"]:
            alerts = batch.get("alerts", [])
            if batch["status"] != "scored":
                icon, tone, state = "✕", CRITICAL, "Rejected"
            elif alerts:
                icon, tone, state = "!", WARN, f"{len(alerts)} alert{'s' if len(alerts) > 1 else ''}"
            else:
                icon, tone, state = "✓", GOOD, "Healthy"
            stats = (f"{batch.get('rows') or 0:,} rows · {pct(batch.get('flagged_share'), 0)} "
                     f"flagged · {pct(batch.get('ood_share'))} OOD"
                     if batch["status"] == "scored" else f"{batch.get('rows') or 0:,} rows")
            chips = "".join(f'<span class="chip up">{html.escape(a.replace("_", " "))}</span>'
                            for a in alerts)
            cards.append(f"""<div class="batch"><span class="pill" style="color:{tone};
background:{tone}14">{icon} {state}</span><div class="name">{label_batch(batch['batch_id'])}</div>
<div class="stats">{stats}</div>{chips}<div class="action">{html.escape(batch.get('action') or '')}
</div></div>""")
        html_block('<div class="batches">' + "".join(cards) + "</div>")
        scored = [b for b in history["batches"] if b["status"] == "scored"]
        if scored:
            frame = pd.DataFrame([{
                "batch": label_batch(b["batch_id"]), "flagged": b.get("flagged_share"),
                "ood": b.get("ood_share"), **{k: v for k, v in (b.get("routes") or {}).items()}}
                for b in scored])
            order = frame.batch.tolist()
            st.markdown("")
            f_col, o_col, r_col = st.columns(3, gap="large")
            with f_col:
                st.markdown("**Prediction shift: share flagged**")
                tol = history["policy"].get("flagged_share_tolerance", .1)
                ref = reference.get("flagged_share", 0)
                bars = alt.Chart(frame).mark_bar(cornerRadiusEnd=4, height=20).encode(
                    y=alt.Y("batch:N", sort=order, title=None, axis=alt.Axis(labelColor=INK)),
                    x=alt.X("flagged:Q", title=None, axis=alt.Axis(format="%")),
                    color=alt.condition(f"abs(datum.flagged - {ref}) > {tol}", alt.value(ACCENT),
                                        alt.value(BRAND)),
                    tooltip=[alt.Tooltip("batch:N"), alt.Tooltip("flagged:Q", format=".1%")])
                rule = alt.Chart(pd.DataFrame({"x": [ref]})).mark_rule(
                    color=INK, strokeDash=[4, 3]).encode(x="x:Q")
                chart(alt.layer(bars, rule), height=200)
                st.caption(f"Dashed: reference {pct(ref)}; orange = beyond ±{tol:.0%}.")
            with o_col:
                st.markdown("**Out-of-distribution share**")
                limit = history["policy"].get("ood_share_alert", .05)
                bars = alt.Chart(frame).mark_bar(cornerRadiusEnd=4, height=20).encode(
                    y=alt.Y("batch:N", sort=order, title=None, axis=alt.Axis(labelColor=INK)),
                    x=alt.X("ood:Q", title=None, axis=alt.Axis(format="%")),
                    color=alt.condition(f"datum.ood >= {limit}", alt.value(CRITICAL),
                                        alt.value(BRAND)),
                    tooltip=[alt.Tooltip("batch:N"), alt.Tooltip("ood:Q", format=".1%")])
                rule = alt.Chart(pd.DataFrame({"x": [limit]})).mark_rule(
                    color=INK, strokeDash=[4, 3]).encode(x="x:Q")
                chart(alt.layer(bars, rule), height=200)
                st.caption(f"Dashed: alert at {limit:.0%} of a batch.")
            with r_col:
                st.markdown("**Where customers were routed**")
                route_cols = [c for c in ROUTES if c in frame]
                routes = frame.melt(id_vars="batch", value_vars=route_cols, var_name="route",
                                    value_name="customers").fillna(0)
                routes["route"] = routes.route.map(lambda r: ROUTES[r][0])
                bars = alt.Chart(routes).mark_bar(height=20, stroke="#fff", strokeWidth=2).encode(
                    y=alt.Y("batch:N", sort=order, title=None, axis=alt.Axis(labelColor=INK)),
                    x=alt.X("customers:Q", stack="normalize", title=None,
                            axis=alt.Axis(format="%")),
                    color=alt.Color("route:N", title=None, legend=alt.Legend(orient="bottom", columns=2),
                                    scale=alt.Scale(
                        domain=[ROUTES[r][0] for r in ROUTES],
                        range=["#E9A23B", CRITICAL, "#9FB7C4"])),
                    tooltip=[alt.Tooltip("batch:N"), alt.Tooltip("route:N"),
                             alt.Tooltip("customers:Q")])
                chart(bars, height=200)
            p_col, e_col = st.columns([2, 1], gap="large")
            with p_col:
                name = st.selectbox("Feature drift (PSI) for batch", [b["batch_id"] for b in scored],
                                    format_func=label_batch, index=min(1, len(scored) - 1))
                batch = next(b for b in scored if b["batch_id"] == name)
                psi = pd.DataFrame({"feature": list(batch["drift"]["psi"]),
                                    "psi": list(batch["drift"]["psi"].values())}
                                   ).nlargest(12, "psi")
                limit = history["policy"].get("psi_threshold", .2)
                bars = alt.Chart(psi).mark_bar(cornerRadiusEnd=3, height=14).encode(
                    y=alt.Y("feature:N", sort="-x", title=None, axis=alt.Axis(labelColor=INK)),
                    x=alt.X("psi:Q", title="Population stability index"),
                    color=alt.condition(f"datum.psi >= {limit}", alt.value(ACCENT),
                                        alt.value(NEUTRAL)),
                    tooltip=[alt.Tooltip("feature:N"), alt.Tooltip("psi:Q", format=".3f")])
                rule = alt.Chart(pd.DataFrame({"x": [limit]})).mark_rule(
                    color=INK, strokeDash=[4, 3]).encode(x="x:Q")
                chart(alt.layer(bars, rule), height=24 * len(psi) + 20)
                st.caption(f"Twelve largest PSI values; dashed line = alert at {limit}.")
            with e_col:
                perf = (batch.get("performance") or {}).get("metrics") or {}
                st.metric("Rows", f"{batch.get('rows', 0):,}", border=True)
                st.metric("Drifted features",
                          len(batch.get("drift", {}).get("drifted_features", [])),
                          border=True)
                if perf:
                    st.metric("ROC-AUC / recall", f"{perf['roc_auc']:.2f} / {perf['recall']:.2f}",
                              border=True)
                report = directory / "monitoring" / batch.get("evidently_report", "missing")
                if report.exists():
                    st.download_button("Evidently drift report (HTML)", report.read_bytes(),
                                       file_name=report.name, mime="text/html",
                                       icon=":material/download:")

    st.divider()
    st.markdown("#### Model lifecycle")
    steps = ["Collect & validate data", "Train on train split", "Select on validation",
             "Lock test evaluation", "Package & verify bundle", "Register & deploy",
             "Serve · OOD → manual review", "Monitor 5 shift types", "Challenger gate"]
    html_block('<div class="flow">' + '<span class="arrow">→</span>'.join(
        f'<span class="step{" hot" if i in (6, 7) else ""}">{i + 1}. {s}</span>'
        for i, s in enumerate(steps)) + '<span class="arrow">↺</span></div>')
    st.caption("No automatic retraining: every alert goes to a person; a challenger replaces the "
               "champion only if it passes every gate; rollback restores a registered bundle "
               "from git and Render redeploys it.")
    if registry:
        cols = st.columns(len(registry))
        for column, entry in zip(cols, registry):
            live = entry.get("status") == "production"
            tone = (f'<span class="pill" style="background:#DCFAE6;color:{GOOD}">production</span>'
                    if live else f'<span class="pill" style="background:{GRID};color:{MUTED}">'
                    f'{html.escape(entry.get("status", ""))}</span>')
            column.markdown(f"""<div class="version{' live' if live else ''}">{tone}
<h4 style="margin:8px 0 2px">{html.escape(entry.get('estimator', ''))}</h4>
<div class="muted">{html.escape(entry['model_version'].split('-', 3)[-1])} · commit
<code>{html.escape(str(entry.get('commit')))}</code></div>
<div style="margin-top:8px;color:{INK}">PR-AUC <b>{entry.get('val_pr_auc', 0):.3f}</b> ·
ROC-AUC <b>{entry.get('val_roc_auc', 0):.3f}</b> · threshold {entry.get('threshold')}</div>
<div class="muted" style="margin-top:6px">{html.escape(entry.get('deployed_at', ''))}
{('→ ' + html.escape(entry['retired_at'])) if entry.get('retired_at') else '→ now'}<br>
{html.escape(entry.get('note', ''))}</div></div>""", unsafe_allow_html=True)
    try:
        from churn_capstone.lifecycle import GATES
    except ImportError:
        GATES = None
    if GATES:
        with st.expander("Champion / challenger gate", icon=":material/rule:"):
            st.markdown(
                f"- PR-AUC gain ≥ **{GATES['min_pr_auc_gain']}**, and the paired-bootstrap lower "
                f"bound ({GATES['bootstrap_resamples']} resamples) above 0\n"
                f"- ROC-AUC loss ≤ **{GATES['max_roc_auc_loss']}**, Brier increase ≤ "
                f"**{GATES['max_brier_increase']}**\n"
                f"- No country or gender group (≥ {GATES['min_subgroup_rows']} rows) loses more "
                f"than **{GATES['max_subgroup_auc_loss']}** ROC-AUC")
            st.code("python scripts/challenger_check.py --champion deploy/artifacts \\\n"
                    "  --challenger artifacts/project --batch <labelled batch> --out gate.json\n"
                    "# rollback: git checkout <commit> -- deploy/artifacts && commit + push",
                    language="bash")
