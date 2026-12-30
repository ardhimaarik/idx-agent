"""Data health: is the app working from fresh, complete data?

Checks
  - IHSG feed: the last bar is recent (the reserve ladder and the daily close jobs depend on it), and there
    are ≥200 bars (200-DMA).
  - prices: every holding and model-portfolio stock has a bar as recent as IHSG's; a stock stuck several
    trading days behind is usually suspended or a feed problem.
  - DES list: the last weekly sync succeeded and the decree is not stale.
  - jobs: the daily close job wrote an equity snapshot recently.
  - integrations: AI provider and Telegram bot.

Status per check: ok | warn | error. `stale_tickers()` is also used by the DCA / reserve planners so
they never size a buy off an old price.
"""

from __future__ import annotations

from datetime import date, datetime

import numpy as np
from sqlmodel import select

from . import data, des_sync, shariah
from .db import EquitySnapshot, Position, aware, now_wib, session
from .universe import BENCHMARK

STALE_AFTER_TRADING_DAYS = 2  # a stock this many IDX days behind IHSG is flagged
BENCHMARK_WARN_DAYS = 3  # business days without a new IHSG bar (long holidays can trigger this)
BENCHMARK_ERROR_DAYS = 7
DES_MAX_AGE_DAYS = 200  # OJK publishes every ~6 months
SNAPSHOT_WARN_DAYS = 3


def bdays(a: date, b: date) -> int:
    """Business days after `a` up to and including `b` (0 if b <= a)."""
    return int(np.busday_count(a, b)) if b > a else 0


def _last_dates(tickers: list[str]) -> dict[str, date]:
    hist = data.history_many(tickers, period="3mo") if tickers else {}  # history_many needs ≥30 bars
    return {t: df.index[-1].date() for t, df in hist.items() if len(df)}


def benchmark_last() -> tuple[date | None, int]:
    df = data.history(BENCHMARK, period="1y")
    if df is None or not len(df):
        return None, 0
    return df.index[-1].date(), len(df)


def stale_tickers(tickers: list[str], ref: date | None = None) -> dict[str, str]:
    """ticker -> why, for prices that are missing or behind the IHSG's last bar."""
    ref = ref or benchmark_last()[0]
    last = _last_dates(tickers)
    out = {}
    for t in tickers:
        d = last.get(t)
        if d is None:
            out[t] = "no price data"
        elif ref and bdays(d, ref) >= STALE_AFTER_TRADING_DAYS:
            out[t] = f"last price {d} ({bdays(d, ref)} trading days behind IHSG)"
    return out


def _check(name: str, status: str, detail: str, **extra) -> dict:
    return {"name": name, "status": status, "detail": detail, **extra}


def report() -> dict:
    today = now_wib().date()
    checks = []

    ref, n = benchmark_last()
    if ref is None:
        checks.append(_check("IHSG feed", "error", "No IHSG data from Yahoo Finance: prices, the reserve ladder "
                                                    "and the close jobs are running blind."))
    else:
        age = bdays(ref, today)
        st = "error" if age >= BENCHMARK_ERROR_DAYS else "warn" if age >= BENCHMARK_WARN_DAYS else "ok"
        msg = f"Last bar {ref}" + (f", {age} business days old" if age else ", today")
        if n < 200:
            st, msg = "warn" if st == "ok" else st, msg + f"; only {n} bars (the 200-day average needs 200)"
        checks.append(_check("IHSG feed", st, msg + ("" if st == "ok" else
                                                      " (normal over exchange holidays; otherwise a feed problem)")))

    with session() as s:
        held = [p.ticker for p in s.exec(select(Position)).all()]
        snap = s.exec(select(EquitySnapshot).order_by(EquitySnapshot.ts.desc())).first()
    tickers = sorted(set(held) | set(shariah.targets()))
    stale = stale_tickers(tickers, ref) if ref else {}
    if stale:
        checks.append(_check("Prices", "warn" if len(stale) < len(tickers) / 2 else "error",
                             f"{len(stale)} of {len(tickers)} stocks have missing or old prices; DCA and reserve "
                             "buys skip them until data is back (a suspended stock looks like this).",
                             items=[{"ticker": t, "why": w} for t, w in stale.items()]))
    else:
        checks.append(_check("Prices", "ok", f"All {len(tickers)} holdings and model stocks are current"))

    sync = des_sync.last_status()
    header, _ = des_sync.read_csv(shariah.UNIVERSE_CSV) if shariah.UNIVERSE_CSV.exists() else ([], [])
    decree, ddate = des_sync.current_decree(header)
    if not sync:
        checks.append(_check("Shariah list (DES)", "warn", f"{decree or 'Unknown decree'}; never synced from OJK. "
                                                            "Use Plan → Sync DES now."))
    else:
        checked = aware(datetime.fromisoformat(sync["checked_at"])) if sync.get("checked_at") else None
        old = ddate and (today - ddate).days > DES_MAX_AGE_DAYS
        st = "warn" if (sync.get("ok") is False or old) else "ok"
        msg = f"{decree} ({ddate})"
        if checked:
            msg += f", checked {checked:%d %b %H:%M}"
        if sync.get("ok") is False:
            msg += f"; last check failed: {str(sync.get('result', '')).splitlines()[0][:160]}"
        elif old:
            msg += f"; decree is over {DES_MAX_AGE_DAYS} days old, a newer list is probably due"
        checks.append(_check("Shariah list (DES)", st, msg))

    if snap is None:
        checks.append(_check("Daily close job", "warn", "No equity snapshot yet; it runs Mon–Fri 16:20 WIB while "
                                                         "`idx-agent serve` is running."))
    else:
        d = aware(snap.ts).date()
        age = bdays(d, today)
        checks.append(_check("Daily close job", "warn" if age >= SNAPSHOT_WARN_DAYS else "ok",
                             f"Last snapshot {d}" + (f" ({age} business days ago: was the app off?)"
                                                     if age >= SNAPSHOT_WARN_DAYS else "")))

    from . import agent, telegram_bot  # local: these import a lot
    llm = agent.describe()
    checks.append(_check("AI agent", "ok" if llm["provider"] else "warn",
                         f"{llm['provider']} · {llm['model']}" if llm["provider"] else "No key: research is off"))
    tg = telegram_bot.info()
    checks.append(_check("Telegram", "ok" if tg["running"] and tg["chat_linked"] else "warn",
                         f"@{tg['username']} paired" if tg["running"] and tg["chat_linked"]
                         else tg.get("error") or ("running, not paired" if tg["running"] else "off")))

    order = {"ok": 0, "warn": 1, "error": 2}
    overall = max((c["status"] for c in checks), key=order.get, default="ok")
    return {"status": overall, "checked_at": now_wib().isoformat(), "checks": checks}
