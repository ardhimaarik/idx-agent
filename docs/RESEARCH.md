# Research: reference apps, courses & strategy deck → design for IDX Agent v2

Compiled 30 Dec 2026. Sources: 9 repos in `reff-app/`, 6 YouTube courses/series (playlist contents + lead-video transcripts),
phoenixscreener.com, github.com/QuantTradingOS, github.com/Bennettxai/FounderOS, and
`Strategic_Investment_Deck_Shariah_IDX_Mei2026.docx.txt`.

---

## 0. The headline finding

**The strategy deck defines what the app must do, and today's app does something else.**
The deck is a *100% Shariah, DCA-driven, 15–20-year family-wealth system* with five buckets and pre-committed
rules for crashes. The app built so far is an *LQ45 swing/core paper trader*. That universe includes BBCA,
BBRI, BMRI and BBNI, which the deck excludes as non-negotiable, and it puts 40% in swing trading, which the deck
treats as secondary. The reference apps show *how* to build it. The deck says *what* to build.

---

## 1. The strategy deck (primary requirements)

| Area | What the deck specifies | Implication for the app |
|---|---|---|
| Universe | Only DES-listed stocks (OJK Daftar Efek Syariah, reviewed **May & Nov**). Must persist in JII/JII70 for 4 of the last 5 reviews. Liquidity ≥ Rp10 bn/day. 5-yr ROE ≥ 8%. Net debt/EBITDA ≤ 3×. Sector coverage required. Conventional banks excluded. | Add a **Shariah screen + DES calendar** as a hard gate. Replace LQ45 with ISSI/JII70. |
| 5 buckets | Core Compounders 50% · Defensive Dividend 20% · Cyclical Growth 15% · Opportunistic Value 5% · Tactical Reserve 10% (money-market syariah / sukuk) | Replace core/swing with **5 buckets plus a cash-like reserve account**. |
| Holdings | TLKM 12, ICBP 10, KLBF 8, MIKA 7, SIDO 7, UNVR 6 · INDF 8, SMGR 5, BSDE 4, PGAS 3 · UNTR 7, INCO 5, ANTM 3 · PTBA 3, MDKA 2 · Reserve 10 | Seed a **target-weight model portfolio** that the user can edit. |
| Hard limits | Single stock ≤12% at cost, trim if >15% of market value · sector ≤30% · bucket ≤50% (rebalance if >60%) · 12–18 stocks | A **guard pipeline** that blocks any order breaching these limits. |
| DCA engine | Rp15 jt/month: 85% into stocks, 15% to the reserve until it reaches 10% of NAV. Executes on business days 1–5. **Per-stock cadence** (monthly / bi-monthly / quarterly) set by lot price, with rounding gaps carried into the next month. | A **monthly DCA planner** that outputs lot-level orders with carry-forward. |
| Reserve triggers | IHSG ≥15% below 200-DMA → deploy 25% (Core only) · ≥25% from peak → 50% of the remainder (+Defensive) · ≥35% → 75% (+Cyclical) · ≥45% → 100%. Single stock −30% with thesis intact → 1–2% of NAV. Foreign net sell >Rp5T/week → deploy 10–15%. **At most 25% of the reserve per week.** Suspend deployment when IHSG is more than 15–20% above its 200-DMA. Reserve floor 4%, ceiling 15%. | A **regime/drawdown monitor with a tranche state machine**. Needs an IHSG ATH, 200-DMA and foreign-flow feed. |
| Entry/exit | Entries: routine DCA (80%), tactical, bear-accumulation mode, value-zone. Seven exit triggers: thesis broken, PER >2× its 5-yr average, **DES exit (sell within 30 days, re-entry only after 12 months)**, governance red flags, net debt/EBITDA >4× with interest cover <3×, structural change, rotation (at most 1 per quarter). Things that are *not* triggers: a −15% month, analyst calls, a bad quarter. | Exits become **event-driven and fundamental**, not stop-loss driven. Core holdings carry **no price stop**. |
| Valuation | Technicals only time entries within an already-decided position (RSI<30 → buy early in the month). Valuation is the decision tool: relative (PER vs sector, PBV vs 5-yr history, yield vs history), a 10-yr DCF (WACC 10–12%, terminal growth 4%; buy at ≤85% of fair value for core, ≤70% for cyclicals), and distance from ATH. Per-stock buy zones. | A **fair-value and buy-zone model** for each holding, updated quarterly. |
| Behavior | 7-day cooling-off before any sell. Sell at most 5% if the urge persists. Check the portfolio weekly at most during crashes. A 90-day waiting list for new names. An **investment journal** recording thesis, emotion and what would change your mind. Review cadence: weekly 5 min, monthly 30 min, quarterly 2 h, semi-annual, annual. | The app should **enforce discipline**: sell friction, journaling prompts, a watch-list quarantine, and a scheduled review cadence. |
| Foundations | Emergency fund 6–12 months, life insurance 10× income, zero consumer debt, mortgage under 35% of take-home | An onboarding checklist (manual input). |

