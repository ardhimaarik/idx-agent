"""REST API consumed by the Next.js dashboard. Binds to localhost by default (no auth)."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Literal

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from . import (actions, agent, bibit, broker, corporate_actions, data, dca, dca_backtest, intraday, performance, picker, des_sync, engine, envfile, health, home, plan, proposals, reserve, scheduler, shariah,
               research_refresh, research_score, screener, simulate, telegram_bot, valuation)
from .config import get_settings
from .db import (Alert, EquitySnapshot, JournalEntry, Order, Research, Signal, WatchItem, engine as db_engine,
                 get_session, journal, now_wib, set_setting)
from .idx_rules import is_market_open
from .indicators import enrich, snapshot
from .universe import BENCHMARK, market_tickers

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db_engine()
    sched = scheduler.start()
    await telegram_bot.start()  # logs and continues if the token is missing or invalid
    yield
    sched.shutdown(wait=False)
    await telegram_bot.stop()


app = FastAPI(title="IDX Agent", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[get_settings().dashboard_origin], allow_methods=["*"],
                   allow_headers=["*"])


def _f(x):
    return None if x is None or pd.isna(x) else float(x)


@app.get("/api/status")
def status():
    cfg = get_settings()
    return {
        "profile": cfg.strategy_profile, "shariah": cfg.shariah,
        "autopilot": cfg.autopilot, "agent_enabled": agent.enabled(), "llm": agent.describe(), "telegram_enabled": telegram_bot.info()["running"],
        "market_open": is_market_open(), "universe": cfg.universe, "model": agent.describe()["model"] or cfg.claude_model,
        "limits": {"core_allocation_pct": cfg.core_allocation_pct, "swing_allocation_pct": cfg.swing_allocation_pct,
                   "max_position_pct": cfg.max_position_pct, "max_open_swing": cfg.max_open_swing,
                   "max_core_holdings": cfg.max_core_holdings, "swing_risk_per_trade_pct": cfg.swing_risk_per_trade_pct},
    }


# ---------------------------------------------------------------- keys & integrations (Settings page)

LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def local_only(request: Request) -> None:
    """Secrets endpoints: only from this machine, and only from the dashboard origin (blocks drive-by
    requests that another website could make to localhost from your browser)."""
    host = request.client.host if request.client else ""
    if host not in LOOPBACK and host != "testclient":
        raise HTTPException(403, "settings can only be changed from this computer")
    origin = request.headers.get("origin")
    allowed = {get_settings().dashboard_origin, "http://localhost:3000", "http://127.0.0.1:3000"}
    if origin and origin not in allowed:
        raise HTTPException(403, "origin not allowed")
    if request.method != "GET" and "application/json" not in request.headers.get("content-type", ""):
        raise HTTPException(415, "JSON body required")


def _config_view() -> dict:
    return {"values": envfile.read(), "llm": agent.describe(), "agent_enabled": agent.enabled(),
            "telegram": telegram_bot.info(), "env_file": str(envfile.ENV_FILE)}


class ConfigIn(BaseModel):
    values: dict[str, str | None]  # KEY -> value; "" or null clears; omitted keys stay unchanged


@app.get("/api/valuation")
def valuations():
    """Holdings and model-portfolio stocks (first call can take ~30 s; cached 6 h)."""
    tickers = sorted({p["ticker"] for p in broker.portfolio()["positions"]} | set(shariah.targets()))
    return [valuation.value(t) for t in tickers]


@app.get("/api/valuation/{ticker}")
def valuation_one(ticker: str):
    return valuation.value(ticker)


@app.get("/api/simulate")
def simulate_plan(years: int = 20, monthly: float | None = None, start: float | None = None,
                  div_yield: float = 2.5, inflation: float = 3.0):
    """Monte Carlo of the DCA plan; percentages are in % (2.5 = 2.5%)."""
    if not 1 <= years <= 40 or not 0 <= div_yield <= 15 or not 0 <= inflation <= 20:
        raise HTTPException(400, "years 1-40, div_yield 0-15 %, inflation 0-20 %")
    cfg = get_settings()
    rets = simulate.monthly_returns()
    if len(rets) < 60:
        raise HTTPException(503, "IHSG history unavailable")
    start = broker.portfolio()["equity"] if start is None else start
    monthly = cfg.monthly_contribution if monthly is None else monthly
    if start < 0 or monthly < 0:
        raise HTTPException(400, "start and monthly must be ≥ 0")
    return simulate.simulate(start, monthly, years, rets, div_yield / 100, inflation / 100)


@app.get("/api/backtest/dca")
def backtest_dca(years: int = 10):
    """Monthly DCA plan replayed on real prices (first call fetches price history: ~20 s)."""
    if not 1 <= years <= 20:
        raise HTTPException(400, "years 1-20")
    out = dca_backtest.run_live(years)
    out["months"] = [{k: m[k] for k in ("date", "contributed", "nav", "ihsg_nav")} for m in out["months"]]
    return out


@app.get("/api/screen")
def screen_last():
    result = screener.last()
    return {"running": screener._running.locked(), "result": result,
            "funnel": screener.funnel(result["rows"]) if result else None,
            "plan": shariah.plan(), "scoring": picker.config(), "scorings": {p: picker.config(p) for p in picker.SETTINGS},
            "scoring_pool": picker.pool(),
            "pillars": picker.PILLARS, "investor": picker.investor(),
            "max_commodity": picker.max_commodity(picker.investor()),
            "missing_pool": screener.missing_pool()}


@app.post("/api/screen/run")
def screen_run():
    return {"started": screener.run_background()}


class ScoringIn(BaseModel):
    weights: dict[str, float]
    own_bonus: float
    strong: float
    weak: float
    gap: float


@app.put("/api/scoring")
def scoring_save(body: ScoringIn, pool: Literal["des", "any"]):
    """Save one set of weights. If it is the set in use, the plan is chosen from scratch with it."""
    old = picker.config(pool)
    try:
        picker.save_config(body.model_dump(), pool)
        if pool == picker.pool():
            screener.rescore(fresh=True)
    except ValueError as e:
        picker.save_config(old, pool)
        raise HTTPException(400, str(e)) from e
    return screen_last()


@app.delete("/api/scoring")
def scoring_reset(pool: Literal["des", "any"]):
    picker.save_config(None, pool)
    if pool == picker.pool():
        screener.rescore(fresh=True)
    return screen_last()


@app.get("/api/actions")
def action_signals():
    return actions.signals()


@app.post("/api/screen/{ticker}/watch")
def screen_watch(ticker: str):
    try:
        return {"message": screener.watch(ticker)}
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/bibit/import")
async def bibit_import(request: Request):
    """Body: one Bibit Transaction History PDF (raw bytes). Stocks sections only; re-importing adds nothing."""
    body = await request.body()
    if not body.startswith(b"%PDF"):
        raise HTTPException(400, "Not a PDF file")
    parsed = bibit.parse_pdf(body)
    saved = bibit.store(parsed["rows"])
    screener.rescore()  # ranking 2 depends on what you own
    return {**saved, "period": parsed["period"], "checks": parsed["checks"], "warnings": parsed["warnings"]}


@app.get("/api/bibit")
def bibit_summary():
    return bibit.summary()


@app.delete("/api/bibit")
def bibit_clear():
    deleted = bibit.clear()
    screener.rescore()
    return {"deleted": deleted}


@app.get("/api/home")
def home_page():
    """Next steps and dates for the Home page and the first-run wizard."""
    errors = [c["name"] for c in health.report()["checks"] if c["status"] == "error"]
    p = shariah.plan()
    changes = [f"+{t}" for t in p.get("added", [])] + [f"−{t}" for t in p.get("removed", [])]
    return {"steps": home.next_steps(plan.summary(), bibit.summary(), screener.last(), changes, errors),
            "next": home.next_dates(now_wib().date())}


@app.get("/api/performance")
def performance_summary():
    """Real DCA vs IHSG bought with the same money on the same days, plus the buy-zone scorecard."""
    return performance.summary()


@app.get("/api/intraday/backtest")
def intraday_backtest():
    """Opening-range breakout over the last ~60 days of 15-minute bars (model portfolio + watchlist)."""
    out = intraday.backtest()
    cfg = get_settings()
    out["enabled"] = cfg.intraday_allocation_pct > 0
    out["allocation_pct"] = cfg.intraday_allocation_pct
    out["trades"] = out["trades"][-100:]
    return out


@app.get("/api/health")
def data_health():
    return health.report()


@app.get("/api/config", dependencies=[Depends(local_only)])
def get_config():
    return _config_view()


@app.put("/api/config", dependencies=[Depends(local_only)])
async def put_config(body: ConfigIn):
    try:
        changed = envfile.update(body.values)
    except envfile.EnvError as e:
        raise HTTPException(400, str(e)) from e
    if "TELEGRAM_BOT_TOKEN" in changed:
        await telegram_bot.restart()
    return {"changed": changed, **_config_view()}


@app.post("/api/config/llm-test", dependencies=[Depends(local_only)])
def llm_test():
    try:
        return {"ok": True, "message": agent.ping()}
    except agent.AgentUnavailable as e:
        return {"ok": False, "message": str(e)}


@app.post("/api/config/telegram/pair", dependencies=[Depends(local_only)])
def telegram_pair():
    info = telegram_bot.info()
    if not info["running"]:
        raise HTTPException(400, info["error"] or "Save a valid bot token first")
    code = telegram_bot.new_pairing_code()
    return {"code": code, "link": f"https://t.me/{info['username']}?start={code}", "expires_in": 600}


@app.post("/api/config/telegram/test", dependencies=[Depends(local_only)])
async def telegram_test():
    try:
        await telegram_bot.send_test()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "message": str(e)}
    return {"ok": True, "message": "Test message sent"}


class SettingsIn(BaseModel):
    autopilot: bool | None = None
    profile: str | None = None  # shariah_dca | legacy


@app.post("/api/settings")
def update_settings(body: SettingsIn):
    """Changes persist in the database and override .env after a restart."""
    if body.profile is not None:
        if body.profile not in {"shariah_dca", "legacy"}:
            raise HTTPException(400, "profile must be shariah_dca or legacy")
        set_setting("strategy_profile", body.profile)
    if body.autopilot is not None:
        set_setting("autopilot", body.autopilot)
    return status()


class PaperIn(BaseModel):
    starting_cash: float = Field(ge=0, le=1e12)
    monthly_contribution: float = Field(ge=0, le=1e12)


@app.get("/api/paper")
def paper_money():
    return broker.paper_money()


def _save_paper(body: PaperIn, answers: dict | None, fresh: bool = False) -> None:
    """Money and answers together decide which stocks fit, so they are saved, tried and undone together."""
    if not body.starting_cash and not body.monthly_contribution:
        raise HTTPException(400, "Set a starting balance or a monthly amount; with both at 0 there is nothing to invest")
    old, money = picker.investor(), broker.paper_money()
    try:
        broker.set_paper_money(body.starting_cash, body.monthly_contribution)
        picker.save_investor(answers)
        screener.rescore(fresh)
    except ValueError as e:
        broker.set_paper_money(money["starting_cash"], money["monthly_contribution"])
        picker.save_investor(old)
        raise HTTPException(400, str(e)) from e


@app.put("/api/paper")
def paper_money_save(body: PaperIn):
    _save_paper(body, picker.investor())
    return broker.paper_money()


class InvestorIn(PaperIn):
    horizon: Literal["short", "mid", "long"]
    emergency: bool
    debt: bool
    drop: Literal["sell", "hold", "buy"]
    avoid: list[str] = Field(max_length=20)
    shariah: Literal["any", "des", "strict"]


@app.get("/api/investor")
def investor():
    return {"answers": picker.investor(), **broker.paper_money()}


@app.put("/api/investor")
def investor_save(body: InvestorIn):
    """The "About you" form: sets the simulation's money and chooses the plan again from stocks that fit the answers."""
    old, new = picker.investor(), body.model_dump(exclude={"starting_cash", "monthly_contribution"})
    # only answers that change the choice may reshuffle the plan; sending the same form again must not
    choice = [(picker.max_commodity(a), sorted(a["avoid"]) if a else [], a["shariah"] if a else "des") for a in (old, new)]
    _save_paper(body, new, fresh=choice[0] != choice[1])
    if screener.missing_pool():
        screener.run_background(fresh=True)
    return investor()


