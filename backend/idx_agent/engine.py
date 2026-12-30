"""The trading loop: monitor positions, scan for signals, rebalance core, snapshot equity.

Every job returns a short human-readable report and pushes notable events to
registered notifiers (Telegram, logs).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import timedelta

from sqlmodel import select

from . import broker, data
from .config import get_settings
from .db import EquitySnapshot, Order, Position, Signal, now_wib, session
from .idx_rules import LOT_SIZE, lots_for_budget
from .strategies import rank_core, regime_ok, swing_entries, swing_exit
from .universe import BENCHMARK, get_universe

log = logging.getLogger(__name__)

_notifiers: list[Callable[[str], None]] = []


def register_notifier(fn: Callable[[str], None]) -> None:
    _notifiers.append(fn)


def notify(text: str) -> None:
    log.info(text)
    for fn in _notifiers:
        try:
            fn(text)
        except Exception:
            log.exception("notifier failed")


def _store_signals(sigs) -> list[Signal]:
    out = []
    cutoff = now_wib() - timedelta(hours=20)
    with session() as s:
        for sg in sigs:
            dup = s.exec(select(Signal).where(Signal.ticker == sg.ticker, Signal.strategy == sg.strategy,
                                              Signal.created_at >= cutoff)).first()
            if dup:
                out.append(dup)
                continue
            row = Signal(**sg.dict())
            s.add(row)
            s.commit()
            s.refresh(row)
            out.append(row)
    return out


def _mark(signal_id: int, status: str) -> None:
    with session() as s:
        row = s.get(Signal, signal_id)
        if row:
            row.status = status
            s.add(row)
            s.commit()


# --------------------------------------------------------------------------- monitor

def monitor_positions() -> str:
    """Check stops/targets/trailing stops on all open positions."""
    cfg = get_settings()
    with session() as s:
        positions = s.exec(select(Position)).all()
    if cfg.shariah:
        # Long-term buckets have no price stops (deck: never sell Core in a drawdown);
        # exits come from plan.run_checks() and the journal. Only the swing satellite is monitored.
        positions = [p for p in positions if p.bucket == "swing"]
    positions = [p for p in positions if p.bucket != "intraday"]  # managed by intraday.run_live
    if not positions:
        return "No open positions to monitor."
    lines = []
    hist = data.history_many([p.ticker for p in positions], period="1y")
    for p in positions:
        df = hist.get(p.ticker)
        if df is None:
            continue
        if p.bucket == "swing":
            reason, highest = swing_exit(df, p.stop_loss, p.take_profit, p.highest_close)
        else:
            close = float(df["close"].iloc[-1])
            highest = max(p.highest_close or close, close)
            reason = f"core stop ({close:,.0f} <= {p.stop_loss:,.0f})" if p.stop_loss and close <= p.stop_loss else None
        with session() as s:
            row = s.get(Position, p.id)
            if row:
                row.highest_close = highest
                s.add(row)
                s.commit()
        if reason:
            if cfg.autopilot:
                try:
                    fill = broker.sell(p.ticker, source="autopilot", reason=reason)
                    lines.append(f"🔴 {fill.text()} — {reason}")
                except broker.OrderError as e:
                    lines.append(f"⚠️ exit {p.ticker} failed: {e}")
            else:
                lines.append(f"⚠️ EXIT signal {p.ticker}: {reason}")
    report = "\n".join(lines) if lines else f"Monitored {len(positions)} positions — no exits."
    if lines:
        notify("📡 Position monitor\n" + report)
    return report


# --------------------------------------------------------------------------- swing

def scan_swing() -> str:
    cfg = get_settings()
    if cfg.swing_allocation_pct <= 0:
        return "Swing satellite disabled (SWING_ALLOCATION_PCT=0)."
    universe = get_universe()
    hist = data.history_many(universe, period="2y")
    sigs = []
    for t, df in hist.items():
        sigs.extend(swing_entries(t, df))
    sigs.sort(key=lambda s: s.score, reverse=True)
    stored = _store_signals(sigs)
    if not stored:
        return f"Swing scan: {len(hist)} stocks, no setups."

    lines = [f"🔎 Swing scan: {len(stored)} setups in {len(hist)} stocks"]
    for sg in stored[:8]:
        lines.append(f"• {sg.ticker} {sg.strategy} @ {sg.price:,.0f} SL {sg.stop_loss:,.0f} TP {sg.take_profit:,.0f} (score {sg.score:.0f})")

    bull = regime_ok(data.history(BENCHMARK, period="2y"))
    if not bull:
        lines.append("🐻 IHSG below 200-day SMA — regime filter ON, no new swing entries (signals logged only).")
    elif cfg.autopilot:
        lines.extend(_execute_swing(stored))
    report = "\n".join(lines)
    notify(report)
    return report


def _execute_swing(signals: list[Signal]) -> list[str]:
    cfg = get_settings()
    out = []
    pf = broker.portfolio()
    held = {p["ticker"] for p in pf["positions"]}
    swing_mv = sum(p["market_value"] for p in pf["positions"] if p["bucket"] == "swing")
    open_swing = sum(1 for p in pf["positions"] if p["bucket"] == "swing")
    swing_budget = pf["equity"] * cfg.swing_allocation_pct / 100 - swing_mv
    for sg in signals:
        if sg.status != "NEW":
            continue
        if open_swing >= cfg.max_open_swing or swing_budget <= 0:
            break
        if sg.ticker in held:
            _mark(sg.id, "SKIPPED")
            continue
        lots = broker.size_swing(pf["equity"], min(pf["cash"], swing_budget), sg.price, sg.stop_loss)
        if lots <= 0:
            _mark(sg.id, "SKIPPED")
            continue
        try:
            fill = broker.buy(sg.ticker, lots, bucket="swing", stop_loss=sg.stop_loss, take_profit=sg.take_profit,
                              strategy=sg.strategy, source="autopilot", reason=sg.rationale)
            _mark(sg.id, "EXECUTED")
            out.append(f"🟢 {fill.text()}")
            held.add(sg.ticker)
            open_swing += 1
            swing_budget -= fill.price * fill.lots * LOT_SIZE
            pf = broker.portfolio()
        except broker.OrderError as e:
            _mark(sg.id, "SKIPPED")
            out.append(f"⚠️ {sg.ticker}: {e}")
    return out


# --------------------------------------------------------------------------- core

def rebalance_core(force: bool = False) -> str:
    """Legacy profile: monthly core rebalance (first trading day) unless force=True."""
    cfg = get_settings()
    if cfg.shariah:
        return "Core ranking rebalance belongs to the legacy profile; the Shariah plan uses the DCA planner (/dca)."
    today = now_wib().date()
    if not force:
        with session() as s:
            last = s.exec(select(Order).where(Order.bucket == "core").order_by(Order.created_at.desc())).first()
        if last and (last.created_at.year, last.created_at.month) == (today.year, today.month):
            return "Core already rebalanced this month."

    universe = get_universe()
    hist = data.history_many(universe, period="2y")
    funds = {t: data.fundamentals(t) for t in hist}
    ranked = rank_core(hist, funds)
    sig_ids = {row.ticker: row.id for row in _store_signals(ranked[: cfg.max_core_holdings])}
    n = cfg.max_core_holdings
    top = [r for r in ranked[:n] if r.score >= 55]
    keep_zone = {r.ticker for r in ranked[: 2 * n]}
    lines = ["🏛 Core rebalance — top ranked: " + ", ".join(f"{r.ticker}({r.score:.0f})" for r in ranked[:n])]

    if not cfg.autopilot:
        notify("\n".join(lines))
        return "\n".join(lines)

    pf = broker.portfolio()
    core = [p for p in pf["positions"] if p["bucket"] == "core"]
    for p in core:
        if p["ticker"] not in keep_zone:
            try:
                fill = broker.sell(p["ticker"], source="autopilot", reason="dropped out of core ranking")
                lines.append(f"🔴 {fill.text()}")
            except broker.OrderError as e:
                lines.append(f"⚠️ {p['ticker']}: {e}")

    pf = broker.portfolio()
    held_core = {p["ticker"]: p for p in pf["positions"] if p["bucket"] == "core"}
    held_any = {p["ticker"] for p in pf["positions"]}
    target_each = pf["equity"] * cfg.core_allocation_pct / 100 / n
    for r in top:
        if r.ticker in held_any and r.ticker not in held_core:
            continue  # already held as a swing trade
        current = held_core.get(r.ticker, {}).get("market_value", 0)
        gap = target_each - current
        lots = lots_for_budget(min(gap, broker.portfolio()["cash"]), r.price, cfg.buy_fee_pct)
        if lots <= 0 or gap < target_each * 0.25:
            continue
        try:
            fill = broker.buy(r.ticker, lots, bucket="core", stop_loss=r.stop_loss, strategy=r.strategy,
                              source="autopilot", reason=f"core score {r.score:.0f}: {r.rationale}")
            lines.append(f"🟢 {fill.text()}")
            if r.ticker in sig_ids:
                _mark(sig_ids[r.ticker], "EXECUTED")
        except broker.OrderError as e:
            lines.append(f"⚠️ {r.ticker}: {e}")
    report = "\n".join(lines)
    notify(report)
    return report


# --------------------------------------------------------------------------- reporting

def snapshot_equity() -> dict:
    pf = broker.portfolio()
    bench = data.quote(BENCHMARK)
    with session() as s:
        s.add(EquitySnapshot(equity=pf["equity"], cash=pf["cash"], benchmark=bench.price if bench else None))
        s.commit()
    return pf


def daily_brief() -> str:
    pf = broker.portfolio()
    bench = data.quote(BENCHMARK)
    lines = [
        f"📊 IDX daily brief — {now_wib():%a %d %b %Y}",
        f"IHSG {bench.price:,.2f} ({bench.change_pct:+.2f}%)" if bench else "IHSG n/a",
        f"NAV Rp{pf['equity']:,.0f} ({pf['return_pct']:+.2f}% on Rp{pf['invested']:,.0f} invested) | "
        f"cash Rp{pf['cash']:,.0f} | reserve Rp{pf['reserve']:,.0f}",
    ]
    for p in pf["positions"]:
        lines.append(f"• {p['ticker']} [{p['bucket']}] {p['lots']} lot {p['price']:,.0f} ({p['unrealized_pct']:+.1f}%)")
    with session() as s:
        new = s.exec(select(Signal).where(Signal.status == "NEW", Signal.bucket == "swing")
                     .order_by(Signal.created_at.desc()).limit(5)).all()
    if new:
        lines.append("Open setups: " + ", ".join(f"{x.ticker}({x.strategy})" for x in new))
    from .proposals import pending
    pend = pending()
    if pend:
        lines.append(f"⏳ {len(pend)} proposal(s) awaiting approval: " + ", ".join(f"{p.ticket} {p.side} {p.ticker}" for p in pend[:6]))
    return "\n".join(lines)
