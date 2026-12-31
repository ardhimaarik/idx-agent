"""How the plan is really doing: DCA vs IHSG bought with the same money on the same days, and whether
buying in the valuation 'buy zone' beat buying at fair / above fair.

IHSG (^JKSE) is a price index without dividends, so the shadow IHSG understates an index fund by roughly its
dividend yield; the plan's NAV includes dividends received. Returns are price-only for the zone scorecard.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

import pandas as pd
from sqlmodel import select

from . import broker, data, guards
from .db import Account, Contribution, EquitySnapshot, Order, aware, session
from .dca_backtest import irr
from .universe import BENCHMARK

ZONES = ("buy", "fair", "above fair")
MIN_DAYS_FOR_IRR = 365


def _day(d) -> pd.Timestamp:
    return pd.Timestamp(d.date() if isinstance(d, datetime) else d)


def _close_at(series: pd.Series, d) -> float | None:
    s = series[series.index <= _day(d)]
    return float(s.iloc[-1]) if len(s) else None


def compare(flows: list[tuple[datetime, float]], ihsg: pd.Series, plan_value: float, now: pd.Timestamp,
            snapshots: list[tuple[datetime, float, float | None]] = ()) -> dict:
    """flows: dated money in. snapshots: (time, plan equity, IHSG close) from the daily close job."""
    bought = [(d, a, a / px) for d, a in flows if (px := _close_at(ihsg, d))]
    contributed = sum(a for _, a, _ in bought)
    ihsg_now = _close_at(ihsg, now)
    units = sum(u for _, _, u in bought)
    ihsg_value = units * ihsg_now if ihsg_now else 0.0
    out = {"contributed": contributed, "plan_value": plan_value, "ihsg_value": ihsg_value,
           "plan_return_pct": (plan_value / contributed - 1) * 100 if contributed else None,
           "ihsg_return_pct": (ihsg_value / contributed - 1) * 100 if contributed else None,
           "plan_irr_pct": None, "ihsg_irr_pct": None, "days": 0, "months": [], "series": []}
    if not bought:
        return out
    out["days"] = (_day(now) - _day(bought[0][0])).days
    if out["days"] >= MIN_DAYS_FOR_IRR:
        money_in = [(_day(d), -a) for d, a, _ in bought]
        for key, end in (("plan_irr_pct", plan_value), ("ihsg_irr_pct", ihsg_value)):
            r = irr(money_in + [(_day(now), end)])
            out[key] = r * 100 if r is not None else None
    months = defaultdict(lambda: [0.0, 0.0, None])
    for d, a, u in bought:
        m = months[d.strftime("%Y-%m")]
        m[0] += a
        m[1] += u
        m[2] = m[2] or a / u
    out["months"] = [{"month": k, "contributed": v[0], "ihsg_at": v[2], "ihsg_value_now": v[1] * (ihsg_now or 0)}
                     for k, v in sorted(months.items())]
    for ts, equity, bench in snapshots:
        px = bench or _close_at(ihsg, ts)
        so_far = [(a, u) for d, a, u in bought if _day(d) <= _day(ts)]
        if px and so_far:
            out["series"].append({"date": str(_day(ts).date()), "contributed": sum(a for a, _ in so_far),
                                  "plan": equity, "ihsg": sum(u for _, u in so_far) * px})
    if not out["series"] or out["series"][-1]["date"] != str(_day(now).date()):
        out["series"].append({"date": str(_day(now).date()), "contributed": contributed, "plan": plan_value,
                              "ihsg": ihsg_value})
    return out


def score_zones(orders: list[dict], last: dict[str, float], ihsg: pd.Series, now: pd.Timestamp) -> dict:
    """orders: {ticker, price, zone, date}. Return since purchase per zone, and versus IHSG over the same days."""
    ihsg_now = _close_at(ihsg, now)
    rows = defaultdict(list)
    unrecorded = 0
    for o in orders:
        px, ix = last.get(o["ticker"]), _close_at(ihsg, o["date"])
        if o["zone"] not in ZONES:
            unrecorded += 1
            continue
        if not px or not ix or not ihsg_now:
            continue
        ret = px / o["price"] - 1
        rows[o["zone"]].append((ret, ret - (ihsg_now / ix - 1), (_day(now) - _day(o["date"])).days))
    zones = {}
    for z in ZONES:
        r = rows[z]
        n = len(r)
        zones[z] = {"n": n,
                    "avg_return_pct": sum(x[0] for x in r) / n * 100 if n else None,
                    "avg_vs_ihsg_pct": sum(x[1] for x in r) / n * 100 if n else None,
                    "beat_ihsg_pct": sum(x[1] > 0 for x in r) / n * 100 if n else None,
                    "avg_days": sum(x[2] for x in r) / n if n else None}
    return {"zones": zones, "unrecorded": unrecorded}


def _flows() -> list[tuple[datetime, float]]:
    """Starting cash, then each dated contribution. Deposits from before contributions were dated count once,
    on the day of the first buy."""
    with session() as s:
        acct = s.get(Account, 1)
        rows = s.exec(select(Contribution).order_by(Contribution.created_at)).all()
        first_buy = s.exec(select(Order).where(Order.side == "BUY").order_by(Order.created_at)).first()
    if acct is None:
        return []
    flows = [(aware(acct.created_at), acct.starting_cash)] if acct.starting_cash else []
    undated = acct.contributed - sum(r.amount for r in rows)
    if undated > 1:
        flows.append((aware(first_buy.created_at if first_buy else acct.created_at), undated))
    flows += [(aware(r.created_at), r.amount) for r in rows]
    return sorted(flows, key=lambda f: f[0])


def summary() -> dict:
    now = pd.Timestamp.now().normalize()
    df = data.history(BENCHMARK, period="5y")
    ihsg = df["close"] if df is not None and len(df) else pd.Series(dtype=float)
    with session() as s:
        snaps = [(aware(x.ts), x.equity, x.benchmark) for x in s.exec(select(EquitySnapshot).order_by(EquitySnapshot.ts))]
        buys = s.exec(select(Order).where(Order.side == "BUY", Order.status == "FILLED")).all()
    buys = [o for o in buys if o.bucket not in guards.SATELLITE_BUCKETS]
    pfo = broker.portfolio()
    last = {p["ticker"]: p["price"] for p in pfo["positions"]}
    for t in {o.ticker for o in buys} - set(last):
        q = data.quote(t)
        if q:
            last[t] = q.price
    return {"dca": compare(_flows(), ihsg, pfo["equity"], now, snaps),
            "zones": score_zones([{"ticker": o.ticker, "price": o.price, "zone": o.zone, "date": aware(o.created_at)}
                                  for o in buys], last, ihsg, now)}
