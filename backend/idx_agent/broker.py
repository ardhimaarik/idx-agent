"""Paper broker that enforces IDX rules (lots, ticks, ARA/ARB, fees, position limits).

Fills happen at the latest (delayed) close rounded to a valid tick. This is a
simulation; nothing here talks to a real broker.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlmodel import select

from . import data, guards
from .config import get_settings
from .db import Account, Contribution, DcaPause, ExitWatch, Order, Position, Proposal, ReserveState, add_alert, journal, session, set_setting
from .idx_rules import LOT_SIZE, lots_for_budget, price_limits, round_to_tick


class OrderError(Exception):
    pass


@dataclass
class Fill:
    order_id: int
    ticker: str
    side: str
    lots: int
    price: float
    fee: float
    realized_pnl: float | None = None

    def text(self) -> str:
        s = f"{self.side} {self.ticker} {self.lots} lot @ {self.price:,.0f} (fee {self.fee:,.0f})"
        if self.realized_pnl is not None:
            s += f" | P/L {self.realized_pnl:+,.0f}"
        return s


def _price(ticker: str) -> tuple[float, float]:
    q = data.quote(ticker)
    if q is None:
        raise OrderError(f"No market data for {ticker}")
    return q.price, q.prev_close


def portfolio(prices: dict[str, float] | None = None) -> dict:
    """Account snapshot with mark-to-market values."""
    with session() as s:
        acct = s.get(Account, 1)
        positions = s.exec(select(Position)).all()
        rows, mv_total = [], 0.0
        for p in positions:
            px = (prices or {}).get(p.ticker)
            if px is None:
                q = data.quote(p.ticker)
                px = q.price if q else p.avg_price
            mv = px * p.shares
            mv_total += mv
            rows.append({
                "id": p.id, "ticker": p.ticker, "bucket": p.bucket, "strategy": p.strategy,
                "lots": p.shares // LOT_SIZE, "shares": p.shares, "avg_price": p.avg_price,
                "price": px, "market_value": mv, "unrealized": mv - p.avg_price * p.shares,
                "unrealized_pct": (px / p.avg_price - 1) * 100 if p.avg_price else 0,
                "stop_loss": p.stop_loss, "take_profit": p.take_profit,
                "opened_at": p.opened_at.isoformat(),
            })
        equity = acct.cash + acct.reserve + mv_total
        invested = acct.starting_cash + acct.contributed
        for r in rows:
            r["weight_pct"] = r["market_value"] / equity * 100 if equity else 0
        realized = sum(o.realized_pnl or 0 for o in s.exec(select(Order).where(Order.side == "SELL")).all())
        return {
            "cash": acct.cash, "reserve": acct.reserve, "starting_cash": acct.starting_cash,
            "contributed": acct.contributed, "invested": invested, "market_value": mv_total,
            "equity": equity, "return_pct": (equity / invested - 1) * 100 if invested else 0.0,
            "realized_pnl": realized, "positions": sorted(rows, key=lambda r: -r["market_value"]),
        }


def default_bucket(ticker: str) -> str:
    cfg = get_settings()
    if not cfg.shariah:
        return "swing"
    from .shariah import bucket_of
    return bucket_of(ticker) or "value"


def _zone(ticker: str) -> str:
    """Valuation zone right now, stored on the order for the buy-zone scorecard ("" if unknown)."""
    try:
        from . import valuation
        return valuation.value(ticker).get("zone") or ""
    except Exception:
        return ""


def buy(ticker: str, lots: int, *, bucket: str | None = None, stop_loss: float | None = None,
        take_profit: float | None = None, strategy: str = "", source: str = "manual",
        reason: str = "", limit_price: float | None = None) -> Fill:
    cfg = get_settings()
    ticker = ticker.upper()
    bucket = bucket or default_bucket(ticker)
    if lots <= 0:
        raise OrderError("Lots must be > 0")
    last, prev = _price(ticker)
    zone = "" if bucket in guards.SATELLITE_BUCKETS or not cfg.shariah else _zone(ticker)
    px = round_to_tick(limit_price if limit_price else last, "up")
    lo, hi = price_limits(prev, cfg.arb_pct)
    if not lo <= px <= hi:
        raise OrderError(f"Price {px:,} outside auto-rejection band {lo:,}–{hi:,}")
    if limit_price and limit_price < last:
        raise OrderError(f"Limit {limit_price:,.0f} below market {last:,.0f}; not filled (paper fills at market)")

    gross = px * lots * LOT_SIZE
    fee = gross * cfg.buy_fee_pct / 100
    pf = portfolio()
    why = guards.check(guards.GuardContext(guards.OrderIntent("BUY", ticker, lots, px, bucket, source), pf))
    if why:
        raise OrderError(why)
    if gross + fee > pf["cash"]:
        raise OrderError(f"Insufficient cash: need {gross + fee:,.0f}, have {pf['cash']:,.0f}")
    existing = next((p for p in pf["positions"] if p["ticker"] == ticker), None)
    new_weight = ((existing["market_value"] if existing else 0) + gross) / pf["equity"] * 100
    if new_weight > cfg.max_position_pct + 0.01:
        raise OrderError(f"Position would be {new_weight:.1f}% of equity (max {cfg.max_position_pct}%)")

    with session() as s:
        acct = s.get(Account, 1)
        acct.cash -= gross + fee
        pos = s.exec(select(Position).where(Position.ticker == ticker)).first()
        shares = lots * LOT_SIZE
        if pos:
            total_cost = pos.avg_price * pos.shares + px * shares
            pos.shares += shares
            pos.avg_price = total_cost / pos.shares
            pos.stop_loss = stop_loss or pos.stop_loss
            pos.take_profit = take_profit or pos.take_profit
        else:
            pos = Position(ticker=ticker, bucket=bucket, shares=shares, avg_price=px, stop_loss=stop_loss,
                           take_profit=take_profit, highest_close=px, strategy=strategy)
        s.add(pos)
        order = Order(ticker=ticker, side="BUY", lots=lots, price=px, fee=fee, bucket=pos.bucket,
                      reason=reason, source=source, zone=zone)
        s.add(order)
        s.add(acct)
        s.commit()
        s.refresh(order)
    fill = Fill(order.id, ticker, "BUY", lots, px, fee)
    add_alert(f"[{source}] {fill.text()} — {reason}".strip(" —"), "trade")
    journal(f"{fill.text()} [{bucket}] — {reason}".strip(" —"), ticker=ticker, kind="trade")
    return fill


def exercise_rights(ticker: str, lots: int, price: float, *, source: str = "manual", reason: str = "") -> Fill:
    """Exercise rights (HMETD): buy new shares at the fixed exercise price. Not an exchange trade, so the
    market-price, tick and auto-rejection checks don't apply; the plan guards do. No trading fee."""
    ticker = ticker.upper()
    pf = portfolio()
    held = next((p for p in pf["positions"] if p["ticker"] == ticker), None)
    if not held:
        raise OrderError(f"No open position in {ticker}: rights go to existing holders")
    why = guards.check(guards.GuardContext(guards.OrderIntent("BUY", ticker, lots, price, held["bucket"], source), pf))
    if why:
        raise OrderError(why)
    gross = price * lots * LOT_SIZE
    if gross > pf["cash"]:
        raise OrderError(f"Insufficient cash: need {gross:,.0f}, have {pf['cash']:,.0f}")
    with session() as s:
        acct = s.get(Account, 1)
        acct.cash -= gross
        pos = s.exec(select(Position).where(Position.ticker == ticker)).first()
        shares = lots * LOT_SIZE
        pos.avg_price = (pos.avg_price * pos.shares + price * shares) / (pos.shares + shares)
        pos.shares += shares
        order = Order(ticker=ticker, side="BUY", lots=lots, price=price, fee=0.0, bucket=pos.bucket,
                      reason=reason, source=source)
        s.add_all([pos, order, acct])
        s.commit()
        s.refresh(order)
    fill = Fill(order.id, ticker, "BUY", lots, price, 0.0)
    add_alert(f"[{source}] rights exercised: {fill.text()} — {reason}".strip(" —"), "trade")
    journal(f"Rights exercised: {fill.text()} — {reason}".strip(" —"), ticker=ticker, kind="trade")
    return fill


