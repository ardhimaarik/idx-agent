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
