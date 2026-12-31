"""Telegram interface: alerts, portfolio, research and paper orders from your phone.

Only the chat id in TELEGRAM_CHAT_ID may issue commands. If it is not set yet,
send /start to the bot and it will reply with your chat id.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import time

from sqlmodel import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import NetworkError
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from . import agent, broker, dca, engine, news_brief, plan, proposals, reserve
from .config import get_settings
from .db import Signal, WatchItem, journal, session

log = logging.getLogger(__name__)

HELP = """IDX paper-trading agent 🇮🇩 (Shariah DCA plan)
/plan — buckets, drift, reserve level
/proposals — pending orders with Approve / Reject buttons
/approveall DCA-2026-12 — approve a whole batch
/dca — run this month's DCA plan now
/reserve — reserve tranche check
/thesis TLKM text — journal a thesis
/sellintent TLKM reason — start the 7-day sell cooling-off
/journal [TICKER] — recent journal entries
/review — weekly 5-minute review
/dessync — check OJK for a new Shariah list now (also runs every Monday)
/pf — portfolio
/brief — daily brief
/news — news on your stocks, sectors and the market (also sent at 17:00)
/newsfull — the last news brief in full: every stock per sector, with sources
/signals — open setups (with approve buttons)
/scan — run swing scan now
/rebalance — run core rebalance now
/research BBCA — Claude research judged against your plan
/analyze BBCA — neutral analysis of any IDX stock (incl. non-Shariah), no trades
/profile shariah|legacy — switch strategy profile
/buy BBCA 10 — paper buy 10 lots
/sell TLKM [lots] [TRIGGER] — paper sell; no trigger = max 5% of the position (min 1 lot)
/watch BBCA [note] · /unwatch BBCA · /watchlist
/autopilot on|off"""

_app: Application | None = None
_loop: asyncio.AbstractEventLoop | None = None


def _authorized(update: Update) -> bool:
    cid = get_settings().telegram_chat_id
    return bool(cid) and str(update.effective_chat.id) == str(cid)


async def _guard(update: Update) -> bool:
    if _authorized(update):
        return True
    await update.effective_message.reply_text(
        f"Not authorized. Your chat id is {update.effective_chat.id} — set TELEGRAM_CHAT_ID to this value "
        "in backend/.env and restart.")
    return False


async def _run(fn, *args, **kw):
    return await asyncio.to_thread(fn, *args, **kw)


def _parts(text: str, size: int = 3900) -> list[str]:
    """Telegram allows 4096 characters per message: split between lines, never inside one unless it is too long itself."""
    out = []
    while len(text) > size:
        cut = max(text.rfind("\n\n", 0, size), 0) or max(text.rfind("\n", 0, size), 0) or size
        out.append(text[:cut])
        text = text[cut:].lstrip("\n")
    return [*out, text]


async def _reply_long(update: Update, text: str):
    for part in _parts(text):
        await update.effective_message.reply_text(part)


_last_error: str | None = None
_retry_task: asyncio.Task | None = None
RETRY_SECONDS = 60  # after a network error at startup (e.g. Wi-Fi not up yet after login / sleep)
_pairing: tuple[str, float] | None = None  # (code, expires_at) created from the dashboard Settings page


def new_pairing_code(ttl: int = 600) -> str:
    """One-time code: sending `/start CODE` to the bot links that chat as the only authorized chat."""
    global _pairing
    code = f"{secrets.randbelow(900000) + 100000}"
    _pairing = (code, time.time() + ttl)
    return code


def _claim_pairing(args: list[str]) -> bool:
    global _pairing
    if not (_pairing and args) or time.time() > _pairing[1]:
        return False
    if not secrets.compare_digest(args[0].strip(), _pairing[0]):
        return False
    _pairing = None
    return True


async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if _claim_pairing(list(ctx.args or [])):
        from . import envfile
        envfile.update({"TELEGRAM_CHAT_ID": str(update.effective_chat.id)})
        await update.message.reply_text("✅ Paired. This chat now controls IDX Agent.\n\n" + HELP)
        return
    if await _guard(update):
        await update.message.reply_text(HELP)


async def cmd_pf(update: Update, ctx):
    if not await _guard(update):
        return
    pf = await _run(broker.portfolio)
    lines = [f"💼 Equity Rp{pf['equity']:,.0f} ({pf['return_pct']:+.2f}%)",
             f"Cash Rp{pf['cash']:,.0f} · Realized Rp{pf['realized_pnl']:+,.0f}"]
    for p in pf["positions"]:
        lines.append(f"{p['ticker']} [{p['bucket']}] {p['lots']} lot avg {p['avg_price']:,.0f} → {p['price']:,.0f} "
                     f"({p['unrealized_pct']:+.1f}%) SL {p['stop_loss'] or '-'} TP {p['take_profit'] or '-'}")
    await update.message.reply_text("\n".join(lines))


async def cmd_brief(update: Update, ctx):
    if await _guard(update):
        await update.message.reply_text(await _run(engine.daily_brief))


async def cmd_news(update: Update, ctx):
    await _job(update, news_brief.run, wait="Mengumpulkan berita… (1-3 menit)")


async def cmd_newsfull(update: Update, ctx):
    if await _guard(update):
        await _reply_long(update, await _run(news_brief.last_full))


async def cmd_scan(update: Update, ctx):
    if await _guard(update):
        await update.message.reply_text("Scanning… (~30s)")
        await _reply_long(update, await _run(engine.scan_swing))


async def cmd_rebalance(update: Update, ctx):
    if await _guard(update):
        await update.message.reply_text("Ranking core universe… (~1-2 min)")
        await _reply_long(update, await _run(engine.rebalance_core, True))


async def cmd_signals(update: Update, ctx):
    if not await _guard(update):
        return
    with session() as s:
        rows = s.exec(select(Signal).where(Signal.status == "NEW", Signal.action == "BUY")
                      .order_by(Signal.created_at.desc()).limit(8)).all()
    if not rows:
        await update.message.reply_text("No open signals.")
        return
    for r in rows:
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("✅ Paper buy", callback_data=f"buy:{r.id}"),
                                    InlineKeyboardButton("✖ Skip", callback_data=f"skip:{r.id}")]])
        sl = f"{r.stop_loss:,.0f}" if r.stop_loss else "-"
        tp = f"{r.take_profit:,.0f}" if r.take_profit else "-"
        await update.message.reply_text(
            f"{r.ticker} · {r.strategy} [{r.bucket}] score {r.score:.0f}\n@ {r.price:,.0f} SL {sl} TP {tp}\n{r.rationale}",
            reply_markup=kb)


def _proposal_kb(pid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("✅ Approve", callback_data=f"pa:{pid}"),
                                  InlineKeyboardButton("✖ Reject", callback_data=f"pr:{pid}")]])


async def cmd_proposals(update: Update, ctx):
    if not await _guard(update):
        return
    rows = await _run(proposals.pending)
    if not rows:
        await update.message.reply_text("No pending proposals.")
        return
    batches = sorted({p.batch for p in rows if p.batch})
    if batches:
        await update.message.reply_text("Batches: " + ", ".join(f"/approveall {b}" for b in batches))
    for p in rows[:15]:
        await update.message.reply_text(proposals.summary_line(p), reply_markup=_proposal_kb(p.id))


async def cmd_approveall(update: Update, ctx):
    if not await _guard(update):
        return
    if not ctx.args:
        await update.message.reply_text("Usage: /approveall DCA-2026-12")
        return
    done = await _run(proposals.approve_batch, ctx.args[0], "telegram")
    if not done:
        await update.message.reply_text("Nothing pending in that batch.")
        return
    await _reply_long(update, "\n".join(f"{p.ticket} {p.status}: {p.result}" for p in done))


async def _job(update: Update, fn, *a, wait="Working…"):
    if not await _guard(update):
        return
    await update.message.reply_text(wait)
    await _reply_long(update, await _run(fn, *a))


async def cmd_plan(update: Update, ctx):
    if not await _guard(update):
        return
    s = await _run(plan.summary)
    lines = [f"🕌 NAV Rp{s['nav']:,.0f} ({s['return_pct']:+.2f}% on Rp{s['invested']:,.0f})"]
    for b in s["buckets"]:
        lines.append(f"{b['label']}: {b['actual_pct']:.1f}% (target {b['target_pct']:g}%)")
    under = sorted((h for h in s["holdings"] if h["in_model"]), key=lambda h: h["drift_pp"])[:5]
    lines.append("Most underweight: " + ", ".join(f"{h['ticker']} {h['drift_pp']:+.1f}pp" for h in under))
    ms = s["reserve_state"]["market"]
    if ms:
        lines.append(f"IHSG {ms['drawdown_pct']:.1f}% below ATH, {ms['vs_sma200_pct']:+.1f}% vs 200-DMA → L{ms['level']}")
    lines.append(f"Pending proposals: {s['pending_proposals']} · DCA this month: "
                 f"{'done' if s['dca']['this_month_done'] else 'not yet'}")
    await update.message.reply_text("\n".join(lines))


async def cmd_dca(update: Update, ctx):
    await _job(update, dca.run_monthly, True, wait="Planning this month's DCA…")


async def cmd_reserve(update: Update, ctx):
    await _job(update, reserve.run_daily, wait="Checking IHSG drawdown…")


async def cmd_review(update: Update, ctx):
    await _job(update, plan.weekly_review, wait="Preparing review…")


async def cmd_dessync(update: Update, ctx):
    from . import des_sync
    await _job(update, des_sync.run, wait="Checking the OJK Daftar Efek Syariah…")


async def _journal_cmd(update: Update, ctx, kind: str):
    if not await _guard(update):
        return
    if len(ctx.args) < 2:
        await update.message.reply_text(f"Usage: /{'sellintent' if kind == 'sell_intent' else kind} TICKER text")
        return
    e = await _run(journal, " ".join(ctx.args[1:]), ticker=ctx.args[0], kind=kind)
    extra = (f"\nCooling-off started: you can sell {e.ticker} after {get_settings().sell_cooldown_days} days "
             "(the guard checks this)." if kind == "sell_intent" else "")
    await update.message.reply_text(f"📝 Journaled {kind} for {e.ticker}.{extra}")


async def cmd_thesis(update: Update, ctx):
    await _journal_cmd(update, ctx, "thesis")


async def cmd_sellintent(update: Update, ctx):
    await _journal_cmd(update, ctx, "sell_intent")


async def cmd_journal(update: Update, ctx):
    if not await _guard(update):
        return
    from sqlmodel import select as _select
    from .db import JournalEntry
    with session() as s:
        q = _select(JournalEntry)
        if ctx.args:
            q = q.where(JournalEntry.ticker == ctx.args[0].upper())
        rows = s.exec(q.order_by(JournalEntry.created_at.desc()).limit(10)).all()
    await _reply_long(update, "\n".join(f"{r.created_at:%d %b} [{r.kind}] {r.ticker} {r.text}" for r in rows)
                      or "Journal empty.")


async def on_button(update: Update, ctx):
    q = update.callback_query
    await q.answer()
    if not _authorized(update):
        return
    action, sid = q.data.split(":")
    if action in {"pa", "pr"}:
        fn = proposals.approve if action == "pa" else proposals.reject
        p = await _run(fn, int(sid), "telegram")
        await q.edit_message_text(f"{p.ticket} {p.status}: {p.result or proposals.summary_line(p)}")
        return
    with session() as s:
        sig = s.get(Signal, int(sid))
        if not sig or sig.status != "NEW":
            await q.edit_message_text("Signal no longer open.")
            return
        if action == "skip":
            sig.status = "SKIPPED"
            s.add(sig)
            s.commit()
            await q.edit_message_text(f"Skipped {sig.ticker}.")
            return
        ticker, price, stop, tp, bucket, strat, why = (sig.ticker, sig.price, sig.stop_loss, sig.take_profit,
                                                       sig.bucket, sig.strategy, sig.rationale)
    try:
        pf = await _run(broker.portfolio)
        lots = broker.size_swing(pf["equity"], pf["cash"], price, stop or price * 0.92)
        fill = await _run(broker.buy, ticker, lots, bucket=bucket, stop_loss=stop, take_profit=tp,
                          strategy=strat, source="telegram", reason=why)
        with session() as s:
            sig = s.get(Signal, int(sid))
            sig.status = "EXECUTED"
            s.add(sig)
            s.commit()
        await q.edit_message_text(f"✅ {fill.text()}")
    except broker.OrderError as e:
        await q.edit_message_text(f"⚠️ {ticker}: {e}")


async def cmd_buy(update: Update, ctx):
    if not await _guard(update):
        return
    try:
        ticker, lots = ctx.args[0], int(ctx.args[1])
        fill = await _run(broker.buy, ticker, lots, source="telegram", reason="manual")
        await update.message.reply_text(f"✅ {fill.text()}")
    except (IndexError, ValueError):
        await update.message.reply_text("Usage: /buy BBCA 10")
    except broker.OrderError as e:
        await update.message.reply_text(f"⚠️ {e}")


async def cmd_sell(update: Update, ctx):
    """/sell TLKM [lots] [TRIGGER]: without a trigger it is an urge sell (max 5% of the position, at least 1 lot, never all)."""
    if not await _guard(update):
        return
    from .guards import EXIT_TRIGGERS
    try:
        ticker = ctx.args[0]
        rest = ctx.args[1:]
        lots = int(rest.pop(0)) if rest and rest[0].isdigit() else None
        trigger = rest.pop(0).upper() if rest else ""
        fill = await _run(broker.sell, ticker, lots, source="telegram", reason="manual", trigger=trigger)
        await update.message.reply_text(f"✅ {fill.text()}")
    except (IndexError, ValueError):
        await update.message.reply_text("Usage: /sell TLKM [lots] [TRIGGER]\nTriggers: " + " ".join(sorted(EXIT_TRIGGERS))
                                        + "\nNo trigger = urge sell, max 5% of the position (min 1 lot).")
    except broker.OrderError as e:
        await update.message.reply_text(f"⚠️ {e}")


async def cmd_analyze(update: Update, ctx):
    """Neutral analysis on the stock's own merits (any IDX stock, no trades)."""
    ctx.args = [*(ctx.args or [])[:1], "neutral"]
    await cmd_research(update, ctx)


