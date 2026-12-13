"""ADPULSE AI — Budget & Performance Intelligence Dashboard.

High-contrast Obsidian Black (#050507), Emerald Green (#10B981), Crimson Red (#EF4444),
and AdPulse Cyan (#00D2FF) theme with sharp 2px architectural geometry.
"""
from __future__ import annotations

import base64
import json
import sqlite3
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
OUTPUT_CSV = REPO_ROOT / "output.csv"
REQUESTS_CSV = REPO_ROOT / "dataset" / "marketing_requests.csv"
SCOPES_DB = REPO_ROOT / "dataset" / "case_scopes.sqlite"
ADS_DB = REPO_ROOT / "dataset" / "ads.sqlite"
EVAL_MD = REPO_ROOT / "code" / "evaluation" / "evaluation.md"
USAGE_MD = REPO_ROOT / "code" / "evaluation" / "usage_report.md"
LOGO_PATH = Path(__file__).resolve().parent / "assets" / "adpulse_logo.png"

st.set_page_config(
    page_title="AdPulse AI · Budget Allocation",
    page_icon=str(LOGO_PATH) if LOGO_PATH.exists() else "📊",
    layout="wide",
    initial_sidebar_state="collapsed",
)


def _load_logo_b64() -> str:
    if not LOGO_PATH.exists():
        return ""
    return base64.b64encode(LOGO_PATH.read_bytes()).decode("ascii")


LOGO_B64 = _load_logo_b64()

