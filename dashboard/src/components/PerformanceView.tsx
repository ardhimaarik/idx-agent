"use client";

import { useEffect, useState } from "react";
import { api, num, pct, rp, tone, type Performance } from "@/lib/api";
import { Badge, Panel } from "./ui";
import { Lines, ZONE_CLS } from "./ValueViews";

const ZONES = ["buy", "fair", "above fair"] as const;

function Stat({ label, value, sub, cls = "" }: { label: string; value: string; sub?: string; cls?: string }) {
  return (
    <div>
      <div className="text-xs text-muted">{label}</div>
      <div className={`num text-lg font-semibold ${cls}`}>{value}</div>
      {sub && <div className="num text-xs text-muted">{sub}</div>}
    </div>
  );
}

export function PerformanceView() {
  const [p, setP] = useState<Performance | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api<Performance>("/performance").then(setP).catch((e) => setErr((e as Error).message)); }, []);
  if (err) return <Panel title="Performance"><p className="text-sm text-down">{err}</p></Panel>;
  if (!p) return <Panel title="Performance"><p className="text-sm text-muted">Loading…</p></Panel>;
  const d = p.dca, z = p.zones;
  const gap = d.plan_return_pct != null && d.ihsg_return_pct != null ? d.plan_return_pct - d.ihsg_return_pct : null;
  const young = d.days < 365;

  return (
    <div className="space-y-4">
      <Panel title="Your DCA vs IHSG · same money, same days" right={<span className="text-xs text-muted">{d.days} days of history</span>}>
        {d.contributed === 0 ? <p className="text-sm text-muted">No contributions yet. The first monthly DCA starts the comparison.</p> : (
          <>
            <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
              <Stat label="Money put in" value={rp(d.contributed)} />
              <Stat label="Your plan now" value={rp(d.plan_value)} cls={tone(d.plan_return_pct)}
                sub={`${pct(d.plan_return_pct, 2)}${d.plan_irr_pct != null ? ` · ${pct(d.plan_irr_pct, 1)}/yr` : ""}`} />
              <Stat label="Same money in IHSG" value={rp(d.ihsg_value)} cls={tone(d.ihsg_return_pct)}
                sub={`${pct(d.ihsg_return_pct, 2)}${d.ihsg_irr_pct != null ? ` · ${pct(d.ihsg_irr_pct, 1)}/yr` : ""}`} />
              <Stat label="Plan minus IHSG" value={gap == null ? "–" : `${gap >= 0 ? "+" : ""}${num(gap, 2)} pp`} cls={tone(gap)}
                sub={gap == null ? "" : gap >= 0 ? "ahead of IHSG" : "behind IHSG"} />
            </div>
            {d.series.length >= 2 ? (
              <div className="mt-4">
                <Lines labels={d.series.map((s) => s.date)} series={[
                  { name: "Your plan", values: d.series.map((s) => s.plan), color: "var(--accent)" },
                  { name: "Same money in IHSG", values: d.series.map((s) => s.ihsg), color: "var(--muted)" },
                  { name: "Money put in", values: d.series.map((s) => s.contributed), color: "var(--muted)", dashed: true },
                ]} />
              </div>
            ) : <p className="mt-3 text-xs text-muted">The chart fills in from the daily close snapshots (Mon–Fri 16:20 WIB).</p>}
            <table className="mt-4 w-full text-sm">
              <thead className="text-left text-xs uppercase tracking-wider text-muted">
                <tr><th className="pb-2 font-medium">Month</th><th className="pb-2 font-medium">Put in</th><th className="pb-2 font-medium">IHSG then</th><th className="pb-2 font-medium">That money in IHSG now</th></tr>
              </thead>
              <tbody className="num">
                {d.months.map((m) => (
                  <tr key={m.month} className="border-t border-border">
                    <td className="py-1.5">{m.month}</td><td>{rp(m.contributed)}</td><td>{num(m.ihsg_at, 0)}</td>
                    <td className={tone(m.ihsg_value_now - m.contributed)}>{rp(m.ihsg_value_now)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
        <p className="mt-3 text-xs text-muted">
          Each contribution also &quot;buys&quot; IHSG at that day&apos;s close. Your plan includes dividends and the reserve; IHSG is a price index
          without dividends, so it is understated by roughly its yield (~2–3% a year). Yearly returns appear after 12 months.
          {young && " With under a year of history, the gap mostly reflects luck and fees, not skill."}
        </p>
      </Panel>

      <Panel title="Did buying in the buy zone pay off?" right={<span className="text-xs text-muted">long-term buys, zone at the moment of purchase</span>}>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs uppercase tracking-wider text-muted">
              <tr>{["Zone when bought", "Buys", "Avg return", "Vs IHSG same days", "Beat IHSG", "Avg held"].map((h) =>
                <th key={h} className="pb-2 pr-3 font-medium">{h}</th>)}</tr>
            </thead>
            <tbody className="num">
              {ZONES.map((k) => {
                const s = z.zones[k];
                return (
                  <tr key={k} className="border-t border-border">
                    <td className="py-1.5 pr-3 font-sans"><Badge cls={ZONE_CLS[k]}>{k}</Badge></td>
                    <td className="pr-3">{s.n}</td>
                    <td className={`pr-3 ${tone(s.avg_return_pct)}`}>{pct(s.avg_return_pct, 1)}</td>
                    <td className={`pr-3 ${tone(s.avg_vs_ihsg_pct)}`}>{s.avg_vs_ihsg_pct == null ? "–" : `${s.avg_vs_ihsg_pct >= 0 ? "+" : ""}${num(s.avg_vs_ihsg_pct, 1)} pp`}</td>
                    <td className="pr-3">{s.beat_ihsg_pct == null ? "–" : `${num(s.beat_ihsg_pct, 0)}%`}</td>
                    <td>{s.avg_days == null ? "–" : `${num(s.avg_days, 0)} d`}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-xs text-muted">
          If the valuation model works, &quot;buy&quot; rows should beat &quot;fair&quot; and &quot;above fair&quot; over time. Price returns only (dividends excluded).
          {z.unrecorded > 0 && ` ${z.unrecorded} older buy${z.unrecorded > 1 ? "s were" : " was"} made before zones were recorded and ${z.unrecorded > 1 ? "are" : "is"} not counted.`}
          {" "}Judge it after a year or more and dozens of buys; a few weeks of prices say little.
        </p>
      </Panel>
    </div>
  );
}
