# Data behind the scoring test

The observations used in [RESEARCH.md section 6](../RESEARCH.md), as of 31 December 2026. One row = one stock on one date.
`analyse.py` recomputes the main tables from these files.

These are calculated values, not a copy of Yahoo's prices and statements, which are Yahoo's to distribute. To rebuild the
files from scratch, download those with `yfinance`; the results will differ a little when Yahoo revises its data.

**test_a_10_years.csv** (1,928 rows): 21 half-yearly dates, prices and dividends only.

| Column | Meaning |
|---|---|
| `yield` | dividends of the past year / price (0.04 = 4%) |
| `mom12_1` | return from 12 months ago to 1 month ago |
| `trend200` | price vs its 200-day average |
| `lowvol` | minus the daily volatility over 120 days (higher = calmer) |
| `return_next`, `ihsg_next` | return until the next date: the stock incl. dividends (limited to -90%..+300%), IHSG price only |

**test_b_monthly.csv** (4,080 rows): 32 monthly dates, using only annual reports published by then.

| Column | Meaning |
|---|---|
| `passed` | passes the screener's filter on that date |
| `vs_fair_pct` | price vs fair value, % (below 0 = cheaper than fair value) |
| `roe_avg` ... `yield` | points per criterion, 0-100 (scales: `SCALES` in `backend/idx_agent/picker.py`) |
| `return_3m`, `ihsg_3m`, ... | return over the next 3, 6 and 12 months; empty when that period had not ended |

**test_c_monthly_all_stocks.csv** (5,716 rows): test B for every stock. Same columns, plus `shariah` (on the DES);
`financial` replaces `bank` and includes insurers and lenders. `margin` and `stable` are empty when Yahoo has no revenue.
`analyse_all_stocks.py` recomputes the "All stocks" tables.

Limits (overlapping months, today's stock list used for the past, few stocks per signal) are in RESEARCH.md section 6.
