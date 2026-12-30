"""Entry point.

  idx-agent serve              # API + scheduler + Telegram bot
  idx-agent plan|dca|reserve|checks|review|proposals   # Shariah DCA plan
  idx-agent approve P-0003 | approve DCA-2026-12
  idx-agent scan|rebalance|monitor|brief|portfolio
  idx-agent research BBCA
  idx-agent backtest [TICKER]
  idx-agent telegram-setup     # check bot token, find chat id, send a test message
  idx-agent des-sync [--dry-run] [--force]   # update shariah_universe.csv from OJK
  idx-agent llm-check          # check the AI key / provider with one tiny request
"""

from __future__ import annotations

import argparse
import json
import logging


def cli() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    p = argparse.ArgumentParser(prog="idx-agent")
    p.add_argument("command", choices=["serve", "scan", "rebalance", "monitor", "brief", "portfolio", "research", "reset", "backtest",
                                        "plan", "dca", "reserve", "checks", "review", "proposals", "approve",
                                        "telegram-setup", "llm-check", "des-sync"])
    p.add_argument("--dry-run", action="store_true", help="des-sync: show changes without writing")
    p.add_argument("--force", action="store_true", help="des-sync: apply even a large removal")
    p.add_argument("ticker", nargs="?")
    a = p.parse_args()

    from . import agent, broker, dca, engine, plan, proposals, reserve
    from .config import get_settings
    from .db import engine as db_engine

    db_engine()
    if a.command == "serve":
        import uvicorn
        cfg = get_settings()
        uvicorn.run("idx_agent.api:app", host=cfg.api_host, port=cfg.api_port)
    elif a.command == "scan":
        print(engine.scan_swing())
    elif a.command == "rebalance":
        print(engine.rebalance_core(force=True))
    elif a.command == "monitor":
        print(engine.monitor_positions())
    elif a.command == "brief":
        print(engine.daily_brief())
    elif a.command == "portfolio":
        print(json.dumps(broker.portfolio(), indent=2, default=str))
    elif a.command == "backtest":
        from . import backtest
        res = backtest.run(tickers=[a.ticker] if a.ticker else None)
        res.pop("trades")
        print(json.dumps(res, indent=2))
    elif a.command == "plan":
        print(json.dumps(plan.summary(), indent=2, default=str))
    elif a.command == "dca":
        print(dca.run_monthly(force=True))
    elif a.command == "reserve":
        print(reserve.run_daily())
    elif a.command == "checks":
        print(plan.run_checks())
    elif a.command == "review":
        print(plan.weekly_review())
    elif a.command == "proposals":
        for pr in proposals.pending():
            print(proposals.summary_line(pr), f"[{pr.batch}]")
    elif a.command == "approve":
        if not a.ticker:
            p.error("approve needs a ticket (P-0003) or a batch (DCA-2026-12)")
        if a.ticker.upper().startswith("P-"):
            done = [proposals.approve(int(a.ticker[2:]), by="cli")]
        else:
            done = proposals.approve_batch(a.ticker, by="cli")
        for pr in done:
            print(pr.ticket, pr.status, pr.result)
    elif a.command == "telegram-setup":
        from . import telegram_setup
        print(telegram_setup.run())
    elif a.command == "des-sync":
        from . import des_sync
        print(des_sync.run(dry_run=a.dry_run, force=a.force))
    elif a.command == "llm-check":
        print(json.dumps(agent.describe()))
        try:
            print(agent.ping())
        except agent.AgentUnavailable as e:
            print(f"✗ {e}")
    elif a.command == "reset":
        broker.reset_account()
        print("Paper account reset.")
    elif a.command == "research":
        if not a.ticker:
            p.error("research needs a ticker")
        print(agent.research(a.ticker).content)


if __name__ == "__main__":
    cli()
