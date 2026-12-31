"use client";

import { useCallback, useEffect, useState } from "react";
import { api, num, pct, rp, tone, type BibitImport, type BibitSummary } from "@/lib/api";
import type { Lang } from "./lang";
import { Badge, Btn, Panel } from "./ui";
import { Lines, ZONE_CLS } from "./ValueViews";

export const ACTION_CLS: Record<string, string> = {
  keep: "bg-up/15 text-up", pause: "bg-warn/15 text-warn", overweight: "bg-warn/15 text-warn", exit_watch: "bg-warn/15 text-warn", not_in_plan: "bg-warn/15 text-warn", exit_wait: "bg-warn/15 text-warn",
  exit_tranche: "bg-down/15 text-down", des_exit: "bg-down/15 text-down",
};
const ACTION_LABEL: Record<string, string> = {
  keep: "keep", pause: "hold, pause buys", overweight: "overweight: pause buys", exit_watch: "watch: pause buys", not_in_plan: "not in plan", exit_wait: "exit: wait for fair", exit_tranche: "exit: 1/3 tranche", des_exit: "DES exit",
};

export function Uploader({ onDone, lang = "en" }: { onDone: () => void; lang?: Lang }) {
  const id = lang === "id";
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState<{ name: string; r?: BibitImport; err?: string }[]>([]);
  const upload = async (files: FileList | null) => {
    if (!files?.length) return;
    setBusy(true);
    const out: typeof results = [];
    for (const f of Array.from(files)) {
      try {
        const r = await api<BibitImport>("/bibit/import", { method: "POST", body: f, headers: { "content-type": "application/pdf" } });
        out.push({ name: f.name, r });
      } catch (e) { out.push({ name: f.name, err: (e as Error).message }); }
    }
    setResults(out);
    setBusy(false);
    onDone();
  };
  return (
    <Panel title={id ? "Impor riwayat Bibit" : "Import Bibit statements"} right={<span className="text-xs text-muted">Bibit app → Akun → Riwayat Transaksi → download PDF</span>}>
      <label className={`inline-flex cursor-pointer items-center gap-2 rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white ${busy ? "opacity-60" : ""}`}>
        {busy ? (id ? "Membaca…" : "Reading…") : id ? "Pilih file PDF" : "Choose PDF files"}
        <input type="file" accept="application/pdf" multiple className="hidden" disabled={busy}
          onChange={(e) => { upload(e.target.files); e.target.value = ""; }} />
      </label>
      <p className="mt-2 text-xs text-muted">
        {id ? "Boleh satu file per tahun; mengimpor file yang sama lagi tidak menambah data. Yang dibaca hanya bagian saham (transaksi, exercise rights, dividen tunai), dengan parser biasa, dan tiap bagian dicocokkan dengan baris Total di PDF. Nama, SID, dan PDF-nya tidak disimpan." : <>One file per year is fine; importing the same file again adds nothing. Only the stock sections are read (transactions, rights
        exercises, cash dividends), by a plain parser, and each is checked against the statement&apos;s own Total line. Your name, SID and the
        PDF itself are not stored.</>}
      </p>
      {results.map(({ name, r, err }) => (
        <div key={name} className="mt-3 rounded-md bg-panel-2 px-3 py-2 text-sm">
          <div className="font-medium">{name}{r?.period && <span className="text-muted"> · {r.period}</span>}</div>
          {err && <div className="text-down">{err}</div>}
          {r && <>
            <div className="text-xs">{r.imported} new rows, {r.skipped} already imported</div>
            <div className="mt-1 flex flex-wrap gap-1">{r.checks.map((c) => (
              <Badge key={c.section} cls={c.ok ? "bg-up/15 text-up" : "bg-down/15 text-down"}>
                {c.section.replace("Stocks - ", "")} {c.ok ? "✓ matches Total" : `✗ ${c.parsed.map((x) => rp(x)).join("/")} vs ${c.expected.map((x) => rp(x)).join("/")}`}
              </Badge>))}</div>
            {r.warnings.map((w) => <div key={w} className="mt-1 text-xs text-warn">{w}</div>)}
          </>}
        </div>
      ))}
    </Panel>
  );
}

