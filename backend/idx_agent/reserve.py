"""Tactical reserve: pre-committed bear-market deployment (Shariah profile).

Tranche ladder from the strategy deck (cumulative share of the reserve balance at the
start of the bear episode):
  L1  IHSG >= 15% below its 200-day SMA  -> 25%  (Core only)
  L2  IHSG >= 25% below its all-time high -> 50%  (+ Defensive)
  L3  >= 35% below ATH                     -> 75%  (+ Cyclical)
  L4  >= 45% below ATH                     -> 100% (all buckets)
Never more than RESERVE_WEEKLY_CAP_PCT (25%) of the episode balance in one ISO week.
The episode ends when IHSG closes back above its 200-day SMA.
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from . import broker, data, exits, proposals, shariah
from .config import get_settings
from .dca import prices_for, split_by_weight
from .db import Account, Alert, ReserveState, add_alert, aware, now_wib, session
from .idx_rules import LOT_SIZE
from .universe import BENCHMARK

LEVEL_FRACTION = {0: 0.0, 1: 0.25, 2: 0.50, 3: 0.75, 4: 1.0}
LEVEL_BUCKETS = {1: {"core"}, 2: {"core", "defensive"}, 3: {"core", "defensive", "cyclical"},
                 4: {"core", "defensive", "cyclical", "value"}}
LEVEL_TEXT = {0: "no trigger", 1: "IHSG ≥15% below 200-DMA", 2: "IHSG ≥25% below ATH",
              3: "IHSG ≥35% below ATH", 4: "IHSG ≥45% below ATH"}
SUSPEND_ABOVE_SMA = 0.20  # deck: no deployment while IHSG is >20% above its 200-DMA
MIN_DEPLOY = 500_000  # don't create dust proposals


def target_level(close: float, sma200: float, ath: float) -> int:
    dd = 1 - close / ath if ath else 0.0
    below = 1 - close / sma200 if sma200 else 0.0
    if close > sma200 * (1 + SUSPEND_ABOVE_SMA):
        return 0
    if dd >= 0.45:
        return 4
    if dd >= 0.35:
        return 3
    if dd >= 0.25:
        return 2
    if below >= 0.15:
        return 1
    return 0


def week_key(d: date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def deployable(level: int, start_balance: float, deployed: float, week_used: float, balance: float,
               weekly_cap_pct: float = 25.0) -> float:
    if level <= 0:
        return 0.0
    remaining = start_balance * LEVEL_FRACTION[level] - deployed
    week_room = start_balance * weekly_cap_pct / 100 - week_used
    return max(0.0, min(remaining, week_room, balance))


def market_state() -> dict | None:
    df = data.history(BENCHMARK, period="max")
    if df is None or len(df) < 200:
        return None
    c = df["close"]
    close, sma200, ath = float(c.iloc[-1]), float(c.tail(200).mean()), float(c.max())
    return {"close": close, "sma200": sma200, "ath": ath, "ath_date": str(c.idxmax().date()),
            "drawdown_pct": (1 - close / ath) * 100, "vs_sma200_pct": (close / sma200 - 1) * 100,
            "as_of": str(df.index[-1].date()), "level": target_level(close, sma200, ath),
            "suspended": close > sma200 * (1 + SUSPEND_ABOVE_SMA)}


def state() -> ReserveState:
    with session() as s:
        st = s.get(ReserveState, 1)
        if st is None:
            s.add(ReserveState(id=1))
            try:
                s.commit()
            except IntegrityError:  # another request created it a moment ago
                s.rollback()
            st = s.get(ReserveState, 1)
        return st


def _alert_once(message: str, key: str, days: int = 7, level: str = "warn") -> bool:
    since = now_wib() - timedelta(days=days)
    with session() as s:
        if s.exec(select(Alert).where(Alert.message.contains(key), Alert.created_at >= since)).first():
            return False
    add_alert(message, level)
    return True


def drawdown_opportunities() -> list[str]:
    """Deck: a model holding down ≥30% (thesis intact) may get 1-2% of NAV — needs a human thesis check."""
    out = []
    tickers = list(shariah.targets())
    hist = data.history_many(tickers, period="1y")
    for t, df in hist.items():
        hi, last = float(df["high"].max()), float(df["close"].iloc[-1])
        dd = (1 - last / hi) * 100 if hi else 0
        if dd >= 30:
            msg = (f"{t} is -{dd:.0f}% from its 52-week high ({last:,.0f} vs {hi:,.0f}). If the thesis is intact, "
                   "the deck allows 1-2% of NAV from the reserve — review the thesis first.")
            if _alert_once(msg, f"{t} is -"):
                out.append("🔍 " + msg)
    return out


def refund(p) -> float:
    """A RESERVE buy that won't execute gives its cash back to the reserve.

    REJECTED / EXPIRED: the money returns, but the tranche stays counted as used at this level, so the
    same buys aren't proposed again every day (the next level, or the next episode, can deploy again).
    FAILED (a guard or data problem): the money returns and the tranche can be retried.
    """
    if p.kind != "RESERVE" or p.side != "BUY" or p.status not in {"REJECTED", "EXPIRED", "FAILED"}:
        return 0.0
    fee = get_settings().buy_fee_pct / 100
    with session() as s:
        acct = s.get(Account, 1)
        amount = min(p.est_price * p.lots * LOT_SIZE * (1 + fee), max(acct.cash, 0.0))
        if amount <= 0:
            return 0.0
        acct.cash -= amount
        acct.reserve += amount
        s.add(acct)
        st = s.get(ReserveState, 1)
        if p.status == "FAILED" and st and st.episode_active and st.episode_start and \
                aware(p.created_at) >= aware(st.episode_start):
            st.deployed = max(0.0, st.deployed - amount)
            if st.week_key == week_key(aware(p.created_at).date()):
                st.week_deployed = max(0.0, st.week_deployed - amount)
            s.add(st)
        s.commit()
    add_alert(f"{p.ticket} {p.status.lower()}: Rp{amount:,.0f} returned to the tactical reserve", "info")
    return amount


def run_daily() -> str:
    cfg = get_settings()
    if not cfg.shariah:
        return "Reserve logic is only used by the shariah_dca profile."
    ms = market_state()
    if ms is None:
        return "Reserve check: IHSG history unavailable — no action (missing data never triggers a deployment)."
    lvl = ms["level"]
    pf = broker.portfolio()
    lines = [f"🛡 Reserve Rp{pf['reserve']:,.0f} ({pf['reserve'] / pf['equity'] * 100 if pf['equity'] else 0:.1f}% NAV)"
             f" · IHSG {ms['close']:,.0f}, {ms['drawdown_pct']:.1f}% below ATH, {ms['vs_sma200_pct']:+.1f}% vs 200-DMA"
             f" → L{lvl} ({LEVEL_TEXT[lvl]})"]
    today = now_wib().date()
    wk = week_key(today)
    with session() as s:
        st = s.get(ReserveState, 1) or ReserveState(id=1)
        if lvl == 0:
            if st.episode_active and ms["close"] > ms["sma200"]:
                add_alert(f"Bear episode ended: IHSG back above its 200-DMA. Deployed Rp{st.deployed:,.0f}.", "info")
                lines.append(f"✅ Bear episode ended (deployed Rp{st.deployed:,.0f}). DCA resumes refilling the reserve.")
                st = ReserveState(id=1)
                s.merge(st)
                s.commit()
            s.commit()
            return "\n".join(lines + drawdown_opportunities())
        if not st.episode_active:
            st.episode_active, st.episode_start, st.episode_start_balance = True, now_wib(), pf["reserve"]
            st.deployed, st.level = 0.0, 0
            lines.append(f"🐻 Bear episode started; episode reserve Rp{pf['reserve']:,.0f}")
            add_alert(f"Bear episode started at L{lvl} ({LEVEL_TEXT[lvl]})", "warn")
        if st.week_key != wk:
            st.week_key, st.week_deployed = wk, 0.0
        st.level = max(st.level, lvl)
        amount = deployable(lvl, st.episode_start_balance, st.deployed, st.week_deployed, pf["reserve"],
                            cfg.reserve_weekly_cap_pct)
        if amount < MIN_DEPLOY:
            s.add(st)
            s.commit()
            lines.append(f"No deployment now: L{lvl} allows {LEVEL_FRACTION[lvl]:.0%} of the episode reserve "
                         f"(Rp{st.episode_start_balance * LEVEL_FRACTION[lvl]:,.0f}), deployed Rp{st.deployed:,.0f}, "
                         f"this week Rp{st.week_deployed:,.0f} of the {cfg.reserve_weekly_cap_pct:g}% weekly cap; "
                         f"deployable now Rp{amount:,.0f} (minimum Rp{MIN_DEPLOY:,.0f}).")
            return "\n".join(lines)
        failing = exits.watched()  # fails the screener: no new buys
        weights = {t.ticker: t.target_pct for t in shariah.model_portfolio()
                   if t.bucket in LEVEL_BUCKETS[lvl] and shariah.is_eligible(t.ticker)[0] and t.ticker not in failing}
        prices = prices_for(list(weights))
        plan = split_by_weight(amount * 0.998, weights, {t: p for t, p in prices.items() if t in weights},
                               cfg.buy_fee_pct)
        cost = sum(lots * prices[t] * LOT_SIZE for t, lots in plan.items()) * (1 + cfg.buy_fee_pct / 100)
        if not plan or cost < MIN_DEPLOY:
            s.add(st)
            s.commit()
            lines.append(f"No deployment now: L{lvl} allows Rp{amount:,.0f}, but whole lots of the eligible "
                         f"buckets cost Rp{cost:,.0f} (minimum Rp{MIN_DEPLOY:,.0f}) or prices are missing.")
            return "\n".join(lines)
        # Move only what the proposals need; the rest stays in the reserve.
        acct = s.get(Account, 1)
        acct.reserve -= cost
        acct.cash += cost
        st.deployed += cost
        st.week_deployed += cost
        s.add(acct)
        s.add(st)
        s.commit()

    batch = f"RESERVE-L{lvl}-{today:%Y-%m-%d}"
    lines.append(f"💸 Moving Rp{cost:,.0f} from reserve to cash → {', '.join(sorted(LEVEL_BUCKETS[lvl]))}")
    tgt = shariah.targets()
    for t, lots in sorted(plan.items(), key=lambda kv: -kv[1] * prices[kv[0]]):
        p = proposals.create(kind="RESERVE", side="BUY", ticker=t, lots=lots, est_price=prices[t],
                             bucket=tgt[t].bucket, batch=batch,
                             reason=f"reserve tranche L{lvl}: {LEVEL_TEXT[lvl]}")
        lines.append("• " + proposals.summary_line(p))
    lines.append("Rejected or expired proposals return their money to the reserve.")
    add_alert(f"Reserve L{lvl}: Rp{cost:,.0f} moved to cash, {len(plan)} buy proposals", "warn")
    return "\n".join(lines)
