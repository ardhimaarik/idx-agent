"""Intraday paper practice: opening-range breakout (ORB) on 15-minute bars. Long only, flat by the close.

Rules (one trade per stock per day):
  - opening range = high/low of the bars before 09:30 WIB (the first two 15-minute bars);
  - entry: the first bar before 14:30 that closes above the range high, at that close;
  - stop = range low (skipped if more than MAX_STOP_PCT below the entry); target = entry + REWARD_R × risk;
  - exit at the stop, the target, or 15:45 (if a bar touches both, the stop is assumed first).
Data is Yahoo's 15-minute bars, ~15 minutes late, so this is practice: a real day trader would be filled at
different prices. Off unless INTRADAY_ALLOCATION_PCT > 0. In the Shariah profile only DES stocks are traded
(the guards apply), but note that fast speculative trading sits poorly with the deck's long-term intent.
"""

from __future__ import annotations

from datetime import time

import pandas as pd
from sqlmodel import select

from . import broker, data, shariah
from .config import get_settings
from .db import Order, aware, now_wib, session, watchlist
from .idx_rules import round_to_tick

OR_END, ENTRY_END, EXIT_AT = time(9, 30), time(14, 30), time(15, 45)
MAX_STOP_PCT = 3.0
REWARD_R = 2.0


def orb_trade(bars: pd.DataFrame, complete: bool = True) -> dict | None:
    """The ORB trade in one day's bars, or None. complete=False (live): an open trade has exit=None."""
    bars = bars.sort_index()
    times = bars.index.time
    opening = bars[times < OR_END]
    if len(opening) < 2:
        return None
    hi, lo = float(opening["high"].max()), float(opening["low"].min())
    rest = bars[times >= OR_END]
    sig = next((i for i, (ts, c) in enumerate(zip(rest.index, rest["close"])) if ts.time() < ENTRY_END and c > hi), None)
    if sig is None:
        return None
    entry, stop = round_to_tick(float(rest["close"].iloc[sig]), "up"), round_to_tick(lo, "down")
    if entry <= stop or (entry - stop) / entry * 100 > MAX_STOP_PCT:
        return None
    target = round_to_tick(entry + REWARD_R * (entry - stop), "up")
    trade = {"entry_time": rest.index[sig], "entry": entry, "stop": stop, "target": target, "exit": None, "why": None}
    for ts, row in rest.iloc[sig + 1:].iterrows():
        if row["low"] <= stop:
            trade.update(exit=stop, why="stop")
        elif row["high"] >= target:
            trade.update(exit=target, why="target")
        elif ts.time() >= EXIT_AT:
            trade.update(exit=round_to_tick(float(row["close"])), why="time")
        if trade["exit"] is not None:
            trade["exit_time"] = ts
            break
    if trade["exit"] is None and complete:
        trade.update(exit=round_to_tick(float(rest["close"].iloc[-1])), why="time", exit_time=rest.index[-1])
    if trade["exit"] is not None:
        cfg = get_settings()
        trade["r"] = (trade["exit"] - entry) / (entry - stop)
        trade["net_pct"] = (trade["exit"] * (1 - cfg.sell_fee_pct / 100) / (entry * (1 + cfg.buy_fee_pct / 100)) - 1) * 100
    return trade


def backtest_bars(hist: dict[str, pd.DataFrame]) -> dict:
    trades = []
    for t, df in hist.items():
        for d, bars in df.groupby(df.index.date):
            tr = orb_trade(bars)
            if tr:
                trades.append({"ticker": t, "date": str(d), **{k: tr[k] for k in ("entry", "stop", "target", "exit",
                                                                                   "why", "r", "net_pct")}})
    n = len(trades)
    return {"trades": trades, "summary": {
        "trades": n, "wins": sum(x["r"] > 0 for x in trades),
        "win_rate_pct": sum(x["r"] > 0 for x in trades) / n * 100 if n else None,
        "avg_r": sum(x["r"] for x in trades) / n if n else None,
        "avg_net_pct": sum(x["net_pct"] for x in trades) / n if n else None,
        "by_exit": {w: sum(x["why"] == w for x in trades) for w in ("target", "stop", "time")},
        "tickers": len(hist), "days": len({x["date"] for x in trades})}}


def universe() -> list[str]:
    return sorted(set(shariah.targets()) | set(watchlist()))


def backtest(tickers: list[str] | None = None) -> dict:
    """ORB over the last ~60 days of 15-minute bars (all Yahoo keeps)."""
    hist = {}
    for t in tickers or universe():
        df = data.history(t, period="60d", interval="15m")
        if df is not None and len(df):
            hist[t] = df
    return backtest_bars(hist)


def _traded_today(ticker: str) -> bool:
    today = now_wib().date()
    with session() as s:
        rows = s.exec(select(Order).where(Order.ticker == ticker, Order.bucket == "intraday")).all()
    return any(aware(o.created_at).date() == today for o in rows)


def run_live() -> str:
    """Every 15 minutes in market hours: manage open intraday trades, then look for fresh breakouts."""
    cfg = get_settings()
    if cfg.intraday_allocation_pct <= 0:
        return ""
    now = now_wib()
    today = now.date()
    lines = []
    pf = broker.portfolio()
    for p in [p for p in pf["positions"] if p["bucket"] == "intraday"]:
        df = data.history(p["ticker"], period="1d", interval="15m")
        bars = df[df.index.date == today] if df is not None and len(df) else df
        low = float(bars["low"].min()) if bars is not None and len(bars) else p["price"]
        high = float(bars["high"].max()) if bars is not None and len(bars) else p["price"]
        why = ("stop" if p.get("stop_loss") and low <= p["stop_loss"] else
               "target" if p.get("take_profit") and high >= p["take_profit"] else
               "close of day" if now.time() >= EXIT_AT else None)
        if why:
            try:
                lines.append("⏱ " + broker.sell(p["ticker"], source="intraday", reason=f"intraday {why}").text())
            except broker.OrderError as e:
                lines.append(f"⚠️ intraday exit {p['ticker']} failed: {e}")
    if now.time() >= ENTRY_END:
        return "\n".join(lines)
    pf = broker.portfolio()
    book = [p for p in pf["positions"] if p["bucket"] == "intraday"]
    budget = pf["equity"] * cfg.intraday_allocation_pct / 100 - sum(p["market_value"] for p in book)
    for t in universe():
        if len(book) >= cfg.intraday_max_open or budget <= 0:
            break
        if any(p["ticker"] == t for p in book) or _traded_today(t):
            continue
        df = data.history(t, period="1d", interval="15m")
        if df is None or not len(df):
            continue
        bars = df[df.index.date == today]
        tr = orb_trade(bars, complete=False) if len(bars) else None
        if not tr or tr["exit"] is not None or tr["entry_time"] != bars.index[-1]:
            continue  # no signal, already over, or not a fresh signal on the latest bar
        lots = broker.size_swing(pf["equity"], min(pf["cash"], budget), tr["entry"], tr["stop"])
        if lots <= 0:
            continue
        try:
            fill = broker.buy(t, lots, bucket="intraday", stop_loss=tr["stop"], take_profit=tr["target"],
                              strategy="orb", source="intraday",
                              reason=f"ORB breakout, stop {tr['stop']:,} target {tr['target']:,}")
        except broker.OrderError as e:
            lines.append(f"⚠️ intraday entry {t} skipped: {e}")
            continue
        lines.append("⚡ " + fill.text())
        book.append({"ticker": t, "market_value": fill.price * lots * 100})
        budget -= fill.price * lots * 100
    return "\n".join(lines)
