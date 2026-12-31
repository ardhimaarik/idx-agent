import os
import tempfile

os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"
os.environ["STARTING_CASH"] = "100000000"
os.environ["TELEGRAM_BOT_TOKEN"] = ""
os.environ["ANTHROPIC_API_KEY"] = ""
# Never let the developer's real backend/.env (keys, chat id, chosen models) leak into tests.
for _k, _v in {"TELEGRAM_CHAT_ID": "", "OPENROUTER_API_KEY": "", "LLM_API_KEY": "", "LLM_BASE_URL": "",
               "LLM_MODEL": "", "LLM_PROVIDER": "auto", "OPENROUTER_MODEL": "anthropic/claude-opus-5.5",
               "CLAUDE_MODEL": "claude-opus-5-5", "DES_SYNC_ENABLED": "false",
               "SWING_ALLOCATION_PCT": "0", "INTRADAY_ALLOCATION_PCT": "0"}.items():
    os.environ[_k] = _v
os.environ["AUTOPILOT"] = "false"
os.environ["STRATEGY_PROFILE"] = "shariah_dca"


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _no_valuation_on_buy(monkeypatch):
    """broker.buy records the valuation zone; tests must not fetch statements from Yahoo for that."""
    from idx_agent import broker
    monkeypatch.setattr(broker, "_zone", lambda t: "")


@pytest.fixture(autouse=True)
def _no_real_screen(monkeypatch, tmp_path):
    """The developer's own data/screen.json must not pause buys in tests."""
    from idx_agent import screener
    monkeypatch.setattr(screener, "RESULT", tmp_path / "screen.json")


@pytest.fixture(autouse=True)
def _example_plan(monkeypatch, tmp_path):
    """The real plan is rebuilt after every screen; tests use a fixed example."""
    import csv
    import json
    from pathlib import Path

    from idx_agent import shariah
    with open(Path(__file__).parent / "example_plan.csv") as f:
        stocks = [{**r, "target_pct": float(r["target_pct"]), "score": 50.0} for r in csv.DictReader(f)]
    path = tmp_path / "plan.json"
    path.write_text(json.dumps({"stocks": stocks}))
    monkeypatch.setattr(shariah, "PLAN_FILE", path)
