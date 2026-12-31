export type Position = {
  id: number; ticker: string; bucket: string; strategy: string; lots: number; shares: number;
  avg_price: number; price: number; market_value: number; unrealized: number; unrealized_pct: number;
  stop_loss: number | null; take_profit: number | null; weight_pct: number; opened_at: string;
};
export type Portfolio = {
  cash: number; reserve: number; contributed: number; invested: number; starting_cash: number; market_value: number; equity: number; return_pct: number;
  realized_pnl: number; positions: Position[];
};
export type Signal = {
  id: number; ticker: string; strategy: string; action: string; bucket: string; score: number; price: number;
  stop_loss: number | null; take_profit: number | null; rationale: string; status: string; created_at: string;
};
export type Order = {
  id: number; ticker: string; side: string; lots: number; price: number; fee: number; bucket: string;
  status: string; reason: string; realized_pnl: number | null; source: string; created_at: string;
};
export type Alert = { id: number; level: string; message: string; created_at: string };
export type ResearchItem = {
  id: number; ticker: string; kind: string; mode?: string; verdict: string; model: string; created_at: string; preview: string;
  fair_low?: number | null; fair_high?: number | null; buy_below?: number | null; price_at?: number | null;
  triggers?: string[]; confidence?: string; thesis?: string;
};
export type Research = ResearchItem & { content: string };
export type Status = {
  profile: string; shariah: boolean; autopilot: boolean; agent_enabled: boolean; llm?: { provider: string | null; model: string | null }; telegram_enabled: boolean; market_open: boolean; universe: string;
  model: string; limits: Record<string, number>;
};
export type EquityPoint = { ts: string; equity: number; cash: number; benchmark: number | null };
export type Candle = { t: string; o: number; h: number; l: number; c: number; v: number; sma20: number | null; sma50: number | null; sma200: number | null; rsi: number | null };
export type StockDetail = {
  ticker: string; shariah: { eligible: boolean; note: string; verified: boolean; in_model: boolean }; technicals: Record<string, number | string | null>; fundamentals: Record<string, number | string | null>;
  news: { title: string; link: string; published: string; source: string }[]; candles: Candle[];
};
export type Market = {
  benchmark: { ticker: string; price: number; change_pct: number; as_of: string } | null;
  stocks: { ticker: string; price: number; change_pct: number; ret_1m: number; value: number; shariah: boolean }[];
  profile: string;
};

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: { "content-type": "application/json", ...(init?.headers ?? {}) },
    cache: "no-store",
  });
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail ?? msg; } catch {}
    throw new Error(msg);
  }
  return res.json();
}

export const post = <T,>(path: string, body?: unknown) =>
  api<T>(path, { method: "POST", body: body ? JSON.stringify(body) : undefined });

const idr = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 0 });
export const rp = (n: number | null | undefined) => (n == null ? "–" : `Rp${idr.format(n)}`);
export const num = (n: number | null | undefined, d = 0) =>
  n == null || !Number.isFinite(n) ? "–" : new Intl.NumberFormat("id-ID", { maximumFractionDigits: d, minimumFractionDigits: d }).format(n);
export const pct = (n: number | null | undefined, d = 2) => (n == null || !Number.isFinite(n) ? "–" : `${n >= 0 ? "+" : ""}${n.toFixed(d)}%`);
export const tone = (n: number | null | undefined) => (n == null || n === 0 ? "text-muted" : n > 0 ? "text-up" : "text-down");
export const compact = (n: number) =>
  n >= 1e12 ? `${(n / 1e12).toFixed(1)}T` : n >= 1e9 ? `${(n / 1e9).toFixed(1)}M` : n >= 1e6 ? `${(n / 1e6).toFixed(1)}jt` : idr.format(n);
const asDate = (s: string) => new Date(/[zZ]|[+-]\d\d:\d\d$/.test(s) ? s : `${s}Z`);
export const when = (s: string) => asDate(s).toLocaleString("id-ID", { dateStyle: "short", timeStyle: "short" });