@app.get("/api/portfolio")
def portfolio():
    return broker.portfolio()


@app.get("/api/equity")
def equity(s: Session = Depends(get_session)):
    rows = s.exec(select(EquitySnapshot).order_by(EquitySnapshot.ts)).all()
    return [{"ts": r.ts.isoformat(), "equity": r.equity, "cash": r.cash, "benchmark": r.benchmark} for r in rows]


@app.get("/api/orders")
def orders(limit: int = 100, s: Session = Depends(get_session)):
    return s.exec(select(Order).order_by(Order.created_at.desc()).limit(limit)).all()


class OrderIn(BaseModel):
    ticker: str
    side: str
    lots: int | None = None
    bucket: str | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    reason: str = "manual"
    trigger: str = ""  # SELL: exit trigger, or "" for a discretionary sell (capped at 5% of the position)


@app.post("/api/orders")
def place_order(body: OrderIn):
    try:
        if body.side.upper() == "BUY":
            fill = broker.buy(body.ticker, body.lots or 0, bucket=body.bucket, stop_loss=body.stop_loss,
                              take_profit=body.take_profit, source="dashboard", reason=body.reason)
        else:
            fill = broker.sell(body.ticker, body.lots, source="dashboard", reason=body.reason, trigger=body.trigger)
    except broker.OrderError as e:
        raise HTTPException(400, str(e))
    return {"ok": True, "fill": fill.text()}


