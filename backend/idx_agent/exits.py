"""Stocks that fail the Shariah screener, or were replaced in the plan by a much better score (picker.py): stop
buying, then leave in stages (paper account). "Fails" below covers both.

  - fails the latest screen        -> no DCA / reserve buys from then on;
  - still fails CONFIRM_DAYS later -> confirmed, i.e. the next half-yearly screen agrees. One screen can be noise
    or a cyclical low (the deck: a single bad quarter is not a sell trigger);
  - confirmed and price above fair value -> journal a sell intent, wait out the 7-day cooling-off, then propose a
    third of the position (trigger ROTATION: one stock per quarter), at most one tranche per TRANCHE_DAYS;
  - still held after REVIEW_DAYS   -> alert to review the thesis by hand. Never an automatic sale below fair value;
  - passes a later screen          -> cleared, buying resumes.
DES exits, debt, governance etc. keep their own faster rules (plan.py, guards.py).
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta

from sqlmodel import select

from . import bibit, broker, guards, proposals, screener, shariah, valuation
from .db import ExitWatch, Proposal, add_alert, aware, journal, now_wib, session

CONFIRM_DAYS = 150  # screens run in June and December
TRANCHES = 3
TRANCHE_DAYS = 30
REVIEW_DAYS = 365


def watched() -> dict[str, ExitWatch]:
    with session() as s:
        return {w.ticker: w for w in s.exec(select(ExitWatch)).all()}


def confirmed(w: ExitWatch, screen_at: datetime) -> bool:
    return screen_at - aware(w.since) >= timedelta(days=CONFIRM_DAYS)


def _long_term_positions() -> dict[str, dict]:
    return {p["ticker"]: p for p in broker.portfolio()["positions"] if p["bucket"] not in guards.SATELLITE_BUCKETS}


def sync() -> list[str]:
    """Bring the watch list in line with the latest screen. No screen yet: nothing changes."""
    screen = screener.last()
    if not screen:
        return []
    ran_at = datetime.fromisoformat(screen["ran_at"])
    rows = {r["ticker"]: r for r in screen["rows"]}
    replaced = shariah.plan().get("replaced", {})
    held = {t for t, sh in bibit.shares_held(bibit.transactions()).items() if sh > 0.5}
    lines = []
    with session() as s:
        have = {w.ticker: w for w in s.exec(select(ExitWatch)).all()}
        for t in sorted(set(shariah.targets()) | set(_long_term_positions()) | held | set(have)):
            fails = rows[t]["fails"] if t in rows else ["not among the liquid stocks screened"]
            if not fails and t in replaced and replaced[t] in rows:
                new = replaced[t]
                fails = [f"replaced by {new}: score {rows[t]['final']:.0f} vs {rows[new]['final']:.0f}"]
            w = have.get(t)
            if not fails:
                if w:
                    s.delete(w)
                    lines.append(f"✅ {t} has no exit reason any more")
                continue
            if w is None:
                w = ExitWatch(ticker=t, since=ran_at)
                lines.append(f"⏸ {t}, no new buys ({'; '.join(fails)})")
            w.reasons = "; ".join(fails)
            s.add(w)
        s.commit()
    for ln in lines:
        add_alert(ln, "info")
    return lines


def _last_tranche(ticker: str) -> datetime | None:
    with session() as s:
        p = s.exec(select(Proposal).where(Proposal.ticker == ticker, Proposal.kind == "EXIT")
                   .order_by(Proposal.created_at.desc())).first()
    return aware(p.created_at) if p else None


def run() -> list[str]:
    """Daily: sync, then propose at most one exit tranche."""
    from .reserve import _alert_once  # local import: reserve -> dca -> exits
    lines = sync()
    screen = screener.last()
    if not screen:
        return lines
    ran_at, now = datetime.fromisoformat(screen["ran_at"]), now_wib()
    held = _long_term_positions()
    # a stock already being sold goes first, then the one failing longest
    for t, w in sorted(watched().items(), key=lambda kv: (not kv[1].start_lots, kv[1].since)):
        p = held.get(t)
        if not p or not confirmed(w, ran_at) or not shariah.is_eligible(t)[0]:  # off the DES: DES_EXIT handles it
            continue
        if now - aware(w.since) >= timedelta(days=REVIEW_DAYS):
            msg = (f"{t}: failing the screener for over a year and still held ({w.reasons}). Review the thesis: if it "
                   "is broken, sell with trigger THESIS_BROKEN instead of waiting for fair value.")
            if _alert_once(msg, f"{t}: failing the screener for over a year", days=90):
                lines.append("🔎 " + msg)
        fair = valuation.value(t).get("fair")
        if not fair or p["price"] < fair:
            continue
        intent = guards.latest_sell_intent(t)
        if intent is None or now - aware(intent.created_at) > timedelta(days=guards.SELL_INTENT_MAX_AGE_DAYS):
            journal(f"Exit rule: failed two half-yearly screens ({w.reasons}) and trades at or above fair value "
                    f"Rp{fair:,.0f}. A third can be sold after the cooling-off.", ticker=t, kind="sell_intent")
            lines.append(f"📝 {t}: confirmed exit reason at/above fair value; cooling-off started")
            continue
        last = _last_tranche(t)
        if proposals.pending(side="SELL", kind="EXIT") or (last and now - last < timedelta(days=TRANCHE_DAYS)):
            continue
        start = w.start_lots or p["lots"]
        lots = min(p["lots"], math.ceil(start / TRANCHES))
        order = guards.OrderIntent("SELL", t, lots, p["price"], p["bucket"], trigger="ROTATION")
        if guards.check(guards.GuardContext(order, broker.portfolio())):
            continue  # cooling-off still running, or another stock was rotated this quarter
        with session() as s:
            row = s.get(ExitWatch, t)
            row.start_lots = start
            s.add(row)
            s.commit()
        pr = proposals.create(kind="EXIT", side="SELL", ticker=t, lots=lots, est_price=p["price"], bucket=p["bucket"],
                              trigger="ROTATION", batch=f"EXIT-{now:%Y-%m-%d}",
                              reason=f"Exit tranche (1/{TRANCHES} of {start} lots): failed two screens ({w.reasons}); "
                                     f"price at or above fair value Rp{fair:,.0f}")
        lines.append("🚪 " + proposals.summary_line(pr))
    return lines
