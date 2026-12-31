"""Recomputes the "All stocks" tables of docs/RESEARCH.md section 6 from test_c_monthly_all_stocks.csv.
Run: cd backend && uv run python ../docs/scoring-test/analyse_all_stocks.py"""
from pathlib import Path

import numpy as np
import pandas as pd

HEALTH = ("debt", "cash", "cover", "liquid")  # not used for banks and other financial companies
KEYS = ("roe_avg", "margin", "roe_now", "stable", "growth", *HEALTH, "fair", "yield")
W25 = dict(zip(KEYS, (9, 6, 4, 3, 3, 8, 8, 5, 4, 25, 25)))   # used for Shariah stocks only
W15 = dict(zip(KEYS, (5, 4, 2, 2, 2, 5, 5, 3, 2, 35, 35)))   # used for all stocks


def weights(moat, health, fair, dividend):
    return {k: W25[k] * (moat if k in KEYS[:5] else health) / 25 for k in KEYS[:9]} | {"fair": fair, "yield": dividend}


SETS = {"25/25/25+25": W25, "35/30/27+8": weights(35, 30, 27, 8), "20/20/30+30": weights(20, 20, 30, 30), "15/15/35+35": W15,
        "15/35/25+25": weights(15, 35, 25, 25), "50/50/0+0": weights(50, 50, 0, 0), "0/0/50+50": weights(0, 0, 50, 50)}
r = pd.read_csv(Path(__file__).parent / "test_c_monthly_all_stocks.csv")


def score(q, w):
    used = {k: q[k].notna() & ~(q.financial & (k in HEALTH)) for k in w}
    return sum(q[k].fillna(0) * w[k] * m for k, m in used.items()) / sum(w[k] * m for k, m in used.items()).replace(0, 1)


def top12(q, s):
    chosen, sectors, commodities = [], {}, 0
    for i in np.argsort(-np.asarray(s), kind="stable"):
        sector, commodity = q.sector.values[i], q.commodity.values[i]
        if len(chosen) < 12 and sectors.get(sector, 0) < 2 and not (commodity and commodities >= 3):
            chosen.append(i)
            sectors[sector] = sectors.get(sector, 0) + 1
            commodities += commodity
    return chosen


print("Rank correlation with the later return (3 / 6 / 12 months), stocks that pass")
for k in KEYS:
    ic = []
    for h in (3, 6, 12):
        q = r[r.passed & r[f"return_{h}m"].notna() & r[k].notna() & ~(r.financial & (k in HEALTH))]
        ic.append(pd.Series([g[k].rank().corr(g[f"return_{h}m"].rank()) for _, g in q.groupby("date")]).mean())
    print(f"  {k:8} " + "  ".join(f"{x:+.2f}" for x in ic))

for name, pool in (("all stocks", r), ("Shariah only", r[r.shariah])):
    for limit, q in (("pass", pool), ("pass, not above fair value", pool[pool.vs_fair_pct <= 0])):
        print(f"\n{name}, {limit}: average return of 12 picks a month, %")
        for h in (3, 6, 12):
            months = [g for _, g in q[q.passed & q[f"return_{h}m"].notna()].groupby("date")]
            half, rng = len(months) // 2, np.random.default_rng(0)
            rand = [np.mean([g[f"return_{h}m"].values[top12(g, rng.random(len(g)))].mean() for g in months]) * 100 for _ in range(100)]
            print(f"  {h:2} months  random {np.mean(rand):+.1f} ({np.percentile(rand, 5):+.1f}..{np.percentile(rand, 95):+.1f})")
            for label, w in SETS.items():
                got = [g[f"return_{h}m"].values[top12(g, score(g, w).values)].mean() * 100 for g in months]
                print(f"     {label:12} {np.mean(got):+.1f}   first half {np.mean(got[:half]):+.1f}   second half {np.mean(got[half:]):+.1f}")

q = r[r.return_6m.notna()].copy()
q["score"] = score(q, W15)
q["signal"] = np.select([~q.passed, q.vs_fair_pct > 0, q.score >= 65, q.score >= 45], ["5 stop", "4 wait", "1 strong buy", "2 buy"], "3 too weak")
for name, pool in (("all stocks", q), ("non-Shariah only", q[~q.shariah])):
    print(f"\n6 months after each signal, 15/15/35+35, {name}")
    for s, g in pool.groupby("signal"):
        print(f"  {s:13} n={len(g):4} stocks={g.ticker.nunique():3} median {g.return_6m.median() * 100:+.1f}%  "
              f"beat IHSG {(g.return_6m > g.ihsg_6m).mean() * 100:.0f}%  fell >20% {(g.return_6m < -0.2).mean() * 100:.0f}%")