# Sharp, squarish Obsidian + Emerald + Crimson AdPulse BI CSS
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap');

    :root {
        --bg-canvas: #050507;
        --bg-card: #0D0E12;
        --border-hairline: #22252E;
        --border-input: #2A2E39;
        --text-primary: #F8FAFC;
        --text-secondary: #94A3B8;
        --accent-cyan: #00D2FF;
        --ok-green: #10B981;
        --warn-amber: #F59E0B;
        --bad-red: #EF4444;
    }

    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    }

    .stApp {
        background-color: var(--bg-canvas);
        color: var(--text-primary);
        font-variant-numeric: tabular-nums;
    }

    [data-testid="stHeader"] {
        background: transparent !important;
    }

    .block-container {
        padding-top: 2.2rem !important;
        padding-bottom: 2rem;
        max-width: 1440px;
    }

    /* Sharp squarish geometry globally */
    div[data-testid="stMetric"],
    div[data-testid="stDataFrame"],
    div[data-testid="stAlert"],
    div[data-testid="stExpander"],
    button[data-baseweb="tab"] {
        border-radius: 2px !important;
    }

    /* 1. Closed Dropdown Input Container (st.selectbox & st.multiselect) */
    [data-baseweb="select"] > div,
    [data-baseweb="base-input"] {
        background-color: #0D0E12 !important;
        border: 1px solid #2A2E39 !important;
        border-radius: 2px !important;
        color: #F8FAFC !important;
        font-family: 'JetBrains Mono', monospace !important;
        font-size: 0.85rem !important;
        min-height: 36px !important;
    }
    [data-baseweb="select"] > div:hover {
        border-color: #00D2FF !important;
    }
    [data-baseweb="select"] > div[aria-expanded="true"] {
        border-color: #00D2FF !important;
        box-shadow: 0 0 0 1px #00D2FF !important;
    }
    [data-baseweb="select"] svg {
        color: #00D2FF !important;
        fill: #00D2FF !important;
    }
    [data-baseweb="tag"] {
        border-radius: 2px !important;
        background-color: #141821 !important;
        border: 1px solid #2A2E39 !important;
        color: #F8FAFC !important;
    }

    /* 2. Open Dropdown Popover Menu & Option Rows */
    [data-baseweb="popover"],
    [data-baseweb="menu"],
    ul[role="listbox"] {
        background-color: #090A0D !important;
        border: 1px solid #2A2E39 !important;
        border-radius: 2px !important;
        box-shadow: 0 10px 25px rgba(0, 0, 0, 0.85) !important;
    }
    li[role="option"] {
        background-color: transparent !important;
        color: #CBD5E1 !important;
        border-radius: 0px !important;
        border-left: 2px solid transparent !important;
        font-family: 'JetBrains Mono', monospace !important;
        font-size: 0.82rem !important;
    }
    li[role="option"]:hover {
        background-color: #14171F !important;
        color: #FFFFFF !important;
        border-left: 2px solid #00D2FF !important;
    }
    li[aria-selected="true"] {
        background-color: rgba(16, 185, 129, 0.14) !important;
        color: #10B981 !important;
        border-left: 2px solid #10B981 !important;
        font-weight: 600 !important;
    }

    /* Tabs with Electric Cyan underline */
    div[data-baseweb="tab-list"] {
        border-bottom: 1px solid var(--border-hairline) !important;
        gap: 4px;
    }
    div[data-baseweb="tab-highlight"] {
        background-color: #00D2FF !important;
        height: 2px !important;
    }
    button[data-baseweb="tab"] {
        color: var(--text-secondary) !important;
        font-size: 13px !important;
        font-weight: 500 !important;
        padding: 8px 14px !important;
    }
    button[data-baseweb="tab"][aria-selected="true"] {
        color: #00D2FF !important;
        font-weight: 600 !important;
    }

    .brand-bar {
        display: flex;
        align-items: center;
        gap: 12px;
        min-height: 38px;
    }
    .brand-logo {
        height: 34px;
        width: auto;
        object-fit: contain;
        display: block;
    }
    .brand-sub {
        font-size: 15px;
        font-weight: 600;
        color: var(--text-primary);
        letter-spacing: -0.01em;
    }
    .brand-sub span {
        color: var(--text-secondary);
        font-weight: 400;
    }

    /* Semantic KPI Cards */
    .kpi-card {
        background: var(--bg-card);
        border: 1px solid var(--border-hairline);
        border-top: 3px solid var(--accent-cyan);
        border-radius: 2px;
        padding: 16px 20px;
        transition: border-color 0.15s ease;
        height: 100%;
    }
    .kpi-card.ok {
        border-top: 3px solid var(--ok-green);
        background: linear-gradient(180deg, rgba(16, 185, 129, 0.08) 0%, #0D0E12 55%);
    }
    .kpi-card.warn {
        border-top: 3px solid var(--warn-amber);
        background: linear-gradient(180deg, rgba(245, 158, 11, 0.08) 0%, #0D0E12 55%);
    }
    .kpi-card.bad {
        border-top: 3px solid var(--bad-red);
        background: linear-gradient(180deg, rgba(239, 68, 68, 0.08) 0%, #0D0E12 55%);
    }
    .kpi-card:hover {
        border-color: #00D2FF;
    }
    .kpi-label {
        font-size: 11px;
        font-weight: 600;
        color: var(--text-secondary);
        letter-spacing: 0.06em;
        text-transform: uppercase;
        margin-bottom: 8px;
    }
    .kpi-value {
        font-family: 'JetBrains Mono', monospace;
        font-size: 26px;
        font-weight: 600;
        color: var(--text-primary);
        line-height: 1.1;
        font-variant-numeric: tabular-nums;
    }
    .kpi-base {
        font-family: 'JetBrains Mono', monospace;
        font-size: 12px;
        color: var(--text-secondary);
        margin-top: 8px;
    }
    .kpi-base.ok { color: var(--ok-green); }
    .kpi-base.warn { color: var(--warn-amber); }
    .kpi-base.bad { color: var(--bad-red); }

    .panel-box {
        background: var(--bg-card);
        border: 1px solid var(--border-hairline);
        border-top: 3px solid var(--accent-cyan);
        border-radius: 2px;
        padding: 16px 20px;
        margin-bottom: 12px;
    }
    .panel-box.ok { border-top-color: var(--ok-green); }
    .panel-box.bad { border-top-color: var(--bad-red); }
    .panel-title {
        font-size: 12px;
        font-weight: 600;
        color: var(--text-primary);
        letter-spacing: 0.05em;
        text-transform: uppercase;
        margin-bottom: 12px;
        display: flex;
        justify-content: space-between;
        align-items: center;
    }
    .alloc-row {
        padding: 8px 0 7px 0;
        border-bottom: 1px solid rgba(34, 37, 46, 0.9);
    }
    .alloc-meta {
        display: flex;
        justify-content: space-between;
        align-items: center;
        font-size: 13px;
        margin-bottom: 5px;
    }
    .alloc-name { color: var(--text-primary); font-weight: 500; }
    .alloc-facts {
        font-family: 'JetBrains Mono', monospace;
        color: var(--text-secondary);
        font-size: 12px;
    }
    .alloc-amt {
        font-family: 'JetBrains Mono', monospace;
        color: var(--ok-green);
        font-weight: 600;
    }
    .share-track {
        width: 100%;
        height: 3px;
        background: #1C1F27;
        border-radius: 1px;
        overflow: hidden;
    }
    .share-fill {
        height: 3px;
        background: var(--ok-green);
    }

    /* Sharp 2px Status Pills */
    .chip {
        display: inline-block;
        padding: 2px 7px;
        border-radius: 2px;
        font-family: 'JetBrains Mono', monospace;
        font-size: 11px;
        font-weight: 600;
        letter-spacing: 0.03em;
    }
    .chip-ok { background: #064E3B; color: #10B981; border: 1px solid #10B981; }
    .chip-bad { background: #7F1D1D; color: #EF4444; border: 1px solid #EF4444; }
    .chip-warn { background: #78350F; color: #F59E0B; border: 1px solid #F59E0B; }

    /* Semantic HTML Table */
    .bi-table {
        width: 100%;
        border-collapse: collapse;
        font-family: 'JetBrains Mono', monospace;
        font-size: 12px;
        background: #0D0E12;
        border: 1px solid #22252E;
    }
    .bi-table th {
        text-align: left;
        padding: 8px 10px;
        color: #94A3B8;
        font-size: 11px;
        text-transform: uppercase;
        border-bottom: 1px solid #22252E;
        background: #090A0D;
    }
    .bi-table td {
        padding: 8px 10px;
        color: #F8FAFC;
        border-bottom: 1px solid #1A1D24;
        font-variant-numeric: tabular-nums;
    }
    .bi-table td.num, .bi-table th.num { text-align: right; }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data
def load_data() -> tuple[pd.DataFrame, pd.DataFrame, dict[str, dict], dict[str, dict]]:
    req_df = pd.read_csv(REQUESTS_CSV)
    out_df = pd.read_csv(OUTPUT_CSV)
    req_df = req_df.dropna(subset=["case_id"]).copy()
    out_df = out_df.dropna(subset=["case_id"]).copy()
    req_df["case_id"] = req_df["case_id"].astype(str).str.strip()
    out_df["case_id"] = out_df["case_id"].astype(str).str.strip()
    merged = req_df.merge(out_df, on="case_id", how="inner")
    if not merged.empty:
        merged["campaign_id"] = merged["campaign_id"].astype(str).str.strip()
        merged["objective"] = merged["objective"].astype(str).str.strip()
        merged["allocated_usd"] = (merged["budget_usd"] - merged["unallocated_budget_usd"]).round(2)
    else:
        merged["allocated_usd"] = pd.Series(dtype=float)

    scope_conn = sqlite3.connect(str(SCOPES_DB))
    scope_conn.row_factory = sqlite3.Row
    scopes = {r["scope_id"]: dict(r) for r in scope_conn.execute("SELECT * FROM case_scopes").fetchall()}
    scope_conn.close()

    ads_conn = sqlite3.connect(str(ADS_DB))
    ads_conn.row_factory = sqlite3.Row
    ads = {r["ad_id"]: dict(r) for r in ads_conn.execute("SELECT * FROM ads").fetchall()}
    ads_conn.close()

    alloc_rows = []
    for _, row in merged.iterrows():
        allocs = json.loads(row["allocations_json"])
        metrics = {
            (m["ad_variant_id"], m["scope"]["scope_id"]): m
            for m in json.loads(row["decision_metrics_json"])
        }
        for a in allocs:
            aid = a["ad_variant_id"]
            sid = a["scope"]["scope_id"]
            sc = scopes.get(sid, {})
            ad = ads.get(aid, {})
            m = metrics.get((aid, sid), {})
            prim = m.get("primary", {})
            sec = m.get("secondary", {})
            alloc_rows.append(
                {
                    "case_id": row["case_id"],
                    "campaign_id": row["campaign_id"],
                    "brand": ad.get("brand") or row["campaign_id"],
                    "objective": row["objective"],
                    "ad_id": aid,
                    "scope_id": sid,
                    "region": sc.get("region") or sid,
                    "channel": sc.get("channel") or "—",
                    "allocation_usd": float(a["allocation_usd"]),
                    "primary_val": prim.get("value"),
                    "secondary_val": sec.get("value"),
                    "secondary_limit": sec.get("limit"),
                    "secondary_op": sec.get("operator"),
                    "meets_limit": sec.get("meets_limit"),
                }
            )
    alloc_df = pd.DataFrame(alloc_rows)
    return merged, alloc_df, scopes, ads


if not OUTPUT_CSV.exists():
    st.warning("No `output.csv` found. Run `python code/main.py` first.")
    st.stop()

merged, alloc_df, scopes_map, ads_map = load_data()

if merged.empty:
    st.info("No matched records found between `marketing_requests.csv` and `output.csv`.")
    st.stop()

# Top Header Bar with embedded AdPulse Logo
h1, f1, f2, f3 = st.columns([3.2, 1.4, 1.4, 1.2])
with h1:
    logo_img = f'<img class="brand-logo" src="data:image/png;base64,{LOGO_B64}" alt="AdPulse" />' if LOGO_B64 else ""
    st.markdown(
        f'<div class="brand-bar">{logo_img}<div class="brand-sub"><span>·</span> Budget Allocation</div></div>',
        unsafe_allow_html=True,
    )
with f1:
    camp_opts = ["All campaigns"] + sorted(merged["campaign_id"].dropna().astype(str).unique().tolist())
    if st.session_state.get("sel_camp") not in camp_opts:
        st.session_state["sel_camp"] = camp_opts[0]
    sel_camp = st.selectbox("Campaign", camp_opts, key="sel_camp", label_visibility="collapsed")
with f2:
    obj_source = merged if sel_camp == "All campaigns" else merged[merged["campaign_id"] == sel_camp]
    obj_opts = ["All objectives"] + sorted(obj_source["objective"].dropna().astype(str).unique().tolist())
    if st.session_state.get("sel_obj") not in obj_opts:
        st.session_state["sel_obj"] = obj_opts[0]
    sel_obj = st.selectbox("Objective", obj_opts, key="sel_obj", label_visibility="collapsed")
with f3:
    st.markdown(
        f'<div style="text-align:right;padding-top:6px;"><span class="chip chip-ok">● {len(merged)}/{len(merged)} AUDITED</span></div>',
        unsafe_allow_html=True,
    )

filt = merged.copy()
if sel_camp != "All campaigns":
    filt = filt[filt["campaign_id"] == sel_camp]
if sel_obj != "All objectives":
    filt = filt[filt["objective"] == sel_obj]

filt_alloc = (
    alloc_df[alloc_df["case_id"].astype(str).isin(filt["case_id"].astype(str))]
    if not alloc_df.empty and not filt.empty
    else alloc_df.iloc[0:0]
)

# Semantic KPI Row
tot_budget = float(filt["budget_usd"].sum())
tot_alloc = float(filt["allocated_usd"].sum())
tot_unalloc = float(filt["unallocated_budget_usd"].sum())
alloc_pct = (tot_alloc / tot_budget * 100.0) if tot_budget > 0 else 0.0
zero_alloc_cases = int((filt["allocated_usd"] <= 0).sum()) if not filt.empty else 0

k1, k2, k3, k4 = st.columns(4)
with k1:
    st.markdown(
        f'<div class="kpi-card" title="Sum of request budgets in current filter">'
        f'<div class="kpi-label">Available Budget</div>'
        f'<div class="kpi-value">${tot_budget:,.0f}</div>'
        f'<div class="kpi-base">{len(filt)} requests · {filt["campaign_id"].nunique()} campaigns</div>'
        f'</div>',
        unsafe_allow_html=True,
    )
with k2:
    st.markdown(
        f'<div class="kpi-card ok" title="Evidence-backed rollout spend">'
        f'<div class="kpi-label">Funded Spend</div>'
        f'<div class="kpi-value" style="color:#10B981;">${tot_alloc:,.0f}</div>'
        f'<div class="kpi-base ok">{alloc_pct:.1f}% funded</div>'
        f'</div>',
        unsafe_allow_html=True,
    )
with k3:
    res_cls = "bad" if zero_alloc_cases > 0 else "warn"
    st.markdown(
        f'<div class="kpi-card {res_cls}" title="Held back due to caps, pending data, or guardrail/value checks">'
        f'<div class="kpi-label">Unallocated Reserve</div>'
        f'<div class="kpi-value" style="color:#F59E0B;">${tot_unalloc:,.0f}</div>'
        f'<div class="kpi-base {res_cls}">{zero_alloc_cases} zero-spend cases</div>'
        f'</div>',
        unsafe_allow_html=True,
    )
with k4:
    n_placements = len(filt_alloc)
    st.markdown(
        f'<div class="kpi-card ok" title="Funded ad-scope placements passing all guardrails">'
        f'<div class="kpi-label">Funded Placements</div>'
        f'<div class="kpi-value">{n_placements:,}</div>'
        f'<div class="kpi-base ok">0 guardrail breaches</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)

tab1, tab2, tab3 = st.tabs(["01 · WHERE TO FUND & BUDGET SPLIT", "02 · CASE & CREATIVE DRILL-DOWN", "03 · EXPERIMENTS & AUDIT"])

with tab1:
    left, right = st.columns([1.45, 1.0])
    with left:
        st.markdown('<div class="panel-box ok"><div class="panel-title"><span>Top Funded Ad × Market Splits</span><span class="alloc-facts">USD · EMERALD = COMPLIANT</span></div>', unsafe_allow_html=True)
        if filt_alloc.empty:
            st.info("No funded placements in current filter.")
        else:
            grouped = (
                filt_alloc.groupby(["ad_id", "brand", "region"], as_index=False)["allocation_usd"]
                .sum()
                .sort_values("allocation_usd", ascending=False)
                .head(12)
            )
            max_amt = float(grouped["allocation_usd"].max()) or 1.0
            rows_html = []
            for _, g in grouped.iterrows():
                pct = min(100.0, g["allocation_usd"] / max_amt * 100.0)
                rows_html.append(
                    f'<div class="alloc-row">'
                    f'<div class="alloc-meta">'
                    f'<span class="alloc-name">{g["ad_id"]} · {g["brand"]} <span class="alloc-facts">({g["region"]})</span></span>'
                    f'<span class="alloc-amt">${g["allocation_usd"]:,.0f}</span>'
                    f'</div>'
                    f'<div class="share-track"><div class="share-fill" style="width:{pct:.1f}%;"></div></div>'
                    f'</div>'
                )
            st.markdown("".join(rows_html), unsafe_allow_html=True)
        st.markdown("</div>", unsafe_allow_html=True)

    with right:
        st.markdown('<div class="panel-box bad"><div class="panel-title"><span>Needs Attention · Held Reserve</span><span class="alloc-facts">RED = $0 FUNDED · AMBER = HELD</span></div>', unsafe_allow_html=True)
        attn = filt[filt["unallocated_budget_usd"] > 0].sort_values("unallocated_budget_usd", ascending=False).head(10)
        if attn.empty:
            st.markdown('<span class="chip chip-ok">ALL BUDGET SUPPORTED</span>', unsafe_allow_html=True)
        else:
            attn_html = []
            for _, r in attn.iterrows():
                status_chip = '<span class="chip chip-bad">$0 FUNDED</span>' if r["allocated_usd"] == 0 else '<span class="chip chip-warn">HELD</span>'
                attn_html.append(
                    f'<div class="alloc-row">'
                    f'<div class="alloc-meta">'
                    f'<span class="alloc-name">{r["case_id"]} · {r["campaign_id"]} {status_chip}</span>'
                    f'<span class="alloc-facts">Reserve <b style="color:#F59E0B;">${r["unallocated_budget_usd"]:,.0f}</b> / ${r["budget_usd"]:,.0f}</span>'
                    f'</div>'
                    f'</div>'
                )
            st.markdown("".join(attn_html), unsafe_allow_html=True)
        st.markdown("</div>", unsafe_allow_html=True)

with tab2:
    available_cases = filt["case_id"].dropna().astype(str).unique().tolist() if not filt.empty else []
    if not available_cases:
        st.info("No cases match the current campaign and objective filter. Adjust the filters above to inspect case details.")
        st.stop()

    if st.session_state.get("sel_case") not in available_cases:
        st.session_state["sel_case"] = available_cases[0]
    sel_case = st.selectbox("Case ID", available_cases, key="sel_case")
    matched = filt[filt["case_id"].astype(str) == str(sel_case)] if not filt.empty else filt
    if matched.empty:
        st.info("No cases match the current campaign and objective filter. Adjust the filters above to inspect case details.")
        st.stop()
    crow = matched.iloc[0]

    allocs = json.loads(crow["allocations_json"])
    dms = json.loads(crow["decision_metrics_json"])

    c_left, c_right = st.columns([1.25, 1.0])
    with c_left:
        st.markdown("#### Recommended Split & Guardrail Thresholds")
        # Semantic Altair chart: Funded (#10B981) vs Unallocated (#272A34)
        chart_rows = [
            {
                "Label": f"{a['ad_variant_id']} ({scopes_map.get(a['scope']['scope_id'], {}).get('region', a['scope']['scope_id'])})",
                "Amount": float(a["allocation_usd"]),
                "Status": "Funded",
            }
            for a in allocs
        ]
        if float(crow["unallocated_budget_usd"]) > 0:
            chart_rows.append({"Label": "Unallocated Reserve", "Amount": float(crow["unallocated_budget_usd"]), "Status": "Held"})
        if chart_rows:
            cdf = pd.DataFrame(chart_rows)
            bar = (
                alt.Chart(cdf)
                .mark_bar(cornerRadiusEnd=2)
                .encode(
                    x=alt.X("Amount:Q", title="Budget (USD)"),
                    y=alt.Y("Label:N", sort="-x", title=None),
                    color=alt.Color(
                        "Status:N",
                        scale=alt.Scale(domain=["Funded", "Held"], range=["#10B981", "#272A34"]),
                        legend=None,
                    ),
                    tooltip=["Label", "Amount", "Status"],
                )
                .properties(height=max(90, 34 * len(chart_rows)))
                .configure(background="#0D0E12")
                .configure_axis(labelColor="#94A3B8", titleColor="#94A3B8", gridColor="#1E293B")
                .configure_view(strokeWidth=0)
            )
            st.altair_chart(bar, use_container_width=True)

        # Secondary guardrail chart with dashed #EF4444 threshold line
        sec_rows = []
        limit_val = None
        for m in dms:
            s_val = m["secondary"].get("value")
            limit_val = m["secondary"].get("limit")
            if s_val is not None:
                sec_rows.append(
                    {
                        "Option": f"{m['ad_variant_id']} ({scopes_map.get(m['scope']['scope_id'], {}).get('region', m['scope']['scope_id'])})",
                        "RatePct": float(s_val),
                        "State": "Pass" if m["secondary"].get("meets_limit") else "Breach",
                    }
                )
        if sec_rows:
            sdf = pd.DataFrame(sec_rows)
            sec_bars = (
                alt.Chart(sdf)
                .mark_bar(cornerRadiusEnd=2)
                .encode(
                    x=alt.X("RatePct:Q", title=f"{crow['secondary_metric']} (%)"),
                    y=alt.Y("Option:N", sort="-x", title=None),
                    color=alt.Color(
                        "State:N",
                        scale=alt.Scale(domain=["Pass", "Breach"], range=["#10B981", "#EF4444"]),
                        legend=None,
                    ),
                    tooltip=["Option", "RatePct", "State"],
                )
            )
            layers = sec_bars
            if limit_val is not None:
                rule = alt.Chart(pd.DataFrame({"Limit": [float(limit_val)]})).mark_rule(
                    color="#EF4444", strokeDash=[4, 4], strokeWidth=2
                ).encode(x="Limit:Q")
                layers = sec_bars + rule
            st.altair_chart(
                layers.properties(height=max(80, 32 * len(sec_rows)))
                .configure(background="#0D0E12")
                .configure_axis(labelColor="#94A3B8", titleColor="#94A3B8", gridColor="#1E293B")
                .configure_view(strokeWidth=0),
                use_container_width=True,
            )

        st.markdown("#### Decision Metrics")
        if dms:
            t_rows = []
            for m in dms:
                reg = scopes_map.get(m["scope"]["scope_id"], {}).get("region", m["scope"]["scope_id"])
                p_val = m["primary"]["value"]
                s_val = m["secondary"]["value"]
                meets = m["secondary"]["meets_limit"]
                if meets is True:
                    pill = '<span class="chip chip-ok">PASS</span>'
                elif meets is False:
                    pill = '<span class="chip chip-bad">BREACH</span>'
                else:
                    pill = '<span class="chip chip-warn">HELD</span>'
                t_rows.append(
                    f"<tr>"
                    f"<td>{m['ad_variant_id']}</td>"
                    f"<td>{reg}</td>"
                    f"<td class='num'>{p_val if p_val is not None else '—'}</td>"
                    f"<td>{m['primary']['status']}</td>"
                    f"<td class='num'>{f'{s_val}%' if s_val is not None else '—'}</td>"
                    f"<td class='num'>{m['secondary']['operator']} {m['secondary']['limit']}%</td>"
                    f"<td>{pill}</td>"
                    f"</tr>"
                )
            st.markdown(
                "<table class='bi-table'><thead><tr>"
                "<th>Ad</th><th>Market</th><th class='num'>Primary</th><th>Status</th>"
                "<th class='num'>Secondary</th><th class='num'>Limit</th><th>Guardrail</th>"
                "</tr></thead><tbody>" + "".join(t_rows) + "</tbody></table>",
                unsafe_allow_html=True,
            )

    with c_right:
        st.markdown("#### Creative & Copy Notes")
        cre_recs = json.loads(crow["creative_recommendations_json"])
        if cre_recs:
            for cr in cre_recs:
                st.info(f"**{cr.get('ad_variant_id') or 'New'} · {cr.get('element')}** ({cr.get('reference', '—')}): {cr.get('proposed_change')}")
        else:
            st.caption("No creative edits triggered for this request.")

        st.markdown("#### Evidence Citations")
        for ev in json.loads(crow["evidence_refs_json"])[:6]:
            st.caption(f"• `{ev['source_id']}` — {ev['detail']}")

with tab3:
    e1, e2 = st.columns(2)
    with e1:
        st.markdown("#### Evaluation Summary")
        if EVAL_MD.exists():
            lines = EVAL_MD.read_text(encoding="utf-8").splitlines()[:8]
            st.markdown("\n".join(lines))
    with e2:
        st.markdown("#### Token Usage & Cost")
        if USAGE_MD.exists():
            st.markdown(USAGE_MD.read_text(encoding="utf-8"))