async def cmd_profile(update: Update, ctx):
    if not await _guard(update):
        return
    from .db import set_setting
    if ctx.args and ctx.args[0].lower() in {"shariah", "shariah_dca", "legacy"}:
        set_setting("strategy_profile", "legacy" if ctx.args[0].lower() == "legacy" else "shariah_dca")
    p = get_settings().strategy_profile
    await update.message.reply_text(f"Profile: {p}. Switch with /profile shariah | /profile legacy "
                                    "(same paper account; Shariah checks apply only in shariah mode).")


async def cmd_research(update: Update, ctx):
    if not await _guard(update):
        return
    if not ctx.args:
        await update.message.reply_text("Usage: /research BBCA [neutral]  ·  /analyze BBCA")
        return
    mode = "neutral" if len(ctx.args) > 1 and ctx.args[1].lower() == "neutral" else "plan"
    if not agent.enabled():
        await update.message.reply_text("AI agent not configured (set ANTHROPIC_API_KEY or OPENROUTER_API_KEY in backend/.env).")
        return
    await update.message.reply_text(f"🧠 Researching {ctx.args[0].upper()} ({mode})… (1-3 min)")
    try:
        r = await _run(agent.research, ctx.args[0], mode)
        await _reply_long(update, r.content)
    except agent.AgentUnavailable as e:
        await update.message.reply_text(f"⚠️ {e}")