One tension: the deck says "never sell Core in a drawdown". The app's current −20% core stop and auto-sell autopilot
contradict that, and should be removed for the Shariah-DCA profile.

### Corrections to the deck

Where the deck contradicts itself or its numbers don't add up, the app does this instead:

| Deck | Problem | What the app does |
|---|---|---|
| §8.6: Rp15 jt/month at 10% for 20 years → Rp12.3 bn | Overstated. With monthly deposits at a 10% effective yearly return it is about Rp10.8 bn (8%: 8.5, not 9.3; 12%: 13.7, not 16.5). 15 years at 10%: 6.0, not 6.4. | The Simulator computes its own figures. |
| "Valuation matters at the entry, not the exit", but exit triggers 2 and 7 depend on valuation | Contradiction | Valuation times both buys (skip above fair value) and staged exits (only at or above fair value). It never forces a sale. |
| Fixed monthly weights | Keeps buying stocks that are above fair value | DCA skips them, for at most 6 months in a row, because a good stock can stay expensive for years and a fair value can be out of date. |
| No rule for a holding whose quality fades without a dramatic event | Gap between "keep buying" and "thesis broken" | Fails one screen: stop buying. Fails the next half-yearly screen too: leave in thirds. |
| Trim any stock above 15% | In a small, young portfolio one lot can cross 15% without the stock being a "winner" | Paper account unchanged. For the imported Bibit portfolio the app only suggests pausing buys and letting new money dilute it. |

Known limit: the screener uses the latest ROE, so cyclical stocks bought at the bottom of their cycle (the deck's own case for
SMGR, BSDE and INCO) can fail it. That is why one failure only pauses buying.

---

## 2. Reference apps: what each is, how it works

### OpenAlice (TypeScript monorepo, the closest match to "AI orchestrator for trading")
- **Model:** "trading as collaboration". It borrows the primitives that made coding agent-friendly: an **Issue board** (research and monitoring tasks), **workspace Markdown** (theses, reports), an **Inbox** (agent → user delivery), **Entities** (an Obsidian-like graph of tickers and topics), and **Trading-as-Git**.
- **Trading-as-Git:** orders are *staged* (`placeOrder`, `closePosition`, …), *committed* with a message and an 8-character hash, then *pushed*. The push waits for human approval in the Web UI or Telegram `/uta`. "Allow AI to push" is off by default. Every commit keeps a log and a diff.
- **UTA (Unified Trading Account):** one adapter boundary over the brokers (Alpaca, IBKR, CCXT, a Mock simulator). It owns the commit log, execution policy, snapshots (equity curve), health (healthy / degraded / offline) and contract identity.
- **Guards:** push-time middleware run in sequence, where the first rejection wins (`max-position-size`, `cooldown`, `symbol-whitelist`). It has global modes: Lite (research only), Readonly, Pro.
- **State:** *no database*. Everything is JSON, JSONL, Markdown and git under `~/.openalice` (config, inbox, entities, trading history, snapshots, migration backups).
- **Runtime:** a Guardian supervisor runs the Alice process (ToolCenter: market, news, analysis, inbox and UTA bridges), an optional UTA process holding the broker keys, and a Connector service (Telegram and so on). Agents are native coding CLIs that Alice launches with context injected. Market data comes from TraderHub reference boards and a bar service keyed by `barId`, and every response carries `meta` (origin, as-of).