def sell(ticker: str, lots: int | None = None, *, source: str = "manual", reason: str = "",
         limit_price: float | None = None, trigger: str = "") -> Fill:
    cfg = get_settings()
    ticker = ticker.upper()
    with session() as s:
        pos = s.exec(select(Position).where(Position.ticker == ticker)).first()
        if not pos:
            raise OrderError(f"No open position in {ticker}")
        held = pos.shares // LOT_SIZE
        lots = held if lots is None else lots
        if not 0 < lots <= held:
            raise OrderError(f"Can sell 1–{held} lots of {ticker}")
        last, prev = _price(ticker)
        px = round_to_tick(limit_price if limit_price else last, "down")
        lo, hi = price_limits(prev, cfg.arb_pct)
        px = min(max(px, lo), hi)
        if limit_price and limit_price > last:
            raise OrderError(f"Limit {limit_price:,.0f} above market {last:,.0f}; not filled")
        intent = guards.OrderIntent("SELL", ticker, lots, px, pos.bucket, source, trigger)
        why = guards.check(guards.GuardContext(intent, portfolio()))
        if why:
            raise OrderError(why)

        shares = lots * LOT_SIZE
        gross = px * shares
        fee = gross * cfg.sell_fee_pct / 100
        # Realized P/L net of the sell fee; the buy fee was already paid from cash.
        pnl = gross - fee - pos.avg_price * shares
        acct = s.get(Account, 1)
        acct.cash += gross - fee
        bucket = pos.bucket
        if shares >= pos.shares:
            s.delete(pos)
        else:
            pos.shares -= shares
            s.add(pos)
        order = Order(ticker=ticker, side="SELL", lots=lots, price=px, fee=fee, bucket=bucket,
                      reason=reason, source=source, realized_pnl=pnl, trigger=trigger.upper())
        s.add(order)
        s.add(acct)
        s.commit()
        s.refresh(order)
    fill = Fill(order.id, ticker, "SELL", lots, px, fee, pnl)
    add_alert(f"[{source}] {fill.text()} — {reason}".strip(" —"), "trade")
    journal(f"{fill.text()} — {reason}{f' (trigger {trigger})' if trigger else ''}".strip(" —"),
            ticker=ticker, kind="trade")
    return fill


