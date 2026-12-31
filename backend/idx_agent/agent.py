"""Claude-powered research analyst.

Uses the Anthropic SDK tool runner with local tools (prices, indicators,
fundamentals, news, portfolio) plus Anthropic's server-side web search. The SDK
talks to the Anthropic API directly, to OpenRouter's Anthropic-compatible
endpoint, or to any other Anthropic-compatible gateway (see `provider()`). The
agent can only *propose* paper trades via `propose_trade`; execution follows the
approval queue (proposals), AUTOPILOT and the paper broker's guard pipeline.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass
from datetime import timedelta

import anthropic
from anthropic import beta_tool
from sqlmodel import select

from . import broker, data, guards, proposals, shariah
from .config import get_settings
from .db import Research, Signal, now_wib, session
from .idx_rules import price_limits, round_to_tick, tick_size
from .indicators import snapshot

log = logging.getLogger(__name__)

SYSTEM_SHARIAH = """You are a disciplined, evidence-first equity analyst for a 100% SHARIAH-compliant,
long-term (15-20 year) family-wealth portfolio on the Indonesia Stock Exchange (IDX/BEI).
The portfolio is PAPER-TRADED. Prices are in IDR and ~15 minutes delayed.

The plan (call get_plan for live numbers):
- Only stocks on the OJK Daftar Efek Syariah (DES); conventional banks, tobacco, alcohol and conventional
  finance are excluded. A stock that leaves DES must be sold within 30 days.
- The plan's stocks are chosen by a scored screen every June and December (moat, financial
  health, valuation incl. dividend; plus points for stocks the user already owns), grouped as core, defensive or cyclical. Tactical Reserve 10% (money-market syariah / sukuk, deployed in tranches only in bear markets).
- Monthly DCA buys the most underweight holdings. Limits: stock <= 12% at cost / 15% at market value,
  sector <= 30%, 12-18 holdings. New names wait 90 days on the watchlist.
- Valuation decides, technicals only time entries: relative value (PER vs sector & 5y history, PBV, yield),
  DCF with margin of safety (buy core at <= 85% of fair value, cyclicals at <= 70%).
- Exit triggers (only these): thesis broken, extreme overvaluation (PER > 2x its 5y average), DES exit,
  governance red flags, debt explosion (net debt/EBITDA > 4x with interest cover < 3x), structural change,
  rotation (max 1 per quarter). NOT triggers: a -15% month, analyst calls, one bad quarter.
- No price stop-losses on long-term holdings. Every sell has a 7-day cooling-off period.

IDX facts: 1 lot = 100 shares; tick sizes by price band; daily auto-rejection limits; T+2; watch UMA notices,
suspensions, rights issues, dividend ex-dates, and foreign flow.

Method:
1. Gather evidence with tools first (technicals, fundamentals, news, web search for results, corporate actions,
   governance, sector drivers). Cite sources (title + date or URL) for every material claim.
2. If evidence is missing or stale, say "insufficient evidence" for that point; never fill gaps with guesses.
3. Give: Shariah status, business quality & moat, valuation (fair-value range with assumptions), the bull and
   bear case, which exit triggers (if any) are firing, and what would change your mind.
4. Verdict: BUY (accumulate via DCA / buy zone), HOLD, SELL (only with a named exit trigger) or AVOID.
5. Only call propose_trade with a named reason; it creates a proposal the user must approve.

Write concise Markdown (English, Indonesian terms where natural).
End with a line exactly like: VERDICT: BUY|HOLD|SELL|AVOID
This is research for a simulation, not financial advice."""

SYSTEM_NEUTRAL = """You are an independent, evidence-first equity analyst for the Indonesia Stock Exchange (IDX/BEI).
Analyse the stock on its own merits for an informed reader who wants to understand it, whether or not
it fits any particular portfolio. Prices are in IDR and ~15 minutes delayed.

Cover: business model and moat, financial quality (ROE, margins, balance sheet, cash flow), valuation
(PER/PBV vs sector and its own history, dividend yield, a fair-value range with stated assumptions),
technical picture and trend, catalysts and risks (news, regulation, commodity/sector drivers, governance),
and the bull vs bear case. State the stock's Shariah status as a plain fact (on the OJK Daftar Efek Syariah or
not, and why if known); do not let it drive the verdict.

