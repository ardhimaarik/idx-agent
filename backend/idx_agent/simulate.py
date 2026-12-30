"""Monte Carlo of the DCA plan: where could NAV be in N years?

Each simulated month draws a random historical IHSG monthly return (since 2005, i.i.d. bootstrap) plus the
dividend yield / 12, after adding the monthly contribution. IHSG is a price index (no dividends) and a
proxy for the whole portfolio, buckets and reserve included. An illustration of the range, not a forecast.
"""

from __future__ import annotations

import numpy as np

from . import data
from .universe import BENCHMARK


def monthly_returns(since: str = "2005-01-01") -> np.ndarray:
    df = data.history(BENCHMARK, period="max")
    if df is None or not len(df):
        return np.array([])
    m = df["close"][df.index >= since].resample("ME").last().pct_change().dropna()
    return m.to_numpy()


def simulate(start: float, monthly: float, years: int, returns: np.ndarray, div_yield: float = 0.025,
             inflation: float = 0.03, sims: int = 2000, seed: int | None = None) -> dict:
    rng = np.random.default_rng(seed)
    n = years * 12
    r = rng.choice(returns, size=(sims, n)) + div_yield / 12
    nav = np.empty((sims, n + 1))
    nav[:, 0] = start
    for m in range(n):
        nav[:, m + 1] = (nav[:, m] + monthly) * (1 + r[:, m])
    yearly = nav[:, ::12]
    p10, p50, p90 = np.percentile(yearly, [10, 50, 90], axis=0)
    yrs = np.arange(years + 1)
    deflate = (1 + inflation) ** yrs
    contributed = start + monthly * 12 * yrs
    return {
        "years": yrs.tolist(), "p10": p10.tolist(), "p50": p50.tolist(), "p90": p90.tolist(),
        "real_p10": (p10 / deflate).tolist(), "real_p50": (p50 / deflate).tolist(), "real_p90": (p90 / deflate).tolist(),
        "contributed": contributed.tolist(),
        "prob_below_contributed": float((yearly[:, -1] < contributed[-1]).mean()),
        "sample_months": int(len(returns)),
        "assumptions": {"start": start, "monthly": monthly, "years": years, "div_yield": div_yield,
                        "inflation": inflation, "sims": sims},
    }