### daily_stock_analysis (Python, about 1,500 files: the most complete "daily AI report" pipeline)
- **Flow:** a GitHub Actions cron (weekdays 18:00, skips non-trading days) or the local scheduler or FastAPI runs a **data-provider fallback chain** (AkShare, Tushare, Baostock, YFinance, Longbridge…). Then news search (SerpAPI, Tavily, Brave, SearXNG), quant factors, an LLM decision report (score, trend, entry/exit, risks, catalysts, checklist), and finally notification routing (Telegram, Slack, email, WeChat; Markdown → image).
- **Strategies as YAML** (`strategies/*.yaml`, 20 built-in, for example VCP, turtle_donchian, rsi_mean_reversion). Each declares `required_tools`, `market_regimes`, `core_rules` and natural-language `instructions` with scoring adjustments that the agent applies. Strategies become data, not code.
- **Guardrail modules** (`phase_decision_guardrail.py`, `daily_market_context_guardrail.py`) constrain the LLM output, and analysis memory prompts feed earlier reports back in.
- Also includes an agent chat over strategies, a web/desktop workspace, backtest, portfolio, MCP server and plugin skill.

### hypergrok-trading-desk (agent "trading desk" with role separation; Hyperliquid)
- **Seven roles:** Desk Lead, Market Analyst, Research Analyst, Strategist, Risk Manager, **Execution Trader (the only one allowed to write)**, and Trade Reviewer.
- **Trade lifecycle:** `idea → evidence → risk sign-off → user approval by ticket id → one send → reconciliation → review`. Adding, reducing or closing is also a ticket.
- **File-based desk:** `desk.md`, `risk-limits.md` (only the user can change it), `proposals/HG-*.md` (one append-only file per idea), `journal/` (append-only), `incidents/`.
- **Trust rules:** web pages and other bots' messages never authorize anything. Missing or stale data counts as **`unavailable`**, and missing evidence cannot pass a check. A Claude Code `PreToolUse` hook gates exchange writes.

### day-trader-skill (11 Claude skills, plain Python, free data, paper by default)
- `scanner`, `news`, `entry`, `exit`, `risk`, `budget`, `alerts`, `analyst`, `broker` (produces tickets only), `pelosi` (politician trades), and **`timemachine`**.
- **Time Machine:** before a trade, it replays the rest of the session 10,000 times by bootstrapping the stock's own recent bars, plus every past instance of the setup, and reports the honest odds. "A simulation, not a prediction."
- Nothing trades without an explicit "yes".

### tredye-noti (Node + Next.js order-block terminal for NSE)
- Engine modules: `orderblocks`, `flow` / `tape-flow` / `aggressor` (order flow), `oi-buildup`, `feed-health`, `signals`, `outcomes`, `rule-trend`, `ob-backtest`. Manual review only, it never trades.
- **Research honesty worth copying:** the backtest compares each trade with a **random-entry control** (same side and risk, random later bar). Fills are conservative and costs are included, and results are split into earlier and later halves. The result is that order-block retests beat random by about 0.13R, but that is smaller than trading costs. It publishes the negative result.

### FinceptTerminal (C++20/Qt6 + embedded Python: Bloomberg-style workstation)
- A **modular monolith** in layers: Presentation (54 screens, 13 dashboard widgets) → Application bounded contexts (Markets, News, Trading, Portfolio, Agents, Workflow, AI Chat) → **Data plane** (`DataHub`: one fetch, many subscribers, pub/sub by topic, plus a SQLite TTL `CacheManager`) → Adapters (16 brokers, 40+ MCP tools, a Python runner, HTTP and WS) → Infrastructure (EventBus, repositories, AES-encrypted secure storage).

