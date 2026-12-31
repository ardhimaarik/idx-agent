"use client";

import { useCallback, useEffect, useState } from "react";
import { api, compact, num, pct, post, when, type Screen } from "@/lib/api";
import { CRITERION, NonShariah, ScoringPanel, SKIP } from "./Ranking";
import { Badge, Btn, Panel } from "./ui";
import { ZONE_CLS } from "./ValueViews";

const STATUS_CLS: Record<string, string> = {
  plan: "bg-accent/15 text-accent", watchlist: "bg-warn/15 text-warn",
};

export function ScreenerView({ openStock }: { openStock: (t: string) => void }) {
  const [res, setRes] = useState<Screen | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const load = useCallback(() => api<Screen>("/screen").then(setRes).catch(() => {}), []);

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
  const plan = res?.plan.stocks;
  const rows = r ? (showAll ? r.rows : r.rows.filter((x) => x.fails.length === 0)) : [];
  return (
    <div className="space-y-4">
    <Panel title="Long-term screener" right={
      <div className="flex items-center gap-3">
        {r && <span className="text-xs text-muted">Last run {when(r.ran_at)}</span>}
        <Btn variant="primary" busy={res?.running} onClick={start}>{res?.running ? "Screening…" : "Run screen"}</Btn>
      </div>
    }>
      <p className="mb-3 text-xs text-muted">
        Every stock → liquid (≥ Rp5 bn/day traded) → market cap ≥ Rp5 T, ROE ≥ 10% (4-year average and latest combined), a fair value, and for non-banks free cash flow
        positive in 3 of 4 years and net debt/EBITDA ≤ 3×. The passing stocks are scored and the best become the plan. Non-Shariah stocks are only shown and used if you allow them in the introduction. Runs automatically the first Monday of June and
        December (after the DES update); a full run takes a few minutes. Nothing is bought until the monthly DCA proposes it. &quot;Watch&quot; starts the 90-day wait for a stock you want outside the plan.
      </p>
      {msg && <p className="mb-3 text-sm text-accent">{msg}</p>}
      {!r ? <p className="text-sm text-muted">{res?.running ? "Running the first screen…" : "No screen yet. Run one."}</p> : (
        <>
          {plan && (
            <div className="mb-4 rounded-md bg-panel-2 px-4 py-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span className="mr-1 font-medium">The plan: {plan.length} stocks</span>
                {plan.map((x) => (
                  <button key={x.ticker} className="rounded-md border border-border px-2 py-0.5 hover:text-accent" onClick={() => openStock(x.ticker)}>
                    <b className="font-semibold">{x.ticker}</b> <span className="num text-xs text-muted">{num(x.final, 0)}</span></button>
                ))}
              </div>
              {(!!res.plan.added?.length || !!res.plan.removed?.length) && <p className="mt-2">Last change: in {res.plan.added?.join(", ") || "none"} · out {res.plan.removed?.join(", ") || "none"}</p>}
              <p className="mt-2 text-xs text-muted">
                Final score = {100 - res.scoring.own_bonus}% company score + {res.scoring.own_bonus} points if you own it in Bibit. The best 12 form the plan: at most 2 per sector and {res.max_commodity} commodity
                stocks, and no new stock above fair value. A plan stock stays until it fails, scores under {res.scoring.weak}, or another scores {res.scoring.gap} points more.
              </p>
            </div>
          )}
          <div className="mb-3 flex items-center gap-4 text-sm">
            <span><b className="num">{r.passed}</b> pass of <span className="num">{r.liquid}</span> liquid · {r.pool === "any" ? "Shariah and non-Shariah" : <><span className="num">{r.des_count}</span> on the DES</>}</span>
            <label className="flex items-center gap-1 text-xs text-muted">
              <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} /> show stocks that failed
            </label>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs uppercase tracking-wider text-muted">
                <tr>{["Ticker", "Final", "Score", "Moat", "Health", "Value", "Sector", "Mkt cap", "Value/day", "ROE avg / now", "PER", "ND/EBITDA", "Yield", "vs fair", "Zone", "Status", ""].map((h, i) =>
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
                    <td className="pr-3 font-semibold">{num(x.final, 0)}{x.owned && <span className="font-sans text-xs font-normal text-muted"> own</span>}{x.des === false && <NonShariah lang="en" />}{x.skips?.map((k) => <span key={k} className="block whitespace-normal font-sans text-xs font-normal text-muted">{SKIP[k].en}</span>)}</td>
                    <td className="pr-3">{num(x.score, 0)}</td>
                    {(["moat", "health", "value"] as const).map((p) => (
                      <td key={p} className="pr-3 text-muted" title={res.pillars[p].filter((k) => x.points[k] != null).map((k) => `${CRITERION[k].en}: ${num(x.points[k], 0)}/100`).join("\n")}>{x.pillars[p] == null ? "–" : num(x.pillars[p], 0)}</td>))}
                    <td className="pr-3 font-sans text-xs text-muted">{x.sector}</td>
                    <td className="pr-3">{x.market_cap ? compact(x.market_cap) : "–"}</td>
                    <td className="pr-3">{compact(x.value60)}</td>
                    <td className="pr-3">{x.roe_avg != null ? `${num(x.roe_avg * 100, 0)}%` : "–"} / {x.roe != null ? `${num(x.roe * 100, 0)}%` : "–"}</td>
                    <td className="pr-3">{num(x.pe, 1)}</td>
                    <td className="pr-3">{num(x.nd_ebitda, 1)}</td>
                    <td className="pr-3">{x.dividend_yield != null ? `${num(x.dividend_yield, 1)}%` : "–"}</td>
                    <td className="pr-3">{pct(x.discount_pct, 0)}</td>
                    <td className="pr-3 font-sans">{x.zone ? <Badge cls={ZONE_CLS[x.zone]}>{x.zone}</Badge> : "–"}</td>
                    <td className="pr-3 font-sans">{x.status && <Badge cls={STATUS_CLS[x.status]}>{x.status}</Badge>}</td>
                    <td className="font-sans">{x.fails.length === 0 && !x.status &&
                      <Btn variant="ghost" onClick={() => watch(x.ticker)}>Watch</Btn>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Panel>
    {res && <ScoringPanel screen={res} onSaved={setRes} />}
    </div>
  );
}
