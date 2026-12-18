"""
DealRadar - Day 2: build the clean dataset data/deals_clean.csv.

Inputs
    deals.csv                 reference dataset (checked by hand)
    my_deals.csv              what Gemini extracted (from extract_deals.py)
    data/mismatch_review.csv  every disagreement, with Rijul's decision in the "decision" column

Rules, in order, for each field of each deal
    1. If Rijul made a decision for this startup + field, use it.
    2. Otherwise use the reference value if it isn't blank.
    3. Otherwise use Gemini's value.
    Investors: where the reference only lists the lead (or nothing), use Gemini's full list.

Then every value is normalised (one spelling per sector, standard stage names,
YYYY-MM-DD dates, amount as a number) and two columns are added:
    verified     yes = every checked field agreed in both files or was decided by Rijul
    stage_group  Early / Growth / Debt / Undisclosed

Run
    python build_clean.py
"""

import csv
from datetime import datetime
from pathlib import Path

# Re-use the matching logic from compare.py so both scripts pair deals the same way.
from compare import FIELDS, fields_agree, load, name_key, pair_rows

REF_FILE = Path("deals.csv")
MINE_FILE = Path("my_deals.csv")
REVIEW_FILE = Path("data/mismatch_review.csv")
OUT_FILE = Path("data/deals_clean.csv")

COLUMNS = [
    "date", "startup", "sector", "subsector", "business_model",
    "amount_usd_mn", "amount_note", "stage", "investors", "lead_investor",
    "week", "source_url", "verified", "stage_group",
]

# Same company written two ways (Rijul's decision: use "Glance").
NAME_FIXES = {"Glance AI": "Glance"}

# One spelling per sector. Anything not listed here is kept as it is.
SECTOR_FIXES = {
    "Advance Hardware & Technology": "Advanced Hardware & Technology",
    "Healthtech": "Health Tech",
}

# Every stage name we have seen -> one of the 8 standard names.
STAGE_FIXES = {
    "": "Undisclosed",
    "Angel": "Pre-Seed",            # angel cheques come before a seed round
    "Pre-Seed": "Pre-Seed",
    "Seed": "Seed",
    "Pre-Series A": "Pre-Series A",
    "Series A": "Series A",
    "Series A*": "Series A",
    "Series A2": "Series A",
    "Series A (part of a larger round)": "Series A",
    "Pre-Series B": "Series A",     # bridge round between Series A and Series B
    "Series B": "Series B",
    "Series C": "Series C+",
    "Series D": "Series C+",
    "Series E": "Series C+",
    "Debt": "Debt",
}

STAGE_GROUPS = {
    "Pre-Seed": "Early", "Seed": "Early", "Pre-Series A": "Early",
    "Series A": "Growth", "Series B": "Growth", "Series C+": "Growth",
    "Debt": "Debt", "Undisclosed": "Undisclosed",
}


def load_decisions() -> dict:
    """Return {(startup name, field): value} for every mismatch Rijul decided."""
    decisions = {}
    for r in load(REVIEW_FILE):
        if r["type"] == "field_mismatch" and r["decision"].strip():
            decisions[(name_key(r), r["field"])] = r["decision"].strip()
    return decisions


def clean_text(value: str) -> str:
    return " ".join((value or "").split())


def normalise_date(value: str) -> str:
    """Accept a few common formats and return YYYY-MM-DD (or blank)."""
    value = clean_text(value)
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return value  # unknown format: keep it so it can be spotted


def normalise_amount(value: str) -> str:
    """Amount in USD millions as a plain number, or blank if undisclosed."""
    try:
        return str(round(float(value), 3))
    except (TypeError, ValueError):
        return ""


def normalise_stage(value: str) -> str:
    value = clean_text(value)
    if value not in STAGE_FIXES:
        print(f"  ! unknown stage '{value}', marked Undisclosed - add it to STAGE_FIXES")
    return STAGE_FIXES.get(value, "Undisclosed")


def merge(mine: dict, ref: dict, decisions: dict) -> dict:
    """Combine one deal from both files using the rules at the top of this file."""
    key = name_key(ref)
    # A decision only applies to fields where the two files disagree. This matters when
    # a startup has two rounds (e.g. GIVA): the other round must keep its own values.
    decided = {f for f in FIELDS if (key, f) in decisions and not fields_agree(f, mine, ref)}
    row = {}
    for col in COLUMNS[:12]:  # every column except verified / stage_group
        if col in decided:
            row[col] = decisions[(key, col)]
        elif clean_text(ref.get(col)):
            row[col] = clean_text(ref.get(col))
        else:
            row[col] = clean_text(mine.get(col))

    # The reference sometimes lists only the lead investor (or nothing) under investors.
    ref_inv, ref_lead = clean_text(ref.get("investors")), clean_text(ref.get("lead_investor"))
    if (not ref_inv or ref_inv.lower() == ref_lead.lower()) and clean_text(mine.get("investors")):
        row["investors"] = clean_text(mine.get("investors"))

    # If more leads than investors are listed (e.g. Zorit), the investor list is incomplete.
    if len(row["lead_investor"].split(",")) > len(row["investors"].split(",")):
        row["investors"] = row["lead_investor"]

    # Verified = every checked field agreed in both files, or Rijul decided it.
    ok = all(fields_agree(f, mine, ref) or f in decided for f in FIELDS)
    row["verified"] = "yes" if ok else "no"
    return row


def single_source(row: dict) -> dict:
    """A deal found in only one file: keep it, but it can't be verified."""
    out = {col: clean_text(row.get(col)) for col in COLUMNS[:12]}
    out["verified"] = "no"
    return out


def main():
    ref, mine = load(REF_FILE), load(MINE_FILE)
    for rows in (ref, mine):
        for r in rows:
            r["startup"] = NAME_FIXES.get(r["startup"].strip(), r["startup"].strip())

    decisions = load_decisions()
    pairs, only_mine, only_ref = pair_rows(mine, ref)
    clean = [merge(m, r, decisions) for m, r in pairs]
    clean += [single_source(r) for r in only_ref + only_mine]

    for row in clean:
        row["date"] = normalise_date(row["date"])
        row["sector"] = SECTOR_FIXES.get(row["sector"], row["sector"])
        row["stage"] = normalise_stage(row["stage"])
        row["stage_group"] = STAGE_GROUPS[row["stage"]]
        row["amount_usd_mn"] = normalise_amount(row["amount_usd_mn"])

    clean.sort(key=lambda r: (r["date"], r["startup"].lower()), reverse=True)
    OUT_FILE.parent.mkdir(exist_ok=True)
    with OUT_FILE.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(clean)

    verified = sum(r["verified"] == "yes" for r in clean)
    print(f"Wrote {len(clean)} deals to {OUT_FILE} ({verified} verified, {len(clean) - verified} not)")
    print(f"  matched in both files: {len(pairs)}, only in reference: {len(only_ref)}, only in Gemini: {len(only_mine)}")
    for r in clean:
        if r["verified"] == "no":
            print(f"  not verified: {r['startup']}")


if __name__ == "__main__":
    main()
