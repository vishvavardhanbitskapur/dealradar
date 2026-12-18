"""
DealRadar - Day 2: accuracy check.

Compares an extracted CSV (default my_deals.csv) against the reference
dataset (default deals.csv), matching deals by startup name (case-insensitive).

Run
    python compare.py
    python compare.py --mine my_deals.csv --ref deals.csv --out mismatches.csv
"""

import argparse
import csv
from collections import defaultdict
from pathlib import Path

FIELDS = ["date", "sector", "amount_usd_mn", "stage", "lead_investor"]
AMOUNT_TOLERANCE = 0.1  # USD millions


def load(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def name_key(row: dict) -> str:
    name = row["startup"].replace("’", "'").replace("‘", "'")  # curly -> straight apostrophe
    return " ".join(name.lower().split())


def text_equal(a: str, b: str) -> bool:
    return " ".join((a or "").lower().split()) == " ".join((b or "").lower().split())


def amount_equal(a: str, b: str) -> bool:
    a, b = (a or "").strip(), (b or "").strip()
    if not a and not b:
        return True  # both undisclosed
    if not a or not b:
        return False
    try:
        return abs(float(a) - float(b)) <= AMOUNT_TOLERANCE
    except ValueError:
        return False


def fields_agree(field: str, mine: dict, ref: dict) -> bool:
    if field == "amount_usd_mn":
        return amount_equal(mine.get(field), ref.get(field))
    return text_equal(mine.get(field), ref.get(field))


def pair_rows(mine: list[dict], ref: list[dict]):
    """Match rows by startup name. If a startup appears more than once
    (e.g. two rounds), pair rows with the same date first, then the rest in order."""
    mine_by, ref_by = defaultdict(list), defaultdict(list)
    for r in mine:
        mine_by[name_key(r)].append(r)
    for r in ref:
        ref_by[name_key(r)].append(r)

    pairs, only_mine, only_ref = [], [], []
    for name in sorted(set(mine_by) | set(ref_by)):
        m, f = list(mine_by.get(name, [])), list(ref_by.get(name, []))
        for row in list(m):  # same-date pairs first
            same = next((x for x in f if x["date"] == row["date"]), None)
            if same:
                pairs.append((row, same))
                m.remove(row)
                f.remove(same)
        while m and f:  # leftovers, in order
            pairs.append((m.pop(0), f.pop(0)))
        only_mine += m
        only_ref += f
    return pairs, only_mine, only_ref


def main():
    ap = argparse.ArgumentParser(description="Compare extracted deals against the reference CSV")
    ap.add_argument("--mine", default="my_deals.csv")
    ap.add_argument("--ref", default="deals.csv")
    ap.add_argument("--out", default="mismatches.csv")
    args = ap.parse_args()

    mine, ref = load(Path(args.mine)), load(Path(args.ref))
    pairs, only_mine, only_ref = pair_rows(mine, ref)

    print(f"Rows: {len(mine)} in {args.mine}, {len(ref)} in {args.ref}")
    print(f"Matched by startup name: {len(pairs)}")

    print(f"\nOnly in {args.ref} ({len(only_ref)}) - missed by the extractor:")
    for r in only_ref:
        print(f"  - {r['startup']} ({r['date']}, {r.get('amount_note', '')})")
    print(f"\nOnly in {args.mine} ({len(only_mine)}) - not in the reference:")
    for r in only_mine:
        print(f"  - {r['startup']} ({r['date']}, {r.get('amount_note', '')})")

    mismatch_rows = []
    agree = {f: 0 for f in FIELDS}
    for m, r in pairs:
        for f in FIELDS:
            if fields_agree(f, m, r):
                agree[f] += 1
            else:
                mismatch_rows.append({
                    "type": "field_mismatch", "startup": r["startup"], "field": f,
                    "mine": m.get(f, ""), "reference": r.get(f, ""),
                    "source_url": r.get("source_url", ""),
                })
    for r in only_ref:
        mismatch_rows.append({"type": f"only_in_{Path(args.ref).stem}", "startup": r["startup"],
                              "field": "", "mine": "", "reference": "", "source_url": r.get("source_url", "")})
    for r in only_mine:
        mismatch_rows.append({"type": f"only_in_{Path(args.mine).stem}", "startup": r["startup"],
                              "field": "", "mine": "", "reference": "", "source_url": r.get("source_url", "")})

    print("\nField agreement on matched deals:")
    n = len(pairs)
    for f in FIELDS:
        pct = 100 * agree[f] / n if n else 0
        print(f"  {f:<15} {agree[f]:>4}/{n}  {pct:5.1f}%")
    total = n * len(FIELDS)
    overall = 100 * sum(agree.values()) / total if total else 0
    print(f"  {'OVERALL':<15} {sum(agree.values()):>4}/{total}  {overall:5.1f}%")

    with Path(args.out).open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["type", "startup", "field", "mine", "reference", "source_url"])
        w.writeheader()
        w.writerows(mismatch_rows)
    print(f"\nWrote {len(mismatch_rows)} rows to {args.out}")


if __name__ == "__main__":
    main()
