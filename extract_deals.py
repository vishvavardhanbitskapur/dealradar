"""
DealRadar - Day 1: turn Indian startup funding news into a structured CSV.

How it works
1. Reads article URLs from sources.txt (one per line) and/or from RSS feeds.
   Good inputs: Inc42 "Funding Galore" and Entrackr weekly funding reports,
   which list a whole week of deals in one article.
2. Downloads each article and strips it to plain text.
3. Sends the text to Gemini, which returns every deal as JSON that must match
   the Deal schema below (Pydantic checks it).
4. Normalises the amount to USD millions, removes duplicates and appends
   everything to deals.csv.

Setup (once)
    pip install -r requirements.txt
    Get a free API key at https://aistudio.google.com/apikey, then:
    macOS/Linux:  export GEMINI_API_KEY="your-key"
    Windows:      setx GEMINI_API_KEY "your-key"   (then open a new terminal)

Run
    python extract_deals.py                 # uses sources.txt
    python extract_deals.py --rss           # also pulls funding posts from RSS_FEEDS
    python extract_deals.py --out my.csv    # different output file
"""

import argparse
import csv
import os
import re
import sys
import time
from pathlib import Path
from typing import Optional

import requests
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

# ---------- settings ----------
MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
RSS_FEEDS = [
    "https://inc42.com/feed/",
    "https://entrackr.com/feed",
]
# Only RSS items whose title contains one of these words are treated as funding posts.
FUNDING_WORDS = ("raised", "funding", "raises", "bags", "secures")
HEADERS = {"User-Agent": "Mozilla/5.0 (DealRadar student project)"}
MAX_CHARS = 60_000  # roundup tables are long; this keeps prompts within limits

COLUMNS = [
    "date", "startup", "sector", "subsector", "business_model",
    "amount_usd_mn", "amount_note", "stage", "investors", "lead_investor",
    "week", "source_url",
]


# ---------- schema Gemini must follow ----------
class Deal(BaseModel):
    date: str = Field(description="Deal date as YYYY-MM-DD; use the article's year if only day and month are given")
    startup: str
    sector: str = Field(description="e.g. Fintech, AI, Clean Tech, Health Tech, Ecommerce, Advanced Hardware & Technology")
    subsector: Optional[str] = None
    business_model: Optional[str] = Field(None, description="B2B, B2C, B2G or combinations")
    amount: Optional[str] = Field(None, description="Amount exactly as written, e.g. '$45 Mn', '$800K', 'Rs 20 Cr'; null if undisclosed")
    stage: Optional[str] = Field(None, description="Pre-Seed, Seed, Series A, Debt, etc.; null if not stated")
    investors: Optional[str] = Field(None, description="All investors, comma-separated")
    lead_investor: Optional[str] = None


class DealList(BaseModel):
    deals: list[Deal]


PROMPT = """You are extracting startup funding deals from an Indian startup news article.
Return EVERY funding deal mentioned (one object per startup per round). Do not invent
values: if a field is not in the text, use null. Skip acquisitions, IPOs, fund launches
and hiring news.

Week covered by the article (if stated): {week}

ARTICLE TEXT:
{text}
"""


# ---------- helpers ----------
def fetch_text(url: str) -> tuple[str, str]:
    """Return (page title, readable text with table rows kept on one line)."""
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
        tag.decompose()
    # Keep tables readable: one row per line, cells separated by " | "
    for tr in soup.find_all("tr"):
        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
        tr.replace_with(" | ".join(cells) + "\n")
    title = soup.title.get_text(strip=True) if soup.title else ""
    text = re.sub(r"\n{3,}", "\n\n", soup.get_text("\n", strip=True))
    return title, text[:MAX_CHARS]


def guess_week(title: str, text: str) -> str:
    """Pull a 'Nov 23-27' style range from the title or first lines, if any."""
    m = re.search(r"\[([^\]]*\d[^\]]*)\]", title + " " + text[:3000])
    return m.group(1).strip() if m else ""


