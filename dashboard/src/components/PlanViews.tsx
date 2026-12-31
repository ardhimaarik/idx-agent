"use client";

import { useEffect, useState } from "react";
import { Check, ShieldAlert, X } from "lucide-react";
import {
  api, num, pct, post, rp, tone, when,
  type Health, type JournalEntry, type Plan, type Proposal, type Valuation,
} from "@/lib/api";
import { Badge, Btn, Panel, Stat } from "./ui";
import { ZONE_CLS } from "./ValueViews";

type RunFn = (key: string, fn: () => Promise<unknown>, ok?: (r: any) => string) => Promise<void>;

const BUCKET_COLOR: Record<string, string> = {
  core: "var(--accent)", defensive: "#2fb67c", cyclical: "#f0b429", value: "#a970ff",
  reserve: "#7a8699", cash: "#4a5466", swing: "#e5675d",
};

export function useLoad<T>(path: string, tick: number): [T | null, string | null] {
  const [data, setData] = useState<T | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    api<T>(path).then((d) => { if (live) { setData(d); setErr(null); } }).catch((e) => live && setErr((e as Error).message));
    return () => { live = false; };
  }, [path, tick]);
  return [data, err];
}

/** Actual vs target bar: filled = actual, tick mark = target. */
function TargetBar({ actual, target, max = 60, color = "var(--accent)" }: { actual: number; target: number; max?: number; color?: string }) {
  const w = (v: number) => `${Math.min(100, Math.max(0, (v / max) * 100))}%`;
  return (
    <div className="relative h-2 w-full rounded-full bg-panel-2">
      <div className="absolute inset-y-0 left-0 rounded-full" style={{ width: w(actual), background: color }} />
      {target > 0 && <div className="absolute -top-1 h-4 w-0.5 bg-text" style={{ left: w(target) }} title={`target ${target}%`} />}
    </div>
  );
}

/* ------------------------------------------------------------------ Plan */

const DOT: Record<string, string> = { ok: "bg-up", warn: "bg-warn", error: "bg-down" };