async def cmd_watch(update: Update, ctx):
    if not await _guard(update) or not ctx.args:
        return
    t = ctx.args[0].upper()
    with session() as s:
        s.merge(WatchItem(ticker=t, note=" ".join(ctx.args[1:])))
        s.commit()
    await update.message.reply_text(f"👀 Watching {t}")


async def cmd_unwatch(update: Update, ctx):
    if not await _guard(update) or not ctx.args:
        return
    with session() as s:
        w = s.get(WatchItem, ctx.args[0].upper())
        if w:
            s.delete(w)
            s.commit()
    await update.message.reply_text(f"Removed {ctx.args[0].upper()}")


async def cmd_watchlist(update: Update, ctx):
    if not await _guard(update):
        return
    with session() as s:
        items = s.exec(select(WatchItem)).all()
    await update.message.reply_text("\n".join(f"{w.ticker} {w.note}" for w in items) or "Watchlist empty.")


async def cmd_autopilot(update: Update, ctx):
    if not await _guard(update):
        return
    cfg = get_settings()
    if ctx.args and ctx.args[0].lower() in {"on", "off"}:
        cfg.autopilot = ctx.args[0].lower() == "on"
    await update.message.reply_text(f"Autopilot is {'ON' if cfg.autopilot else 'OFF'} (paper trading only). "
                                    "OFF = planner/agent orders wait for your approval.")