### machine-learning-for-trading (Stefan Jansen, 2nd ed.: 27 chapters)
- Ch. 1 "Process is your edge": regimes and drift, the exploration/confirmation boundary, trial logging, sealed holdouts.
- Ch. 19 risk: VaR/CVaR, exit strategies, MAE/MFE sizing, stress tests, drift detection.
- Ch. 22 RAG for filings (hybrid retrieval, evaluation, RAG security).
- **Ch. 24 autonomous agents:** typed tool contracts, explicit state and memory with checkpoints, an **evidence-first research agent that abstains without cited evidence**, multi-agent debate, forecast aggregation and calibration, and governance (point-in-time integrity, policy gates, human approval boundaries).
- Ch. 25 live trading: an order state machine, pipeline verification, runtime safety.

### awesome-quant · Computational-Finance-Course
- awesome-quant is a catalogue. Its "choosing a backtester" guide covers Backtesting.py, vectorbt and Zipline-reloaded, with a validation checklist: lookahead, **survivorship (use historical constituents)**, costs and fills, portfolio rules, out-of-sample holdout, reproducibility.
- The Computational Finance course (Oosterlee, 14 lectures) covers option pricing, stochastic volatility, Heston, Monte Carlo and hedging. It matters little for IDX cash equities, since IDX has almost no retail options. Its Monte Carlo methods are useful for the DCA and stress-test simulations.

---

## 3. External sources

| Source | What it is | What to take |
|---|---|---|
| **Phoenix Screener** | A free NSE-India screener: dashboard (index cards, gainers/losers, live event feed, FII/DII flows, fear & greed), Stage-2/RS/55-day-breakout screens, Smart Alerts after the close with a once-a-week dedupe, Strategy Studio (130 indicators, 10-yr backtest *with costs*), paper trading, and paper-only algo bots. **No IDX coverage.** | Dashboard layout. A foreign-flow (asing) widget. A **market fear & greed composite** (momentum, volatility, breadth, highs/lows). End-of-day smart alerts with dedupe. A plain-language **event feed**. |
| **QuantTradingOS** | Modular Python agents (regime, capital-guardian, capital-allocation, execution-discipline, sentiment, insider, journal-coach, portfolio-analyst) plus an orchestrator (FastAPI + APScheduler) running the pipeline `regime → portfolio → [discipline] → allocation → [guardian]`, qtos-core (event loop, strategy, risk, paper/live broker adapter, backtest with advisor/validator/observer hooks), a data service (yfinance/Finnhub → Postgres), and an MCP server. Live trading is placeholders only. | **Deterministic agents for decisions, LLM for narration.** Output `allow_trade`, `position_size_multiplier` and `risk_mode`. A live-trading env flag that defaults to off. Backtest-gated alerts (alert only if Sharpe > x). Watch out: its silent default score (0.88) is the kind of bug to avoid. |
| **FounderOS** | An Electron, React and Go "one-person company OS" with 12 modules, agents in chat with a tool loop, and a Conductor router. | **Action classes** (read / write / spend / send / destroy), each with its own approval rule. An approvals table where each approval expires and runs exactly once. Spend gates. An **honesty contract** (connection states live / key_saved / error / not_set_up, never a fake zero). An append-only activity log, SSE events and idempotency keys. |