export function HealthPanel({ tick }: { tick: number }) {
  const [h] = useLoad<Health>("/health", tick);
  const [open, setOpen] = useState(false);
  if (!h) return null;
  const bad = h.checks.filter((c) => c.status !== "ok");
  const show = open || h.status === "error" ? h.checks : bad;
  return (
    <Panel title="Data health" right={
      <button onClick={() => setOpen(!open)} className="flex items-center gap-1.5 text-xs text-muted hover:text-text">
        <span className={`h-2 w-2 rounded-full ${DOT[h.status]}`} />
        {h.status === "ok" ? "All good" : `${bad.length} to check`} · {open ? "hide" : "show all"}
      </button>
    }>
      {show.length === 0 ? <p className="text-xs text-muted">Prices, IHSG, the Shariah list, jobs, AI and Telegram are all fine.</p> : (
        <ul className="space-y-1.5 text-sm">
          {show.map((c) => (
            <li key={c.name} className="flex items-start gap-2">
              <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${DOT[c.status]}`} />
              <span><b className="font-medium">{c.name}</b> <span className="text-muted">· {c.detail}</span>
                {c.items && c.items.length > 0 && (
                  <span className="mt-0.5 block text-xs text-muted">{c.items.map((i) => `${i.ticker}: ${i.why}`).join(" · ")}</span>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

export function PlanView({ tick, run, busy, openStock }: { tick: number; run: RunFn; busy: string | null; openStock: (t: string) => void }) {
  const [plan, err] = useLoad<Plan>("/plan", tick);
  const [vals] = useLoad<Valuation[]>("/valuation", 0); // slow on first load (~30 s), cached 6 h server-side
  if (err) return <div className="text-sm text-down">{err}</div>;
  if (!plan) return <div className="text-muted">Loading plan…</div>;
  const rs = plan.reserve_state;
  const ms = rs.market;
  const level = ms?.level ?? 0;
  const model = plan.holdings.filter((h) => h.in_model || h.lots > 0);

  return (
    <>
      {plan.universe.unverified > 0 && (
        <div className="flex items-start gap-2 rounded-md border border-warn/40 bg-warn/10 px-4 py-3 text-sm text-warn">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{plan.universe.unverified} of {plan.universe.count} rows in <code>backend/plan/{plan.universe.file}</code> are an
            unverified seed. Check them against the OJK Daftar Efek Syariah (May/Nov) and ISSI/JII70, then set <code>verified=1</code>.</span>
        </div>
      )}

      <div className={`flex flex-wrap items-center gap-2 rounded-md border px-4 py-2 text-xs ${plan.universe.sync?.ok === false ? "border-warn/40 bg-warn/10 text-warn" : "border-border text-muted"}`}>
        <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
        <span className="flex-1">
          Shariah list: {plan.universe.sync?.decree ? <>OJK DES <b>{plan.universe.sync.decree}</b></> : "not synced yet"}
          {plan.universe.sync?.checked_at && <> · checked {when(plan.universe.sync.checked_at)}</>}
          {plan.universe.sync?.ok === false && <> · last check failed: {plan.universe.sync.result?.split("\n")[0]}</>}
          {" "}· auto-checks every Monday 07:00 WIB
        </span>
        <Btn busy={busy === "des_sync"} onClick={() => run("des_sync", () => post<{ report: string }>("/jobs/des_sync"), (r) => r.report.split("\n")[0])}>Sync DES now</Btn>
      </div>

      <HealthPanel tick={tick} />

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Stat label="NAV" value={rp(plan.nav)} sub={`${pct(plan.return_pct)} on invested`} subTone={tone(plan.return_pct)} />
        <Stat label="Invested" value={rp(plan.invested)} sub={`DCA ${rp(plan.dca.monthly_contribution)}/mo`} />
        <Stat label="Tactical reserve" value={rp(rs.balance)} sub={`${num(rs.pct_nav, 1)}% · target ${rs.target_pct}%`} />
        <Stat label="Cash carry-forward" value={rp(plan.cash)} sub={`${num(plan.nav ? (plan.cash / plan.nav) * 100 : 0, 1)}% of NAV`} />
        <Stat label="Holdings" value={`${plan.counts.holdings}`} sub={`target ${plan.counts.min}–${plan.counts.max} · ${plan.pending_proposals} pending`}
          subTone={plan.pending_proposals ? "text-warn" : undefined} />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Buckets — actual vs target">
          <ul className="space-y-3">
            {plan.buckets.map((b) => (
              <li key={b.bucket}>
                <div className="mb-1 flex items-baseline justify-between text-sm">
                  <span className="flex items-center gap-2">
                    <span className="h-2.5 w-2.5 rounded-sm" style={{ background: BUCKET_COLOR[b.bucket] }} />{b.label}
                  </span>
                  <span className="num text-xs text-muted">
                    <span className="text-text">{num(b.actual_pct, 1)}%</span>{b.target_pct > 0 && ` / ${b.target_pct}%`} · {rp(b.value)}
                  </span>
                </div>
                <TargetBar actual={b.actual_pct} target={b.target_pct} color={BUCKET_COLOR[b.bucket]} />
              </li>
            ))}
          </ul>
        </Panel>

        <Panel title="Reserve & market regime" right={<Badge cls={level >= 2 ? "bg-down/15 text-down" : level === 1 ? "bg-warn/15 text-warn" : ""}>L{level}</Badge>}>
          {ms ? (
            <div className="num mb-4 grid grid-cols-3 gap-3 text-sm">
              <div><div className="text-xs text-muted">IHSG</div>{num(ms.close)}<div className="text-xs text-muted">{ms.as_of}</div></div>
              <div><div className="text-xs text-muted">From ATH</div><span className="text-down">-{num(ms.drawdown_pct, 1)}%</span><div className="text-xs text-muted">ATH {num(ms.ath)} · {ms.ath_date}</div></div>
              <div><div className="text-xs text-muted">vs 200-DMA</div><span className={tone(ms.vs_sma200_pct)}>{pct(ms.vs_sma200_pct, 1)}</span><div className="text-xs text-muted">{num(ms.sma200)}</div></div>
            </div>
          ) : <p className="mb-4 text-sm text-warn">IHSG data unavailable — no deployment decisions are made without data.</p>}
          <table className="w-full text-sm">
            <thead className="text-left text-xs uppercase tracking-wider text-muted">
              <tr><th className="pb-1 font-medium">Level</th><th className="pb-1 font-medium">Trigger</th><th className="pb-1 font-medium">Deploy</th><th className="pb-1 font-medium">Into</th></tr>
            </thead>
            <tbody>
              {rs.ladder.map((l) => (
                <tr key={l.level} className={`border-t border-border ${l.level === level ? "font-semibold text-text" : "text-muted"}`}>
                  <td className="py-1.5">L{l.level}{l.level === level && " ●"}</td><td>{l.rule}</td>
                  <td className="num">{l.cumulative_pct}%</td><td className="text-xs">{l.buckets.join(", ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-3 text-xs text-muted">
            {rs.episode_active
              ? `Bear episode active · episode reserve ${rp(rs.episode_start_balance)} · deployed ${rp(rs.deployed)}. Max 25% per week.`
              : "No bear episode. DCA keeps the reserve at its target."}
            {ms?.suspended && " Deployment suspended: IHSG is >20% above its 200-DMA."}
            {" "}Foreign flow: {rs.foreign_flow}.
          </p>
        </Panel>
      </div>

      <Panel title="Holdings vs target" right={
        <div className="flex items-center gap-2">
          <span className="text-xs text-muted">
            DCA {plan.dca.this_month_done ? `done for ${plan.dca.last_month}` : `due (business day ${plan.dca.business_day}/${plan.dca.window_days})`}
          </span>
          <Btn variant="primary" busy={busy === "dca"} onClick={() => run("dca", () => post<{ report: string }>("/jobs/dca"), (r) => r.report.split("\n")[0])}>Run DCA</Btn>
        </div>
      }>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs uppercase tracking-wider text-muted">
              <tr>{["Ticker", "Bucket", "Sector", "Target", "Actual", "Drift", "", "Lots", "P/L", "Value", "Shariah"].map((h, i) => <th key={i} className="pb-2 pr-4 font-medium">{h}</th>)}</tr>
            </thead>
            <tbody className="num">
              {model.map((h) => (
                <tr key={h.ticker} className="border-t border-border">
                  <td className="py-2 pr-4 font-sans">
                    <button className="font-semibold hover:text-accent" onClick={() => openStock(h.ticker)}>{h.ticker}</button>
                    <div className="max-w-40 truncate text-xs text-muted">{h.name}</div>
                    {h.buy_pause && <span title={h.buy_pause}><Badge cls="bg-warn/15 text-warn">buys paused</Badge></span>}
                  </td>
                  <td className="pr-4"><Badge>{h.bucket}</Badge></td>
                  <td className="pr-4 font-sans text-xs text-muted">{h.sector}</td>
                  <td className="pr-4">{h.target_pct ? `${num(h.target_pct, 0)}%` : "–"}</td>
                  <td className="pr-4">{num(h.actual_pct, 1)}%</td>
                  <td className={`pr-4 ${h.drift_pp < -1 ? "text-warn" : h.drift_pp > 3 ? "text-down" : "text-muted"}`}>{pct(h.drift_pp, 1).replace("%", "pp")}</td>
                  <td className="w-28 pr-4"><TargetBar actual={h.actual_pct} target={h.target_pct} max={15} color={BUCKET_COLOR[h.bucket]} /></td>
                  <td className="pr-4">{h.lots || "–"}{h.pending > 0 && <span className="ml-1 text-xs text-warn">+{h.pending}p</span>}</td>
                  <td className={`pr-4 ${tone(h.unrealized_pct)}`}>{pct(h.unrealized_pct, 1)}</td>
                  <td className="pr-4 font-sans">{(() => {
                    const v = vals?.find((x) => x.ticker === h.ticker);
                    if (!vals) return <span className="text-xs text-muted">…</span>;
                    if (!v?.zone) return <span className="text-xs text-muted" title={v?.notes.join(" · ")}>n/a</span>;
                    return <span title={`fair ${rp(v.fair ?? 0)} · buy below ${rp(v.buy_below ?? 0)}`}><Badge cls={ZONE_CLS[v.zone]}>{v.zone}</Badge></span>;
                  })()}</td>
                  <td className="font-sans">
                    {!h.eligible ? <Badge cls="bg-down/15 text-down">not eligible</Badge>
                      : h.verified ? <Badge cls="bg-up/15 text-up">DES ✓</Badge> : <Badge cls="bg-warn/15 text-warn">seed</Badge>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-xs text-muted">
          Limits: stock ≤ {plan.limits.max_stock_cost_pct}% at cost / {plan.limits.max_stock_mv_pct}% at market · sector ≤ {plan.limits.max_sector_pct}% ·
          bucket ≤ {plan.limits.max_bucket_pct}% · {plan.limits.sell_cooldown_days}-day sell cooling-off · {plan.limits.quarantine_days}-day quarantine for names outside the plan.
          The stocks and targets come from the last screen (Screener page).
        </p>
      </Panel>

      <Panel title="Sector exposure">
        {plan.sectors.length === 0 ? <p className="text-sm text-muted">No holdings yet — run the DCA plan.</p> : (
          <ul className="grid gap-x-8 gap-y-3 md:grid-cols-2">
            {plan.sectors.map((s) => (
              <li key={s.sector}>
                <div className="mb-1 flex justify-between text-sm"><span>{s.sector}</span>
                  <span className={`num text-xs ${s.actual_pct > s.cap_pct ? "text-down" : "text-muted"}`}>{num(s.actual_pct, 1)}% / cap {s.cap_pct}%</span></div>
                <TargetBar actual={s.actual_pct} target={s.cap_pct} max={40} color={s.actual_pct > s.cap_pct ? "var(--down)" : "var(--accent)"} />
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </>
  );
}

/* ------------------------------------------------------------------ Proposals */

const statusCls = (s: string) =>
  s === "EXECUTED" ? "bg-up/15 text-up" : s === "FAILED" || s === "REJECTED" ? "bg-down/15 text-down" : s === "PENDING" ? "bg-warn/15 text-warn" : "";

function RightsForm({ run, busy }: { run: RunFn; busy: string | null }) {
  const [f, setF] = useState({ ticker: "", old: "", new: "", price: "" });
  const field = (k: keyof typeof f, label: string, w: string) => (
    <label className="space-y-1">
      <span className="block text-xs text-muted">{label}</span>
      <input value={f[k]} onChange={(e) => setF({ ...f, [k]: k === "ticker" ? e.target.value.toUpperCase() : e.target.value })}
        className={`num ${w} rounded-md border border-border bg-panel-2 px-2 py-1.5 text-sm outline-none focus:border-accent`} />
    </label>
  );
  const submit = () => run("rights", () => post<Proposal>("/rights", { ticker: f.ticker, old: Number(f.old), new: Number(f.new), price: Number(f.price) }),
    (p: Proposal) => `Rights proposal ${p.ticket}: ${p.lots} lot(s) at ${rp(p.est_price)}`);
  return (
    <Panel title="Rights issue (HMETD)" right={<span className="text-xs text-muted">Yahoo doesn&apos;t report these: enter them when announced</span>}>
      <div className="flex flex-wrap items-end gap-3">
        {field("ticker", "Ticker", "w-24")}
        {field("old", "Per … shares held", "w-28")}
        {field("new", "… new shares", "w-28")}
        {field("price", "Exercise price (Rp)", "w-36")}
        <Btn variant="primary" busy={busy === "rights"} onClick={submit}>Create exercise proposal</Btn>
      </div>
      <p className="mt-2 text-xs text-muted">E.g. 4 : 1 at Rp1,500 = 1 new share per 4 held. Only whole lots are exercised; approving buys them at the exercise price
        (plan guards apply, no fee). Reject or let it expire to let the rights lapse.</p>
    </Panel>
  );
}

export function ProposalsView({ tick, run, busy, openStock }: { tick: number; run: RunFn; busy: string | null; openStock: (t: string) => void }) {
  const [rows, err] = useLoad<Proposal[]>("/proposals?limit=200", tick);
  if (err) return <div className="text-sm text-down">{err}</div>;
  if (!rows) return <div className="text-muted">Loading…</div>;
  const pending = rows.filter((r) => r.status === "PENDING");
  const history = rows.filter((r) => r.status !== "PENDING");
  const batches = [...new Set(pending.map((p) => p.batch))];

  return (
    <>
      <RightsForm run={run} busy={busy} />
      <Panel title={`Awaiting approval (${pending.length})`} right={<span className="text-xs text-muted">Guards run again when you approve · paper only</span>}>
        {pending.length === 0 ? <p className="text-sm text-muted">Nothing pending. The DCA planner, reserve tranches, exit checks and Claude create proposals here.</p> : (
          <div className="space-y-5">
            {batches.map((b) => {
              const items = pending.filter((p) => p.batch === b);
              const total = items.reduce((a, p) => a + p.est_value, 0);
              return (
                <div key={b || "none"}>
                  <div className="mb-2 flex flex-wrap items-center gap-2">
                    <span className="font-semibold">{b || "Unbatched"}</span>
                    <span className="num text-xs text-muted">{items.length} orders · ≈{rp(total)}</span>
                    {b && items.length > 1 && (
                      <Btn variant="primary" busy={busy === `batch-${b}`} onClick={() => run(`batch-${b}`, () => post<Proposal[]>(`/proposals/batch/${b}/approve`),
                        (r: Proposal[]) => `${r.filter((x) => x.status === "EXECUTED").length}/${r.length} executed`)}>
                        <Check className="h-3.5 w-3.5" />Approve batch
                      </Btn>
                    )}
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                      <tbody className="num">
                        {items.map((p) => (
                          <tr key={p.id} className="border-t border-border">
                            <td className="py-2 pr-3 text-xs text-muted">{p.ticket}</td>
                            <td className="pr-3"><Badge cls={p.side === "BUY" ? "bg-up/15 text-up" : "bg-down/15 text-down"}>{p.side}</Badge></td>
                            <td className="pr-3 font-sans"><button className="font-semibold hover:text-accent" onClick={() => openStock(p.ticker)}>{p.ticker}</button></td>
                            <td className="pr-3">{p.lots} lot</td>
                            <td className="pr-3">≈{rp(p.est_value)}</td>
                            <td className="pr-3"><Badge>{p.bucket}</Badge></td>
                            <td className="min-w-64 pr-3 font-sans text-xs text-muted">{p.kind} · {p.reason}</td>
                            <td className="text-right whitespace-nowrap">
                              <Btn busy={busy === `pa-${p.id}`} onClick={() => run(`pa-${p.id}`, () => post<Proposal>(`/proposals/${p.id}/approve`),
                                (r: Proposal) => `${r.ticket} ${r.status}: ${r.result}`)}><Check className="h-3.5 w-3.5" /></Btn>{" "}
                              <Btn variant="ghost" busy={busy === `pr-${p.id}`} onClick={() => run(`pr-${p.id}`, () => post<Proposal>(`/proposals/${p.id}/reject`),
                                (r: Proposal) => `${r.ticket} rejected`)}><X className="h-3.5 w-3.5" /></Btn>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Panel>

      <Panel title="History">
        {history.length === 0 ? <p className="text-sm text-muted">No decided proposals yet.</p> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs uppercase tracking-wider text-muted">
                <tr>{["Ticket", "Decided", "Side", "Ticker", "Lots", "Status", "Result"].map((h) => <th key={h} className="pb-2 pr-3 font-medium">{h}</th>)}</tr>
              </thead>
              <tbody className="num">
                {history.map((p) => (
                  <tr key={p.id} className="border-t border-border">
                    <td className="py-2 pr-3 text-xs text-muted">{p.ticket}</td>
                    <td className="pr-3 text-xs text-muted">{p.decided_at ? when(p.decided_at) : "–"}</td>
                    <td className="pr-3">{p.side}</td>
                    <td className="pr-3 font-sans font-semibold">{p.ticker}</td>
                    <td className="pr-3">{p.lots}</td>
                    <td className="pr-3"><Badge cls={statusCls(p.status)}>{p.status}</Badge></td>
                    <td className="font-sans text-xs text-muted">{p.result} <span className="opacity-70">· {p.decided_by}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </>
  );
}

/* ------------------------------------------------------------------ Journal */

const KINDS: { id: string; label: string; hint: string }[] = [
  { id: "thesis", label: "Thesis", hint: "Why you own it, what the business must keep doing, fair-value view." },
  { id: "sell_intent", label: "Sell intent", hint: "Starts the cooling-off clock. The broker refuses the sell until it is old enough." },
  { id: "review", label: "Review", hint: "Weekly / monthly / quarterly review notes." },
  { id: "note", label: "Note", hint: "Anything else worth remembering." },
];

export function JournalView({ tick, run, busy }: { tick: number; run: RunFn; busy: string | null }) {
  const [rows, err] = useLoad<JournalEntry[]>("/journal?limit=200", tick);
  const [kind, setKind] = useState("thesis");
  const [filter, setFilter] = useState("");
  const shown = (rows ?? []).filter((r) => !filter || r.ticker === filter.toUpperCase() || r.kind === filter);

  return (
    <div className="grid gap-4 lg:grid-cols-[22rem_1fr]">
      <Panel title="New entry">
        <form className="space-y-3 text-sm" onSubmit={(e) => {
          e.preventDefault();
          const form = e.currentTarget;
          const f = new FormData(form);
          const body = { kind, ticker: String(f.get("ticker") ?? "").trim().toUpperCase(), text: String(f.get("text") ?? "").trim(),
            emotion: String(f.get("emotion") ?? ""), change_mind: String(f.get("change_mind") ?? "") };
          if (!body.text) return;
          run("journal", () => post("/journal", body), () => kind === "sell_intent" ? `Sell intent for ${body.ticker} journaled — cooling-off started` : "Journaled")
            .then(() => form.reset());
        }}>
          <div className="flex flex-wrap gap-1">
            {KINDS.map((k) => (
              <button type="button" key={k.id} onClick={() => setKind(k.id)}
                className={`rounded-md px-2.5 py-1 text-xs font-medium ${kind === k.id ? "bg-accent text-white" : "border border-border bg-panel-2 text-muted"}`}>{k.label}</button>
            ))}
          </div>
          <p className="text-xs text-muted">{KINDS.find((k) => k.id === kind)?.hint}</p>
          <input name="ticker" placeholder={kind === "sell_intent" ? "Ticker (required)" : "Ticker (optional)"} required={kind === "sell_intent"}
            className="w-full rounded-md border border-border bg-panel-2 px-3 py-2 uppercase outline-none placeholder:normal-case" />
          <textarea name="text" rows={5} required placeholder="What and why…" className="w-full rounded-md border border-border bg-panel-2 px-3 py-2 outline-none" />
          <input name="emotion" placeholder="How do you feel? (calm, fear, FOMO…)" className="w-full rounded-md border border-border bg-panel-2 px-3 py-2 outline-none" />
          <input name="change_mind" placeholder="What would change your mind?" className="w-full rounded-md border border-border bg-panel-2 px-3 py-2 outline-none" />
          <button type="submit" disabled={busy === "journal"} className="w-full rounded-md bg-accent px-3 py-2 font-medium text-white disabled:opacity-50">Save entry</button>
        </form>
      </Panel>

      <Panel title="Journal" right={
        <input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter ticker / kind"
          className="w-40 rounded-md border border-border bg-panel-2 px-2 py-1 text-xs outline-none" />
      }>
        {err && <p className="text-sm text-down">{err}</p>}
        {shown.length === 0 ? <p className="text-sm text-muted">No entries yet. Write a thesis for each holding — it is what you will judge exit triggers against.</p> : (
          <ul className="space-y-3">
            {shown.map((r) => (
              <li key={r.id} className="border-b border-border pb-3 last:border-0">
                <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
                  <span className="num">{when(r.created_at)}</span>
                  <Badge cls={r.kind === "sell_intent" ? "bg-down/15 text-down" : r.kind === "thesis" ? "bg-up/15 text-up" : ""}>{r.kind.replace("_", " ")}</Badge>
                  {r.ticker && <span className="font-semibold text-text">{r.ticker}</span>}
                </div>
                <p className="mt-1 text-sm whitespace-pre-wrap">{r.text}</p>
                {(r.emotion || r.change_mind) && (
                  <p className="mt-1 text-xs text-muted">{r.emotion && <>Feeling: {r.emotion}. </>}{r.change_mind && <>Would change my mind: {r.change_mind}</>}</p>
                )}
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </div>
  );
}