def _send(text: str) -> None:
    """Thread-safe notifier used by the scheduler."""
    cid = get_settings().telegram_chat_id
    if not (_app and _loop and cid):
        return

    async def send():
        for part in _parts(text):  # one after the other, so the parts arrive in order
            await _app.bot.send_message(chat_id=cid, text=part)

    asyncio.run_coroutine_threadsafe(send(), _loop)


async def start() -> Application | None:
    global _app, _loop
    token = get_settings().telegram_bot_token
    if not token:
        log.info("TELEGRAM_BOT_TOKEN not set — Telegram disabled")
        return None
    _loop = asyncio.get_running_loop()
    _app = Application.builder().token(token).build()
    for name, fn in [("start", cmd_start), ("help", cmd_start), ("pf", cmd_pf), ("brief", cmd_brief), ("news", cmd_news), ("newsfull", cmd_newsfull),
                     ("scan", cmd_scan), ("rebalance", cmd_rebalance), ("signals", cmd_signals),
                     ("buy", cmd_buy), ("sell", cmd_sell), ("research", cmd_research), ("watch", cmd_watch),
                     ("unwatch", cmd_unwatch), ("watchlist", cmd_watchlist), ("autopilot", cmd_autopilot),
                     ("plan", cmd_plan), ("proposals", cmd_proposals), ("approveall", cmd_approveall),
                     ("dca", cmd_dca), ("reserve", cmd_reserve), ("review", cmd_review), ("thesis", cmd_thesis),
                     ("sellintent", cmd_sellintent), ("journal", cmd_journal), ("analyze", cmd_analyze),
                     ("profile", cmd_profile), ("dessync", cmd_dessync)]:
        _app.add_handler(CommandHandler(name, fn))
    _app.add_handler(CallbackQueryHandler(on_button))
    global _last_error
    try:
        await _app.initialize()
        await _app.start()
        await _app.updater.start_polling(drop_pending_updates=True)
    except Exception as e:  # invalid token, no network: keep the rest of the app running
        log.warning("Telegram bot failed to start: %s", e)
        _last_error = f"{type(e).__name__}: {e}"
        _app = None
        if isinstance(e, NetworkError):
            _schedule_retry()
        return None
    _last_error = None
    engine.register_notifier(_send)
    log.info("Telegram bot started")
    return _app