@app.get("/api/signals")
def signals(limit: int = 50, s: Session = Depends(get_session)):
    return s.exec(select(Signal).order_by(Signal.created_at.desc()).limit(limit)).all()


@app.post("/api/signals/{sid}/execute")
def execute_signal(sid: int, s: Session = Depends(get_session)):
    sig = s.get(Signal, sid)
    if not sig or sig.status != "NEW":
        raise HTTPException(404, "signal not open")
    pf = broker.portfolio()
    stop = sig.stop_loss or sig.price * 0.92
    lots = broker.size_swing(pf["equity"], pf["cash"], sig.price, stop)
    try:
        fill = broker.buy(sig.ticker, lots, bucket=sig.bucket, stop_loss=sig.stop_loss, take_profit=sig.take_profit,
                          strategy=sig.strategy, source="dashboard", reason=sig.rationale)
    except broker.OrderError as e:
        raise HTTPException(400, str(e))
    sig.status = "EXECUTED"
    s.add(sig)
    s.commit()
    return {"ok": True, "fill": fill.text()}


@app.post("/api/signals/{sid}/skip")
def skip_signal(sid: int, s: Session = Depends(get_session)):
    sig = s.get(Signal, sid)
    if not sig:
        raise HTTPException(404)
    sig.status = "SKIPPED"
    s.add(sig)
    s.commit()
    return {"ok": True}