def size_swing(equity: float, cash: float, entry: float, stop: float) -> int:
    """Risk-based sizing: lose at most swing_risk_per_trade_pct of equity if stop hits."""
    cfg = get_settings()
    risk_per_share = max(entry - stop, entry * 0.01)
    risk_budget = equity * cfg.swing_risk_per_trade_pct / 100
    lots_risk = int(risk_budget // (risk_per_share * LOT_SIZE))
    lots_cap = lots_for_budget(equity * cfg.max_position_pct / 100, entry, cfg.buy_fee_pct)
    lots_cash = lots_for_budget(cash, entry, cfg.buy_fee_pct)
    return max(0, min(lots_risk, lots_cap, lots_cash))


def paper_money() -> dict:
    """The simulation's money settings, and whether the account has been used since the last reset."""
    cfg = get_settings()
    with session() as s:
        started = s.get(Account, 1).contributed > 0 or s.exec(select(Order)).first() is not None
    return {"starting_cash": cfg.starting_cash, "monthly_contribution": cfg.monthly_contribution, "started": started}


def set_paper_money(starting_cash: float, monthly_contribution: float) -> dict:
    """The monthly amount counts from the next DCA. The starting balance applies now to an unused account; otherwise
    at the next reset, because changing it afterwards would falsify the return so far."""
    set_setting("starting_cash", starting_cash)
    set_setting("monthly_contribution", monthly_contribution)
    out = paper_money()
    if not out["started"]:
        with session() as s:
            acct = s.get(Account, 1)
            acct.cash = acct.starting_cash = starting_cash
            s.add(acct)
            s.commit()
    return out


def reset_account() -> None:
    cfg = get_settings()
    with session() as s:
        for model in (Position, Order, Proposal, ReserveState, Contribution, DcaPause):
            for row in s.exec(select(model)).all():
                s.delete(row)
        acct = s.get(Account, 1)
        acct.cash = acct.starting_cash = cfg.starting_cash
        acct.reserve = acct.contributed = 0.0
        acct.last_dca_month = ""
        for w in s.exec(select(ExitWatch)).all():  # screener state stays; only the sale in progress is void
            w.start_lots = 0
            s.add(w)
        s.add(acct)
        s.commit()
