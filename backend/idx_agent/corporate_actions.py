"""Dividends and splits for the paper portfolio (runs with the daily close job).

- Dividend: cash += dividend per share × shares held on the ex-date. No withholding tax: dividends of
  Indonesian individuals are tax-exempt when reinvested in Indonesia, and the next DCA reinvests the cash.
- Split: shares held on the ex-date × ratio (rounded down); total cost is unchanged, so the average price falls.
- Shares held on the ex-date = shares now − bought on/after the ex-date + sold on/after the ex-date.
- Only ex-dates in the last LOOKBACK_DAYS after the position was opened are applied; each one once.
"""

from __future__ import annotations

import math
from datetime import date, timedelta

from sqlmodel import select

from . import data
from .db import Account, CorporateAction, Order, Position, add_alert, aware, journal, now_wib, session
from .idx_rules import LOT_SIZE

LOOKBACK_DAYS = 30


def shares_on(ticker: str, ex: date, shares_now: int, orders: list[Order]) -> int:
    after = [o for o in orders if o.ticker == ticker and o.status == "FILLED" and aware(o.created_at).date() >= ex]
    bought = sum(o.lots * LOT_SIZE for o in after if o.side == "BUY")
    sold = sum(o.lots * LOT_SIZE for o in after if o.side == "SELL")
    return shares_now - bought + sold


def run(today: date | None = None) -> str:
    today = today or now_wib().date()
    since = today - timedelta(days=LOOKBACK_DAYS)
    lines = []
    with session() as s:
        positions = s.exec(select(Position)).all()
        orders = s.exec(select(Order)).all()
        done = {(a.ticker, a.kind, a.ex_date) for a in s.exec(select(CorporateAction)).all()}
        acct = s.get(Account, 1)
        for pos in positions:
            opened = aware(pos.opened_at).date()
            acts = data.corporate_actions(pos.ticker)
            events = [("split", d, v) for d, v in acts["splits"]] + [("dividend", d, v) for d, v in acts["dividends"]]
            for kind, d, val in sorted(events, key=lambda e: (e[1], e[0] != "split")):
                ex = date.fromisoformat(d)
                if not (opened < ex <= today and ex >= since) or (pos.ticker, kind, d) in done:
                    continue
                held = shares_on(pos.ticker, ex, pos.shares, orders)
                if held <= 0:
                    continue
                amount = 0.0
                if kind == "dividend":
                    amount = val * held
                    acct.cash += amount
                    msg = f"💰 {pos.ticker} dividend Rp{val:,.2f}/share × {held:,} shares = Rp{amount:,.0f} (ex {d})"
                else:
                    cost = pos.avg_price * pos.shares
                    pos.shares += math.floor(held * val) - held
                    pos.avg_price = cost / pos.shares if pos.shares else pos.avg_price
                    msg = f"🔀 {pos.ticker} split {val:g}:1 on {d}: {held:,} → {math.floor(held * val):,} shares"
                s.add(CorporateAction(ticker=pos.ticker, kind=kind, ex_date=d, value=val, shares=held, amount=amount))
                done.add((pos.ticker, kind, d))
                lines.append((pos.ticker, msg))
            s.add(pos)
        s.add(acct)
        s.commit()
    for ticker, m in lines:
        add_alert(m, "trade")
        journal(m, ticker=ticker, kind="trade")
    return "\n".join(m for _, m in lines)


def dividends_received(year: int | None = None) -> float:
    with session() as s:
        rows = s.exec(select(CorporateAction).where(CorporateAction.kind == "dividend")).all()
    return sum(r.amount for r in rows if year is None or r.ex_date.startswith(str(year)))
