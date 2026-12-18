# How accurate is DealRadar's AI extraction?

**Result: 94.3% field-level agreement with a hand-checked reference dataset (674 of 715 values), and 144 of 144 deals found.**

## How it was measured
- **Data:** 7 Inc42 weekly funding roundups (Oct 26 – Dec 13, 2026), 144 deals.
- **Test:** `extract_deals.py` (Gemini `gemini-3.8-flash`) extracted every deal into `my_deals.csv`.
  `compare.py` matched each deal to the reference `deals.csv` by startup name (case-insensitive)
  and checked 5 fields per deal.
- **Rules:** date, sector, stage and lead investor must match as text (ignoring case and spaces);
  amount must be within $0.1 Mn.

| Field | Agreement |
|---|---|
| Date | 100.0% (143/143) |
| Amount (USD Mn) | 100.0% (143/143) |
| Stage | 99.3% (142/143) |
| Sector | 95.8% (137/143) |
| Lead investor | 76.2% (109/143) |
| **Overall** | **94.3% (674/715)** |

143 deals matched by name automatically. The 144th was the same company written two ways
("Glance" vs "Glance AI").

## What the disagreements were
All 41 disagreeing values were checked against the article's own funding table. In every case,
Gemini's value matched what the article says. The differences came from the reference dataset:
- 18 lead investors were blank in the reference, though the article names one
- 16 lead investors were shortened or reworded (e.g. "FMO" vs "Dutch entrepreneurial development bank FMO")
- 6 sector names used a different spelling ("Advance" vs "Advanced Hardware & Technology")
- 1 stage note ("Series A*" vs "Series A (part of a larger round)")

So the main weakness is not wrong facts but **inconsistent naming**. That is why
`build_clean.py` standardises names before the data is used.

## Weekly-total check
Adding up every disclosed amount per week gives the same total in the reference, the Gemini
extraction and the clean dataset. Six of the seven weeks are within $1 Mn of the rounded total
in Inc42's headline. The exception is Oct 26–30: our deals add up to $130.2 Mn, while the headline
says "over $132 Mn", a $1.8 Mn gap that is still unexplained.

| Week | Inc42 headline | Our total |
|---|---|---|
| Dec 7–13 | ~$410 Mn | $410.2 Mn |
| Nov 30–Dec 4 | ~$219 Mn | $219.0 Mn |
| Nov 23–27 | ~$147 Mn | $147.6 Mn |
| Nov 16–20 | $291+ Mn | $291.3 Mn |
| Nov 9–13 | $25+ Mn | $25.2 Mn |
| Nov 2–6 | $255 Mn | $255.5 Mn |
| Oct 26–30 | $132+ Mn | $130.2 Mn |

*Limits:* 144 deals from one news source; the reference was itself built from the same articles.