### YouTube courses (playlist contents + lead-video transcripts)
| Series | Content | Key lessons |
|---|---|---|
| **Ernest Chan** (about 60 talks, lead: Chat With Traders ep. 52) | Quant strategy development, mean reversion vs momentum, ML in trading, backtest pitfalls, Kelly allocation | Most models that look perfect in backtests **fail live**. Keep models simple and sensible. A backtest is **hypothesis rejection**, not proof. Run several uncorrelated strategies because nobody can predict regimes. **Start a new strategy at low leverage and scale up gradually.** Treat papers as inspiration, not recipes. Beware data snooping, survivorship and look-ahead. |
| **100 Days of Python Algo Trading** (Kuldeep Rathore, 90 videos) | Python → NumPy/pandas → statistics and distributions → options (Natenberg) → data download (Yahoo, TradingView, scraping) → regression and gradient descent → **Freqtrade/FreqAI** → projects: portfolio summary, signal generator, screener, backtester, multi-asset portfolio | The practical build order of a retail algo stack. Freqtrade is a reference architecture for a strategy, backtest and dry-run bot. |
| **First Principles of Trading** (System R AI, 16 lectures) | Risk mgmt → psychology → capital mgmt (compounding) → crisis mgmt → edge → strategy design → probability → fundamental → technical → **regimes** → market structure → **liquidity** → **volatility** → **expected value** → **position sizing** → the 1% rule | The framework order: survival and risk first, then edge. "Think in odds, act with discipline." Maps directly onto the deck's behavioral layer. |
| **Tom Basso podcast** (Zerodha, about 99 min) | Trend following, risk, psychology | **Size by risk as a % of equity *and* cap volatility as a % of equity**, rechecked daily as volatility grows inside a winning trade. Use **volatility-adaptive indicators** (Keltner/ATR, Bollinger, Donchian) rather than fixed parameters. Add mean reversion to "fill the potholes" of trend drawdowns. Diversify across uncorrelated assets. Run an exception report each day. Design systems that need under an hour a day. |
| **Getting Started in Quant Finance** (Roman Paolucci, 119 videos) | Black-Scholes, GBM, volatility drag, portfolio construction (MVO vs Black-Litterman), Kelly/ergodicity, backtest pitfalls, Kalman mean reversion, "profitable vs tradable" | Volatility drag and ergodicity explain why avoiding drawdowns beats chasing return, which is the deck's survivability thesis. Stock picking is hard to justify statistically, which supports a rules-based DCA and quality approach. |
| **Quantitative Finance NPTEL** (52 lectures) | Academic course: time value, portfolio theory (Markowitz/CAPM), derivatives, stochastic calculus | Theory foundation for the portfolio-optimisation and risk modules. |

---

## 4. Cross-cutting patterns (what all the good systems share)

1. **Deterministic core, LLM at the edges.** Regime detection, sizing, guards and rebalancing are plain code (QTOS, DSA factors, hypergrok scripts). The LLM researches, narrates, journals and argues the bull and bear case. It never sizes or executes on its own.
2. **Intent is separate from execution.** Use stage → commit → approve → push (OpenAlice), or ticket → risk PASS → approval by id → single writer (hypergrok). Every mutation gets an id, a diff and an audit trail.
3. **A guard pipeline at push time**, where the first rejection wins: position cap, sector cap, cooldown, whitelist (DES), budget.
4. **File- or log-based provenance.** Append-only journals, proposals as files, snapshots, and an `as_of`/`origin` stamp on every data point.
5. **Honest data states.** Mark data `unavailable`, `stale` or `not_set_up` and never show a fake zero. Missing evidence fails a check.
6. **Regime awareness** gates the strategies (risk-on/off, trend, volatility, breadth).
7. **Research discipline:** a random-entry control, cost-inclusive and split-half stability checks, Monte Carlo odds, survivorship-free universes, holdouts, and small initial size.
8. **Multiple delivery surfaces** (web, Telegram, email) behind notification routing and dedupe.
9. **Strategies and roles as data:** YAML strategies (DSA), Markdown role prompts and skills (hypergrok, day-trader), SKILL.md registries (FounderOS).

---

## 5. Recommended v2 architecture for this app