def to_usd_mn(amount: Optional[str], inr_per_usd: float = 88.0) -> Optional[float]:
    """'$45 Mn' -> 45.0, '$800K' -> 0.8, 'Rs 20 Cr' -> ~2.27. None if unknown."""
    if not amount:
        return None
    s = amount.replace(",", "").lower()
    m = re.search(r"(\d+(?:\.\d+)?)", s)
    if not m:
        return None
    n = float(m.group(1))
    if "rs" in s or "inr" in s or "₹" in s:
        if "cr" in s:
            return round(n * 1e7 / inr_per_usd / 1e6, 3)
        if "lakh" in s or "lac" in s:
            return round(n * 1e5 / inr_per_usd / 1e6, 3)
        return round(n / inr_per_usd / 1e6, 3)
    if "bn" in s or "billion" in s:
        return n * 1000
    if "mn" in s or "million" in s or re.search(r"\d\s*m\b", s):
        return n
    if "k" in s:
        return round(n / 1000, 3)
    return round(n / 1e6, 3)  # bare dollar figure


def rss_links(feeds: list[str]) -> list[str]:
    links = []
    for feed in feeds:
        try:
            r = requests.get(feed, headers=HEADERS, timeout=30)
            r.raise_for_status()
            soup = BeautifulSoup(r.content, "xml")
            for item in soup.find_all("item"):
                title = (item.title.text if item.title else "").lower()
                if any(w in title for w in FUNDING_WORDS) and item.link:
                    links.append(item.link.text.strip())
        except Exception as e:
            print(f"  ! could not read feed {feed}: {e}")
    return links


def extract(client, url: str) -> list[dict]:
    from google.genai import types

    title, text = fetch_text(url)
    week = guess_week(title, text)
    resp = client.models.generate_content(
        model=MODEL,
        contents=PROMPT.format(week=week or "unknown", text=text),
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=DealList,
            temperature=0,
        ),
    )
    parsed = DealList.model_validate_json(resp.text)
    rows = []
    for d in parsed.deals:
        rows.append({
            "date": d.date,
            "startup": d.startup.strip(),
            "sector": d.sector,
            "subsector": d.subsector or "",
            "business_model": d.business_model or "",
            "amount_usd_mn": to_usd_mn(d.amount),
            "amount_note": d.amount or "undisclosed",
            "stage": d.stage or "",
            "investors": d.investors or "",
            "lead_investor": d.lead_investor or "",
            "week": week,
            "source_url": url,
        })
    return rows


def load_existing(path: Path) -> tuple[list[dict], set]:
    if not path.exists():
        return [], set()
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    keys = {(r["startup"].lower(), r["date"]) for r in rows}
    return rows, keys


def main():
    ap = argparse.ArgumentParser(description="Extract Indian startup funding deals into a CSV")
    ap.add_argument("--sources", default="sources.txt", help="file with one article URL per line")
    ap.add_argument("--rss", action="store_true", help="also pull funding posts from RSS feeds")
    ap.add_argument("--out", default="deals.csv")
    args = ap.parse_args()

    if not os.environ.get("GEMINI_API_KEY"):
        sys.exit("Set GEMINI_API_KEY first (see the top of this file).")

    from google import genai
    client = genai.Client()

    urls = []
    src = Path(args.sources)
    if src.exists():
        urls += [u.strip() for u in src.read_text().splitlines() if u.strip() and not u.startswith("#")]
    if args.rss:
        urls += rss_links(RSS_FEEDS)
    urls = list(dict.fromkeys(urls))  # de-duplicate, keep order
    if not urls:
        sys.exit("No URLs. Add some to sources.txt or use --rss.")

    out = Path(args.out)
    rows, seen = load_existing(out)
    added = 0
    for i, url in enumerate(urls, 1):
        print(f"[{i}/{len(urls)}] {url}")
        try:
            new = extract(client, url)
        except Exception as e:
            print(f"  ! skipped: {e}")
            continue
        for r in new:
            key = (r["startup"].lower(), r["date"])
            if key not in seen:
                seen.add(key)
                rows.append(r)
                added += 1
        print(f"  + {len(new)} deals found")
        time.sleep(4)  # stay under the free tier's per-minute limit

    rows.sort(key=lambda r: r["date"], reverse=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    print(f"\nDone: {added} new deals, {len(rows)} total in {out}")


if __name__ == "__main__":
    main()