export type PlanHolding = {
  ticker: string; name: string; sector: string; bucket: string; target_pct: number; actual_pct: number;
  drift_pp: number; cost_pct: number; lots: number; price: number | null; market_value: number;
  unrealized_pct: number | null; eligible: boolean; eligibility_note: string; verified: boolean;
  in_model: boolean; pending: number; buy_pause: string;
};
export type MarketState = {
  close: number; sma200: number; ath: number; ath_date: string; drawdown_pct: number; vs_sma200_pct: number;
  as_of: string; level: number; suspended: boolean;
};
export type Plan = {
  profile: string; nav: number; cash: number; reserve: number; invested: number; return_pct: number;
  dividends?: { total: number; this_year: number };
  holdings: PlanHolding[];
  buckets: { bucket: string; label: string; target_pct: number; actual_pct: number; value: number }[];
  sectors: { sector: string; actual_pct: number; cap_pct: number }[];
  counts: { holdings: number; min: number; max: number };
  limits: Record<string, number>;
  reserve_state: {
    balance: number; pct_nav: number; target_pct: number; floor_pct: number; yield_pct: number;
    episode_active: boolean; episode_start_balance: number; deployed: number; level_reached: number;
    market: MarketState | null; foreign_flow: string;
    ladder: { level: number; rule: string; cumulative_pct: number; buckets: string[] }[];
  };
  dca: { monthly_contribution: number; last_month: string; this_month_done: boolean; business_day: number; window_days: number };
  pending_proposals: number;
  universe: { count: number; unverified: number; file: string;
    sync?: { checked_at?: string; ok?: boolean; decree?: string; result?: string } };
  autopilot: boolean;
};
export type Proposal = {
  id: number; ticket: string; batch: string; kind: string; side: string; ticker: string; lots: number;
  est_price: number; est_value: number; bucket: string; trigger: string; reason: string; status: string;
  result: string; decided_by: string; created_at: string; decided_at: string | null;
};
export type JournalEntry = {
  id: number; ticker: string; kind: string; text: string; emotion: string; change_mind: string; created_at: string;
};

export type HealthCheck = { name: string; status: "ok" | "warn" | "error"; detail: string; items?: { ticker: string; why: string }[] };
export type Health = { status: "ok" | "warn" | "error"; checked_at: string; checks: HealthCheck[] };

export type Valuation = {
  ticker: string; price: number | null; triggers: string[]; notes: string[]; bucket?: string;
  eps_ttm?: number | null; pe_now?: number | null; pe_avg5?: number | null; pe_median?: number | null; pe_years?: number;
  relative_fair?: number | null; dcf_fair?: number | null; growth?: number; fair?: number | null; buy_below?: number | null;
  discount_pct?: number | null; zone?: "buy" | "fair" | "above fair" | null; nd_ebitda?: number | null; interest_cover?: number | null;
};
export type Simulation = {
  years: number[]; p10: number[]; p50: number[]; p90: number[]; real_p10: number[]; real_p50: number[]; real_p90: number[];
  contributed: number[]; prob_below_contributed: number; sample_months: number;
  assumptions: { start: number; monthly: number; years: number; div_yield: number; inflation: number; sims: number };
};
export type ScoreHorizon = { price: number; return_pct: number; ihsg_pct: number; excess_pct: number; right: boolean | null; toward_fair: boolean | null } | null;
export type Scorecard = {
  reports: { id: number; ticker: string; mode: string; verdict: string; date: string; price_at: number | null;
    fair_low: number | null; fair_high: number | null; horizons: Record<"3m" | "6m" | "12m", ScoreHorizon> }[];
  summary: Record<"3m" | "6m" | "12m", { scored: number; right: number; pending: number; fair_scored: number; toward_fair: number }>;
};
export type DcaBacktest = {
  months: { date: string; contributed: number; nav: number; ihsg_nav: number }[];
  summary: { start: string; end: string; months: number; years: number; contributed: number; final_nav: number; irr_pct: number | null;
    ihsg_final: number; ihsg_irr_pct: number | null; dividends: number; reserve: number; max_drawdown_pct: number;
    late_start: Record<string, string>; no_data: string[] };
};
export type Criterion = "roe_avg" | "margin" | "roe_now" | "stable" | "growth" | "debt" | "cash" | "cover" | "liquid" | "fair" | "yield";
export type Answers = { horizon: "short" | "mid" | "long"; emergency: boolean; debt: boolean; drop: "sell" | "hold" | "buy"; avoid: string[]; shariah: "any" | "des" | "strict" };
export type Investor = { answers: Answers | null; starting_cash: number; monthly_contribution: number; started: boolean };
/** Why a healthy stock doesn't fit the answers of the "About you" form. */
export type Skip = "lot" | "debt" | "shariah" | "sector";
export type Pillar = "moat" | "health" | "value";
export type Scoring = { weights: Record<Criterion, number>; own_bonus: number; strong: number; weak: number; gap: number };
export type ActionSignal = "sell" | "strong_buy" | "buy" | "wait" | "enough" | "hold" | "stop";
export type Actions = { source: "bibit" | "paper" | null; pool: Pool; rows: { ticker: string; score: number | null; final: number | null; owned: boolean; in_plan: boolean; des?: boolean;
  target_pct: number; held_pct: number; gap_pp: number; zone: "buy" | "fair" | "above fair" | null; signal: ActionSignal }[] };
