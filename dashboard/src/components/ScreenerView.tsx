"use client";

import { useCallback, useEffect, useState } from "react";
import { api, compact, num, pct, post, when, type ScreenResult } from "@/lib/api";
import { Badge, Btn, Panel } from "./ui";
import { ZONE_CLS } from "./ValueViews";

const STATUS_CLS: Record<string, string> = {
  model: "bg-accent/15 text-accent", watchlist: "bg-warn/15 text-warn", universe: "", new: "bg-up/15 text-up",
};

export function ScreenerView({ openStock }: { openStock: (t: string) => void }) {
  const [res, setRes] = useState<{ running: boolean; result: ScreenResult | null } | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const load = useCallback(() => api<{ running: boolean; result: ScreenResult | null }>("/screen").then(setRes).catch(() => {}), []);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!res?.running) return;
    const id = setInterval(load, 10_000);
    return () => clearInterval(id);
  }, [res?.running, load]);

  const start = async () => { await post("/screen/run"); setMsg(null); load(); };
  const watch = async (t: string) => {
    try { setMsg((await post<{ message: string }>(`/screen/${t}/watch`)).message); load(); }
    catch (e) { setMsg((e as Error).message); }
  };

  const r = res?.result;
  const rows = r ? (showAll ? r.rows : r.rows.filter((x) => x.fails.length === 0)) : [];
  return (
    <Panel title="Shariah long-term screener" right={
      <div className="flex items-center gap-3">
        {r && <span className="text-xs text-muted">Last run {when(r.ran_at)}</span>}
        <Btn variant="primary" busy={res?.running} onClick={start}>{res?.running ? "Screening…" : "Run screen"}</Btn>
      </div>
    }>
      <p className="mb-3 text-xs text-muted">
        Every DES stock → liquid (≥ Rp5 bn/day traded) → market cap ≥ Rp5 T, ROE ≥ 10%, a fair value, and for non-banks free cash flow
        positive in 3 of 4 years and net debt/EBITDA ≤ 3×. Ranked cheapest vs fair value. Runs automatically the first Monday of June and
        December (after the DES update); a full run takes a few minutes. Nothing is bought: &quot;Watch&quot; starts the 90-day watchlist wait.
      </p>
      {msg && <p className="mb-3 text-sm text-accent">{msg}</p>}
      {!r ? <p className="text-sm text-muted">{res?.running ? "Running the first screen…" : "No screen yet. Run one."}</p> : (
        <>
          <div className="mb-3 flex items-center gap-4 text-sm">
            <span><b className="num">{r.passed}</b> pass of <span className="num">{r.liquid}</span> liquid · <span className="num">{r.des_count}</span> on the DES</span>
            <label className="flex items-center gap-1 text-xs text-muted">
              <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} /> show stocks that failed
            </label>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs uppercase tracking-wider text-muted">
                <tr>{["Ticker", "Sector", "Mkt cap", "Value/day", "ROE", "PER", "ND/EBITDA", "Yield", "vs fair", "Zone", "Status", ""].map((h, i) =>
                  <th key={i} className="pb-2 pr-3 font-medium">{h}</th>)}</tr>
              </thead>
              <tbody className="num">
                {rows.map((x) => (
                  <tr key={x.ticker} className="border-t border-border align-top">
                    <td className="py-1.5 pr-3 font-sans">
                      <button className="font-semibold hover:text-accent" onClick={() => openStock(x.ticker)}>{x.ticker}</button>
                      <div className="max-w-44 truncate text-xs text-muted">{x.name}</div>
                      {x.fails.length > 0 && <div className="max-w-72 text-xs text-down">{x.fails.join(" · ")}</div>}
                    </td>
                    <td className="pr-3 font-sans text-xs text-muted">{x.sector}</td>
                    <td className="pr-3">{x.market_cap ? compact(x.market_cap) : "–"}</td>
                    <td className="pr-3">{compact(x.value60)}</td>
                    <td className="pr-3">{x.roe != null ? `${num(x.roe * 100, 0)}%` : "–"}</td>
                    <td className="pr-3">{num(x.pe, 1)}</td>
                    <td className="pr-3">{num(x.nd_ebitda, 1)}</td>
                    <td className="pr-3">{x.dividend_yield != null ? `${num(x.dividend_yield, 1)}%` : "–"}</td>
                    <td className="pr-3">{pct(x.discount_pct, 0)}</td>
                    <td className="pr-3 font-sans">{x.zone ? <Badge cls={ZONE_CLS[x.zone]}>{x.zone}</Badge> : "–"}</td>
                    <td className="pr-3 font-sans"><Badge cls={STATUS_CLS[x.status]}>{x.status}</Badge></td>
                    <td className="font-sans">{x.fails.length === 0 && (x.status === "new" || x.status === "universe") &&
                      <Btn variant="ghost" onClick={() => watch(x.ticker)}>Watch</Btn>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Panel>
  );
}
