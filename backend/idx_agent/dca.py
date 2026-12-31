"""Monthly DCA planner (Shariah profile).

Each month (within the first DCA_WINDOW_DAYS business days):
  1. deposit MONTHLY_CONTRIBUTION into the paper account and accrue reserve yield;
  2. top up the tactical reserve (15% of the contribution until it reaches 10% of NAV,
     or immediately to target if it fell below the 4% floor outside a bear episode);
  3. spend the remaining cash on the most *underweight* model holdings, in whole lots; between holdings
     that are about equally underweight, one in its valuation buy zone goes first (BUY_ZONE_TIE_BAND).
     Skipped: stocks failing the screener (exits.py) and stocks above fair value, the latter for at most
     MAX_SKIPS months in a row (a good stock can stay "expensive" for years, or the fair value is out of date).

Underweight-first buying gives two of the deck's rules for free: expensive lots are
bought every 2-3 months once enough gap has built up (cadence), and money left over
from rounding stays in cash for next month (carry-forward). Drift is corrected with
new money instead of selling.
"""

from __future__ import annotations

from datetime import date

from . import broker, data, exits, proposals, shariah, valuation
from .config import get_settings
from .db import Account, Contribution, DcaPause, ReserveState, add_alert, now_wib, session
from .idx_rules import LOT_SIZE


BUY_ZONE_TIE_BAND = 0.05  # a buy-zone stock beats one at most 5% of target more underweight
MAX_SKIPS = 6  # after this many months above fair value in a row, DCA buys the stock again


def lot_cost(price: float, fee_pct: float) -> float:
    return price * LOT_SIZE * (1 + fee_pct / 100)


def allocate(budget: float, targets: dict[str, float], values: dict[str, float], prices: dict[str, float],
             nav: float, fee_pct: float = 0.15, in_zone: set[str] = frozenset()) -> dict[str, int]:
    """Greedy underweight-first allocation in whole lots.

    targets: ticker -> target % of NAV. values: ticker -> current market value.
    A lot is bought only while the holding is below target by at least half a lot.
    in_zone: tickers in their valuation buy zone; they win near-ties (BUY_ZONE_TIE_BAND).
    """
    vals = {t: values.get(t, 0.0) for t in targets}
    out: dict[str, int] = {}
    while True:
        best, best_score = None, 0.0
        for t, pct in targets.items():
            px = prices.get(t)
            if not px or pct <= 0:
                continue
            cost = lot_cost(px, fee_pct)
            if cost > budget:
                continue
            tv = pct / 100 * nav
            gap = tv - vals[t]
            if gap < 0.5 * px * LOT_SIZE:
                continue
            score = gap / tv + (BUY_ZONE_TIE_BAND if t in in_zone else 0.0)  # relative underweight
            if score > best_score:
                best, best_score = t, score
        if best is None:
            return out
        out[best] = out.get(best, 0) + 1
        vals[best] += prices[best] * LOT_SIZE
        budget -= lot_cost(prices[best], fee_pct)