@app.get("/api/alerts")
def alerts(limit: int = 50, s: Session = Depends(get_session)):
    return s.exec(select(Alert).order_by(Alert.created_at.desc()).limit(limit)).all()


@app.get("/api/research")
def research_list(ticker: str | None = None, s: Session = Depends(get_session)):
    q = select(Research)
    if ticker:
        q = q.where(Research.ticker == ticker.upper(), Research.kind == "deep")
    rows = s.exec(q.order_by(Research.created_at.desc()).limit(50)).all()
    return [{"id": r.id, "ticker": r.ticker, "kind": r.kind, "mode": r.mode, "verdict": r.verdict, "model": r.model,
             "created_at": r.created_at.isoformat(), "preview": r.content[:200],
             "fair_low": r.fair_low, "fair_high": r.fair_high, "buy_below": r.buy_below, "price_at": r.price_at,
             "triggers": [t for t in r.triggers.split(",") if t], "confidence": r.confidence, "thesis": r.thesis}
            for r in rows]


@app.get("/api/research/scorecard")
def research_scorecard():
    return research_score.scorecard()


@app.get("/api/research/{rid}")
def research_get(rid: int, s: Session = Depends(get_session)):
    r = s.get(Research, rid)
    if not r:
        raise HTTPException(404)
    return r