def _schedule_retry() -> None:
    global _retry_task, _last_error

    async def later():
        global _retry_task
        await asyncio.sleep(RETRY_SECONDS)
        _retry_task = None
        await start()

    if _retry_task is None:
        _last_error = f"{_last_error} (retrying every {RETRY_SECONDS:g}s)"
        _retry_task = asyncio.get_running_loop().create_task(later())


async def stop() -> None:
    global _app, _retry_task
    if _retry_task:
        _retry_task.cancel()
        _retry_task = None
    if _app:
        try:
            await _app.updater.stop()
            await _app.stop()
            await _app.shutdown()
        finally:
            _app = None


async def restart() -> Application | None:
    """Re-read TELEGRAM_BOT_TOKEN (e.g. after it was changed on the Settings page) and restart polling."""
    await stop()
    return await start()


def info() -> dict:
    cfg = get_settings()
    bot = _app.bot if _app else None
    return {"running": bool(_app), "username": getattr(bot, "username", None) if bot else None,
            "chat_linked": bool(cfg.telegram_chat_id),
            "pairing_active": bool(_pairing and time.time() < _pairing[1]), "error": _last_error}


async def send_test() -> None:
    cid = get_settings().telegram_chat_id
    if not (_app and cid):
        raise RuntimeError("bot not running or no chat paired yet")
    await _app.bot.send_message(chat_id=cid, text="✅ Test message from IDX Agent. Send /help to see commands.")