export type ScreenRow = {
  ticker: string; name: string; sector: string; market_cap: number | null; value60: number; roe: number | null; pe: number | null;
  nd_ebitda: number | null; dividend_yield: number | null; price: number | null; fair: number | null; buy_below: number | null;
  discount_pct: number | null; zone: "buy" | "fair" | "above fair" | null; fails: string[]; status: "plan" | "watchlist" | "";
  des?: boolean; skips?: Skip[]; score: number; final: number; owned: boolean; pillars: Record<Pillar, number | null>; points: Partial<Record<Criterion, number>>; roe_avg: number | null;
};
export type ScreenResult = { ran_at: string; des_count: number; pool?: "any" | "des"; listed?: number; priced: number; liquid: number; passed: number; rows: ScreenRow[] };
export type IntradayBacktest = {
  enabled: boolean; allocation_pct: number;
  summary: { trades: number; wins: number; win_rate_pct: number | null; avg_r: number | null; avg_net_pct: number | null;
    by_exit: Record<"target" | "stop" | "time", number>; tickers: number; days: number };
};
export type ZoneScore = { n: number; avg_return_pct: number | null; avg_vs_ihsg_pct: number | null; beat_ihsg_pct: number | null; avg_days: number | null };
export type Performance = {
  dca: {
    contributed: number; plan_value: number; ihsg_value: number; plan_return_pct: number | null; ihsg_return_pct: number | null;
    plan_irr_pct: number | null; ihsg_irr_pct: number | null; days: number;
    months: { month: string; contributed: number; ihsg_at: number; ihsg_value_now: number }[];
    series: { date: string; contributed: number; plan: number; ihsg: number }[];
  };
  zones: { zones: Record<"buy" | "fair" | "above fair", ZoneScore>; unrecorded: number };
};
export type BibitPosition = {
  ticker: string; shares: number; cost: number; avg_price: number; price: number | null; market_value: number | null;
  unrealized: number | null; realized: number; dividends: number; weight_pct: number; first: string; last: string;
  zone: string | null; fair: number | null; in_model: boolean; des: boolean | null; screen: string; screen_fails: string[];
  target_pct: number; status: { action: string; text: string };
};
export type BibitClosed = { ticker: string; realized: number; dividends: number; bought: number; first: string; last: string };
export type BibitSummary = { empty: true } | {
  empty: false; first: string; last: string; count: number; years: number[]; missing_years: number[]; warnings: string[];
  positions: BibitPosition[]; closed: BibitClosed[]; screen_ran_at: string | null;
  totals: { market_value: number; cost: number; unrealized: number; realized: number; dividends: number; bought: number };
  vs_ihsg: Performance["dca"];
  plan: { ticker: string; target_pct: number; held_pct: number }[];
};
export type BibitImport = { imported: number; skipped: number; period: string; warnings: string[];
  checks: { section: string; ok: boolean; expected: number[]; parsed: number[] }[] };
export type HomeStep = { id: string; level: "do" | "know"; view: string; items: string[] };
export type Home = { steps: HomeStep[]; next: { dca: string; screen: string } };
export type ScreenFunnel = { stages: { id: "liquid" | "business" | "audit" | "value"; left: number; stopped: string[] }[];
  zones: Record<"buy" | "fair" | "above fair", number> };
export type Pool = "des" | "any";
export type Screen = { running: boolean; result: ScreenResult | null; funnel: ScreenFunnel | null; plan: PickedPlan;
  /** The weights in use, and both sets: Shariah stocks only ("des") and all stocks ("any"). */
  scoring: Scoring; scoring_pool: Pool; scorings: Record<Pool, Scoring>; pillars: Record<Pillar, Criterion[]>; investor: Answers | null; max_commodity: number;
  /** Non-Shariah stocks are allowed, but the last screen didn't look at them. */ missing_pool: boolean };
/** Empty object before the first screen. */
export type PickedPlan = { stocks?: { ticker: string; score: number; final: number; target_pct: number }[]; added?: string[]; removed?: string[]; replaced?: Record<string, string> };