class ResearchIn(BaseModel):
    ticker: str
    mode: str = "plan"  # plan | neutral


@app.post("/api/research")
def research_run(body: ResearchIn):
    if body.mode not in {"plan", "neutral"}:
        raise HTTPException(400, "mode must be plan or neutral")
    try:
        return agent.research(body.ticker, body.mode)
    except agent.AgentUnavailable as e:
        raise HTTPException(503, str(e))


@app.post("/api/brief")
def brief():
    out = {"text": engine.daily_brief()}
    if agent.enabled():
        try:
            out["claude"] = agent.market_brief().content
        except agent.AgentUnavailable as e:
            out["claude_error"] = str(e)
    return out


@app.get("/api/stock/{ticker}")
def stock(ticker: str):
    df = data.history(ticker, period="2y")
    if df is None or df.empty:
        raise HTTPException(404, f"no data for {ticker}")
    e = enrich(df).tail(250)
    candles = [{"t": str(i.date()), "o": _f(r.open), "h": _f(r.high), "l": _f(r.low), "c": _f(r.close),
                "v": _f(r.volume), "sma20": _f(r.sma20), "sma50": _f(r.sma50), "sma200": _f(r.sma200),
                "rsi": _f(r.rsi14)} for i, r in e.iterrows()]
    from . import shariah
    ok, why = shariah.is_eligible(ticker)
    row = shariah.universe().get(ticker.upper())
    return {"ticker": ticker.upper(), "shariah": {"eligible": ok, "note": why, "verified": bool(row and row.verified),
                                                  "in_model": ticker.upper() in shariah.targets()},
            "technicals": snapshot(df), "fundamentals": data.fundamentals(ticker),
            "news": data.news(ticker.upper()), "candles": candles}


@app.get("/api/market")
def market():
    from . import shariah
    tickers = market_tickers()
    hist = data.history_many(tickers, period="3mo")
    rows = []
    for t, df in hist.items():
        c = df["close"]
        if len(c) < 2:
            continue
        rows.append({"ticker": t, "price": float(c.iloc[-1]), "change_pct": float((c.iloc[-1] / c.iloc[-2] - 1) * 100),
                     "ret_1m": float((c.iloc[-1] / c.iloc[-min(21, len(c))] - 1) * 100),
                     "value": float(c.iloc[-1] * df["volume"].iloc[-1]),
                     "shariah": shariah.is_eligible(t)[0]})
    b = data.quote(BENCHMARK)
    return {"benchmark": b.__dict__ if b else None, "stocks": sorted(rows, key=lambda r: -r["value"]),
            "profile": get_settings().strategy_profile}


@app.get("/api/watchlist")
def watch_list(s: Session = Depends(get_session)):
    return s.exec(select(WatchItem)).all()