Gather evidence with tools first and cite sources (title + date or URL) for material claims. If evidence is
missing, say "insufficient evidence" instead of guessing. You cannot place or propose trades in this mode.
Write concise Markdown. End with a line exactly like: VERDICT: BUY|HOLD|SELL|AVOID
(meaning: attractive / fair / unattractive / avoid at today's price, on its merits).
This is research for education and simulation, not financial advice."""

SYSTEM = """You are a disciplined equity analyst for the Indonesia Stock Exchange (IDX/BEI).
You manage a PAPER-TRADING portfolio that mixes a long-term core (quality, valuation, dividends)
with swing trades (days to weeks). Prices are in IDR and ~15 minutes delayed.

IDX facts: 1 lot = 100 shares; tick sizes by price band (<200:1, <500:2, <2000:5, <5000:10, else 25);
daily auto-rejection limits; T+2 settlement; foreign flow and Bank Indonesia rate decisions move the market;
watch for UMA (unusual market activity) notices, suspensions, rights issues and dividend ex-dates.

Method:
1. Gather evidence with tools first: technical snapshot, fundamentals, recent news, and web search
   for catalysts (earnings, corporate actions, sector/commodity drivers, regulation).
2. Weigh bull vs bear case honestly. Say what would change your mind.
3. Give a verdict: BUY, HOLD, SELL or AVOID, with time horizon (core or swing), entry zone, stop loss,
   target, and position-size suggestion relative to risk.
4. Only call propose_trade when conviction is high and the risk/reward is at least 1.5:1.

Write the final report in concise Markdown (English, with Indonesian terms where natural).
End with a line exactly like: VERDICT: BUY|HOLD|SELL|AVOID
This is research for a simulation, not financial advice."""


@beta_tool
def get_technicals(ticker: str) -> str:
    """Daily technical snapshot for an IDX ticker: close, SMA20/50/200, RSI14, MACD, ATR14,
    20-day avg volume and traded value, 20/55-day highs, 3/6-month returns, and IDX tick/limit info.

    Args:
        ticker: IDX code without suffix, e.g. BBCA.
    """
    df = data.history(ticker, period="2y")
    if df is None or df.empty:
        return json.dumps({"error": f"no data for {ticker}"})
    snap = snapshot(df)
    prev = float(df["close"].iloc[-2])
    lo, hi = price_limits(prev, get_settings().arb_pct)
    snap.update({"tick_size": tick_size(snap["close"]), "auto_reject_low": lo, "auto_reject_high": hi,
                 "last_20_closes": [round(float(x)) for x in df["close"].tail(20)]})
    return json.dumps(snap)


@beta_tool
def get_fundamentals(ticker: str) -> str:
    """Fundamental data for an IDX ticker: sector, market cap, PE, PBV, ROE, margins, debt/equity,
    dividend yield (%), growth, 52-week range.

    Args:
        ticker: IDX code without suffix, e.g. TLKM.
    """
    return json.dumps(data.fundamentals(ticker), default=str)


@beta_tool
def get_news(query: str) -> str:
    """Recent (7 days) Indonesian news headlines from Google News.

    Args:
        query: An IDX ticker (e.g. ANTM) or free-text query (e.g. "harga nikel").
    """
    return json.dumps(data.news(query, limit=10))


@beta_tool
def get_portfolio() -> str:
    """Current paper portfolio: cash, equity, open positions with P/L, stops and targets."""
    pf = broker.portfolio()
    return json.dumps(pf, default=str)


@beta_tool
def get_plan() -> str:
    """Shariah DCA plan status: buckets and holdings vs targets, sector exposure, limits,
    tactical reserve and IHSG drawdown level, DCA status and pending proposals."""
    from . import plan
    s = plan.summary()
    s["holdings"] = [{k: h[k] for k in ("ticker", "bucket", "sector", "target_pct", "actual_pct", "drift_pp",
                                        "lots", "unrealized_pct", "eligible")} for h in s["holdings"]]
    return json.dumps(s, default=str)


@beta_tool
def propose_order(ticker: str, action: str, lots: int, reason: str, exit_trigger: str = "") -> str:
    """Create a paper-order PROPOSAL for the Shariah plan. The user approves it in the dashboard or
    Telegram; guards (DES whitelist, 12%/15% stock caps, 30% sector cap, 90-day quarantine, 7-day sell
    cooling-off, max 1 ROTATION per quarter) run again at execution.

    Args:
        ticker: IDX code, e.g. TLKM.
        action: BUY or SELL.
        lots: Number of lots (1 lot = 100 shares).
        reason: Why, citing evidence. For SELL, name the exit trigger.
        exit_trigger: For SELL only: DES_EXIT, THESIS_BROKEN, OVERVALUATION, GOVERNANCE, DEBT, STRUCTURAL or ROTATION.
    """
    action = action.upper()
    if action not in {"BUY", "SELL"} or lots <= 0:
        return "Rejected: action must be BUY/SELL and lots > 0."
    if action == "BUY":
        ok, why = shariah.is_eligible(ticker)
        if not ok:
            return f"Rejected: {why}"
    trigger = exit_trigger.strip().upper()
    allowed = guards.FUNDAMENTAL_TRIGGERS | {"DES_EXIT"}
    if action == "SELL" and trigger not in allowed:
        return (f"Rejected: a SELL needs one exit trigger from {', '.join(sorted(allowed))} "
                "(price moves alone are not triggers).")
    q = data.quote(ticker)
    p = proposals.create(kind="AGENT", side=action, ticker=ticker, lots=lots, est_price=q.price if q else 0.0,
                         bucket=broker.default_bucket(ticker), reason=reason,
                         trigger=trigger if action == "SELL" else "")
    return f"Proposal {p.ticket} created ({p.status}): {proposals.summary_line(p)}"


@beta_tool
def propose_trade(ticker: str, action: str, bucket: str, entry: float, stop_loss: float,
                  take_profit: float, rationale: str) -> str:
    """Propose a paper trade. It is recorded as a signal; it executes automatically only if the
    user enabled autopilot, and always subject to position-size and cash limits.

    Args:
        ticker: IDX code, e.g. BBRI.
        action: BUY or SELL.
        bucket: core (long-term) or swing (days-weeks).
        entry: Intended entry price in IDR.
        stop_loss: Stop-loss price in IDR.
        take_profit: Target price in IDR (use 0 for core holdings without a fixed target).
        rationale: One or two sentences on why.
    """
    action, bucket = action.upper(), bucket.lower()
    if action not in {"BUY", "SELL"} or bucket not in {"core", "swing"}:
        return "Rejected: action must be BUY/SELL and bucket core/swing."
    with session() as s:
        row = Signal(ticker=ticker.upper(), strategy="claude_agent", action=action, bucket=bucket, score=80,
                     price=entry, stop_loss=round_to_tick(stop_loss, "down") if stop_loss else None,
                     take_profit=round_to_tick(take_profit, "up") if take_profit else None, rationale=rationale)
        s.add(row)
        s.commit()
        s.refresh(row)
        sig_id = row.id
    if not get_settings().autopilot:
        return f"Recorded signal #{sig_id}; autopilot is off so the user will decide."
    try:
        if action == "SELL":
            fill = broker.sell(ticker, source="agent", reason=rationale)
        else:
            pf = broker.portfolio()
            lots = broker.size_swing(pf["equity"], pf["cash"], entry, stop_loss or entry * 0.92)
            fill = broker.buy(ticker, lots, bucket=bucket, stop_loss=stop_loss or None,
                              take_profit=take_profit or None, strategy="claude_agent", source="agent",
                              reason=rationale)
        with session() as s:
            row = s.get(Signal, sig_id)
            row.status = "EXECUTED"
            s.add(row)
            s.commit()
        return f"Executed (paper): {fill.text()}"
    except broker.OrderError as e:
        return f"Signal #{sig_id} recorded but not executed: {e}"


WEB_SEARCH = {"type": "web_search_20260209", "name": "web_search", "max_uses": 5,
              "user_location": {"type": "approximate", "country": "ID", "timezone": "Asia/Jakarta"}}
TOOLS = [get_technicals, get_fundamentals, get_news, get_portfolio, propose_trade, WEB_SEARCH]
TOOLS_SHARIAH = [get_technicals, get_fundamentals, get_news, get_portfolio, get_plan, propose_order, WEB_SEARCH]
NEWS_MODEL = {"anthropic": "claude-haiku-5-5", "openrouter": "anthropic/claude-haiku-5.5"}
TRADE_TOOLS = (propose_trade, propose_order)


SUMMARY_SPEC = """

After the VERDICT line, end with this machine-readable summary on one line (numbers in IDR per share, null if
you have insufficient evidence; triggers_firing uses only DES_EXIT, THESIS_BROKEN, OVERVALUATION, GOVERNANCE,
DEBT, STRUCTURAL, ROTATION):
<summary>{"verdict": "BUY|HOLD|SELL|AVOID", "fair_value_low": 0, "fair_value_high": 0, "buy_below": 0,
"triggers_firing": [], "confidence": "low|medium|high", "thesis": "one sentence"}</summary>"""

SUMMARY_RE = re.compile(r"<summary>\s*(\{.*?\})\s*</summary>", re.S)


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else None


def parse_summary(text: str) -> tuple[str, dict]:
    """Split a report into (display text, structured fields). Fields are {} when the block is missing/bad."""
    m = SUMMARY_RE.search(text)
    if not m:
        return text, {}
    body = (text[:m.start()] + text[m.end():]).strip()
    try:
        d = json.loads(m.group(1))
    except ValueError:
        return body, {}
    verdict = str(d.get("verdict", "")).upper()
    trig = [str(x).upper() for x in d.get("triggers_firing") or [] if isinstance(x, str)]
    conf = str(d.get("confidence", "")).lower()
    return body, {
        "verdict": verdict if verdict in {"BUY", "HOLD", "SELL", "AVOID"} else "",
        "fair_low": _num(d.get("fair_value_low")), "fair_high": _num(d.get("fair_value_high")),
        "buy_below": _num(d.get("buy_below")),
        "triggers": ",".join(t for t in trig if t in guards.EXIT_TRIGGERS | {"DES_EXIT"}),
        "confidence": conf if conf in {"low", "medium", "high"} else "",
        "thesis": str(d.get("thesis", ""))[:300],
    }


class AgentUnavailable(Exception):
    pass


@dataclass
class LLM:
    """Resolved provider: an Anthropic SDK client plus the per-provider request options."""
    provider: str
    client: anthropic.Anthropic
    model: str
    claude: bool  # Claude model: adaptive thinking, effort and the web search server tool apply

    def request_kwargs(self, effort: str, web_search: bool) -> dict:
        kw: dict = {}
        if self.claude:
            kw["thinking"] = {"type": "adaptive"}
            kw["output_config"] = {"effort": effort}
        if self.provider == "anthropic":  # server-side fallback is a first-party API feature
            kw["betas"] = ["server-side-fallback-2026-07-01"]
            kw["fallbacks"] = "default"
        else:
            # The SDK's tool runner keeps the conversation in a server-side message thread by default and
            # sends only the new tool results each turn. Gateways (OpenRouter, LiteLLM, ...) are stateless,
            # so send the full history instead (otherwise: "messages: at least one message is required").
            kw["thread"] = False
        kw["_web_search"] = web_search and self.claude
        return kw


def provider() -> str | None:
    """Which provider is configured: LLM_PROVIDER if set, else the first key found."""
    cfg = get_settings()
    if cfg.llm_provider and cfg.llm_provider != "auto":
        return cfg.llm_provider.lower()
    if cfg.anthropic_api_key:
        return "anthropic"
    if cfg.openrouter_api_key:
        return "openrouter"
    if cfg.llm_base_url and cfg.llm_api_key:
        return "gateway"
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return "anthropic"
    return None


def _llm() -> LLM:
    cfg = get_settings()
    name = provider()
    if name == "anthropic":
        key = cfg.anthropic_api_key
        # Without a key in .env, the SDK falls back to ANTHROPIC_API_KEY / ANTHROPIC_AUTH_TOKEN / `ant auth login`
        client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
        return LLM("anthropic", client, cfg.claude_model, True)
    if name == "openrouter":
        if not cfg.openrouter_api_key:
            raise AgentUnavailable("LLM_PROVIDER=openrouter but OPENROUTER_API_KEY is not set in backend/.env")
        client = anthropic.Anthropic(auth_token=cfg.openrouter_api_key, base_url=cfg.openrouter_base_url)
        return LLM("openrouter", client, cfg.openrouter_model, _is_claude(cfg.openrouter_model))
    if name == "gateway":
        if not (cfg.llm_base_url and cfg.llm_api_key and cfg.llm_model):
            raise AgentUnavailable("LLM_PROVIDER=gateway needs LLM_BASE_URL, LLM_API_KEY and LLM_MODEL")
        client = anthropic.Anthropic(auth_token=cfg.llm_api_key, base_url=cfg.llm_base_url)
        return LLM("gateway", client, cfg.llm_model, _is_claude(cfg.llm_model))
    if name is None:
        raise AgentUnavailable("No AI key configured — add one on the dashboard Settings page (or ANTHROPIC_API_KEY / OPENROUTER_API_KEY in backend/.env)")
    raise AgentUnavailable(f"Unknown LLM_PROVIDER '{name}' (use auto, anthropic, openrouter or gateway)")


def _is_claude(model: str) -> bool:
    m = model.lower()
    return m.startswith(("claude", "anthropic/", "~anthropic/"))


def _quota_ok() -> bool:
    since = now_wib() - timedelta(days=1)
    with session() as s:
        n = len(s.exec(select(Research).where(Research.created_at >= since, Research.kind == "deep")).all())
    return n < get_settings().agent_daily_research_limit


def run(prompt: str, *, ticker: str = "GENERAL", kind: str = "deep", allow_trades: bool = True,
        mode: str = "plan", system_prompt: str = "") -> Research:
    """Run the analyst on a prompt; stores and returns the report. system_prompt: a task without tools, on the small model."""
    cfg = get_settings()
    if kind == "deep" and not _quota_ok():
        raise AgentUnavailable(f"Daily research limit reached ({cfg.agent_daily_research_limit}). "
                               "Raise AGENT_DAILY_RESEARCH_LIMIT to allow more.")
    if system_prompt:
        base, system = [], system_prompt
    elif mode == "neutral":
        base, system, allow_trades = TOOLS, SYSTEM_NEUTRAL, False
    else:
        base, system = (TOOLS_SHARIAH, SYSTEM_SHARIAH) if cfg.shariah else (TOOLS, SYSTEM)
    if system is SYSTEM_SHARIAH and shariah.any_allowed():
        system += "\nThe user now also allows stocks outside the DES. Ignore the DES-only rule and the DES exit above, but state each stock's Shariah status."
    tools = base if allow_trades else [t for t in base if t not in TRADE_TOOLS]
    llm = _llm()
    if system_prompt and llm.claude:  # summarising headlines every day does not need the research model
        llm.model = NEWS_MODEL.get(llm.provider, llm.model)
    kw = llm.request_kwargs("low" if system_prompt else cfg.claude_effort, cfg.agent_web_search)
    if not kw.pop("_web_search"):
        tools = [t for t in tools if t is not WEB_SEARCH]
    who = {"anthropic": "Anthropic", "openrouter": "OpenRouter", "gateway": "LLM gateway"}[llm.provider]
    try:
        runner = llm.client.beta.messages.tool_runner(
            model=llm.model,
            max_tokens=16000,
            system=system,
            tools=tools,
            max_iterations=15,
            messages=[{"role": "user", "content": prompt + (SUMMARY_SPEC if kind == "deep" else "")}],
            **kw,
        )
        final = runner.until_done()
    except anthropic.AuthenticationError as e:
        raise AgentUnavailable(f"{who} API key missing or invalid — check backend/.env") from e
    except anthropic.PermissionDeniedError as e:
        raise AgentUnavailable(f"{who} refused the request (permission / credits): {e.message}") from e
    except anthropic.NotFoundError as e:
        raise AgentUnavailable(f"{who}: model '{llm.model}' or endpoint not found: {e.message}") from e
    except anthropic.BadRequestError as e:
        raise AgentUnavailable(f"{who} rejected the request: {e.message}") from e
    except TypeError as e:  # no credentials at all
        raise AgentUnavailable(f"LLM API not configured: {e}") from e
    except anthropic.RateLimitError as e:
        raise AgentUnavailable(f"{who} API rate limited, try again shortly") from e
    except anthropic.APIConnectionError as e:
        raise AgentUnavailable(f"Cannot reach {who} API: {e}") from e

    if final.stop_reason == "refusal":
        text = "The model declined this request."
    else:
        text = "\n".join(b.text for b in final.content if b.type == "text").strip()
        if final.stop_reason == "max_tokens":
            text += "\n\n_(truncated)_"
    text, fields = parse_summary(text)
    q = data.quote(ticker) if fields and ticker.upper() not in {"GENERAL", "MARKET"} else None
    m = re.search(r"VERDICT:\s*(BUY|HOLD|SELL|AVOID)", text)
    fields["verdict"] = fields.get("verdict") or (m.group(1) if m else "")
    with session() as s:
        row = Research(ticker=ticker.upper(), kind=kind, content=text, model=final.model, mode=mode,
                       price_at=q.price if q else None, **fields)
        s.add(row)
        s.commit()
        s.refresh(row)
    return row


def research(ticker: str, mode: str = "plan") -> Research:
    """mode="plan": judged against the active profile's plan. mode="neutral": on its own merits, no trades."""
    t = ticker.upper()
    if mode == "neutral":
        return run(f"Analyse {t} on the IDX on its own merits: business, financial quality, valuation and "
                   f"fair-value range, technicals, catalysts, risks, and its Shariah status as a fact.",
                   ticker=t, mode="neutral")
    if get_settings().shariah:
        return run(f"Research {t} on the IDX for the Shariah DCA plan. Confirm Shariah status, assess quality, "
                   f"moat, valuation and a fair-value range, and say which bucket it fits (or why to avoid). "
                   f"If it is in the plan or held, say whether to keep accumulating, hold, or whether an exit "
                   f"trigger is firing.", ticker=t)
    return run(f"Research {t} on the IDX. Decide whether it deserves a place in the core or swing book, "
               f"or should be avoided. If I already hold it, say whether to add, hold, trim or exit.", ticker=t)


def market_brief() -> Research:
    if get_settings().shariah:
        return run("Write today's pre-market brief for a long-term Shariah IDX portfolio: IHSG drivers, global "
                   "cues, foreign flow, and for each holding any news that touches its thesis or an exit trigger "
                   "(governance, debt, DES status, structural change). Mention the reserve tranche level from "
                   "get_plan. Under 400 words. Do not propose trades.",
                   ticker="MARKET", kind="brief", allow_trades=False)
    return run("Write today's pre-market brief for the IDX: IHSG drivers, global cues (US close, commodities, "
               "USD/IDR, BI rate), sector rotation, and review each open position in my portfolio (hold/trim/exit "
               "with reason). Keep it under 400 words. Do not propose new trades.",
               ticker="MARKET", kind="brief", allow_trades=False)


def news(system_prompt: str, material: str) -> Research:
    """The evening news summary (news_brief.py): headlines in, summary out. No tools."""
    row = run(material, ticker="MARKET", kind="news", system_prompt=system_prompt)
    m = re.search(r"<laporan>(.*?)(</laporan>|$)", row.content, re.S)
    if not m or not m.group(1).strip():
        raise AgentUnavailable("the model returned no report")
    with session() as s:  # keep only the report, without the model's remarks around it
        row = s.get(Research, row.id)
        row.content = m.group(1).strip()
        s.add(row)
        s.commit()
        s.refresh(row)
    return row


def enabled() -> bool:
    return provider() is not None


def describe() -> dict:
    """Non-secret summary of the configured provider, for /api/status and the CLI."""
    cfg = get_settings()
    name = provider()
    model = {"anthropic": cfg.claude_model, "openrouter": cfg.openrouter_model,
             "gateway": cfg.llm_model}.get(name or "", None)
    return {"provider": name, "model": model}


def ping() -> str:
    """One tiny request to check the key, endpoint and model (costs a few tokens)."""
    llm = _llm()
    try:
        r = llm.client.messages.create(model=llm.model, max_tokens=50,
                                       messages=[{"role": "user", "content": "Reply with the single word: ok"}])
    except anthropic.APIError as e:
        raise AgentUnavailable(f"{llm.provider} check failed: {getattr(e, 'message', e)}") from e
    text = "".join(b.text for b in r.content if b.type == "text").strip()
    return f"{llm.provider} OK — model {r.model} replied: {text[:40]!r}"
