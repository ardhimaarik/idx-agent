"""Recomputes the main tables of docs/RESEARCH.md section 6 from the two CSV files.
Run: cd backend && uv run python ../docs/scoring-test/analyse.py"""
from pathlib import Path

import pandas as pd

HERE = Path(__file__).parent
WEIGHTS = {"roe_avg": 9, "margin": 6, "roe_now": 4, "stable": 3, "growth": 3, "debt": 8, "cash": 8, "cover": 5, "liquid": 4,
           "fair": 25, "yield": 25}
HEALTH = {"debt", "cash", "cover", "liquid"}  # not used for banks

a = pd.read_csv(HERE / "test_a_10_years.csv")
print("Test A: return per year, equal weight, 0.4% cost per half year")
for name, q in (("dividend 4%+", a[a["yield"] >= 0.04]), ("all", a), ("no dividend", a[a["yield"] < 0.005])):
    r = q.groupby("date").return_next.mean() - 0.004
    print(f"  {name:14} {((1 + r).prod() ** (2 / len(r)) - 1) * 100:+.1f}%")

b = pd.read_csv(HERE / "test_b_monthly.csv")
print("\nTest B: average rank correlation with the later return, stocks that pass")
for k in WEIGHTS:
    ics = []
    for h in (3, 6, 12):
        q = b[b.passed & b[f"return_{h}m"].notna()]
        ics.append(pd.Series([g[k].rank().corr(g[f"return_{h}m"].rank()) for _, g in q.groupby("date")]).mean())
    print(f"  {k:8} " + "  ".join(f"{x:+.2f}" for x in ics))

used = {k: b.bank.map({True: 0, False: w}) if k in HEALTH else w for k, w in WEIGHTS.items()}
b["score"] = sum(b[k].fillna(0) * w for k, w in used.items()) / sum(used.values())


def signal(r) -> str:
    if not r.passed:
        return "5 stop"
    if r.vs_fair_pct > 0:
        return "4 wait"
    return "1 strong buy" if r.score >= 65 else "2 buy" if r.score >= 45 else "3 too weak"


b["signal"] = b.apply(signal, axis=1)
print("\nTest B: 6 months after each signal")
for name, q in b[b.return_6m.notna()].groupby("signal"):
    print(f"  {name:13} n={len(q):4} stocks={q.ticker.nunique():3} median {q.return_6m.median() * 100:+.1f}%  "
          f"beat IHSG {(q.return_6m > q.ihsg_6m).mean() * 100:.0f}%  fell >20% {(q.return_6m < -0.2).mean() * 100:.0f}%")