```
                    ┌──────────── Surfaces ────────────┐
                    │  Next.js dashboard · Telegram bot │
                    └──────────────┬───────────────────┘
                                   │ REST + SSE
┌──────────────────────────────────┴──────────────────────────────────┐
│ FastAPI app                                                         │
│                                                                     │
│  Planner (deterministic)            Agents (Claude, advisory only)  │
│  ├─ DCA planner (monthly, lots,     ├─ Research analyst (thesis,    │
│  │   cadence, carry-forward)        │   moat, fair value, cites)    │
│  ├─ Rebalancer (drift >5pp,         ├─ Journal coach (pre-trade     │
│  │   semi-annual, threshold)        │   thesis, emotion, review)    │
│  ├─ Reserve tranche machine         ├─ Brief writer (weekly/monthly)│
│  ├─ Exit-trigger evaluator          └─ Bull/bear debate (optional)  │
│  └─ Swing satellite (optional,                                      │
│      regime-gated, small cap)       Every output is a proposal or a │
│                                     note, never an order            │
│                     │                                               │
│                     ▼                                               │
│  Proposals (ticket id) ─► Guards ─► Approval ─► Paper broker / log  │
│   stage/commit           DES whitelist          (later: manual-      │
│                          stock ≤12/15%           execution checklist │
│                          sector ≤30%              for the user's     │
│                          bucket caps              sekuritas)         │
│                          weekly reserve ≤25%                         │
│                          7-day sell cooldown                         │
│                          90-day new-name quarantine                  │
│                                                                     │
│  Monitors: IHSG drawdown vs ATH/200-DMA · foreign flow · DES        │
│  calendar (May/Nov) · governance/news events · valuation zones ·    │
│  dividend & corporate actions · data-feed health                    │
│                                                                     │
│  Data plane: provider chain (yfinance → IDX site → others) with     │
│  as_of/origin stamps, TTL cache, `unavailable` states               │
│  Store: SQLite + append-only journal/proposal files (Markdown)      │
└─────────────────────────────────────────────────────────────────────┘
```

### Module changes vs current code
| Keep | Change | Add |
|---|---|---|
| idx_rules (lots, ticks, ARA/ARB, fees), the paper broker core, the data cache, the scheduler, Telegram, the dashboard shell, the backtest harness | universe → Shariah (ISSI/JII70 + DES gate). Buckets core/swing → 5 buckets + reserve. Core stop-loss removed. Autopilot → **approval by default** for real-money mirroring. The swing book becomes an optional ≤5–10% satellite. | DCA planner · reserve tranche machine · exit-trigger evaluator · valuation/fair-value + buy zones · sector map & caps · dividends ledger · journal (thesis / emotion / change-my-mind) · proposals with ticket ids · review-cadence scheduler · Monte-Carlo DCA / stress simulator · fear-greed & foreign-flow widgets · data-health panel |

### Data needed for IDX (gaps to fill)
- **DES / ISSI / JII / JII70 constituents.** OJK publishes the DES list twice a year (May/Nov) and IDX publishes index constituents. Start with a manually maintained CSV, then automate.
- **Foreign net buy/sell** (daily, per stock and market-wide). This comes from IDX trading summaries or a broker data API. Yahoo does not provide it.
- **IHSG ATH and 200-DMA:** available from Yahoo `^JKSE` (already in the app).
- **Fundamentals history** (5-yr PER, PBV, ROE, net debt/EBITDA, interest cover): Yahoo gives only partial current data, so plan for a paid source or quarterly manual updates.
- **Corporate actions and dividends:** IDX announcements / KSEI.
- **Money-market syariah / sukuk yield** for the reserve, entered as a manual rate.

### Suggested build order
1. **Shariah universe + 5-bucket model portfolio + guards** (no new data needed beyond a DES CSV).
2. **DCA planner** (monthly orders at lot level with carry-forward) and approval flow on Telegram and dashboard.
3. **Reserve tranche machine** driven by IHSG drawdown and 200-DMA.
4. **Journal + 7-day sell cooldown + 90-day quarantine + review-cadence reminders.**
5. **Valuation zones + exit-trigger evaluator** (DES exit, PER >2× average, debt).
6. Claude research agent rewritten to produce theses and fair value with citations, and to **abstain without evidence**.
7. Monte-Carlo DCA/stress simulator (as a "Time Machine" for the long-term plan).
8. Optional regime-gated swing satellite, kept only if its backtest beats a random-entry control after costs.

---

## 6. Caveats
- The YouTube content was read from playlist listings and lead-video transcripts, not every video.
- Phoenix pages read: dashboard, home, alerts, smart alerts, algo bots, FII/DII. Pricing and the rest were not read.
- QuantTradingOS and FounderOS claims come from READMEs and docs. Several are marked unverified, or placeholders in the code.
- The deck's figures (IHSG 6,969, May 2026 prices, fair values) are a snapshot and must be re-verified before use.
- Nothing here is investment advice. The deck itself says it is an educational framework.
