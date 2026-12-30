"""Backtest of the monthly Shariah DCA plan on real historical prices.

Each month (first trading day): add the contribution, top up the reserve (15% of the contribution until it is
10% of NAV, earning the reserve yield), then buy the most underweight model stocks in whole lots at that day's
close with the buy fee (dca.allocate). Dividends are credited to cash on their ex-dates. Nothing is sold.
A stock is bought only once it trades; until then its target is spread over the stocks that do.
Benchmark: the same contributions into IHSG (a price index, so it gets no dividends).

Not simulated: the bear-market reserve ladder, the 90-day watchlist rule, DES changes over time.
Bias: today's model portfolio and DES list were picked with hindsight (look-ahead / survivorship),
so the result flatters the plan.
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from . import data, shariah
from .config import get_settings
from .dca import allocate
from .idx_rules import LOT_SIZE
from .universe import BENCHMARK


def _close(df: pd.DataFrame, d: pd.Timestamp) -> float | None:
    s = df["close"][df.index <= d]
    return float(s.iloc[-1]) if len(s) else None


def irr(flows: list[tuple[pd.Timestamp, float]]) -> float | None:
    """Annual money-weighted return for dated cash flows (negative = money in), by bisection."""
    t0 = flows[0][0]
    ts = [((d - t0).days / 365.25, v) for d, v in flows]

    def npv(r):
        return sum(v / (1 + r) ** t for t, v in ts)

    lo, hi = -0.99, 10.0
    if npv(lo) * npv(hi) > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        if npv(lo) * npv(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def run(targets: dict[str, float], hist: dict[str, pd.DataFrame], ihsg: pd.DataFrame,
        dividends: dict[str, list[tuple[str, float]]], monthly: float, fee_pct: float = 0.15,
        reserve_yield_pct: float = 5.0, reserve_target_pct: float = 10.0, reserve_contribution_pct: float = 15.0) -> dict:
    dates = ihsg.groupby([ihsg.index.year, ihsg.index.month]).head(1).index
    divs = {t: [(pd.Timestamp(d), v) for d, v in dividends.get(t, [])] for t in targets}
    shares = {t: 0 for t in targets}
    cash = reserve = div_total = 0.0
    units = 0.0
    flows, months = [], []
    unit_value, peak, max_dd, prev, nav_prev = 1.0, 1.0, 0.0, None, 0.0
    for d in dates:
        prices = {t: p for t in targets if (df := hist.get(t)) is not None and len(df) and df.index[0] <= d
                  and (p := _close(df, d))}
        if prev is not None:
            for t, lst in divs.items():
                for ex, v in lst:
                    if prev < ex <= d and shares[t]:
                        cash += v * shares[t]
                        div_total += v * shares[t]
            reserve *= (1 + reserve_yield_pct / 100) ** (1 / 12)
        stock_value = sum(shares[t] * prices.get(t, 0.0) for t in targets)
        nav_before = cash + reserve + stock_value
        if nav_prev:
            unit_value *= nav_before / nav_prev
            peak = max(peak, unit_value)
            max_dd = min(max_dd, unit_value / peak - 1)
        cash += monthly
        flows.append((d, -monthly))
        nav = nav_before + monthly
        topup = min(max(0.0, nav * reserve_target_pct / 100 - reserve), monthly * reserve_contribution_pct / 100)
        cash -= topup
        reserve += topup
        avail = {t: targets[t] for t in prices}
        scale = sum(targets.values()) / sum(avail.values()) if avail else 0
        plan = allocate(cash, {t: p * scale for t, p in avail.items()},
                        {t: shares[t] * prices[t] for t in prices}, prices, nav, fee_pct)
        for t, lots in plan.items():
            shares[t] += lots * LOT_SIZE
            cash -= lots * LOT_SIZE * prices[t] * (1 + fee_pct / 100)
        units += monthly / _close(ihsg, d)
        nav_prev = cash + reserve + sum(shares[t] * prices.get(t, 0.0) for t in targets)
        months.append({"date": str(d.date()), "contributed": monthly * len(flows), "nav": nav_prev,
                       "ihsg_nav": units * _close(ihsg, d), "cash": cash, "reserve": reserve,
                       "holdings": {t: n // LOT_SIZE for t, n in shares.items() if n}})
        prev = d
    end = ihsg.index[-1]
    for t, lst in divs.items():  # dividends after the last buy date
        for ex, v in lst:
            if prev < ex <= end and shares[t]:
                cash += v * shares[t]
                div_total += v * shares[t]
    final = cash + reserve + sum(n * (_close(hist[t], end) or 0.0) for t, n in shares.items() if n)
    ihsg_final = units * _close(ihsg, end)
    r, rb = irr(flows + [(end, final)]), irr(flows + [(end, ihsg_final)])
    return {"months": months, "summary": {
        "start": str(dates[0].date()), "end": str(end.date()), "months": len(months),
        "contributed": monthly * len(months), "final_nav": final, "irr_pct": r * 100 if r is not None else None,
        "ihsg_final": ihsg_final, "ihsg_irr_pct": rb * 100 if rb is not None else None,
        "dividends": div_total, "reserve": reserve, "cash": cash, "max_drawdown_pct": max_dd * 100,
        "late_start": {t: str(df.index[0].date()) for t, df in hist.items() if len(df) and df.index[0] > dates[0]},
        "no_data": sorted(t for t in targets if t not in hist or not len(hist[t])),
    }}


def run_live(years: int = 10) -> dict:
    cfg = get_settings()
    targets = {t.ticker: t.target_pct for t in shariah.model_portfolio() if shariah.is_eligible(t.ticker)[0]}
    start = pd.Timestamp(date.today().replace(year=date.today().year - years))
    ihsg = data.history(BENCHMARK, period="max")
    ihsg = ihsg[ihsg.index >= start]
    hist = {}
    for t in targets:
        df = data.history(t, period="max")
        if df is not None and len(df):
            hist[t] = df[df.index >= start]
    divs = {t: data.corporate_actions(t)["dividends"] for t in targets}
    out = run(targets, hist, ihsg, divs, cfg.monthly_contribution, cfg.buy_fee_pct, cfg.reserve_yield_pct,
              cfg.reserve_target_pct, cfg.reserve_contribution_pct)
    out["summary"]["years"] = years
    return out
