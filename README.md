# IDX Agent: Shariah DCA monitor, researcher and paper trader for the Indonesia Stock Exchange

![Plan view: buckets against target, the reserve ladder and holdings](docs/screenshots/plan.png)

The agent runs the **100% Shariah DCA family-wealth plan** from `Strategic_Investment_Deck_Shariah_IDX_Mei2026`
as a paper portfolio:
- only stocks on the Daftar Efek Syariah (DES), split into 5 buckets;
- a monthly DCA contribution;
- a tactical reserve that is spent in stages during bear markets;
- hard limits, a 7-day cooling-off before any sell, and a journal.

Everything it wants to trade becomes a **proposal** that you approve from the web dashboard or Telegram.
**No real orders are ever placed.**

The original LQ45 core and swing trader is still available as the `legacy` profile. Switch between the two with the
profile selector in the dashboard header, `/profile shariah|legacy` in Telegram, or `STRATEGY_PROFILE` in `.env`.
A choice made in the dashboard or Telegram is saved and wins over `.env` after a restart. Both profiles share one paper account.

**Non-Shariah stocks are view and research only in Shariah mode.**
- You can open any ticker's chart, fundamentals and news.
- Watchlisted ones appear in the Market tab tagged *non-Shariah*.
- Claude can run a **neutral analysis** of any stock: the Research tab "Neutral" toggle, the **Neutral analysis** button on a stock page, or `/analyze BBCA` in Telegram. It judges the stock on its merits, states its Shariah status as a fact, and cannot propose trades.
- Only buying is blocked.
`docs/RESEARCH.md` explains the design and the reference apps it borrows from.

```
backend/          Python: data, plan, guards, proposals, DCA, reserve, paper broker, Claude agent, scheduler, Telegram, FastAPI
backend/plan/     editable CSVs: shariah_universe.csv (DES list). The plan itself is data/plan.json, rebuilt by every screen
dashboard/        Next.js terminal UI (proxies /api to the backend)
docs/RESEARCH.md  research on the reference apps, courses and the strategy deck
reff-app/         reference projects (not used at runtime)
```

## A tour of the dashboard

