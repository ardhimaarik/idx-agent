"""SQLite persistence (SQLModel)."""

from __future__ import annotations

from datetime import date as dt_date, datetime, timezone
from typing import Iterator

from sqlalchemy import inspect, text
from sqlmodel import Field, Session, SQLModel, create_engine, select

from .config import get_settings
from .idx_rules import WIB


def now_wib() -> datetime:
    return datetime.now(WIB)


def aware(dt: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes stored in UTC; make them tz-aware (WIB) again."""
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(WIB)


class Account(SQLModel, table=True):
    id: int | None = Field(default=1, primary_key=True)
    cash: float
    starting_cash: float
    reserve: float = 0.0  # tactical reserve (money-market syariah / sukuk), outside stock cash
    contributed: float = 0.0  # sum of monthly DCA contributions
    last_dca_month: str = ""  # YYYY-MM of the last monthly contribution
    created_at: datetime = Field(default_factory=now_wib)


class Position(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    ticker: str = Field(index=True)
    bucket: str = "swing"  # core | defensive | cyclical | value | swing
    shares: int
    avg_price: float
    stop_loss: float | None = None
    take_profit: float | None = None
    highest_close: float | None = None  # for trailing stops
    strategy: str = ""
    opened_at: datetime = Field(default_factory=now_wib)


class Order(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    ticker: str = Field(index=True)
    side: str  # BUY | SELL
    lots: int
    price: float  # fill price
    fee: float = 0.0
    bucket: str = "swing"
    status: str = "FILLED"  # FILLED | REJECTED
    reason: str = ""
    realized_pnl: float | None = None
    source: str = "manual"  # manual | autopilot | telegram | agent
    trigger: str = ""  # SELL: exit trigger (guards.EXIT_TRIGGERS) or "" for a discretionary (urge) sell
    zone: str = ""  # BUY: valuation zone at the fill (buy | fair | above fair), "" if unknown
    created_at: datetime = Field(default_factory=now_wib, index=True)


class BibitTxn(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    uid: str = Field(index=True, unique=True)  # dedupe key: re-importing a statement adds nothing
    date: dt_date
    ticker: str = Field(index=True)
    kind: str  # BUY | SELL | EXERCISE | DIVIDEND
    shares: float
    price: float  # per share (dividend per share for DIVIDEND)
    value: float  # net rupiah: paid for BUY/EXERCISE, received for SELL/DIVIDEND


class ExitWatch(SQLModel, table=True):
    """A holding / model stock that fails the Shariah screener (exits.py). Deleted when it passes again."""
    ticker: str = Field(primary_key=True)
    since: datetime  # date of the first failing screen
    reasons: str = ""
    start_lots: int = 0  # position size when the first exit tranche was proposed


class DcaPause(SQLModel, table=True):
    """Consecutive monthly DCAs that skipped a stock because it was above fair value."""
    ticker: str = Field(primary_key=True)
    months: int = 0
    last_month: str = ""  # YYYY-MM


class Contribution(SQLModel, table=True):
    """One monthly DCA deposit, dated, so performance can be compared with IHSG bought on the same days."""
    id: int | None = Field(default=None, primary_key=True)
    month: str  # YYYY-MM
    amount: float
    created_at: datetime = Field(default_factory=now_wib, index=True)


class Signal(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    ticker: str = Field(index=True)
    strategy: str
    action: str  # BUY | SELL | HOLD
    bucket: str = "swing"
    score: float = 0.0
    price: float = 0.0
    stop_loss: float | None = None
    take_profit: float | None = None
    rationale: str = ""
    status: str = "NEW"  # NEW | EXECUTED | SKIPPED
    created_at: datetime = Field(default_factory=now_wib, index=True)


class Research(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    ticker: str = Field(index=True)
    kind: str = "deep"  # deep | brief
    mode: str = "plan"  # plan (judged against the Shariah plan) | neutral (on its merits)
    content: str
    verdict: str = ""  # BUY | HOLD | SELL | AVOID
    model: str = ""
    # structured summary of a stock report (agent.parse_summary); empty for briefs / unparsed reports
    fair_low: float | None = None
    fair_high: float | None = None
    buy_below: float | None = None
    triggers: str = ""  # comma separated exit triggers the analyst saw firing
    confidence: str = ""  # low | medium | high
    thesis: str = ""
    price_at: float | None = None  # price when the report was written
    created_at: datetime = Field(default_factory=now_wib, index=True)


class EquitySnapshot(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    ts: datetime = Field(default_factory=now_wib, index=True)
    equity: float
    cash: float
    benchmark: float | None = None  # IHSG close


class WatchItem(SQLModel, table=True):
    ticker: str = Field(primary_key=True)
    note: str = ""
    added_at: datetime = Field(default_factory=now_wib)


class Proposal(SQLModel, table=True):
    """An order the planner/agent wants to place. Executes only after approval
    (or immediately when AUTOPILOT=true). Every guard still runs at execution."""
    id: int | None = Field(default=None, primary_key=True)
    batch: str = Field(default="", index=True)  # e.g. DCA-2026-12, RESERVE-L1-2026-12-30
    kind: str = "MANUAL"  # DCA | RESERVE | DES_EXIT | LIMIT_TRIM | AGENT | MANUAL
    side: str = "BUY"
    ticker: str = Field(index=True)
    lots: int
    est_price: float = 0.0
    bucket: str = "core"
    trigger: str = ""  # exit trigger passed to the sell guards (DES_EXIT, LIMIT_TRIM, ...)
    reason: str = ""
    status: str = Field(default="PENDING", index=True)  # PENDING | EXECUTED | REJECTED | FAILED | EXPIRED
    result: str = ""
    decided_by: str = ""
    created_at: datetime = Field(default_factory=now_wib, index=True)
    decided_at: datetime | None = None

    @property
    def ticket(self) -> str:
        return f"P-{self.id:04d}"


class JournalEntry(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    ticker: str = Field(default="", index=True)
    kind: str = "note"  # thesis | sell_intent | trade | review | note
    text: str
    emotion: str = ""  # how you feel right now (fear, greed, FOMO, calm...)
    change_mind: str = ""  # what would make you change your mind
    created_at: datetime = Field(default_factory=now_wib, index=True)


class ReserveState(SQLModel, table=True):
    """Bear-market tranche state machine for the tactical reserve."""
    id: int | None = Field(default=1, primary_key=True)
    episode_active: bool = False
    episode_start: datetime | None = None
    episode_start_balance: float = 0.0
    level: int = 0  # highest tranche level reached this episode (0-4)
    deployed: float = 0.0  # deployed this episode
    week_key: str = ""
    week_deployed: float = 0.0
    updated_at: datetime = Field(default_factory=now_wib)


class CorporateAction(SQLModel, table=True):
    """A dividend or split applied to the paper account (one row per ticker/kind/ex-date, so never twice)."""
    id: int | None = Field(default=None, primary_key=True)
    ticker: str = Field(index=True)
    kind: str  # dividend | split
    ex_date: str = Field(index=True)  # YYYY-MM-DD
    value: float  # dividend per share (Rp) or split ratio (new shares per old share)
    shares: int  # shares held on the ex-date
    amount: float = 0.0  # Rp credited (dividends)
    created_at: datetime = Field(default_factory=now_wib)


class Setting(SQLModel, table=True):
    """Runtime overrides changed from the dashboard/Telegram; survive restarts (beat .env)."""
    key: str = Field(primary_key=True)
    value: str


PERSISTED_SETTINGS = {"strategy_profile": str, "autopilot": lambda v: v == "true",
                      "starting_cash": float, "monthly_contribution": float}


def set_setting(key: str, value) -> None:
    if key not in PERSISTED_SETTINGS:
        raise KeyError(key)
    raw = ("true" if value else "false") if isinstance(value, bool) else str(value)
    with session() as s:
        s.merge(Setting(key=key, value=raw))
        s.commit()
    setattr(get_settings(), key, PERSISTED_SETTINGS[key](raw))


def _apply_overrides(eng) -> None:
    cfg = get_settings()
    with Session(eng) as s:
        for row in s.exec(select(Setting)).all():
            if row.key in PERSISTED_SETTINGS:
                setattr(cfg, row.key, PERSISTED_SETTINGS[row.key](row.value))


class Alert(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    level: str = "info"  # info | warn | trade
    message: str
    created_at: datetime = Field(default_factory=now_wib, index=True)


_engine = None


def engine():
    global _engine
    if _engine is None:
        _engine = create_engine(get_settings().database_url, connect_args={"check_same_thread": False})
        SQLModel.metadata.create_all(_engine)
        _migrate(_engine)
        _apply_overrides(_engine)
        with Session(_engine) as s:
            if s.get(Account, 1) is None:
                cash = get_settings().starting_cash
                s.add(Account(id=1, cash=cash, starting_cash=cash))
                s.commit()
    return _engine


def _migrate(eng) -> None:
    """Add columns introduced after a DB was created (SQLite ALTER TABLE ADD COLUMN)."""
    insp = inspect(eng)
    with eng.begin() as conn:
        for table in SQLModel.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in have:
                    continue
                default = ""
                if col.default is not None and getattr(col.default, "is_scalar", False):
                    v = col.default.arg
                    default = f" DEFAULT {int(v) if isinstance(v, bool) else repr(v)}"
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" '
                                  f'{col.type.compile(eng.dialect)}{default}'))


def session() -> Session:
    return Session(engine())


def get_session() -> Iterator[Session]:  # FastAPI dependency
    with session() as s:
        yield s


def add_alert(message: str, level: str = "info") -> Alert:
    with session() as s:
        a = Alert(message=message, level=level)
        s.add(a)
        s.commit()
        s.refresh(a)
        return a


def journal(text_: str, *, ticker: str = "", kind: str = "note", emotion: str = "",
            change_mind: str = "") -> JournalEntry:
    with session() as s:
        e = JournalEntry(ticker=ticker.upper(), kind=kind, text=text_, emotion=emotion, change_mind=change_mind)
        s.add(e)
        s.commit()
        s.refresh(e)
        return e


def watchlist() -> list[str]:
    with session() as s:
        return [w.ticker for w in s.exec(select(WatchItem)).all()]
