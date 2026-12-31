"use client";

import { useEffect, useState } from "react";
import { api, compact, num, pct, rp, tone, when, type DcaBacktest, type IntradayBacktest, type ResearchItem, type Scorecard, type Simulation, type Valuation } from "@/lib/api";
import { Badge, Btn, Panel } from "./ui";

export const ZONE_CLS: Record<string, string> = {
  buy: "bg-up/15 text-up", fair: "bg-warn/15 text-warn", "above fair": "bg-down/15 text-down",
};

const row = (label: string, value: React.ReactNode) => (
  <div className="flex justify-between gap-3 border-b border-border/60 py-1.5 text-sm last:border-0">
    <span className="text-muted">{label}</span><span className="num text-right">{value}</span>
  </div>
);

export function ValuationPanel({ ticker }: { ticker: string }) {
  const [v, setV] = useState<Valuation | null>(null);
  useEffect(() => { setV(null); api<Valuation>(`/valuation/${ticker}`).then(setV).catch(() => setV(null)); }, [ticker]);
  return (
    <Panel title="Valuation · deck model" right={v?.zone && <Badge cls={ZONE_CLS[v.zone]}>{v.zone}</Badge>}>
      {!v ? <p className="text-sm text-muted">Loading statements…</p> : (
        <>
          {row("Fair value", v.fair ? rp(v.fair) : "–")}
          {row(`Buy below (${v.bucket === "cyclical" || v.bucket === "value" ? "70" : "85"}%)`, v.buy_below ? rp(v.buy_below) : "–")}
          {row("Price vs fair", pct(v.discount_pct, 0))}
          {row("DCF / PER-based", `${v.dcf_fair ? num(v.dcf_fair) : "–"} / ${v.relative_fair ? num(v.relative_fair) : "–"}`)}
          {row(`PER now / ${v.pe_years ?? 0}y median · avg`, `${num(v.pe_now, 1)}× / ${num(v.pe_median, 1)}× · ${num(v.pe_avg5, 1)}×`)}
          {row("Net debt/EBITDA · int. cover", `${num(v.nd_ebitda, 1)}× · ${num(v.interest_cover, 1)}×`)}
          {v.triggers.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1">{v.triggers.map((t) => <Badge key={t} cls="bg-down/15 text-down">{t} firing</Badge>)}</div>
          )}
          {v.notes.length > 0 && <p className="mt-2 text-xs text-muted">{v.notes.join(" · ")}</p>}
          <p className="mt-2 text-xs text-muted">Fair value = the lower of DCF (10y, WACC 11%, terminal 4%, owners' share) and median PER × EPS. From Yahoo statements. Triggers alert only; they never sell.</p>
        </>
      )}
    </Panel>
  );
}