Real screenshots of a paper account, taken on 31 December 2026 (prices are Yahoo's, ~15 minutes late).
New to the app? Open **Guide / Panduan** in the sidebar for step-by-step help in English or Bahasa Indonesia.

**Stock page.** Chart with SMA 20/50/200, Shariah status, the valuation panel (fair value, buy-below price, zone),
technicals, fundamentals and news. Paper buy and sell sit at the top; a sell without an exit trigger is capped at 5% (min 1 lot).

![TLKM stock page with chart, valuation, technicals and news](docs/screenshots/stock.png)

**Home.** Opens first: what needs doing now, what is only worth knowing, and five cards that follow the process from
screener to simulation. On the first visit in a browser a short wizard (English / Indonesian) explains the tool, replays
the last screen stage by stage up to the plan it produced, then imports your Bibit history if you have one and compares the two.

**Proposals.** Everything the DCA, the reserve, the exit checks, rights issues and Claude want to trade waits here for
your approval. The guards run again when you approve.

![Proposals: rights-issue form, pending approvals and history](docs/screenshots/proposals.png)

**Screener.** Every stock (non-Shariah ones only if you allow them) filtered for liquidity, size, ROE, cash flow and debt, then scored; the best 12 become the plan.
"Watch" starts the 90-day watchlist wait; nothing is bought.

![Shariah screener: 42 of 121 liquid DES stocks pass](docs/screenshots/screener.png)

**Simulator.** A Monte Carlo of your monthly DCA (P10 / P50 / P90) and a backtest of the model portfolio on real prices
against IHSG. In this app's number format "M" means *miliar* (billion rupiah).

![Simulator: 20-year fan chart and 10-year backtest against IHSG](docs/screenshots/simulator.png)

**Market.** IHSG, advancers and decliners, and a heatmap of the Shariah universe plus your watchlist.

![Market heatmap of the Shariah universe](docs/screenshots/market.png)

**Guide / Panduan.** Step-by-step help for each screen, switchable between English and Bahasa Indonesia.

![The Guide in Bahasa Indonesia](docs/screenshots/guide-id.png)

## Quick start

```bash
cd backend && cp .env.example .env && uv sync
uv run idx-agent serve      # API on :8000 + scheduler + Telegram bot
cd ../dashboard && npm install && npm run dev   # http://localhost:3000
```

Run `idx-agent` commands from `backend/` (or use `uv run --directory backend idx-agent …` from the repo root).

**About you.** The introduction asks when you need the money, about an emergency fund and debt (warnings only), how much you invest, how you would react to a 30% fall, whether stocks must be Shariah-compliant, and sectors to avoid. Stocks are then left out of the plan (never rescored) when one lot costs more than a quarter of the monthly amount, when you avoid the sector, or, if you would sell after a fall, when net debt/EBITDA is above 1.5×; that answer also limits commodity stocks to 1. The stricter Shariah option leaves out non-banks whose total debt is above 30% of market value (the AAOIFI limit; an estimate, since Yahoo doesn't separate Shariah financing). With "non-Shariah is fine" the plan may also use the ~245 IDX stocks outside the DES (list from Yahoo) that were screened, with their own scoring weights: 15/15/70 instead of 25/25/50 (moat/health/valuation). Without that answer only DES stocks can be bought; switching back proposes selling the others. One app has one plan, so the answers apply to everyone using it.

**Simulation money.** Settings → Simulation money sets the starting balance and the monthly amount (they override `STARTING_CASH` and `MONTHLY_CONTRIBUTION` in `.env`). Once the account is in use, a new starting balance waits for the next reset.

**Keys and Telegram from the dashboard.** Open **Settings** in the sidebar:
- **AI:** pick a provider, paste your Anthropic or OpenRouter key, then click **Test AI**.
- **Telegram:** paste the bot token from @BotFather, then click **Connect my Telegram** and press Start in the chat that opens.
  The bot restarts by itself, and the one-time pairing code (valid 10 minutes) makes your chat the only one that can control it.

Keys are written to `backend/.env` (chmod 600) and shown again only as `…last4`.
The settings API only accepts requests from this machine and from the dashboard origin.

First run: open **Plan → Run DCA**. It deposits this month's contribution and proposes lot-level buys.
Approve the batch under **Proposals** (or `/approveall DCA-2026-12` in Telegram, or `uv run idx-agent approve DCA-2026-12`).

`backend/plan/shariah_universe.csv` was checked on 2026-12-30 against the official lists:
- OJK **DES Periode II 2026** (KEP-31/PM.01/2026, effective 1 Dec 2026, 639 stocks)
- IDX **JII70** for 1 Dec 2026 – 31 May 2027 (Peng-00230/BEI.POP/11-2026)

It has 80 rows: the model portfolio, all of JII70, and 5 former seed names marked `des=0` because they are **not** on the DES
(ASII, TOWR, MEDC, BRPT, PWON). The full DES code list is in `backend/plan/des_codes.txt`. Add a row to make another DES stock tradeable.
**The list now updates itself.** Every Monday at 07:00 WIB a plain script (no AI), `idx_agent/des_sync.py`:
1. reads OJK's DES page and finds the newest decree;
2. downloads that decree's Excel attachment;
3. updates `des`, name, sector and review date for every row.

A stock that leaves the DES is blocked for buys immediately, and if you hold it you get a DES_EXIT sell proposal to approve.
You get a Telegram/dashboard alert only when something changes or the check fails.
Safety rails:
- nothing is written if the file looks wrong (fewer than 300 stocks, or no decree number);
- an older decree never replaces a newer one;
- if more than 25% of your rows would drop out at once, nothing is applied and you get an alert (`des-sync --force` overrides);
- the old CSV is backed up to `plan/backups/`.

Run it any time with `uv run idx-agent des-sync [--dry-run]`, `/dessync` in Telegram, or **Sync DES now** on the Plan page.
New DES stocks are not added as rows automatically; your universe stays yours to curate.
The `jii70` column is still manual: idx.co.id blocks scripted downloads, so update it from IDX's index evaluation each May/November.

CLI: `uv run idx-agent plan | dca | reserve | checks | review | proposals | approve <P-0001|BATCH> | brief | portfolio | research TLKM | reset | telegram-setup | llm-check | des-sync`

### Keep it running (macOS)

`deploy/macos/install.sh` registers the backend and the dashboard as launchd login services: they start when
you log in and restart if they crash. Logs go to `backend/data/logs/`; `deploy/macos/uninstall.sh` removes them.
Stop any `idx-agent serve` / `npm run dev` you started by hand first (same ports). The backend runs under
`caffeinate -s`, so the Mac doesn't sleep while plugged in (the display still does). On battery it sleeps as usual
and nothing runs then; for true 24/7, run the same commands on an always-on machine (a small VPS or a mini PC).

### Run it on a Raspberry Pi (24/7)

A Raspberry Pi 4 or 5 (4 GB or more) with **64-bit** Raspberry Pi OS can run both parts around the clock.
`deploy/raspi/install.sh` sets them up as systemd services that start at boot and restart if they crash.

1. **Install the tools** (once), on the Pi:
   ```bash
   sudo apt update && sudo apt install -y git curl
   curl -LsSf https://astral.sh/uv/install.sh | sh          # uv (it installs Python 3.13 itself)
   curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - && sudo apt install -y nodejs   # Node 22
   exec $SHELL -l                                             # reload PATH so `uv` is found
   ```
2. **Get the code:**
   ```bash
   git clone https://github.com/ardhimaarik/idx-agent.git && cd idx-agent
   ```
3. **Add your settings.** Either copy your Mac's file across, from the Mac:
   `scp backend/.env pi@raspberrypi.local:idx-agent/backend/.env` (use your Pi's user and address),
   or start from the example (`cp backend/.env.example backend/.env`) and fill in the keys later in Settings.
4. **Stop the Mac's backend first** (`deploy/macos/uninstall.sh`, or quit `idx-agent serve`). A Telegram bot
   can only be connected to one running backend; if both run with the same token, they fight over the messages.
   (Or create a second bot for the Pi.)
5. **Install the services**, on the Pi:
   ```bash
   ./deploy/raspi/install.sh
   ```
   The first run takes several minutes (Python packages, then the dashboard build). It asks for your
   password once, to write the services.
6. **Open the dashboard** from any device on your home network: `http://raspberrypi.local:3000`
   (or the Pi's IP address). Check the health panel on the Plan page and "Telegram on" in the sidebar.

| Task | Command (on the Pi) |
|---|---|
| Status | `systemctl status idx-agent-backend idx-agent-dashboard` |
| Live logs | `journalctl -u idx-agent-backend -f` |
| Restart (e.g. after editing `.env`) | `sudo systemctl restart idx-agent-backend` |
| Update to the latest code | `git pull && ./deploy/raspi/install.sh` |
| Remove the services | `./deploy/raspi/uninstall.sh` (keeps your data and `.env`) |

The Pi starts with its own empty paper account (`backend/data/` is not in git). The dashboard has **no login**:
anyone on your network who can open it can place paper trades and change settings (keys are shown masked).
Keep it on your home network; don't forward port 3000 on your router. For access from outside, use a VPN such
as Tailscale. The scheduler uses Jakarta time whatever the Pi's own clock zone is.

## How the plan works

| Piece | Behaviour |
|---|---|
| **Universe** | `plan/shariah_universe.csv`: only rows with `des=1` can be bought. A built-in blocklist always excludes conventional banks (BBCA, BBRI, BMRI, BBNI…), tobacco, alcohol and conventional finance. |
| **Buckets** | Reserve 10%; the plan's stocks share the other 90% equally. Each stock is grouped as cyclical (by sector), core (4-year average ROE ≥ 15%) or defensive. There is no fixed stock list: see **Screener**. |
| **Monthly DCA** | Runs in business days 1–5 of each month.<br>1. Deposits `MONTHLY_CONTRIBUTION` (Rp15 jt).<br>2. Adds 15% to the reserve until the reserve is 10% of NAV. If the reserve falls below 4%, it is topped up straight to target.<br>3. Buys the **most underweight** holdings in whole lots. Between holdings about equally underweight (within 5% of target), one in its valuation buy zone goes first.<br>Skipped: stocks above fair value (for at most 6 months in a row, then bought again).<br>Expensive lots (e.g. UNTR) are bought every few months once the gap is big enough. Leftover cash carries forward, and drift is corrected with new money rather than by selling. |
| **Tactical reserve** | Held separately from cash and earns `RESERVE_YIELD_PCT`. In a bear market it is spent in stages, as a cumulative share of the reserve at the start of the downturn:<br>• L1, IHSG ≥15% below its 200-day average: 25%, Core only<br>• L2, ≥25% below its all-time high: 50%, adds Defensive<br>• L3, ≥35% below: 75%, adds Cyclical<br>• L4, ≥45% below: 100%, all buckets<br>At most 25% of the reserve is spent per week, and nothing is spent while IHSG is more than 20% above its 200-day average. The episode ends when IHSG closes back above its 200-day average. |
| **Guards** | Every order goes through these checks, from any source (manual, Telegram, planner, Claude). The first failing check rejects the order.<br>• DES whitelist<br>• no re-entry for 12 months after a DES exit<br>• 90-day watchlist wait before buying a name outside the plan<br>• at most 18 holdings (plan stocks are exempt; the plan has its own limit of 12)<br>• a stock ≤12% of equity at cost, ≤15% at market value<br>• a sector ≤30%, a bucket ≤60%<br>• 7-day sell cooling-off |
| **Cooling-off** | A sell is refused until you have written a sell intent (`/sellintent TLKM reason`, or the Journal tab) at least 7 days earlier. Mechanical exits (DES exit, trims above 15%) skip the wait. |
| **Selling rules** | Every sell names an exit trigger, or none:<br>• **No trigger** = an urge sell: at most **5% of the position (at least 1 lot), never all of it**: under 20 lots that means 1 lot, and a single remaining lot can't be urge-sold.<br>• **Fundamental triggers** (THESIS_BROKEN, OVERVALUATION, GOVERNANCE, DEBT, STRUCTURAL, ROTATION) may sell any amount, after the cooling-off.<br>• **ROTATION**: at most **one holding per calendar quarter**.<br>Pick the trigger in the Sell control on a stock page, or `/sell TLKM 5 THESIS_BROKEN` in Telegram. |
| **Exit checks** | Run daily.<br>• A holding no longer eligible (you set `des=0` after a DES review) → **DES_EXIT** sell proposal (sell within 30 days).<br>• A stock above 15% of NAV → trim proposal back to 12%.<br>• A bucket above 60% or a sector above 30% → alert.<br>• **OVERVALUATION** (PER > 2× its 5-year average) or **DEBT** (net debt/EBITDA > 4× with interest cover < 3×) firing → alert once; you decide whether to sell.<br>• An eligible holding, model or watchlist stock at or below its buy-zone price → 🟢 alert (at most once per 30 days per stock). Alerts only.<br>There are no price stop-losses on long-term holdings. |
| **Screener exits** | A holding that fails the latest screen, or was replaced in the plan by a stock scoring 15+ points more, gets no new buys. If that still holds 150+ days later (the next half-yearly screen) and trades at or above fair value, the app journals a sell intent, waits the 7-day cooling-off, then proposes selling a third of the position: at most one tranche a month and one stock per quarter (trigger ROTATION). Below fair value nothing is sold; after a year you get a review alert. A later screen that no longer agrees clears it. |
| **Bibit import** | Bibit tab: upload Bibit "Transaction History" PDFs. A plain parser (no LLM) reads only the stock sections and checks them against the statement's own totals. Shows real holdings, realized/unrealized profit, dividends, the same money in IHSG, and each stock's status under the rules above. Name, SID and the PDF are not stored. Read-only. |
| **Valuation** | Each stock page shows a fair value and buy zone from Yahoo statements. Fair value is the **lower** of two methods:<br>• DCF: 10 years, WACC 11%, terminal growth 4%, base = average free cash flow of 3 years, growth = EPS growth clamped to 0–10%, counting only the owners' share of profit (minority holders excluded, e.g. Singtel's 35% of Telkomsel).<br>• PER: median past PER × EPS; cyclical/value stocks use average EPS across the years; no PER value when the median PER is above 40× (earnings near zero).<br>Banks use PER only. Buy zone: ≤85% of fair value for core/defensive, ≤70% for cyclical/value. Calibrated on 2026-12-31: median gap to analyst targets fell from 38% to 19%. Yahoo has only ~4–5 years of statements for IDX stocks. USD reporters (INCO, MDKA, PGAS, ADRO, …) are converted at today's rate. |
| **Dividends and splits** | Checked in the daily close job: dividends are credited to cash on the shares you held on the ex-date (no withholding tax: reinvested dividends are tax-exempt for Indonesian individuals); splits multiply shares and keep total cost. Each event is applied once and journaled. |
| **Rights issues** | Yahoo doesn't report HMETD for IDX, so enter them on the Proposals tab (ticker, ratio, exercise price). The app creates a RIGHTS proposal for the whole-lot part of your entitlement; approving buys those shares at the exercise price (plan guards apply, no trading fee). Reject it or let it expire to let the rights lapse; selling rights isn't simulated. |
| **Screener** | Screener tab: every IDX stock is screened, but only DES stocks are shown and used unless you allow others → liquid (≥ Rp5 bn/day traded) → market cap ≥ Rp5 T, ROE ≥ 10% (4-year average and latest combined 70:30), a fair value, and for non-banks free cash flow positive in 3 of 4 years and net debt/EBITDA ≤ 3×. **Ranking 1** scores all passing stocks out of 100: moat 25 (ROE, margin, stability, growth), financial health 25 (debt, cash conversion, interest cover, liquidity; not for banks), valuation 50 (price vs fair value 25, dividend 25). **Ranking 2** = 90% of that + 10 points for stocks you own in Bibit. Weights and limits can be changed under the table; how they were tested, and what they can't do, is in [docs/RESEARCH.md](docs/RESEARCH.md) section 6. The best 12 form the **plan**: at most 2 per sector and 3 commodity stocks, no new stock above fair value. A plan stock stays until it fails, scores under 45, or an outsider scores 15+ points more. If fewer than 12 stocks pass, the old plan is kept (likely missing data). Runs automatically on the first Monday of June and December (after the DES update) and on demand (a few minutes). "Watch" puts a stock outside the plan on the 90-day watchlist. |
| **Research refresh** | Every Saturday 10:00 the app refreshes research on up to 3 holdings whose report is stale: none yet, newer quarterly results, a price move of ≥15% since the report, or older than 180 days. Without an AI key it only lists them. |
| **Signals** | Home and the wizard show one signal per stock from your rules: strong buy, buy, wait (above fair value), enough (at target), hold, stop buying, sell in stages. Compared with your Bibit portfolio if imported, otherwise the paper account. In our test buy signals meant fewer big losses, not a proven higher average return; the sell rule had too few cases to test. Information only: nothing is traded. |
| **Performance** | The real record, from the first DCA on: your plan against a "shadow IHSG" that buys with the same money on the same days (total and, after 12 months, yearly return; chart from the daily close snapshots), and a buy-zone scorecard: return of buys made in the valuation "buy" zone against "fair" and "above fair" (the zone is saved on each order when it fills). IHSG is a price index, so the shadow excludes dividends. |
| **Guide** | "Guide / Panduan" in the sidebar: step-by-step help for every screen (what it is, how to use it), switchable between English and Bahasa Indonesia. The language choice is remembered in the browser. |
| **Swing budget** | When `SWING_ALLOCATION_PCT` > 0, every long-term target (stocks and reserve) is scaled by (1 − swing %), so that share of NAV stays as cash for swing trades instead of being spent by the DCA. E.g. at 10%: TLKM 12% → 10.8%, reserve 10% → 9%, swing 10%. At 0 the plan is unchanged. |
| **Intraday practice** | Off by default (`INTRADAY_ALLOCATION_PCT=0`). When on, every 15 minutes in market hours it trades an opening-range breakout on 15-minute bars: buy when a bar closes above the 09:00–09:30 high (until 14:30), stop at that range's low, target 2× the risk, flat by 15:45. Long only, own budget, swing risk sizing; DES stocks only in the Shariah profile. Yahoo's bars are ~15 minutes late, so this is practice only. Backtest of the last ~60 days on the Simulator tab: on 2026-12-31 it **lost** on average (−0.74% per trade after fees, 31% winners). |
| **Research history** | Every deep report also saves a structured summary (verdict, fair-value range, buy-below, firing triggers, confidence, one-line thesis, price at the time). The stock page lists past reports and how the price moved since. |
| **Backtest** | Simulator tab → "Backtest on real prices": replays the monthly DCA on the last 3/5/10 years of real prices for today's model portfolio (whole lots, fees, dividends to cash, reserve at its yield), against the same money put into IHSG. Not simulated: the bear-market reserve ladder and DES changes over time. Today's picks are used for the whole period, so it flatters the plan. |
| **Research scorecard** | Research tab: for each deep report, the stock's return vs IHSG after 3, 6 and 12 months. A BUY is right if it beat IHSG, SELL/AVOID if it lagged (HOLD isn't scored); also whether the price moved toward the report's fair value. Price returns only. |
| **Simulator** | Simulator tab: 2,000 Monte Carlo runs of your DCA over 1–40 years, drawing random IHSG monthly returns since 2005 plus a dividend yield. Shows P10/P50/P90 against money put in, nominal or after inflation. IHSG stands in for the whole portfolio, so it is an illustration, not a forecast. |
| **Proposals** | Each one gets a ticket (`P-0001`) and is grouped into a batch (`DCA-2026-12`, `RESERVE-L2-…`, `DES-…`, `TRIM-…`). Pending proposals expire after 7 days, except DES exits. `AUTOPILOT=true` approves them automatically (paper only). |
| **Journal** | Theses, sell intents, reviews and notes, with "how I feel" and "what would change my mind". Every fill is also journaled automatically. |

### What runs automatically (WIB)

| When | Job |
|---|---|
| Mon–Fri 08:30 | Daily brief, plus Claude's pre-market brief if an API key is set |
| Mon–Fri 16:20 | Exit checks → reserve check → monthly DCA (if in the window) → dividends/splits → equity snapshot → brief |
| Mon–Fri 17:00 | News brief in Indonesian: world, Indonesia, markets, sectors, every stock that passed the screen or that you hold or watch, and your steps for the next trading day. Numbers and steps are computed; AI only summarises the news. Telegram gets a one-screen version (your holdings and plan first); `/newsfull` or AI research shows it all. Also on demand with `/news` |
| Monday 07:00 | DES sync from OJK (alerts only on change or failure) |
| Monday 07:30 | Weekly 5-minute review |
| Saturday 10:00 | Research refresh (up to 3 stale holdings) |
| First Monday of Jun/Dec 08:00 | Shariah screener |
| Jan/Apr/Jul/Oct 7 | Quarterly review reminder |
| Jan/Jul 10 | Semi-annual rebalance reminder |
| May/Nov 1 and 28 | DES review month reminder (update the `jii70` column by hand) |

Exchange holidays are skipped: the close jobs don't run on days with no IHSG bar.

## IDX rules the paper broker enforces

- 1 lot = 100 shares
- Tick sizes by price band: 1 / 2 / 5 / 10 / 25
- Auto-rejection: ARA tiered 35% / 25% / 20%; ARB 7% (reported to apply until 30 June 2027), set by `ARB_PCT`
- Fees: buy 0.15%, sell 0.25%; fills use the latest close, about 15 minutes delayed

## AI research agent

Set **one** key on the dashboard **Settings** page (or in `backend/.env`), then click **Test AI** or run `uv run idx-agent llm-check` (one tiny request) to confirm it works:

| Provider | Keys | Notes |
|---|---|---|
| Anthropic | `ANTHROPIC_API_KEY` (+ `CLAUDE_MODEL`, default `claude-opus-5-5`) | Full feature set, including server-side fallback |
| OpenRouter | `OPENROUTER_API_KEY` (+ `OPENROUTER_MODEL`, default `anthropic/claude-opus-5.5`) | Uses OpenRouter's Anthropic-compatible endpoint. Claude models keep thinking and web search; other models (e.g. `openai/…`, `google/…`) run with the local tools only |
| Gateway | `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Any other Anthropic-Messages-compatible endpoint (LiteLLM, a company gateway) |

`LLM_PROVIDER=auto` uses the first key it finds (Anthropic, then OpenRouter, then gateway). Set it to `anthropic`, `openrouter` or `gateway` to force one.
The dashboard header shows which provider and model are active.

The agent works from a Shariah-plan prompt.
- **Tools:** technicals, fundamentals, Google News, portfolio, plan status, and web search.
- **Report:** covers Shariah status, quality and moat, a fair-value range, the bull and bear case, and which exit triggers are firing. It must cite its sources and say "insufficient evidence" rather than guess.
- **Trades:** it can only create proposals with `propose_order`, and a SELL must name an exit trigger.
- **Spend cap:** `AGENT_DAILY_RESEARCH_LIMIT` (5 per day).

## Telegram

Easiest: dashboard **Settings → Telegram bot** (paste the token, then click **Connect my Telegram**). Or from the terminal:
1. In Telegram, open @BotFather → `/newbot`, and put the token it gives you in `backend/.env` as `TELEGRAM_BOT_TOKEN`.
2. With the app stopped, run `uv run idx-agent telegram-setup`. It checks the token, asks you to send the bot a message,
   saves your chat id to `TELEGRAM_CHAT_ID`, and sends a test message.
3. Start the app (`uv run idx-agent serve`) and send `/help`. Only that chat can control the bot.

Commands:
- **Plan:** `/plan /proposals /approveall BATCH /dca /reserve /review /dessync`
- **Journal:** `/thesis TLKM … /sellintent TLKM … /journal [TICKER]`
- **Portfolio and research:** `/pf /brief /news /newsfull /research TLKM /analyze BBCA /buy TLKM 5 /sell TLKM [lots] [TRIGGER] /watch ASII /autopilot on|off /profile shariah|legacy`

`/proposals` shows Approve / Reject buttons.

## Limits and caveats

- **The DES list changes twice a year** (end of May and November, plus occasional mid-period updates). The weekly sync handles `des`; check the alert when it fires. If OJK changes its site layout the sync fails safely and alerts you; then update the CSV by hand.
- **Data gaps.** The deck's foreign-flow trigger (>Rp5T net foreign sell per week) and its fundamental exit triggers need data this app doesn't have yet:
  - PER > 2× its 5-year average
  - net debt / EBITDA > 4× with interest cover < 3×
  - governance red flags

  Foreign flow is shown as "unavailable". The others are left to the research agent and to your quarterly review. Valuation buy zones and DCF are not built yet (step 5 in `docs/RESEARCH.md`).
- **Reserve proposals.** When a reserve stage fires, only the cost of the proposed lots moves from reserve to cash. Reject a reserve buy, or let it expire, and its money goes back to the reserve, but that stage stays used, so you aren't asked again daily. If a buy fails (a guard or data problem), the money returns and the stage can retry.
- **Data health.** The Plan page shows a Data health panel covering the IHSG feed, stale or missing prices, the DES sync, the daily close job, AI and Telegram. DCA and reserve buys skip any stock whose last price is 2+ trading days behind IHSG (usually a suspension).
- **Data source.** Prices are Yahoo Finance `.JK`, delayed.
- **Security.** The API has no authentication and binds to 127.0.0.1. Don't expose it.
- **Legacy profile.** Its swing backtest (`uv run idx-agent backtest`) showed profit factor 1.31 over about 1 year with the IHSG regime filter. The sample is small and has survivorship bias.
- This is a research and simulation tool, not financial advice.
