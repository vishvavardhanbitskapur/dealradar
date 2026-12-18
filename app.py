"""
DealRadar - Streamlit app.

Three pages, picked in the sidebar:
1. Dashboard       KPIs and 4 charts showing where startup money is flowing
2. Deal Search     search by startup or investor, download the result as CSV
3. Thesis Matcher  rank startups against a VC firm's investment thesis (uses Gemini)

The sidebar filters (date range, sector, stage group) apply to every page.

Run locally
    streamlit run app.py
"""

import json
import re
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

import matcher

DATA_FILE = Path("data/deals_clean.csv")
THESES_FILE = Path("theses.json")
STAGE_ORDER = ["Pre-Seed", "Seed", "Pre-Series A", "Series A", "Series B", "Series C+", "Debt", "Undisclosed"]

st.set_page_config(page_title="DealRadar", page_icon="📡", layout="wide")


# ---------- data ----------
@st.cache_data
def load_deals() -> pd.DataFrame:
    df = pd.read_csv(DATA_FILE, dtype=str, keep_default_na=False)
    df["date"] = pd.to_datetime(df["date"])
    df["amount_usd_mn"] = pd.to_numeric(df["amount_usd_mn"], errors="coerce")  # blank -> NaN
    return df


@st.cache_data
def load_theses() -> list[dict]:
    return json.loads(THESES_FILE.read_text(encoding="utf-8"))


def investor_list(cell: str) -> list[str]:
    """'Peak XV Partners, Anupam Mittal (Shaadi.com)' -> ['Peak XV Partners', 'Anupam Mittal']"""
    names = [re.sub(r"\(.*?\)", "", n).strip().rstrip(".") for n in cell.split(",")]
    return [n for n in names if n]


def money(x: float) -> str:
    return f"${x:,.1f} Mn"


# ---------- sidebar: page + filters ----------
deals = load_deals()

st.sidebar.title("📡 DealRadar")
st.sidebar.caption("Indian startup funding, from weekly Inc42 roundups")
page = st.sidebar.radio("Page", ["Dashboard", "Deal Search", "Thesis Matcher"])

st.sidebar.subheader("Filters")
min_day, max_day = deals["date"].min().date(), deals["date"].max().date()
dates = st.sidebar.date_input("Date range", (min_day, max_day), min_value=min_day, max_value=max_day)
sectors = st.sidebar.multiselect("Sector", sorted(deals["sector"].unique()), placeholder="All sectors")
groups = st.sidebar.multiselect("Stage group", ["Early", "Growth", "Debt", "Undisclosed"], placeholder="All stages")

# While the user is still picking the end date, date_input returns only one date.
start, end = (dates[0], dates[1]) if len(dates) == 2 else (dates[0], max_day)
df = deals[(deals["date"].dt.date >= start) & (deals["date"].dt.date <= end)]
if sectors:
    df = df[df["sector"].isin(sectors)]
if groups:
    df = df[df["stage_group"].isin(groups)]

st.sidebar.caption(f"{len(df)} of {len(deals)} deals match the filters")


# ---------- page 1: dashboard ----------
def dashboard(df: pd.DataFrame):
    st.title("Where is Indian startup money flowing?")
    if df.empty:
        st.info("No deals match these filters.")
        return

    disclosed = df["amount_usd_mn"].dropna()
    early_pct = 100 * (df["stage_group"] == "Early").mean()

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Total disclosed funding", f"${disclosed.sum():,.0f} Mn")  # no decimals: fits small screens
    k2.metric("Number of deals", len(df))
    k3.metric("Median round size", money(disclosed.median()) if len(disclosed) else "n/a")
    k4.metric("Early-stage deals", f"{early_pct:.0f}%")
    st.caption(f"{len(df) - len(disclosed)} deals did not disclose an amount and are left out of $ totals.")

    left, right = st.columns(2)

    # Chart 1: $ by sector
    with left:
        by_sector = df.groupby("sector")["amount_usd_mn"].sum().sort_values()
        fig = px.bar(by_sector, orientation="h", labels={"value": "USD Mn", "sector": ""},
                     title="Disclosed funding by sector")
        fig.update_layout(showlegend=False, height=450)
        st.plotly_chart(fig, width="stretch")
        top = by_sector.idxmax()
        share = 100 * by_sector.max() / by_sector.sum() if by_sector.sum() else 0
        st.markdown(f"**{top}** raised the most: {money(by_sector.max())} ({share:.0f}% of disclosed funding).")

    # Chart 2: deals by stage
    with right:
        by_stage = df["stage"].value_counts().reindex(STAGE_ORDER, fill_value=0)
        fig = px.bar(by_stage, labels={"value": "Deals", "stage": ""}, title="Number of deals by stage")
        fig.update_layout(showlegend=False, height=450)
        st.plotly_chart(fig, width="stretch")
        known = by_stage.drop("Undisclosed")
        if known.sum():
            st.markdown(f"Among deals with a known stage, **{known.idxmax()}** was the most common: "
                        f"{known.max()} deals. {by_stage['Undisclosed']} deals did not state a stage.")

    left, right = st.columns(2)

    # Chart 3: most active investors (count each investor once per deal)
    with left:
        counts = pd.Series([inv for cell in df["investors"] for inv in set(investor_list(cell))]).value_counts()
        top15 = counts.head(15).sort_values()
        fig = px.bar(top15, orientation="h", labels={"value": "Deals", "index": ""},
                     title="Top 15 most active investors")
        fig.update_layout(showlegend=False, height=450, yaxis_title="")
        st.plotly_chart(fig, width="stretch")
        if len(counts):
            tied = counts[counts == counts.max()].index.tolist()
            who = tied[0] if len(tied) == 1 else ", ".join(tied[:3]) + (" and others" if len(tied) > 3 else "")
            st.markdown(f"Most active: **{who}** with {counts.max()} deals each." if len(tied) > 1
                        else f"Most active: **{who}** with {counts.max()} deals.")

    # Chart 4: weekly funding total
    with right:
        weekly = df.groupby(df["date"].dt.to_period("W-SUN").dt.start_time)["amount_usd_mn"].sum()
        fig = px.line(weekly, markers=True, labels={"value": "USD Mn", "date": "Week starting"},
                      title="Weekly disclosed funding")
        fig.update_layout(showlegend=False, height=450)
        st.plotly_chart(fig, width="stretch")
        st.markdown(f"Biggest week: **week of {weekly.idxmax():%d %b %Y}** with {money(weekly.max())}.")