export function ResearchHistory({ ticker, tick, price }: { ticker: string; tick: number; price?: number | null }) {
  const [rows, setRows] = useState<ResearchItem[]>([]);
  useEffect(() => { api<ResearchItem[]>(`/research?ticker=${ticker}`).then(setRows).catch(() => setRows([])); }, [ticker, tick]);
  if (!rows.length) return null;
  return (
    <Panel title={`Research history · ${ticker}`}>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-xs uppercase tracking-wider text-muted">
            <tr>{["Date", "Mode", "Verdict", "Fair value", "Buy below", "Price then", "Since", "Triggers", "Conf.", "Thesis"].map((h) =>
              <th key={h} className="pb-2 pr-4 font-medium">{h}</th>)}</tr>
          </thead>
          <tbody className="num">
            {rows.map((r) => (
              <tr key={r.id} className="border-t border-border align-top">
                <td className="py-1.5 pr-4 whitespace-nowrap">{when(r.created_at)}</td>
                <td className="pr-4 font-sans text-xs">{r.mode}</td>
                <td className="pr-4 font-sans">{r.verdict || "–"}</td>
                <td className="pr-4 whitespace-nowrap">{r.fair_low || r.fair_high ? `${num(r.fair_low)}–${num(r.fair_high)}` : "–"}</td>
                <td className="pr-4">{num(r.buy_below)}</td>
                <td className="pr-4">{num(r.price_at)}</td>
                <td className="pr-4">{r.price_at && price ? pct((price / r.price_at - 1) * 100, 1) : "–"}</td>
                <td className="pr-4 font-sans text-xs">{r.triggers?.join(", ") || "–"}</td>
                <td className="pr-4 font-sans text-xs">{r.confidence || "–"}</td>
                <td className="font-sans text-xs text-muted">{r.thesis || r.preview.slice(0, 80)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

const H = ["3m", "6m", "12m"] as const;

export function ResearchScorecard({ tick }: { tick: number }) {
  const [sc, setSc] = useState<Scorecard | null>(null);
  useEffect(() => { api<Scorecard>("/research/scorecard").then(setSc).catch(() => setSc(null)); }, [tick]);
  if (!sc) return null;
  const share = (a: number, b: number) => (b ? `${a}/${b} (${num((a / b) * 100, 0)}%)` : "–");
  return (
    <Panel title="Research scorecard · how reports held up">
      <div className="mb-3 grid grid-cols-3 gap-3 text-sm">
        {H.map((h) => {
          const s = sc.summary[h];
          return (
            <div key={h} className="rounded-md border border-border px-3 py-2">
              <div className="text-xs uppercase tracking-wider text-muted">After {h}</div>
              <div className="num">Verdict right {share(s.right, s.scored)}</div>
              <div className="num text-muted">Toward fair value {share(s.toward_fair, s.fair_scored)}</div>
              {s.pending > 0 && <div className="text-xs text-muted">{s.pending} not old enough yet</div>}
            </div>
          );
        })}
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-xs uppercase tracking-wider text-muted">
            <tr>{["Date", "Ticker", "Verdict", "Price then", ...H.map((h) => `${h} vs IHSG`)].map((x) => <th key={x} className="pb-2 pr-4 font-medium">{x}</th>)}</tr>
          </thead>
          <tbody className="num">
            {sc.reports.map((r) => (
              <tr key={r.id} className="border-t border-border">
                <td className="py-1.5 pr-4">{r.date}</td>
                <td className="pr-4 font-sans font-semibold">{r.ticker}</td>
                <td className="pr-4 font-sans">{r.verdict || "–"}</td>
                <td className="pr-4">{num(r.price_at)}</td>
                {H.map((h) => {
                  const x = r.horizons[h];
                  return <td key={h} className="pr-4">{x ? <span className={x.right === true ? "text-up" : x.right === false ? "text-down" : ""}>{pct(x.excess_pct, 1)}</span> : <span className="text-muted">pending</span>}</td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-xs text-muted">BUY is right if it beat IHSG, SELL/AVOID if it lagged; HOLD isn't scored. Price returns only (no dividends).</p>
    </Panel>
  );
}

function FanChart({ s, real }: { s: Simulation; real: boolean }) {
  const lo = real ? s.real_p10 : s.p10, mid = real ? s.real_p50 : s.p50, hi = real ? s.real_p90 : s.p90;
  const W = 720, H = 260, P = 48;
  const max = Math.max(...hi, ...s.contributed) || 1;
  const x = (i: number) => P + (i / (s.years.length - 1)) * (W - P - 8);
  const y = (v: number) => H - 24 - (v / max) * (H - 40);
  const line = (a: number[]) => a.map((v, i) => `${i ? "L" : "M"}${x(i)},${y(v)}`).join(" ");
  const band = `${line(hi)} ${lo.map((v, i) => `L${x(lo.length - 1 - i)},${y(lo[lo.length - 1 - i])}`).join(" ")} Z`;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * max);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label="Simulated NAV range by year">
      {ticks.map((t) => (
        <g key={t}>
          <line x1={P} x2={W - 8} y1={y(t)} y2={y(t)} stroke="var(--border)" strokeWidth="1" />
          <text x={P - 6} y={y(t) + 4} textAnchor="end" fontSize="10" fill="var(--muted)">{compact(t)}</text>
        </g>
      ))}
      {s.years.filter((yr) => yr % 5 === 0).map((yr) => (
        <text key={yr} x={x(yr)} y={H - 6} textAnchor="middle" fontSize="10" fill="var(--muted)">{yr}y</text>
      ))}
      <path d={band} fill="var(--accent)" opacity="0.15" />
      <path d={line(mid)} fill="none" stroke="var(--accent)" strokeWidth="2.5" />
      <path d={line(s.contributed)} fill="none" stroke="var(--muted)" strokeWidth="1.5" strokeDasharray="5 4" />
    </svg>
  );
}

export function Lines({ series, labels }: { series: { values: number[]; color: string; dashed?: boolean; name: string }[]; labels: string[] }) {
  const W = 720, H = 240, P = 48;
  const max = Math.max(...series.flatMap((s) => s.values)) || 1;
  const n = labels.length;
  const x = (i: number) => P + (i / Math.max(1, n - 1)) * (W - P - 8);
  const y = (v: number) => H - 24 - (v / max) * (H - 40);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * max);
  const yearMarks = labels.map((l, i) => [l, i] as const).filter(([l], i) => i > 0 && l.slice(5, 7) === "01"); // each January
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label="Backtest value over time">
      {ticks.map((t) => (
        <g key={t}>
          <line x1={P} x2={W - 8} y1={y(t)} y2={y(t)} stroke="var(--border)" strokeWidth="1" />
          <text x={P - 6} y={y(t) + 4} textAnchor="end" fontSize="10" fill="var(--muted)">{compact(t)}</text>
        </g>
      ))}
      {yearMarks.filter((_, k) => k % 2 === 0).map(([l, i]) => (
        <text key={l} x={x(i)} y={H - 6} textAnchor="middle" fontSize="10" fill="var(--muted)">{l.slice(0, 4)}</text>
      ))}
      {series.map((s) => (
        <path key={s.name} d={s.values.map((v, i) => `${i ? "L" : "M"}${x(i)},${y(v)}`).join(" ")} fill="none"
          stroke={s.color} strokeWidth={s.dashed ? 1.5 : 2.5} strokeDasharray={s.dashed ? "5 4" : undefined} />
      ))}
    </svg>
  );
}

export function BacktestPanel() {
  const [years, setYears] = useState(10);
  const [b, setB] = useState<DcaBacktest | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    setB(null); setErr(null);
    api<DcaBacktest>(`/backtest/dca?years=${years}`).then(setB).catch((e) => setErr((e as Error).message));
  }, [years]);
  const s = b?.summary;
  return (
    <Panel title="Backtest on real prices · your model portfolio" right={
      <div className="flex gap-1">{[3, 5, 10].map((y) => (
        <button key={y} onClick={() => setYears(y)} className={`rounded px-2 py-0.5 text-xs ${y === years ? "bg-accent text-white" : "text-muted hover:text-text"}`}>{y}y</button>
      ))}</div>
    }>
      {err && <p className="text-sm text-down">{err}</p>}
      {!b && !err && <p className="text-sm text-muted">Replaying {years} years of prices…</p>}
      {b && s && (
        <>
          <div className="mb-3 grid grid-cols-2 gap-3 text-sm lg:grid-cols-4">
            <div><div className="text-xs text-muted">Put in</div><div className="num font-semibold">Rp {compact(s.contributed)}</div></div>
            <div><div className="text-xs text-muted">Plan ended at</div><div className="num font-semibold">Rp {compact(s.final_nav)}</div>
              <div className="num text-xs text-muted">{pct(s.irr_pct, 1)} / yr · dividends Rp {compact(s.dividends)}</div></div>
            <div><div className="text-xs text-muted">Same money in IHSG</div><div className="num font-semibold">Rp {compact(s.ihsg_final)}</div>
              <div className="num text-xs text-muted">{pct(s.ihsg_irr_pct, 1)} / yr (no dividends)</div></div>
            <div><div className="text-xs text-muted">Worst fall</div><div className="num font-semibold text-down">{pct(s.max_drawdown_pct, 1)}</div></div>
          </div>
          <Lines labels={b.months.map((m) => m.date)} series={[
            { name: "plan", values: b.months.map((m) => m.nav), color: "var(--accent)" },
            { name: "ihsg", values: b.months.map((m) => m.ihsg_nav), color: "var(--muted)" },
            { name: "in", values: b.months.map((m) => m.contributed), color: "var(--muted)", dashed: true },
          ]} />
          <p className="mt-2 text-xs text-muted">
            Red: the plan ({s.start} → {s.end}, monthly DCA, dividends to cash, reserve at its yield) · grey: same money in IHSG · dashed: money put in.
            {Object.keys(s.late_start).length > 0 && ` Listed later: ${Object.entries(s.late_start).map(([t, d]) => `${t} (${d})`).join(", ")}.`}
            {" "}Flattered by hindsight: today&apos;s stock picks and Shariah list are used for the whole period. The bear-market reserve ladder isn&apos;t simulated.
          </p>
        </>
      )}
    </Panel>
  );
}

export function IntradayPanel() {
  const [b, setB] = useState<IntradayBacktest | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api<IntradayBacktest>("/intraday/backtest").then(setB).catch((e) => setErr((e as Error).message)); }, []);
  const s = b?.summary;
  return (
    <Panel title="Intraday practice · opening-range breakout, last ~60 days" right={b &&
      <Badge cls={b.enabled ? "bg-up/15 text-up" : ""}>{b.enabled ? `on · ${b.allocation_pct}% of equity` : "off"}</Badge>}>
      {err && <p className="text-sm text-down">{err}</p>}
      {!b && !err && <p className="text-sm text-muted">Replaying 15-minute bars…</p>}
      {s && (
        <div className="grid grid-cols-2 gap-3 text-sm lg:grid-cols-4">
          <div><div className="text-xs text-muted">Trades</div><div className="num font-semibold">{s.trades}</div>
            <div className="text-xs text-muted">{s.tickers} stocks · {s.days} days</div></div>
          <div><div className="text-xs text-muted">Winners</div><div className="num font-semibold">{num(s.win_rate_pct, 0)}%</div></div>
          <div><div className="text-xs text-muted">Average per trade (after fees)</div>
            <div className={`num font-semibold ${tone(s.avg_net_pct)}`}>{pct(s.avg_net_pct, 2)}</div>
            <div className="num text-xs text-muted">{num(s.avg_r, 2)} R</div></div>
          <div><div className="text-xs text-muted">Exits</div>
            <div className="num text-xs">target {s.by_exit.target} · stop {s.by_exit.stop} · 15:45 {s.by_exit.time}</div></div>
        </div>
      )}
      <p className="mt-2 text-xs text-muted">
        Buy when a 15-minute bar closes above the 09:00–09:30 high; stop at that range&apos;s low, target 2× the risk, out by 15:45. Paper only, on
        Yahoo bars ~15 minutes late, so real fills would differ. Turn on with <code>INTRADAY_ALLOCATION_PCT</code> in backend/.env (0 = off).
      </p>
    </Panel>
  );
}

const input = "num w-full rounded-md border border-border bg-panel-2 px-2 py-1.5 text-sm outline-none focus:border-accent";

export function SimulatorView() {
  const [form, setForm] = useState({ years: 20, monthly: "", start: "", div_yield: 2.5, inflation: 3 });
  const [s, setS] = useState<Simulation | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [real, setReal] = useState(false);

  const go = async () => {
    setBusy(true);
    const q = new URLSearchParams({ years: String(form.years), div_yield: String(form.div_yield), inflation: String(form.inflation) });
    if (form.monthly !== "") q.set("monthly", form.monthly);
    if (form.start !== "") q.set("start", form.start);
    try { setS(await api<Simulation>(`/simulate?${q}`)); setErr(null); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  useEffect(() => { go(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const last = s ? s.years.length - 1 : 0;
  const pick = (a?: number[]) => (a ? a[last] : 0);
  const field = (k: keyof typeof form, label: string, placeholder?: string) => (
    <label className="block space-y-1">
      <span className="text-xs text-muted">{label}</span>
      <input type="number" value={form[k]} placeholder={placeholder} onChange={(e) => setForm({ ...form, [k]: e.target.value })} className={input} />
    </label>
  );

  return (
    <div className="grid gap-4 lg:grid-cols-[18rem_1fr]">
      <Panel title="Assumptions">
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); go(); }}>
          {field("years", "Years")}
          {field("monthly", "Monthly contribution (Rp)", s ? String(s.assumptions.monthly) : "plan default")}
          {field("start", "Starting value (Rp)", s ? String(Math.round(s.assumptions.start)) : "current NAV")}
          {field("div_yield", "Dividend yield (% per year)")}
          {field("inflation", "Inflation (% per year)")}
          <Btn variant="primary" busy={busy} onClick={go}>Run 2,000 simulations</Btn>
        </form>
        <p className="mt-3 text-xs text-muted">
          Each month draws a random IHSG monthly return from {s?.sample_months ?? "~260"} months since 2005, plus the dividend yield.
          IHSG stands in for the whole portfolio. 2005–2012 was unusually strong, so treat this as an illustration of the range, not a forecast.
        </p>
      </Panel>
      <div className="space-y-4">
        {err && <p className="text-sm text-down">{err}</p>}
        {s && (
          <>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              {[["Contributed", s.contributed[last]], ["Bad case (P10)", pick(real ? s.real_p10 : s.p10)],
                ["Middle (P50)", pick(real ? s.real_p50 : s.p50)], ["Good case (P90)", pick(real ? s.real_p90 : s.p90)]].map(([l, v]) => (
                <div key={l as string} className="rounded-lg border border-border bg-panel px-4 py-3">
                  <div className="text-xs uppercase tracking-wider text-muted">{l}</div>
                  <div className="num mt-1 text-xl font-semibold">Rp {compact(v as number)}</div>
                </div>
              ))}
            </div>
            <Panel title={`NAV after ${s.assumptions.years} years · ${real ? "today's rupiah" : "nominal"}`} right={
              <button onClick={() => setReal(!real)} className="text-xs text-accent hover:underline">
                Show {real ? "nominal" : `after ${num(s.assumptions.inflation * 100, 1)}% inflation`}
              </button>
            }>
              <FanChart s={s} real={real} />
              <p className="mt-2 text-xs text-muted">
                Line: middle outcome · band: P10–P90 · dashed: money put in.
                Chance of ending below what you put in: {num(s.prob_below_contributed * 100, 1)}%.
                {" "}Contributions are shown nominal{real ? "; outcomes are deflated" : ""}.
              </p>
            </Panel>
          </>
        )}
        <BacktestPanel />
        <IntradayPanel />
      </div>
    </div>
  );
}
