"""How did past research hold up? For each deep report, 3/6/12 months later:

- return of the stock vs IHSG (price only, dividends not included);
- verdict "right": BUY beat IHSG, SELL/AVOID lagged it (HOLD is shown but not scored);
- toward_fair: the price moved closer to the report's fair-value midpoint.
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
from sqlmodel import select

from . import data
from .db import Research, aware, now_wib, session
from .universe import BENCHMARK

HORIZONS = {"3m": 91, "6m": 182, "12m": 365}
SCORED = {"BUY", "SELL", "AVOID"}


def _close_on(df: pd.DataFrame | None, d: date) -> float | None:
    """First close on or after `d` (None if the history doesn't reach that far)."""
    if df is None or not len(df):
        return None
    after = df["close"][df.index >= pd.Timestamp(d)]
    return float(after.iloc[0]) if len(after) else None


def _horizon(r: Research, t0: date, days: int, stock, ihsg) -> dict | None:
    if (now_wib().date() - t0).days < days:
        return None
    p0, p1 = r.price_at or _close_on(stock, t0), _close_on(stock, t0 + timedelta(days=days))
    b0, b1 = _close_on(ihsg, t0), _close_on(ihsg, t0 + timedelta(days=days))
    if not (p0 and p1 and b0 and b1):
        return None
    ret, bret = (p1 / p0 - 1) * 100, (b1 / b0 - 1) * 100
    excess = ret - bret
    right = (excess > 0 if r.verdict == "BUY" else excess < 0) if r.verdict in SCORED else None
    toward = None
    if r.fair_low and r.fair_high:
        mid = (r.fair_low + r.fair_high) / 2
        toward = abs(p1 / mid - 1) < abs(p0 / mid - 1)
    return {"price": p1, "return_pct": ret, "ihsg_pct": bret, "excess_pct": excess, "right": right,
            "toward_fair": toward}


def scorecard() -> dict:
    with session() as s:
        rows = s.exec(select(Research).where(Research.kind == "deep").order_by(Research.created_at.desc())).all()
    ihsg = data.history(BENCHMARK, period="5y")
    reports, summary = [], {h: {"scored": 0, "right": 0, "pending": 0, "fair_scored": 0, "toward_fair": 0}
                            for h in HORIZONS}
    for r in rows:
        t0 = aware(r.created_at).date()
        stock = data.history(r.ticker, period="5y")
        hz = {h: _horizon(r, t0, d, stock, ihsg) for h, d in HORIZONS.items()}
        for h, x in hz.items():
            sm = summary[h]
            if x is None:
                sm["pending"] += (now_wib().date() - t0).days < HORIZONS[h]
                continue
            if x["right"] is not None:
                sm["scored"] += 1
                sm["right"] += x["right"]
            if x["toward_fair"] is not None:
                sm["fair_scored"] += 1
                sm["toward_fair"] += x["toward_fair"]
        reports.append({"id": r.id, "ticker": r.ticker, "mode": r.mode, "verdict": r.verdict, "date": str(t0),
                        "price_at": r.price_at, "fair_low": r.fair_low, "fair_high": r.fair_high, "horizons": hz})
    return {"reports": reports, "summary": summary}