class WatchIn(BaseModel):
    ticker: str
    note: str = ""


@app.post("/api/watchlist")
def watch_add(body: WatchIn, s: Session = Depends(get_session)):
    s.merge(WatchItem(ticker=body.ticker.upper(), note=body.note))
    s.commit()
    return {"ok": True}


@app.delete("/api/watchlist/{ticker}")
def watch_del(ticker: str, s: Session = Depends(get_session)):
    w = s.get(WatchItem, ticker.upper())
    if w:
        s.delete(w)
        s.commit()
    return {"ok": True}


# --------------------------------------------------------------------------- Shariah plan

@app.get("/api/plan")
def get_plan():
    return plan.summary()


@app.get("/api/proposals")
def list_proposals(status: str | None = None, limit: int = 100):
    return [proposals.as_dict(p) for p in proposals.recent(limit, status)]


class RightsIn(BaseModel):
    ticker: str
    old: int  # shares held per ...
    new: int  # ... new shares offered
    price: float  # exercise price (Rp)


@app.post("/api/rights")
def rights_issue(body: RightsIn):
    try:
        return proposals.as_dict(proposals.rights_issue(body.ticker, body.old, body.new, body.price))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/proposals/{pid}/approve")
def approve_proposal(pid: int):
    try:
        return proposals.as_dict(proposals.approve(pid, by="dashboard"))
    except KeyError:
        raise HTTPException(404, "proposal not found")


class RejectIn(BaseModel):
    note: str = ""


@app.post("/api/proposals/{pid}/reject")
def reject_proposal(pid: int, body: RejectIn | None = None):
    try:
        return proposals.as_dict(proposals.reject(pid, by="dashboard", note=body.note if body else ""))
    except KeyError:
        raise HTTPException(404, "proposal not found")


@app.post("/api/proposals/batch/{batch}/approve")
def approve_batch(batch: str):
    return [proposals.as_dict(p) for p in proposals.approve_batch(batch, by="dashboard")]


@app.get("/api/journal")
def journal_list(ticker: str | None = None, limit: int = 100, s: Session = Depends(get_session)):
    q = select(JournalEntry)
    if ticker:
        q = q.where(JournalEntry.ticker == ticker.upper())
    return s.exec(q.order_by(JournalEntry.created_at.desc()).limit(limit)).all()


class JournalIn(BaseModel):
    text: str
    ticker: str = ""
    kind: str = "note"  # thesis | sell_intent | review | note
    emotion: str = ""
    change_mind: str = ""


@app.post("/api/journal")
def journal_add(body: JournalIn):
    if body.kind not in {"thesis", "sell_intent", "review", "note"}:
        raise HTTPException(400, "kind must be thesis, sell_intent, review or note")
    if body.kind == "sell_intent" and not body.ticker:
        raise HTTPException(400, "sell_intent needs a ticker")
    return journal(body.text, ticker=body.ticker, kind=body.kind, emotion=body.emotion, change_mind=body.change_mind)


JOBS = {"scan": engine.scan_swing, "rebalance": lambda: engine.rebalance_core(force=True),
        "monitor": engine.monitor_positions, "snapshot": lambda: str(engine.snapshot_equity()["equity"]),
        "dca": lambda: dca.run_monthly(force=True), "reserve": reserve.run_daily, "checks": plan.run_checks,
        "review": plan.weekly_review, "des_sync": lambda: des_sync.run(force=True),
        "dividends": lambda: corporate_actions.run() or "No new dividends or splits for your holdings.",
        "research_refresh": lambda: research_refresh.run() or "All holdings' research is current."}


@app.post("/api/jobs/{name}")
def run_job(name: str):
    if name not in JOBS:
        raise HTTPException(404, f"unknown job; choose from {list(JOBS)}")
    return {"report": JOBS[name]()}


@app.post("/api/reset")
def reset():
    broker.reset_account()
    return broker.portfolio()
