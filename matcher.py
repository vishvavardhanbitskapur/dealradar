"""
DealRadar - Thesis Matcher.

Given a VC firm's investment thesis and a table of deals, ask Gemini to score how well
each startup fits the thesis, then return the top 10.

How it works
1. Build a compact text list of the startups (one line each) to keep the prompt small.
2. Send it to Gemini with the thesis. Gemini must answer with JSON that matches the
   Match schema below: {startup, fit_score 1-10, reason}.
3. Guard against made-up answers: drop any startup name that isn't in our data.
4. Sort by fit_score and keep the top 10.

Results are cached (st.cache_data), so clicking the button again with the same thesis
and the same filtered data does not call Gemini again.
"""

import os
import time

import pandas as pd
import streamlit as st
from pydantic import BaseModel, Field

MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
BACKUP_MODEL = "gemini-3.5-flash"  # used if the main model says it is overloaded (503)
MAX_TRIES = 3  # free tier is rate-limited: retry 429/503 errors at most 3 times
TIMEOUT_MS = 120_000  # give up on a single request after 2 minutes
TOP_N = 10


# ---------- schema Gemini must follow ----------
class Match(BaseModel):
    startup: str = Field(description="Startup name exactly as written in the list")
    fit_score: int = Field(description="How well the startup fits the thesis, 1 (poor) to 10 (perfect)")
    reason: str = Field(description="One short sentence explaining the fit, based only on the data given")


class MatchList(BaseModel):
    matches: list[Match]


PROMPT = """You are a venture capital analyst. Score how well each startup below fits this
investment thesis. Use only the information given; do not invent facts about the startups.
Return the {top_n} best-fitting startups, each with a fit_score from 1 to 10 and a one-line reason.
Use the startup names exactly as written.

INVESTMENT THESIS:
{thesis}

STARTUPS (startup | sector | subsector | stage | amount_usd_mn | lead_investor):
{startups}
"""


def get_api_key() -> str | None:
    """Streamlit Cloud keeps the key in st.secrets; locally it is an environment variable."""
    try:
        if "GEMINI_API_KEY" in st.secrets:
            return st.secrets["GEMINI_API_KEY"]
    except Exception:
        pass  # no secrets file locally: that's fine
    return os.environ.get("GEMINI_API_KEY")


def latest_round_per_startup(df: pd.DataFrame) -> pd.DataFrame:
    """A startup can appear twice (two rounds). Keep its most recent round only."""
    return df.sort_values("date", ascending=False).drop_duplicates("startup")


def compact_list(df: pd.DataFrame) -> str:
    """One short line per startup, e.g. 'Ambak | Fintech | Lending Tech | Seed | 3.0 | Z47'."""
    lines = []
    for _, r in df.iterrows():
        amount = "" if pd.isna(r["amount_usd_mn"]) else f"{r['amount_usd_mn']:g}"
        cells = [r["startup"], r["sector"], r["subsector"], r["stage"], amount, r["lead_investor"]]
        lines.append(" | ".join("" if pd.isna(c) else str(c) for c in cells))
    return "\n".join(lines)


def ask_gemini(prompt: str) -> tuple[MatchList, str]:
    """Call Gemini, waiting and retrying (max 3 tries) if it is busy or rate-limited.
    Returns the answer and the name of the model that gave it."""
    from google import genai
    from google.genai import errors, types

    client = genai.Client(api_key=get_api_key(), http_options=types.HttpOptions(timeout=TIMEOUT_MS))
    model = MODEL
    for attempt in range(1, MAX_TRIES + 1):
        try:
            resp = client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=MatchList,
                    temperature=0,
                ),
            )
            return MatchList.model_validate_json(resp.text), model
        except errors.APIError as e:
            # 429 = too many requests: wait and retry.
            # 503 = this model is overloaded: switch to the backup model and retry.
            if e.code in (429, 503) and attempt < MAX_TRIES:
                if e.code == 503:
                    model = BACKUP_MODEL
                time.sleep(10 * attempt)
                continue
            raise


@st.cache_data(show_spinner=False)
def match(thesis: str, df: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """Return (top 10 table, model used). The table has:
    rank, startup, sector, stage, amount_usd_mn, fit_score, fit_reason."""
    deals = latest_round_per_startup(df)
    if deals.empty:
        return pd.DataFrame(), ""

    prompt = PROMPT.format(top_n=TOP_N, thesis=thesis.strip(), startups=compact_list(deals))
    result, model_used = ask_gemini(prompt)

    # Guard against made-up names: keep only startups that are really in the data.
    known = {name.lower(): name for name in deals["startup"]}
    rows, seen = [], set()
    for m in result.matches:
        name = known.get(m.startup.strip().lower())
        if name and name not in seen:
            seen.add(name)
            rows.append({"startup": name, "fit_score": max(1, min(10, m.fit_score)), "fit_reason": m.reason})
    if not rows:
        return pd.DataFrame(), model_used

    ranked = pd.DataFrame(rows).sort_values("fit_score", ascending=False, kind="stable").head(TOP_N)
    ranked = ranked.merge(deals[["startup", "sector", "stage", "amount_usd_mn"]], on="startup", how="left")
    ranked.insert(0, "rank", range(1, len(ranked) + 1))
    columns = ["rank", "startup", "sector", "stage", "amount_usd_mn", "fit_score", "fit_reason"]
    return ranked[columns], model_used
