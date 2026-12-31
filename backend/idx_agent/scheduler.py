"""Scheduled jobs on the IDX calendar (WIB)."""

from __future__ import annotations

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from . import agent, corporate_actions, data, dca, des_sync, engine, intraday, news_brief, plan, research_refresh, reserve, screener
from .config import get_settings
from .db import add_alert, now_wib

log = logging.getLogger(__name__)
TZ = "Asia/Jakarta"


def _trading_day() -> bool:
    """True if IHSG printed a bar today (skips exchange holidays)."""
    q = data.quote("^JKSE")
    return bool(q and q.as_of == str(now_wib().date()))


def _safe(name, fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except Exception as e:
        log.exception("job %s failed", name)
        add_alert(f"Job {name} failed: {e}", "warn")
        engine.notify(f"⚠️ Job {name} failed: {e}")


def job_premarket():
    engine.notify(engine.daily_brief())
    if agent.enabled():
        r = _safe("market_brief", agent.market_brief)
        if r:
            engine.notify("🧠 Claude pre-market brief\n\n" + r.content[:3500])


def job_intraday():
    from .idx_rules import is_market_open
    if is_market_open():
        _safe("monitor", engine.monitor_positions)


def _report(name, fn, *a, quiet_prefixes=("Plan checks: all", "DCA for", "Outside the DCA", "Swing satellite",
                                              "No open positions")):
    out = _safe(name, fn, *a)
    if isinstance(out, str) and out and not out.startswith(quiet_prefixes):
        engine.notify(out)
    return out


def job_close():
    if not _trading_day():
        log.info("no IHSG bar today — holiday, skipping close jobs")
        return
    if get_settings().shariah:
        _safe("monitor", engine.monitor_positions)  # swing satellite only
        _safe("scan_swing", engine.scan_swing)
        _report("plan_checks", plan.run_checks)
        out = _safe("reserve", reserve.run_daily)
        if isinstance(out, str) and ("Moving Rp" in out or "episode" in out or "🔍" in out):
            engine.notify(out)
        _report("dca", dca.run_monthly)
    else:
        _safe("monitor", engine.monitor_positions)
        _safe("scan_swing", engine.scan_swing)
        _safe("rebalance_core", engine.rebalance_core)
    _report("corporate_actions", corporate_actions.run)  # dividends / splits; silent when nothing happened
    _safe("snapshot", engine.snapshot_equity)
    engine.notify(engine.daily_brief())


def job_news():
    """17:00: news and numbers on every monitored stock, and the steps for the next trading day. Also on holidays."""
    _report("news", news_brief.run)


def job_weekly_review():
    if get_settings().shariah:
        _report("weekly_review", plan.weekly_review)


def job_des_sync():
    """Weekly: pull the official OJK DES list and update shariah_universe.csv. Notifies only on change/failure."""
    _report("des_sync", des_sync.run, quiet_prefixes=("DES sync: up to date", "DES sync: OJK's newest",
                                                       "DES sync disabled"))


def job_screen():
    """Twice a year, after the DES update: rank liquid quality DES stocks as watchlist candidates."""
    out = _safe("screen", screener.run)
    if isinstance(out, dict) and "rows" in out:
        engine.notify(screener.summary(out))


def job_research_refresh():
    """Weekly: refresh up to 3 stale research reports on holdings (new results, big price move, old)."""
    _report("research_refresh", research_refresh.run)


def job_intraday_book():
    """Every 15 min in market hours: intraday paper book (no-op while INTRADAY_ALLOCATION_PCT is 0)."""
    if not get_settings().intraday_allocation_pct or not _trading_day():
        return
    _report("intraday", intraday.run_live)


def job_reminder(text: str):
    add_alert(text, "info")
    engine.notify(text)


def start() -> BackgroundScheduler:
    sched = BackgroundScheduler(timezone=TZ)
    weekdays = "mon-fri"
    sched.add_job(job_premarket, CronTrigger(day_of_week=weekdays, hour=8, minute=30, timezone=TZ), id="premarket")
    sched.add_job(job_intraday, CronTrigger(day_of_week=weekdays, hour="9-15", minute="*/15", timezone=TZ), id="intraday")
    sched.add_job(job_close, CronTrigger(day_of_week=weekdays, hour=16, minute=20, timezone=TZ), id="close")
    sched.add_job(job_news, CronTrigger(day_of_week=weekdays, hour=17, minute=0, timezone=TZ), id="news")
    # Monday 07:00, before the weekly review, so the review already reflects any DES change
    sched.add_job(job_des_sync, CronTrigger(day_of_week="mon", hour=7, minute=0, timezone=TZ), id="des_sync")
    # first Monday of June / December, after the weekly DES sync has picked up the new list
    sched.add_job(job_screen, CronTrigger(month="6,12", day="1-7", day_of_week="mon", hour=8, timezone=TZ),
                  id="shariah_screen")
    # ~5 min after each 15-minute bar; 15:46 flattens everything before the pre-closing auction
    sched.add_job(job_intraday_book, CronTrigger(day_of_week="mon-fri", hour="9-14", minute="5,20,35,50", timezone=TZ),
                  id="intraday_book")
    sched.add_job(job_intraday_book, CronTrigger(day_of_week="mon-fri", hour=15, minute="5,20,35,46", timezone=TZ),
                  id="intraday_book_last")
    sched.add_job(job_research_refresh, CronTrigger(day_of_week="sat", hour=10, timezone=TZ), id="research_refresh")
    sched.add_job(job_weekly_review, CronTrigger(day_of_week="mon", hour=7, minute=30, timezone=TZ), id="weekly_review")
    sched.add_job(job_reminder, CronTrigger(month="1,4,7,10", day=7, hour=19, timezone=TZ), id="quarterly_review",
                  args=["📅 Quarterly review (2h): read each holding's latest results, update fair value / buy zones, "
                        "check the 7 exit triggers, journal what changed."])
    sched.add_job(job_reminder, CronTrigger(month="1,7", day=10, hour=19, timezone=TZ), id="semiannual_review",
                  args=["📅 Semi-annual rebalance check: any bucket drift > 5pp? Prefer fixing it with new DCA money; "
                        "trim only names above 15% of NAV."])
    sched.add_job(job_reminder, CronTrigger(month="5,11", day="1,28", hour=19, timezone=TZ), id="des_review",
                  args=["🕌 DES review month: the weekly DES sync picks up OJK's new list automatically "
                        "(or run `idx-agent des-sync` / /dessync now). Update the jii70 column by hand from IDX's "
                        "index evaluation announcement. Holdings that leave the DES get a DES_EXIT proposal."])
    sched.start()
    log.info("scheduler started: %s", [j.id for j in sched.get_jobs()])
    return sched
