"""Push-time guard pipeline (Shariah DCA profile).

Every order (manual, Telegram, planner, agent) runs through these checks inside the
paper broker before it fills. Guards run in order; the first rejection wins.
Inspired by OpenAlice's guard middleware and the hard limits in the strategy deck.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlmodel import select

from . import shariah
from .config import get_settings
from .db import JournalEntry, Order, Proposal, WatchItem, aware, now_wib, session

# Pre-committed, mechanical exits that skip the emotional-sell cooling-off period.
MECHANICAL_TRIGGERS = {"DES_EXIT", "LIMIT_TRIM"}
# The deck's fundamental exit triggers. They still need the 7-day cooling-off, but are not capped at 5%.
FUNDAMENTAL_TRIGGERS = {"THESIS_BROKEN", "OVERVALUATION", "GOVERNANCE", "DEBT", "STRUCTURAL", "ROTATION"}
EXIT_TRIGGERS = MECHANICAL_TRIGGERS | FUNDAMENTAL_TRIGGERS
SATELLITE_BUCKETS = {"swing", "intraday"}  # short-term books: own stops, none of the long-term plan rules
URGE_SELL_MAX_PCT = 5  # deck: "sell ≤5% of any position to relieve psychological pressure. Never sell the full position."
ROTATIONS_PER_QUARTER = 1  # deck: "do not rotate more than 1 holding per quarter"
SELL_INTENT_MAX_AGE_DAYS = 60


@dataclass
class OrderIntent:
    side: str  # BUY | SELL
    ticker: str
    lots: int
    price: float
    bucket: str
    source: str = "manual"
    trigger: str = ""


@dataclass
class GuardContext:
    intent: OrderIntent
    portfolio: dict  # broker.portfolio() snapshot before the order
    now: datetime = field(default_factory=now_wib)

    @property
    def gross(self) -> float:
        return self.intent.price * self.intent.lots * 100

    def held(self, ticker: str | None = None) -> dict | None:
        t = (ticker or self.intent.ticker).upper()
        return next((p for p in self.portfolio["positions"] if p["ticker"] == t), None)


Guard = Callable[[GuardContext], str | None]


def shariah_whitelist(ctx: GuardContext) -> str | None:
    if ctx.intent.side != "BUY":
        return None
    ok, why = shariah.is_eligible(ctx.intent.ticker)
    return None if ok else why


def des_reentry(ctx: GuardContext) -> str | None:
    """No re-entry for 12 months after a DES_EXIT sale."""
    if ctx.intent.side != "BUY":
        return None
    since = ctx.now - timedelta(days=365)
    with session() as s:
        hit = s.exec(select(Proposal).where(Proposal.ticker == ctx.intent.ticker, Proposal.kind == "DES_EXIT",
                                            Proposal.status == "EXECUTED", Proposal.decided_at >= since)).first()
    if hit:
        return f"{ctx.intent.ticker} was sold on a DES exit ({aware(hit.decided_at):%d %b %Y}); no re-entry for 12 months"
    return None


def stock_cost_cap(ctx: GuardContext) -> str | None:
    if ctx.intent.side != "BUY" or ctx.intent.bucket in SATELLITE_BUCKETS:
        return None
    cap = get_settings().max_stock_cost_pct
    pos = ctx.held()
    cost = (pos["avg_price"] * pos["shares"] if pos else 0) + ctx.gross
    pct = cost / ctx.portfolio["equity"] * 100 if ctx.portfolio["equity"] else 100
    if pct > cap + 0.01:
        return f"{ctx.intent.ticker} cost basis would be {pct:.1f}% of equity (max {cap:g}% at cost)"
    return None


def sector_cap(ctx: GuardContext) -> str | None:
    if ctx.intent.side != "BUY":
        return None
    cap = get_settings().max_sector_pct
    sector = shariah.sector_of(ctx.intent.ticker)
    mv = sum(p["market_value"] for p in ctx.portfolio["positions"] if shariah.sector_of(p["ticker"]) == sector)
    pct = (mv + ctx.gross) / ctx.portfolio["equity"] * 100 if ctx.portfolio["equity"] else 100
    if pct > cap + 0.01:
        return f"sector {sector} would be {pct:.1f}% of equity (max {cap:g}%)"
    return None


def bucket_cap(ctx: GuardContext) -> str | None:
    if ctx.intent.side != "BUY":
        return None
    cap = get_settings().max_bucket_pct
    mv = sum(p["market_value"] for p in ctx.portfolio["positions"] if p["bucket"] == ctx.intent.bucket)
    pct = (mv + ctx.gross) / ctx.portfolio["equity"] * 100 if ctx.portfolio["equity"] else 100
    if pct > cap + 0.01:
        return f"bucket {ctx.intent.bucket} would be {pct:.1f}% of equity (max {cap:g}%)"
    return None


def holdings_count(ctx: GuardContext) -> str | None:
    if ctx.intent.side != "BUY" or ctx.held():
        return None
    if ctx.intent.ticker in shariah.targets():
        return None  # the plan has its own size limit; stocks that left it must not block its buys
    cap = get_settings().max_holdings
    n = len(ctx.portfolio["positions"])
    if n >= cap:
        return f"already {n} holdings (max {cap}); trim the list before adding a new name"
    return None


def quarantine(ctx: GuardContext) -> str | None:
    """New names outside the plan must wait on the watchlist (90-day rule)."""
    if ctx.intent.side != "BUY" or ctx.held() or ctx.intent.ticker in shariah.targets():
        return None
    if ctx.intent.bucket in SATELLITE_BUCKETS:
        return None
    days = get_settings().quarantine_days
    with session() as s:
        w = s.get(WatchItem, ctx.intent.ticker)
    if w is None:
        return (f"{ctx.intent.ticker} is not in the plan: add it to the watchlist and wait "
                f"{days} days")
    waited = (ctx.now - aware(w.added_at)).days
    if waited < days:
        return f"{ctx.intent.ticker} has been on the watchlist {waited} days; quarantine is {days} days"
    return None


def latest_sell_intent(ticker: str) -> JournalEntry | None:
    with session() as s:
        return s.exec(select(JournalEntry).where(JournalEntry.ticker == ticker.upper(),
                                                 JournalEntry.kind == "sell_intent")
                      .order_by(JournalEntry.created_at.desc())).first()


def sell_cooldown(ctx: GuardContext) -> str | None:
    """7-day cooling-off: an emotional sell needs a journaled sell intent at least N days old."""
    i = ctx.intent
    if i.side != "SELL" or i.trigger.upper() in MECHANICAL_TRIGGERS or i.bucket in SATELLITE_BUCKETS:
        return None
    days = get_settings().sell_cooldown_days
    e = latest_sell_intent(i.ticker)
    if e is None:
        return (f"cooling-off: journal a sell intent for {i.ticker} first (/sellintent {i.ticker} <reason>), "
                f"then sell after {days} days")
    age = ctx.now - aware(e.created_at)
    if age < timedelta(days=days):
        left = timedelta(days=days) - age
        return f"cooling-off: sell intent for {i.ticker} is {age.days}d old; wait {left.days + 1} more day(s)"
    if age > timedelta(days=SELL_INTENT_MAX_AGE_DAYS):
        return f"sell intent for {i.ticker} is older than {SELL_INTENT_MAX_AGE_DAYS} days; journal a fresh one"
    return None


def _is_core_sell(i: OrderIntent) -> bool:
    return i.side == "SELL" and i.bucket not in SATELLITE_BUCKETS


def sell_trigger_known(ctx: GuardContext) -> str | None:
    i = ctx.intent
    t = i.trigger.upper()
    if _is_core_sell(i) and t and t not in EXIT_TRIGGERS:
        return f"unknown exit trigger '{i.trigger}'; use one of {', '.join(sorted(EXIT_TRIGGERS))} or none"
    return None


def urge_sell_cap(ctx: GuardContext) -> str | None:
    """A sell without an exit trigger is an urge: at most 5% of the position (at least 1 lot), never all of it."""
    i = ctx.intent
    if not _is_core_sell(i) or i.trigger.upper() in EXIT_TRIGGERS:
        return None
    held = (ctx.held() or {}).get("lots", 0)
    cap = min(max(1, int(held * URGE_SELL_MAX_PCT // 100)), held - 1)  # 1 lot for positions under 20 lots
    if i.lots <= cap:
        return None
    hint = ("If this is a real exit, name the trigger (THESIS_BROKEN, OVERVALUATION, GOVERNANCE, DEBT, "
            "STRUCTURAL, ROTATION).")
    if cap <= 0:
        return (f"a sell without an exit trigger never sells the full position, and {i.ticker} is down to its only "
                f"lot. {hint}")
    return (f"a sell without an exit trigger is capped at {URGE_SELL_MAX_PCT}% of the position (min 1 lot): at most "
            f"{cap} of {held} lots of {i.ticker}, never the full position. {hint}")


def quarter_start(d: datetime) -> datetime:
    return d.replace(month=3 * ((d.month - 1) // 3) + 1, day=1, hour=0, minute=0, second=0, microsecond=0)


def rotation_limit(ctx: GuardContext) -> str | None:
    i = ctx.intent
    if not _is_core_sell(i) or i.trigger.upper() != "ROTATION":
        return None
    start = quarter_start(ctx.now)
    with session() as s:
        rows = s.exec(select(Order).where(Order.side == "SELL", Order.trigger == "ROTATION")).all()
    done = sorted({o.ticker for o in rows if aware(o.created_at) >= start and o.ticker != i.ticker})
    if len(done) >= ROTATIONS_PER_QUARTER:
        q = (start.month - 1) // 3 + 1
        return (f"rotation limit: already rotated out of {', '.join(done)} in Q{q} {start.year} "
                f"(max {ROTATIONS_PER_QUARTER} holding per quarter)")
    return None


PIPELINE: list[Guard] = [shariah_whitelist, des_reentry, quarantine, holdings_count, stock_cost_cap, sector_cap, bucket_cap,
                         sell_trigger_known, urge_sell_cap, rotation_limit, sell_cooldown]


def check(ctx: GuardContext) -> str | None:
    """Return the first rejection reason, or None if every guard passes."""
    if not get_settings().shariah:
        return None
    for g in PIPELINE:
        why = g(ctx)
        if why:
            return f"[{g.__name__}] {why}"
    return None
