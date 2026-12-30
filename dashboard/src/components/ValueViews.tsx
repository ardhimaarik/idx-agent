"use client";

import { useEffect, useState } from "react";
import { api, compact, num, pct, rp, when, type ResearchItem, type Scorecard, type Simulation, type Valuation } from "@/lib/api";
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
      </div>
    </div>
  );
}