def split_by_weight(budget: float, weights: dict[str, float], prices: dict[str, float],
                    fee_pct: float = 0.15) -> dict[str, int]:
    """Split a budget across tickers in proportion to weights, whole lots, remainder by largest shortfall."""
    tot = sum(w for t, w in weights.items() if prices.get(t))
    if tot <= 0:
        return {}
    out, spent = {}, 0.0
    for t, w in weights.items():
        px = prices.get(t)
        if not px:
            continue
        n = int((budget * w / tot) // lot_cost(px, fee_pct))
        if n:
            out[t] = n
            spent += n * lot_cost(px, fee_pct)
    left = budget - spent
    while True:
        cands = [(budget * w / tot - out.get(t, 0) * lot_cost(prices[t], fee_pct), t)
                 for t, w in weights.items() if prices.get(t) and lot_cost(prices[t], fee_pct) <= left]
        if not cands:
            return out
        _, t = max(cands)
        out[t] = out.get(t, 0) + 1
        left -= lot_cost(prices[t], fee_pct)


def prices_for(tickers: list[str]) -> dict[str, float]:
    """Latest close per ticker, leaving out stale prices (a stock several trading days behind IHSG is
    usually suspended): buys are never sized off an old price. See health.stale_tickers."""
    if not tickers:
        return {}
    from .health import STALE_AFTER_TRADING_DAYS, bdays, benchmark_last
    ref = benchmark_last()[0]

    def fresh(d) -> bool:
        return ref is None or bdays(d, ref) < STALE_AFTER_TRADING_DAYS

    hist = data.history_many(tickers, period="3mo")
    out = {t: float(df["close"].iloc[-1]) for t, df in hist.items() if len(df) and fresh(df.index[-1].date())}
    for t in tickers:
        if t not in out and t not in hist:
            q = data.quote(t)
            if q and fresh(date.fromisoformat(q.as_of)):
                out[t] = q.price
    return out


def business_day_of_month(d: date) -> int:
    return sum(1 for day in range(1, d.day + 1) if date(d.year, d.month, day).weekday() < 5)


def above_fair_gate(zones: dict[str, str | None], month: str) -> tuple[set[str], set[str]]:
    """(tickers to skip this month, tickers bought although above fair because they were skipped MAX_SKIPS times).
    An unknown zone never skips and leaves the count alone."""
    skip, resumed = set(), set()
    with session() as s:
        for t, zone in zones.items():
            row = s.get(DcaPause, t)
            if zone == "above fair":
                row = row or DcaPause(ticker=t)
                if row.last_month != month:
                    row.months, row.last_month = row.months + 1, month
                (skip if row.months <= MAX_SKIPS else resumed).add(t)
                s.add(row)
            elif zone and row:
                s.delete(row)
        s.commit()
    return skip, resumed


def _deposit(month: str) -> tuple[float, float]:
    """Deposit the contribution and accrue one month of reserve yield. Returns (contribution, yield)."""
    cfg = get_settings()
    with session() as s:
        acct = s.get(Account, 1)
        y = acct.reserve * cfg.reserve_yield_pct / 100 / 12
        acct.reserve += y
        acct.cash += cfg.monthly_contribution
        acct.contributed += cfg.monthly_contribution
        acct.last_dca_month = month
        s.add(acct)
        s.add(Contribution(month=month, amount=cfg.monthly_contribution))
        s.commit()
    return cfg.monthly_contribution, y


def _top_up_reserve(contribution: float) -> float:
    cfg = get_settings()
    with session() as s:
        st = s.get(ReserveState, 1)
        if st and st.episode_active:
            return 0.0  # bear episode: reserve is being deployed, don't refill it
    pf = broker.portfolio()
    nav, reserve, cash = pf["equity"], pf["reserve"], pf["cash"]
    target = nav * shariah.reserve_target_pct() / 100
    if reserve >= target:
        return 0.0
    if reserve < nav * cfg.reserve_floor_pct / 100:
        amount = target - reserve
    else:
        amount = min(target - reserve, contribution * cfg.reserve_contribution_pct / 100)
    amount = max(0.0, min(amount, cash))
    if amount:
        with session() as s:
            acct = s.get(Account, 1)
            acct.cash -= amount
            acct.reserve += amount
            s.add(acct)
            s.commit()
    return amount


def run_monthly(force: bool = False) -> str:
    cfg = get_settings()
    if not cfg.shariah:
        return "DCA planner is only used by the shariah_dca profile."
    today = now_wib().date()
    month = f"{today:%Y-%m}"
    with session() as s:
        last = s.get(Account, 1).last_dca_month
    if last == month:
        return f"DCA for {month} already ran."
    bdom = business_day_of_month(today)
    if not force and bdom > cfg.dca_window_days:
        return f"Outside the DCA window (business day {bdom} > {cfg.dca_window_days}); runs next month."

    contrib, y = _deposit(month)
    topup = _top_up_reserve(contrib)
    pf = broker.portfolio()
    values = {p["ticker"]: p["market_value"] for p in pf["positions"]}
    targets = {t.ticker: t.target_pct for t in shariah.model_portfolio() if shariah.is_eligible(t.ticker)[0]}
    exits.sync()
    failing = set(exits.watched()) & set(targets)
    prices = prices_for([t for t in targets if t not in failing])
    budget = pf["cash"] * 0.998  # keep a small buffer for tick rounding
    zones = {t: valuation.value(t).get("zone") for t in prices}
    in_zone = {t for t, z in zones.items() if z == "buy"}
    skip, resumed = above_fair_gate(zones, month)
    buyable = {t: pct for t, pct in targets.items() if t not in failing | skip}
    plan = allocate(budget, buyable, values, prices, pf["equity"], cfg.buy_fee_pct, in_zone)

    batch = f"DCA-{month}"
    lines = [f"🗓 DCA {month}: +Rp{contrib:,.0f} contributed, Rp{topup:,.0f} → reserve"
             + (f", reserve yield +Rp{y:,.0f}" if y else ""),
             f"NAV Rp{pf['equity']:,.0f} · cash Rp{pf['cash']:,.0f} · reserve Rp{pf['reserve']:,.0f}"]
    if failing:
        lines.append("⏸ fails the screener (no new buys): " + ", ".join(sorted(failing)))
    if skip:
        lines.append("⏸ above fair value (skipped this month): " + ", ".join(sorted(skip)))
    if resumed:
        lines.append(f"↩️ above fair value for more than {MAX_SKIPS} months, bought again; check that the fair value is "
                     "up to date: " + ", ".join(sorted(resumed)))
    missing = [t for t in buyable if t not in prices]
    if missing:
        lines.append("⚠️ missing or stale price (skipped this month): " + ", ".join(missing))
    if not plan:
        lines.append("Nothing to buy this month (all holdings at/above target or lots too expensive) — cash carries forward.")
    tgt = shariah.targets()
    created = []
    for t, lots in sorted(plan.items(), key=lambda kv: -kv[1] * prices[kv[0]]):
        gap_pct = targets[t] - values.get(t, 0) / pf["equity"] * 100
        p = proposals.create(kind="DCA", side="BUY", ticker=t, lots=lots, est_price=prices[t], bucket=tgt[t].bucket,
                             batch=batch, reason=f"DCA underweight {gap_pct:.1f}pp vs target {targets[t]:g}%"
                                    + (" · in buy zone" if t in in_zone else ""))
        created.append(p)
    spend = sum(p.lots * p.est_price * LOT_SIZE for p in created)
    if created:
        lines.append(f"{len(created)} buy proposals ≈Rp{spend:,.0f}; carry-forward ≈Rp{pf['cash'] - spend:,.0f}")
        lines += ["• " + proposals.summary_line(p) + (f" → {p.status}" if p.status != "PENDING" else "")
                  for p in created]
        if any(p.status == "PENDING" for p in created):
            lines.append(f"Approve in the dashboard or Telegram (/approveall {batch}).")
    add_alert(f"DCA {month}: {len(created)} proposals ≈Rp{spend:,.0f}", "info")
    return "\n".join(lines)