export function BibitView({ openStock }: { openStock: (t: string) => void }) {
  const [s, setS] = useState<BibitSummary | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = useCallback(() => { setErr(null); api<BibitSummary>("/bibit").then(setS).catch((e) => setErr((e as Error).message)); }, []);
  useEffect(() => { load(); }, [load]);
  const clear = async () => {
    if (!window.confirm("Delete all imported Bibit transactions from this app? Your PDFs are not touched.")) return;
    await api("/bibit", { method: "DELETE" });
    load();
  };

  return (
    <div className="space-y-4">
      <Uploader onDone={load} />
      {err && <Panel title="Bibit portfolio"><p className="text-sm text-down">{err}</p></Panel>}
      {!s && !err && <Panel title="Bibit portfolio"><p className="text-sm text-muted">Loading prices and valuations…</p></Panel>}
      {s && s.empty && <Panel title="Bibit portfolio"><p className="text-sm text-muted">Nothing imported yet.</p></Panel>}
      {s && !s.empty && (() => {
        const t = s.totals, v = s.vs_ihsg;
        const gap = v.plan_irr_pct != null && v.ihsg_irr_pct != null ? v.plan_irr_pct - v.ihsg_irr_pct : null;
        return (
          <>
            {s.warnings.length > 0 && (
              <Panel title="Check these">
                <ul className="list-disc space-y-1 pl-5 text-sm text-warn">{s.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
              </Panel>
            )}
            <Panel title={`Bibit stock portfolio · ${s.first} → ${s.last}`} right={
              <div className="flex items-center gap-3"><span className="text-xs text-muted">{s.count} transactions · {s.years.join(", ")}</span>
                <Btn variant="ghost" onClick={clear}>Delete imported data</Btn></div>}>
              <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
                {[["Value now", rp(t.market_value), ""], ["Cost of open positions", rp(t.cost), ""],
                  ["Unrealized", rp(t.unrealized), tone(t.unrealized)], ["Realized (sold)", rp(t.realized), tone(t.realized)],
                  ["Dividends received", rp(t.dividends), tone(t.dividends)]].map(([l, val, c]) => (
                  <div key={l}><div className="text-xs text-muted">{l}</div><div className={`num text-lg font-semibold ${c}`}>{val}</div></div>
                ))}
              </div>
            </Panel>
            <Panel title="Versus IHSG · same money, same days" right={<span className="text-xs text-muted">{v.days} days</span>}>
              <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
                <div><div className="text-xs text-muted">Net money in (buys − sells)</div><div className="num text-lg font-semibold">{rp(v.contributed)}</div></div>
                <div><div className="text-xs text-muted">Your stocks + dividends</div><div className={`num text-lg font-semibold ${tone(v.plan_return_pct)}`}>{rp(v.plan_value)}</div>
                  <div className="num text-xs text-muted">{v.plan_irr_pct != null ? `${pct(v.plan_irr_pct, 1)}/yr` : pct(v.plan_return_pct, 1)}</div></div>
                <div><div className="text-xs text-muted">Same money in IHSG</div><div className={`num text-lg font-semibold ${tone(v.ihsg_return_pct)}`}>{rp(v.ihsg_value)}</div>
                  <div className="num text-xs text-muted">{v.ihsg_irr_pct != null ? `${pct(v.ihsg_irr_pct, 1)}/yr` : pct(v.ihsg_return_pct, 1)}</div></div>
                <div><div className="text-xs text-muted">You minus IHSG</div><div className={`num text-lg font-semibold ${tone(gap)}`}>{gap == null ? "–" : `${gap >= 0 ? "+" : ""}${num(gap, 1)} pp/yr`}</div></div>
              </div>
              {v.series.length >= 2 && <div className="mt-4"><Lines labels={v.series.map((x) => x.date)} series={[
                { name: "Your stocks + dividends", values: v.series.map((x) => x.plan), color: "var(--accent)" },
                { name: "Same money in IHSG", values: v.series.map((x) => x.ihsg), color: "var(--muted)" },
                { name: "Net money in", values: v.series.map((x) => x.contributed), color: "var(--muted)", dashed: true },
              ]} /></div>}
              <p className="mt-2 text-xs text-muted">Money-weighted yearly return. Each buy also &quot;buys&quot; IHSG that day and each sell sells it; IHSG has no
                dividends here, so it is understated by ~2–3% a year. Month-end values use closing prices.</p>
            </Panel>
            <Panel title="Holdings against your plan's rules" right={<span className="text-xs text-muted">{s.screen_ran_at ? `screener ${s.screen_ran_at.slice(0, 10)}` : "screener not run yet"}</span>}>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="text-left text-xs uppercase tracking-wider text-muted">
                    <tr>{["Ticker", "Lots", "Avg / now", "P/L", "Weight", "Plan target", "Zone", "Screener", "Status"].map((h) => <th key={h} className="pb-2 pr-3 font-medium">{h}</th>)}</tr>
                  </thead>
                  <tbody className="num">
                    {s.positions.map((p) => (
                      <tr key={p.ticker} className="border-t border-border align-top">
                        <td className="py-1.5 pr-3 font-sans"><button className="font-semibold hover:text-accent" onClick={() => openStock(p.ticker)}>{p.ticker}</button></td>
                        <td className="pr-3">{num(p.shares / 100, 0)}</td>
                        <td className="pr-3">{num(p.avg_price, 0)} / {num(p.price, 0)}</td>
                        <td className={`pr-3 ${tone(p.unrealized)}`}>{p.unrealized != null && p.cost ? pct(p.unrealized / p.cost * 100, 1) : "–"}</td>
                        <td className="pr-3">{num(p.weight_pct, 1)}%</td>
                        <td className="pr-3">{p.in_model ? `${num(p.target_pct, 1)}%` : "–"}</td>
                        <td className="pr-3 font-sans">{p.zone ? <Badge cls={ZONE_CLS[p.zone]}>{p.zone}</Badge> : "–"}
                          {p.fair && <div className="num text-xs text-muted">fair {num(p.fair, 0)}</div>}</td>
                        <td className="pr-3 font-sans text-xs">{p.des === false ? <span className="text-down">off DES</span> : p.screen}
                          {p.screen_fails.length > 0 && <div className="max-w-56 text-muted">{p.screen_fails.join(" · ")}</div>}</td>
                        <td className="font-sans"><Badge cls={ACTION_CLS[p.status.action]}>{ACTION_LABEL[p.status.action]}</Badge>
                          <div className="max-w-64 text-xs text-muted">{p.status.text}</div></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mt-2 text-xs text-muted">Status applies the rules you chose: DES exit within 30 days (deck); a stock failing the screener, or replaced in the plan by a much better score, gets no new
                buys; if the next half-yearly screen agrees, it leaves in thirds, only at or above fair value, one stock per quarter after the
                7-day cooling-off. It is information for your own
                decision, not advice, and this app never trades your Bibit account.</p>
            </Panel>
            <div className="grid gap-4 lg:grid-cols-2">
              <Panel title="Your weights vs the plan">
                <table className="w-full text-sm">
                  <thead className="text-left text-xs uppercase tracking-wider text-muted"><tr><th className="pb-2 font-medium">Ticker</th><th className="pb-2 font-medium">Target</th><th className="pb-2 font-medium">In Bibit</th><th className="pb-2 font-medium">Gap</th></tr></thead>
                  <tbody className="num">{s.plan.map((p) => (
                    <tr key={p.ticker} className="border-t border-border"><td className="py-1 font-sans font-semibold">{p.ticker}</td><td>{num(p.target_pct, 1)}%</td>
                      <td>{num(p.held_pct, 1)}%</td><td className={tone(p.held_pct - p.target_pct)}>{num(p.held_pct - p.target_pct, 1)} pp</td></tr>))}</tbody>
                </table>
                <p className="mt-2 text-xs text-muted">Targets are the plan&apos;s stock weights rescaled to 100% of stocks.</p>
              </Panel>
              <Panel title="Closed positions">
                {s.closed.length === 0 ? <p className="text-sm text-muted">None.</p> : (
                  <table className="w-full text-sm">
                    <thead className="text-left text-xs uppercase tracking-wider text-muted"><tr><th className="pb-2 font-medium">Ticker</th><th className="pb-2 font-medium">Held</th><th className="pb-2 font-medium">Realized</th><th className="pb-2 font-medium">Dividends</th></tr></thead>
                    <tbody className="num">{s.closed.map((c) => (
                      <tr key={c.ticker} className="border-t border-border"><td className="py-1 font-sans font-semibold">{c.ticker}</td><td className="text-xs">{c.first} → {c.last}</td>
                        <td className={tone(c.realized)}>{rp(c.realized)}</td><td>{rp(c.dividends)}</td></tr>))}</tbody>
                  </table>
                )}
              </Panel>
            </div>
          </>
        );
      })()}
    </div>
  );
}