# ---------- page 2: deal search ----------
def deal_search(df: pd.DataFrame):
    st.title("Deal Search")
    query = st.text_input("Search by startup or investor name", placeholder="e.g. Peak XV or Ambak")
    if query:
        q = query.strip().lower()
        hit = (df["startup"].str.lower().str.contains(q, regex=False)
               | df["investors"].str.lower().str.contains(q, regex=False)
               | df["lead_investor"].str.lower().str.contains(q, regex=False))
        df = df[hit]

    st.caption(f"{len(df)} deals")
    show = df.assign(date=df["date"].dt.strftime("%Y-%m-%d"))
    st.dataframe(show, width="stretch", hide_index=True)
    st.download_button("Download CSV", show.to_csv(index=False).encode("utf-8"),
                       file_name="dealradar_deals.csv", mime="text/csv")


# ---------- page 3: thesis matcher ----------
def thesis_matcher(df: pd.DataFrame):
    st.title("Thesis Matcher")
    st.write("Pick a VC firm (or write your own thesis) and rank the startups in the filtered data by fit.")

    theses = load_theses()
    ready = {t["firm"]: t for t in theses if t["thesis"]}
    missing = [t for t in theses if not t["thesis"]]

    choice = st.selectbox("VC firm", list(ready) + ["Custom thesis"])
    if choice == "Custom thesis":
        thesis = st.text_area("Describe the investment thesis",
                              placeholder="e.g. Seed-stage deep tech and semiconductor startups in India")
        firm_names = []
    else:
        firm = ready[choice]
        thesis = firm["thesis"]
        firm_names = firm.get("investor_names", [firm["firm"]])
        st.info(thesis)
        st.caption(f"Source: [{firm['source_url']}]({firm['source_url']}), read on {firm['fetched_on']}")

    if missing:
        with st.expander(f"{len(missing)} firm(s) without a thesis yet"):
            for t in missing:
                st.write(f"**{t['firm']}**: {t.get('note', '')}")

    hide_backed = st.checkbox("Hide startups this firm already backed", value=True, disabled=not firm_names)
    pool = df
    if hide_backed and firm_names:
        backed = df["investors"].str.lower().apply(lambda s: any(n.lower() in s for n in firm_names))
        pool = df[~backed]
        if backed.any():
            st.caption(f"Hiding {backed.sum()} deal(s) already backed: {', '.join(df[backed]['startup'])}")

    if st.button("Find best matches", type="primary", disabled=not thesis.strip()):
        if not matcher.get_api_key():
            st.error("GEMINI_API_KEY is not set. Set it in your terminal (or in Streamlit Secrets) and restart the app.")
            return
        with st.spinner("Asking Gemini to score the startups (this can take up to a minute)..."):
            try:
                result, model_used = matcher.match(thesis, pool)
            except Exception as e:
                st.error(f"Gemini request failed: {e}")
                return
        if result.empty:
            st.warning("No matches returned. Try widening the filters.")
        else:
            st.caption(f"Ranked by {model_used}")
            st.dataframe(result, width="stretch", hide_index=True,
                         column_config={"amount_usd_mn": st.column_config.NumberColumn("amount (USD Mn)"),
                                        "fit_reason": st.column_config.TextColumn("fit reason", width="large")})

    st.caption("AI-generated ranking from public funding data. A starting point for research, not investment advice.")


# ---------- show the chosen page ----------
if page == "Dashboard":
    dashboard(df)
elif page == "Deal Search":
    deal_search(df)
else:
    thesis_matcher(df)
