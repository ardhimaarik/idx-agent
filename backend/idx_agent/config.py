"""Runtime settings, loaded from environment variables / backend/.env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore",
                                      env_parse_none_str="none")

    # --- storage
    database_url: str = f"sqlite:///{BASE_DIR / 'data' / 'idx_agent.db'}"

    # --- strategy profile
    #   shariah_dca : 100% Shariah DCA family-wealth plan (5 buckets, reserve tranches, approvals)
    #   legacy      : original LQ45 core ranking + swing book
    strategy_profile: str = "shariah_dca"

    # --- paper account
    starting_cash: float = 0  # initial lump sum (IDR); DCA adds monthly_contribution each month
    buy_fee_pct: float = 0.15  # broker + levy, typical retail
    sell_fee_pct: float = 0.25  # includes 0.1% final sales tax

    # --- IDX auto-rejection. ARA is tiered by price; ARB is configurable
    #     because IDX has changed it several times (symmetric vs flat %).
    #     7% until 30 June 2027 (IDX decision Kep-00186/BEI/12-2026, as reported by the press).
    arb_pct: float | None = 7.0  # None => symmetric with ARA tiers

    # --- portfolio construction (mix: long-term core + swing)
    core_allocation_pct: float = 60.0  # legacy profile: % of equity targeted for core holdings
    swing_allocation_pct: float = 0.0  # swing satellite (legacy default was 40); 0 disables swing scans
    max_position_pct: float = 15.0  # max single position as % of equity
    max_open_swing: int = 5
    intraday_allocation_pct: float = 0.0  # intraday paper practice book (% of equity); 0 = off
    intraday_max_open: int = 3
    max_core_holdings: int = 8
    swing_risk_per_trade_pct: float = 1.0  # % equity risked per swing trade (to stop)
    min_avg_value_idr: float = 5_000_000_000  # liquidity filter: 20d avg traded value
    regime_filter: bool = True  # no new swing longs while IHSG < its 200-day SMA

    # --- Shariah DCA plan (see plan/*.csv and docs/RESEARCH.md)
    monthly_contribution: float = 15_000_000  # Rp15 jt / month
    dca_window_days: int = 5  # execute DCA within the first N business days of the month
    reserve_contribution_pct: float = 15.0  # share of each contribution routed to the tactical reserve
    reserve_target_pct: float = 10.0  # reserve target as % of NAV
    reserve_floor_pct: float = 4.0  # below this (outside a bear episode) top up immediately
    reserve_yield_pct: float = 5.0  # money-market syariah / sukuk yield, annual, accrued monthly
    reserve_weekly_cap_pct: float = 25.0  # max % of the episode's reserve deployed per week
    max_stock_cost_pct: float = 12.0  # single stock cost basis cap (% of equity)
    max_sector_pct: float = 30.0
    max_bucket_pct: float = 60.0
    max_holdings: int = 18
    sell_cooldown_days: int = 7  # sell intent must be journaled this many days before a sell
    quarantine_days: int = 90  # new names (not in model portfolio) must sit on the watchlist this long
    proposal_ttl_days: int = 7  # pending proposals expire after this

    # --- automation
    autopilot: bool = False  # True = execute proposals/signals immediately (paper); False = wait for approval
    universe: str = "SHARIAH"  # SHARIAH | LQ45 | IDX30 | CUSTOM
    custom_universe: str = ""  # comma separated tickers, e.g. "BBCA,TLKM"

    # --- research agent (optional). Provider is picked from whichever key is set, or forced with LLM_PROVIDER.
    llm_provider: str = "auto"  # auto | anthropic | openrouter | gateway
    anthropic_api_key: str | None = None  # direct Anthropic API
    claude_model: str = "claude-opus-5-5"
    claude_effort: str = "medium"  # low | medium | high | xhigh | max
    openrouter_api_key: str | None = None  # sk-or-..., uses OpenRouter's Anthropic-compatible endpoint
    openrouter_model: str = "anthropic/claude-opus-5.5"  # any OpenRouter model id with tool support
    openrouter_base_url: str = "https://openrouter.ai/api"
    llm_base_url: str | None = None  # gateway: any other Anthropic-Messages-compatible endpoint
    llm_api_key: str | None = None  # gateway: sent as a bearer token
    llm_model: str | None = None  # gateway: model id
    agent_web_search: bool = True  # Anthropic web search server tool (Claude models only)
    agent_daily_research_limit: int = 5  # deep-research calls per day (cost guard)

    # --- weekly DES sync from OJK (no LLM): updates plan/shariah_universe.csv
    des_sync_enabled: bool = True

    # --- Telegram (optional)
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None  # only this chat may control the bot

    # --- API / dashboard
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    dashboard_origin: str = "http://localhost:3000"

    timezone: str = "Asia/Jakarta"


    @property
    def shariah(self) -> bool:
        return self.strategy_profile.lower() != "legacy"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.database_url.startswith("sqlite:///"):
        Path(s.database_url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    return s
