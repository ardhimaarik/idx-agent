"use client";

import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import ReactMarkdown from "react-markdown";
import {
  Activity, Bell, BookOpen, Briefcase, Brain, ChevronDown, ClipboardCheck, House, Landmark, LineChart, NotebookPen, Play, RefreshCw, Search,
  CircleHelp, Dices, Footprints, ScanSearch, Settings as SettingsIcon, TrendingUp, Wallet, Signal as SignalIcon, Trash2,
} from "lucide-react";
import {
  api, compact, num, pct, post, rp, tone, when,
  type Alert, type EquityPoint, type Market, type Order, type Portfolio, type Research, type ResearchItem,
  type Signal, type Status, type StockDetail,
} from "@/lib/api";
import { CandleChart, EquityChart } from "./Charts";
import { Badge, Btn, Panel, Stat } from "./ui";
import { JournalView, PlanView, ProposalsView } from "./PlanViews";
import { SettingsView, SimulationSettings } from "./SettingsView";
import { BibitView } from "./BibitView";
import { GuideView } from "./GuideView";
import { HomeView } from "./HomeView";
import { PerformanceView } from "./PerformanceView";
import { ScreenerView } from "./ScreenerView";
import { WizardView, wizardDone } from "./WizardView";
import { ResearchHistory, ResearchScorecard, SimulatorView, ValuationPanel } from "./ValueViews";

export type View = "home" | "wizard" | "plan" | "proposals" | "journal" | "overview" | "signals" | "stock" | "research" | "market" | "orders" | "settings" | "simulator" | "screener" | "guide" | "performance" | "bibit";

type NavItem = { id: View; label: string; icon: typeof Activity };
const HOME: NavItem = { id: "home", label: "Home", icon: House };
const GROUPS: { label: string; items: NavItem[] }[] = [
  { label: "Strategy", items: [
    { id: "plan", label: "Plan", icon: Landmark },
    { id: "proposals", label: "Proposals", icon: ClipboardCheck },
    { id: "screener", label: "Screener", icon: ScanSearch },
    { id: "simulator", label: "Simulator", icon: Dices },
    { id: "journal", label: "Journal", icon: NotebookPen },
  ] },
  { label: "Portfolio", items: [
    { id: "overview", label: "Paper account", icon: Briefcase },
    { id: "bibit", label: "Bibit", icon: Wallet },
    { id: "performance", label: "Performance", icon: TrendingUp },
    { id: "orders", label: "Orders", icon: BookOpen },
  ] },
  { label: "Research", items: [
    { id: "stock", label: "Stock", icon: LineChart },
    { id: "research", label: "AI research", icon: Brain },
    { id: "market", label: "Market", icon: Activity },
    { id: "signals", label: "Signals", icon: SignalIcon },
  ] },
];
const FOOT: NavItem[] = [
  { id: "wizard", label: "Introduction", icon: Footprints },
  { id: "settings", label: "Settings", icon: SettingsIcon },
  { id: "guide", label: "Guide / Panduan", icon: CircleHelp },
];
const SHARIAH_ONLY: View[] = ["home", "wizard", "plan", "proposals", "journal", "screener", "performance", "bibit", "simulator"];

const verdictCls = (v: string) =>
  v === "BUY" ? "bg-up/15 text-up" : v === "SELL" || v === "AVOID" ? "bg-down/15 text-down" : "bg-warn/15 text-warn";

const VIEWS = new Set<string>([HOME, ...GROUPS.flatMap((g) => g.items), ...FOOT].map((n) => n.id));
const onHash = (cb: () => void) => { window.addEventListener("hashchange", cb); return () => window.removeEventListener("hashchange", cb); };

/** The open page lives in the address (#screener, #stock/BBRI, #wizard/2), so Back, refresh and bookmarks work. */
function usePage(): [View, string, (page: string) => void] {
  const hash = useSyncExternalStore(onHash, () => window.location.hash.slice(1), () => "");
  const [name, arg = ""] = hash.split("/");
  const go = useCallback((page: string) => { window.location.hash = page; window.scrollTo(0, 0); }, []);
  return [VIEWS.has(name) ? name as View : "home", arg, go];
}

export default function Terminal() {
  const [view, arg, setView] = usePage();
  const [openGroup, setOpenGroup] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const [pending, setPending] = useState(0);
  const [status, setStatus] = useState<Status | null>(null);
  const [pf, setPf] = useState<Portfolio | null>(null);
  const [equity, setEquity] = useState<EquityPoint[]>([]);
  const [signals, setSignals] = useState<Signal[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [orders, setOrders] = useState<Order[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [lastTicker, setLastTicker] = useState("BBCA");
  const ticker = view === "stock" && /^[A-Z0-9]{2,8}$/.test(arg) ? arg : lastTicker;

  const refresh = useCallback(async () => {
    try {
      const [s, p, e, sg, al, od] = await Promise.all([
        api<Status>("/status"), api<Portfolio>("/portfolio"), api<EquityPoint[]>("/equity"),
        api<Signal[]>("/signals"), api<Alert[]>("/alerts"), api<Order[]>("/orders"),
      ]);
      setStatus(s); setPf(p); setEquity(e); setSignals(sg); setAlerts(al); setOrders(od); setError(null);
      if (s.shariah) setPending((await api<unknown[]>("/proposals?status=PENDING")).length);
      setTick((t) => t + 1);
    } catch (e) {
      setError(`Backend unreachable — start it with \`uv run idx-agent serve\` in backend/. (${(e as Error).message})`);
    }
  }, []);

  useEffect(() => {
    // Initial load + polling; refresh() only calls setState after its fetches resolve.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    refresh();
    const id = setInterval(refresh, 60_000);
    return () => clearInterval(id);
  }, [refresh]);

  // First visit in this browser: start with the wizard, unless the address asks for a page. No extra Back step.
  useEffect(() => { if (!window.location.hash && !wizardDone()) window.location.replace("#wizard"); }, []);

  const run = async (key: string, fn: () => Promise<unknown>, ok?: (r: any) => string) => {
    setBusy(key);
    try {
      const r = await fn();
      setToast(ok ? ok(r) : "Done");
      await refresh();
    } catch (e) {
      setToast(`⚠️ ${(e as Error).message}`);
    } finally {
      setBusy(null);
      setTimeout(() => setToast(null), 6000);
    }
  };

  const openStock = (t: string) => { setLastTicker(t); setView(`stock/${t}`); };
  const shariah = status?.shariah ?? true;
  const current: View = !shariah && SHARIAH_ONLY.includes(view) ? "overview" : view;
  const foot = FOOT.filter((n) => shariah || !SHARIAH_ONLY.includes(n.id));
  const groups = GROUPS.map((g) => ({ ...g, items: g.items.filter((n) =>
    shariah ? n.id !== "signals" || (status?.limits.swing_allocation_pct ?? 0) > 0 : !SHARIAH_ONLY.includes(n.id)) })).filter((g) => g.items.length);
  const badge = (n: number) => n > 0 && <span className="num ml-auto rounded-full bg-warn/20 px-1.5 text-[11px] font-semibold text-warn">{n}</span>;
  const navItem = (n: NavItem) => (
    <button key={n.id} onClick={() => n.id === "stock" ? openStock(ticker) : setView(n.id)} aria-current={current === n.id ? "page" : undefined}
      className={`mb-0.5 flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-sm ${current === n.id ? "bg-panel-2 font-semibold text-text" : "text-muted hover:text-text"}`}>
      <n.icon className="h-4 w-4" />{n.label}{n.id === "proposals" && badge(pending)}
    </button>
  );
  const job = (name: string, label: string) => (
    <Btn busy={busy === name} onClick={() => run(name, () => post<{ report: string }>(`/jobs/${name}`), (r) => r.report.split("\n")[0])}>{label}</Btn>
  );

  return (
    <div className="flex min-h-screen">
      <nav className="sticky top-0 hidden h-screen w-52 shrink-0 flex-col overflow-y-auto border-r border-border bg-panel p-3 md:flex">
        <div className="mb-6 px-2 pt-1">
          <div className="text-lg font-bold tracking-tight"><span className="text-accent">IDX</span> Agent</div>
          <div className="text-xs text-muted">{shariah ? "Shariah DCA · paper · BEI" : "Paper trading · BEI"}</div>
        </div>
        {shariah && navItem(HOME)}
        {groups.map((g) => {
          const active = g.items.some((n) => n.id === current);
          const open = active || openGroup === g.label;
          return (
            <div key={g.label}>
              <button aria-expanded={open} onClick={() => setOpenGroup(openGroup === g.label ? null : g.label)}
                className="mt-1 flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-sm font-medium hover:bg-panel-2">
                {g.label}{!open && g.items.some((n) => n.id === "proposals") && badge(pending)}
                <ChevronDown className={`h-4 w-4 text-muted ${!open && pending > 0 && g.label === "Strategy" ? "" : "ml-auto"} ${open ? "" : "-rotate-90"}`} />
              </button>
              {open && <div className="pl-2">{g.items.map(navItem)}</div>}
            </div>
          );
        })}
        <div className="mt-3 border-t border-border pt-3">{foot.map(navItem)}</div>
        <div className="mt-auto space-y-1.5 px-2 pt-4 text-xs text-muted">
          <Dot on={!!status?.market_open} label={status?.market_open ? "Market open" : "Market closed"} />
          <Dot on={!!status?.agent_enabled} label={status?.agent_enabled ? `AI · ${status.llm?.provider ?? "anthropic"} · ${status.model}` : "AI off (no API key)"} />
          <Dot on={!!status?.telegram_enabled} label={status?.telegram_enabled ? "Telegram on" : "Telegram off"} />
          {(!status?.agent_enabled || !status?.telegram_enabled) && (
            <button onClick={() => setView("settings")} className="text-accent hover:underline">Set up keys →</button>
          )}
        </div>
      </nav>

      <main className="min-w-0 flex-1">
        <header className="sticky top-0 z-10 flex flex-wrap items-center gap-2 border-b border-border bg-bg/90 px-4 py-3 backdrop-blur md:px-6">
          <select aria-label="Page" value={current} onChange={(e) => e.target.value === "stock" ? openStock(ticker) : setView(e.target.value)}
            className="w-full rounded-md border border-border bg-panel px-2 py-2 text-sm font-medium md:hidden">
            {shariah && <option value="home">Home</option>}
            {groups.map((g) => (
              <optgroup key={g.label} label={g.label}>
                {g.items.map((n) => <option key={n.id} value={n.id}>{n.label}{n.id === "proposals" && pending > 0 ? ` (${pending})` : ""}</option>)}
              </optgroup>
            ))}
            {foot.map((n) => <option key={n.id} value={n.id}>{n.label}</option>)}
          </select>
          <form className="flex items-center gap-1.5 rounded-md border border-border bg-panel px-2" onSubmit={(e) => {
            e.preventDefault();
            const t = String(new FormData(e.currentTarget).get("q") ?? "").trim().toUpperCase();
            if (t) openStock(t);
          }}>
            <Search className="h-4 w-4 text-muted" />
            <input name="q" placeholder="Ticker, e.g. BBRI" className="w-36 bg-transparent py-1.5 text-sm uppercase outline-none placeholder:normal-case" />
          </form>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            {status && (
              <select value={status.profile} title="Strategy profile (same paper account)"
                className="rounded-md border border-border bg-panel px-2 py-1.5 text-sm"
                onChange={(e) => {
                  const p = e.target.value;
                  const msg = p === "legacy"
                    ? "Switch to the legacy LQ45/swing profile? Shariah checks (DES whitelist, caps, cooling-off) stop applying to orders. Same paper account."
                    : "Switch to the Shariah DCA profile? Shariah checks apply to every order again. Same paper account.";
                  if (window.confirm(msg)) run("profile", () => post("/settings", { profile: p }), () => `Profile: ${p}`);
                }}>
                <option value="shariah_dca">Shariah DCA</option>
                <option value="legacy">Legacy (LQ45 + swing)</option>
              </select>
            )}
            {status && (
              <label className="flex cursor-pointer items-center gap-2 rounded-md border border-border bg-panel px-3 py-1.5 text-sm">
                <input type="checkbox" checked={status.autopilot} className="accent-[var(--accent)]"
                  onChange={(e) => run("autopilot", () => post("/settings", { autopilot: e.target.checked }), () => `Autopilot ${e.target.checked ? "ON" : "OFF"}`)} />
                {shariah ? "Auto-approve" : "Autopilot"}
              </label>
            )}
            {shariah ? <>{job("reserve", "Reserve check")}{job("checks", "Rule checks")}</> : <>
              <Btn busy={busy === "scan"} onClick={() => run("scan", () => post<{ report: string }>("/jobs/scan"), (r) => r.report.split("\n")[0])}><Play className="h-3.5 w-3.5" />Swing scan</Btn>
              {job("rebalance", "Core rebalance")}{job("monitor", "Check exits")}
            </>}
            <Btn variant="ghost" onClick={refresh} title="Refresh"><RefreshCw className="h-4 w-4" /></Btn>
          </div>
        </header>

        {error && <div className="mx-4 mt-4 rounded-md border border-down/40 bg-down/10 px-4 py-3 text-sm text-down md:mx-6">{error}</div>}

        <div className="space-y-4 p-4 md:p-6">
          {current === "home" && <HomeView tick={tick} go={setView} />}
          {current === "wizard" && <WizardView tick={tick} at={Number(arg) || 0} go={setView} onImported={refresh} />}
          {current === "plan" && <PlanView tick={tick} run={run} busy={busy} openStock={openStock} />}
          {current === "proposals" && <ProposalsView tick={tick} run={run} busy={busy} openStock={openStock} />}
          {current === "journal" && <JournalView tick={tick} run={run} busy={busy} />}
          {current === "settings" && <>{shariah && <SimulationSettings onSaved={refresh} />}<SettingsView onSaved={refresh} /></>}
          {current === "simulator" && <SimulatorView />}
          {current === "performance" && <PerformanceView />}
          {current === "bibit" && <BibitView openStock={openStock} />}
          {current === "screener" && <ScreenerView openStock={openStock} />}
          {current === "guide" && <GuideView />}
          {current === "overview" && <Overview pf={pf} equity={equity} alerts={alerts} openStock={openStock}
            onSell={(t) => shariah ? openStock(t) /* sells need a trigger or the 5% cap: decide on the stock page */
              : run(`sell-${t}`, () => post("/orders", { ticker: t, side: "SELL" }), (r) => r.fill)} busy={busy} />}
          {current === "signals" && <Signals signals={signals} openStock={openStock} busy={busy}
            onExec={(id) => run(`exec-${id}`, () => post(`/signals/${id}/execute`), (r) => r.fill)}
            onSkip={(id) => run(`skip-${id}`, () => post(`/signals/${id}/skip`))} />}
          {current === "stock" && <StockView ticker={ticker} status={status} run={run} busy={busy} />}
          {current === "research" && <ResearchView status={status} run={run} busy={busy} />}
          {current === "market" && <MarketView openStock={openStock} run={run} busy={busy} tick={tick} />}
          {current === "orders" && <Orders orders={orders} onReset={() => {
            if (window.confirm("Reset the paper account? All positions and orders will be deleted.")) run("reset", () => post("/reset"), () => "Paper account reset");
          }} />}
        </div>
      </main>

      {toast && <div className="fixed right-4 bottom-4 z-50 max-w-md rounded-lg border border-border bg-panel px-4 py-3 text-sm shadow-lg">{toast}</div>}
    </div>
  );
}

function Dot({ on, label }: { on: boolean; label: string }) {
  return <div className="flex items-center gap-2"><span className={`h-2 w-2 rounded-full ${on ? "bg-up" : "bg-muted/50"}`} />{label}</div>;
}

/* ------------------------------------------------------------------ Overview */

function Overview({ pf, equity, alerts, openStock, onSell, busy }: {
  pf: Portfolio | null; equity: EquityPoint[]; alerts: Alert[]; openStock: (t: string) => void; onSell: (t: string) => void; busy: string | null;
}) {
  if (!pf) return <div className="text-muted">Loading…</div>;
  const swing = pf.positions.filter((p) => p.bucket === "swing").reduce((a, p) => a + p.market_value, 0);
  const core = pf.market_value - swing;
  const unreal = pf.positions.reduce((a, p) => a + p.unrealized, 0);
  return (
    <>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Stat label="Equity" value={rp(pf.equity)} sub={`${pct(pf.return_pct)} on ${rp(pf.invested)}`} subTone={tone(pf.return_pct)} />
        <Stat label="Cash" value={rp(pf.cash)} sub={`${num((pf.cash / pf.equity) * 100, 1)}% of equity`} />
        <Stat label="Stocks" value={rp(core)} sub={`${num((core / pf.equity) * 100, 1)}%`} />
        {swing > 0 || !pf.reserve
          ? <Stat label="Swing" value={rp(swing)} sub={`${num((swing / pf.equity) * 100, 1)}%`} />
          : <Stat label="Reserve" value={rp(pf.reserve)} sub={`${num((pf.reserve / pf.equity) * 100, 1)}%`} />}
        <Stat label="P/L" value={rp(unreal)} sub={`realized ${rp(pf.realized_pnl)}`} subTone={tone(unreal)} />
      </div>
      <Panel title="Equity vs IHSG"><EquityChart points={equity} /></Panel>
      <Panel title={`Positions (${pf.positions.length})`}>
        {pf.positions.length === 0 ? <p className="text-sm text-muted">No positions yet. Run the DCA plan (Plan tab) and approve its proposals.</p> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs uppercase tracking-wider text-muted">
                <tr>{["Ticker", "Book", "Lots", "Avg", "Last", "P/L", "Weight", "Stop", "Target", ""].map((h) => <th key={h} className="pb-2 pr-4 font-medium">{h}</th>)}</tr>
              </thead>
              <tbody className="num">
                {pf.positions.map((p) => (
                  <tr key={p.id} className="border-t border-border">
                    <td className="py-2 pr-4"><button className="font-sans font-semibold hover:text-accent" onClick={() => openStock(p.ticker)}>{p.ticker}</button></td>
                    <td className="pr-4"><Badge>{p.bucket}</Badge></td>
                    <td className="pr-4">{num(p.lots)}</td>
                    <td className="pr-4">{num(p.avg_price)}</td>
                    <td className="pr-4">{num(p.price)}</td>
                    <td className={`pr-4 ${tone(p.unrealized)}`}>{rp(p.unrealized)} <span className="text-xs">({pct(p.unrealized_pct, 1)})</span></td>
                    <td className="pr-4">{num(p.weight_pct, 1)}%</td>
                    <td className="pr-4 text-down">{num(p.stop_loss)}</td>
                    <td className="pr-4 text-up">{num(p.take_profit)}</td>
                    <td className="text-right"><Btn busy={busy === `sell-${p.ticker}`} variant="ghost" onClick={() => onSell(p.ticker)}>Sell</Btn></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
      <Panel title="Activity" right={<Bell className="h-4 w-4 text-muted" />}>
        <ul className="max-h-80 space-y-2 overflow-y-auto text-sm">
          {alerts.length === 0 && <li className="text-muted">No activity yet.</li>}
          {alerts.map((a) => (
            <li key={a.id} className="flex gap-3">
              <span className="num shrink-0 text-xs text-muted">{when(a.created_at)}</span>
              <span className={a.level === "warn" ? "text-warn" : ""}>{a.message}</span>
            </li>
          ))}
        </ul>
      </Panel>
    </>
  );
}

/* ------------------------------------------------------------------ Signals */

function Signals({ signals, openStock, onExec, onSkip, busy }: {
  signals: Signal[]; openStock: (t: string) => void; onExec: (id: number) => void; onSkip: (id: number) => void; busy: string | null;
}) {
  return (
    <Panel title="Signals" right={<span className="text-xs text-muted">Swing setups, core rankings and Claude proposals</span>}>
      {signals.length === 0 ? <p className="text-sm text-muted">No signals yet — run a swing scan.</p> : (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {signals.map((s) => (
            <div key={s.id} className="rounded-md border border-border bg-panel-2 p-3">
              <div className="flex items-center gap-2">
                <button className="font-semibold hover:text-accent" onClick={() => openStock(s.ticker)}>{s.ticker}</button>
                <Badge cls={s.action === "BUY" ? "bg-up/15 text-up" : "bg-down/15 text-down"}>{s.action}</Badge>
                <Badge>{s.bucket}</Badge>
                <span className="ml-auto text-xs text-muted">{s.status}</span>
              </div>
              <div className="mt-1 text-xs text-muted">{s.strategy} · score {num(s.score)} · {when(s.created_at)}</div>
              <div className="num mt-2 flex gap-4 text-sm">
                <span>@ {num(s.price)}</span><span className="text-down">SL {num(s.stop_loss)}</span><span className="text-up">TP {num(s.take_profit)}</span>
              </div>
              <p className="mt-2 text-sm">{s.rationale}</p>
              {s.status === "NEW" && s.action === "BUY" && (
                <div className="mt-3 flex gap-2">
                  <Btn variant="primary" busy={busy === `exec-${s.id}`} onClick={() => onExec(s.id)}>Paper buy</Btn>
                  <Btn busy={busy === `skip-${s.id}`} onClick={() => onSkip(s.id)}>Skip</Btn>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </Panel>
  );
}

/* ------------------------------------------------------------------ Stock */

type RunFn = (key: string, fn: () => Promise<unknown>, ok?: (r: any) => string) => Promise<void>;

function StockView({ ticker, status, run, busy }: { ticker: string; status: Status | null; run: RunFn; busy: string | null }) {
  const [d, setD] = useState<StockDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [lots, setLots] = useState(1);
  const [trigger, setTrigger] = useState("");
  const [report, setReport] = useState<Research | null>(null);

  useEffect(() => {
    let live = true;
    api<StockDetail>(`/stock/${ticker}`)
      .then((x) => { if (live) { setD(x); setErr(null); } })
      .catch((e) => { if (live) setErr(e.message); });
    return () => { live = false; };
  }, [ticker]);

  if (err) return <Panel><p className="text-down">{ticker}: {err}</p></Panel>;
  if (!d || d.ticker !== ticker) return <div className="text-muted">Loading {ticker}…</div>;
  const t = d.technicals, f = d.fundamentals;
  const last = d.candles.at(-1), prev = d.candles.at(-2);
  const chg = last && prev ? (last.c / prev.c - 1) * 100 : 0;
  const metric = (label: string, v: string) => (
    <div className="flex justify-between border-b border-border py-1.5 text-sm last:border-0"><span className="text-muted">{label}</span><span className="num">{v}</span></div>
  );
  const n = (v: unknown, dgt = 0) => (typeof v === "number" ? num(v, dgt) : "–");
  const blocked = !!status?.shariah && !d.shariah.eligible;
  const ask = (mode: "plan" | "neutral") => run(`research-${mode}`, async () => {
    const r = await post<Research>("/research", { ticker, mode }); setReport(r); return r;
  }, (r) => `Research done: ${r.verdict || "see report"}`);

  return (
    <>
      <div className="flex flex-wrap items-end gap-x-4 gap-y-2">
        <div>
          <h1 className="text-2xl font-bold">{d.ticker}</h1>
          <div className="text-sm text-muted">{String(f.longName ?? "")} · {String(f.sector ?? "")}</div>
          <div className="mt-1">
            {d.shariah.eligible
              ? <Badge cls="bg-up/15 text-up">{d.shariah.verified ? "Shariah ✓ (DES verified)" : "Shariah (seed list)"}{d.shariah.in_model ? " · in plan" : ""}</Badge>
              : <Badge cls="bg-down/15 text-down" >Not Shariah · view & research only</Badge>}
            {!d.shariah.eligible && <span className="ml-2 text-xs text-muted">{d.shariah.note}</span>}
          </div>
        </div>
        <div className="num text-2xl font-semibold">{num(last?.c)}</div>
        <div className={`num text-lg ${tone(chg)}`}>{pct(chg)}</div>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <input type="number" min={1} value={lots} onChange={(e) => setLots(Math.max(1, Number(e.target.value)))}
            className="num w-20 rounded-md border border-border bg-panel px-2 py-1.5 text-sm" />
          <span className="text-sm text-muted">lot = {rp((last?.c ?? 0) * lots * 100)}</span>
          {blocked
            ? <span className="rounded-md border border-border px-3 py-1.5 text-sm text-muted" title={d.shariah.note}>Buy blocked (Shariah profile)</span>
            : <Btn variant="primary" busy={busy === "buy"} onClick={() => run("buy", () => post("/orders", { ticker, side: "BUY", lots }), (r) => r.fill)}>Paper buy</Btn>}
          {status?.shariah && (
            <select value={trigger} onChange={(e) => setTrigger(e.target.value)} title="Why are you selling?"
              className="rounded-md border border-border bg-panel px-2 py-1.5 text-sm">
              <option value="">No exit trigger (urge, max 5%, min 1 lot)</option>
              <option value="THESIS_BROKEN">Thesis broken</option>
              <option value="OVERVALUATION">Overvaluation (PER &gt; 2× 5y avg)</option>
              <option value="GOVERNANCE">Governance red flag</option>
              <option value="DEBT">Debt (ND/EBITDA &gt; 4×)</option>
              <option value="STRUCTURAL">Structural change</option>
              <option value="ROTATION">Rotation (max 1 per quarter)</option>
              <option value="DES_EXIT">Left the DES</option>
            </select>
          )}
          <Btn busy={busy === "sell"} onClick={() => run("sell", () => post("/orders", { ticker, side: "SELL", lots, trigger }), (r) => r.fill)}>Sell</Btn>
          <Btn busy={busy === "watch"} onClick={() => run("watch", () => post("/watchlist", { ticker }), () => `Watching ${ticker}`)}>Watch</Btn>
          <Btn busy={busy === "research-plan"} title="Judged against your plan" onClick={() => ask("plan")}>
            <Brain className="h-3.5 w-3.5" />{status?.agent_enabled ? "Research vs plan" : "AI (needs key)"}
          </Btn>
          <Btn busy={busy === "research-neutral"} title="On its own merits, any stock, no trades" onClick={() => ask("neutral")}>
            <Brain className="h-3.5 w-3.5" />Neutral analysis
          </Btn>
        </div>
      </div>
      <Panel title="Daily chart · SMA20 / 50 / 200"><CandleChart candles={d.candles} /></Panel>
      <div className="grid gap-4 lg:grid-cols-2 xl:grid-cols-4">
        <ValuationPanel ticker={ticker} />
        <Panel title="Technicals">
          {metric("RSI 14", n(t.rsi14, 1))}
          {metric("SMA 20 / 50", `${n(t.sma20)} / ${n(t.sma50)}`)}
          {metric("SMA 200", n(t.sma200))}
          {metric("MACD hist", n(t.macd_hist, 2))}
          {metric("ATR 14", n(t.atr14))}
          {metric("20d high / 10d low", `${n(t.high20)} / ${n(t.low10)}`)}
          {metric("Avg value 20d", typeof t.value20 === "number" ? rp(t.value20).replace("Rp", "Rp ") : "–")}
          {metric("Return 3m / 6m", `${pct(typeof t.ret_3m === "number" ? t.ret_3m * 100 : null, 1)} / ${pct(typeof t.ret_6m === "number" ? t.ret_6m * 100 : null, 1)}`)}
        </Panel>
        <Panel title="Fundamentals">
          {metric("Market cap", typeof f.marketCap === "number" ? `Rp ${compact(f.marketCap)}` : "–")}
          {metric("PE / Fwd PE", `${n(f.trailingPE, 1)} / ${n(f.forwardPE, 1)}`)}
          {metric("PBV", n(f.priceToBook, 2))}
          {metric("ROE", typeof f.returnOnEquity === "number" ? `${num(f.returnOnEquity * 100, 1)}%` : "–")}
          {metric("Net margin", typeof f.profitMargins === "number" ? `${num(f.profitMargins * 100, 1)}%` : "–")}
          {metric("Dividend yield", typeof f.dividendYield === "number" ? `${num(f.dividendYield, 2)}%` : "–")}
          {metric("Debt / equity", n(f.debtToEquity, 1))}
          {metric("52w range", `${n(f.fiftyTwoWeekLow)} – ${n(f.fiftyTwoWeekHigh)}`)}
        </Panel>
        <Panel title="News (7d)">
          <ul className="space-y-2.5 text-sm">
            {d.news.length === 0 && <li className="text-muted">No recent news.</li>}
            {d.news.map((x) => (
              <li key={x.link}><a href={x.link} target="_blank" rel="noreferrer" className="hover:text-accent">{x.title}</a>
                <div className="text-xs text-muted">{x.source} · {x.published.slice(0, 16)}</div></li>
            ))}
          </ul>
        </Panel>
      </div>
      {report && <Panel title={`Claude ${report.mode === "neutral" ? "neutral analysis" : "research vs plan"} · ${report.ticker}`} right={report.verdict && <Badge cls={verdictCls(report.verdict)}>{report.verdict}</Badge>}>
        <div className="prose-research text-sm"><ReactMarkdown>{report.content}</ReactMarkdown></div>
      </Panel>}
      <ResearchHistory ticker={ticker} tick={report?.id ?? 0} price={typeof t.close === "number" ? t.close : null} />
    </>
  );
}

/* ------------------------------------------------------------------ Research */

function ResearchView({ status, run, busy }: { status: Status | null; run: RunFn; busy: string | null }) {
  const [items, setItems] = useState<ResearchItem[]>([]);
  const [open, setOpen] = useState<Research | null>(null);
  const [t, setT] = useState("");
  const [mode, setMode] = useState<"plan" | "neutral">("plan");
  const load = useCallback(() => api<ResearchItem[]>("/research").then(setItems).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);

  return (
    <div className="grid gap-4 lg:grid-cols-[22rem_1fr]">
      <Panel title="Reports">
        {!status?.agent_enabled && (
          <p className="mb-3 rounded-md bg-warn/10 p-2 text-xs text-warn">AI research is off. Add an Anthropic or OpenRouter key on the Settings page.</p>
        )}
        <form className="mb-3 flex gap-2" onSubmit={(e) => {
          e.preventDefault();
          if (!t) return;
          run("deep", async () => { const r = await post<Research>("/research", { ticker: t, mode }); setOpen(r); await load(); return r; }, (r) => `Research ${r.ticker}: ${r.verdict || "done"}`);
        }}>
          <input value={t} onChange={(e) => setT(e.target.value.toUpperCase())} placeholder="Ticker" className="w-full rounded-md border border-border bg-panel-2 px-2 py-1.5 text-sm uppercase" />
          <button className="rounded-md bg-accent px-3 text-sm font-medium text-white disabled:opacity-50" disabled={busy === "deep"}>{busy === "deep" ? "…" : "Research"}</button>
        </form>
        <div className="mb-3 flex gap-1 text-xs">
          {([["plan", "Vs my plan"], ["neutral", "Neutral (any stock)"]] as const).map(([id, label]) => (
            <button key={id} type="button" onClick={() => setMode(id)}
              className={`rounded-md px-2.5 py-1 font-medium ${mode === id ? "bg-accent text-white" : "border border-border bg-panel-2 text-muted"}`}>{label}</button>
          ))}
        </div>
        <p className="mb-3 text-xs text-muted">{mode === "neutral"
          ? "Analyses any IDX stock on its own merits (Shariah status stated as a fact). Cannot propose trades."
          : "Judges the stock against your active plan and can create proposals for your approval."}</p>
        <Btn busy={busy === "brief"} onClick={() => run("brief", async () => { await post("/brief"); await load(); }, () => "Brief generated")}>Market brief</Btn>
        <ul className="mt-3 space-y-1">
          {items.map((r) => (
            <li key={r.id}>
              <button onClick={() => api<Research>(`/research/${r.id}`).then(setOpen)}
                className={`w-full rounded-md px-2 py-2 text-left text-sm hover:bg-panel-2 ${open?.id === r.id ? "bg-panel-2" : ""}`}>
                <div className="flex items-center gap-2"><span className="font-semibold">{r.ticker}</span>
                  {r.verdict && <Badge cls={verdictCls(r.verdict)}>{r.verdict}</Badge>}
                  {r.mode === "neutral" && <Badge>neutral</Badge>}
                  <span className="num ml-auto text-xs text-muted">{when(r.created_at)}</span></div>
              </button>
            </li>
          ))}
        </ul>
      </Panel>
      <Panel title={open ? `${open.ticker} · ${open.mode === "neutral" ? "neutral" : open.kind} · ${open.model}` : "Report"}>
        {open ? <div className="prose-research text-sm"><ReactMarkdown>{open.content}</ReactMarkdown></div> : <p className="text-sm text-muted">Select or run a report.</p>}
      </Panel>
      <div className="lg:col-span-2"><ResearchScorecard tick={items.length} /></div>
    </div>
  );
}

/* ------------------------------------------------------------------ Market */

function MarketView({ openStock, run, busy, tick }: { openStock: (t: string) => void; run: RunFn; busy: string | null; tick: number }) {
  const [m, setM] = useState<Market | null>(null);
  const [w, setW] = useState("");
  useEffect(() => { api<Market>("/market").then(setM).catch(() => {}); }, [tick]);
  if (!m) return <div className="text-muted">Loading universe…</div>;
  const heat = (c: number) => {
    const a = Math.min(1, Math.abs(c) / 4);
    return { background: `color-mix(in srgb, var(${c >= 0 ? "--up" : "--down"}) ${Math.round(a * 70) + 8}%, var(--panel))` };
  };
  return (
    <>
      {m.benchmark && <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="IHSG" value={num(m.benchmark.price, 2)} sub={pct(m.benchmark.change_pct)} subTone={tone(m.benchmark.change_pct)} />
        <Stat label="Advancers" value={String(m.stocks.filter((s) => s.change_pct > 0).length)} />
        <Stat label="Decliners" value={String(m.stocks.filter((s) => s.change_pct < 0).length)} />
        <Stat label="As of" value={m.benchmark.as_of} sub="Yahoo, ~15 min delayed" />
      </div>}
      <Panel title="Universe heatmap · daily change (sorted by traded value)" right={
        <form className="flex items-center gap-1.5" onSubmit={(e) => {
          e.preventDefault();
          const t = w.trim().toUpperCase();
          if (t) run("watch", () => post("/watchlist", { ticker: t }), () => `Watching ${t}`).then(() => setW(""));
        }}>
          <input value={w} onChange={(e) => setW(e.target.value)} placeholder="Add any ticker"
            className="w-32 rounded-md border border-border bg-panel-2 px-2 py-1 text-xs uppercase outline-none placeholder:normal-case" />
          <Btn busy={busy === "watch"} onClick={() => {}}>Watch</Btn>
        </form>
      }>
        {m.profile === "shariah_dca" && (
          <p className="mb-3 text-xs text-muted">Shariah universe plus your watchlist. Tiles marked <span className="font-semibold text-warn">non-Shariah</span> are
            view and research only; they can&apos;t be bought in the Shariah profile.</p>
        )}
        <div className="grid grid-cols-3 gap-1.5 sm:grid-cols-5 lg:grid-cols-8">
          {m.stocks.map((s) => (
            <button key={s.ticker} onClick={() => openStock(s.ticker)} style={heat(s.change_pct)}
              className="rounded-md p-2 text-left transition hover:ring-1 hover:ring-text/30">
              <div className="flex items-center justify-between gap-1 text-sm font-semibold">{s.ticker}
                {m.profile === "shariah_dca" && !s.shariah && <span className="rounded bg-warn/20 px-1 text-[9px] font-semibold uppercase text-warn">non-Shariah</span>}
              </div>
              <div className="num text-xs">{pct(s.change_pct)}</div>
              <div className="num text-[11px] opacity-70">1m {pct(s.ret_1m, 1)}</div>
            </button>
          ))}
        </div>
      </Panel>
    </>
  );
}

/* ------------------------------------------------------------------ Orders */

function Orders({ orders, onReset }: { orders: Order[]; onReset: () => void }) {
  return (
    <Panel title={`Order history (${orders.length})`} right={<Btn variant="ghost" onClick={onReset}><Trash2 className="h-3.5 w-3.5" />Reset account</Btn>}>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-xs uppercase tracking-wider text-muted">
            <tr>{["Time", "Side", "Ticker", "Lots", "Price", "Fee", "P/L", "Source", "Reason"].map((h) => <th key={h} className="pb-2 pr-4 font-medium">{h}</th>)}</tr>
          </thead>
          <tbody>
            {orders.map((o) => (
              <tr key={o.id} className="border-t border-border align-top">
                <td className="num py-2 pr-4 whitespace-nowrap text-muted">{when(o.created_at)}</td>
                <td className={`pr-4 font-semibold ${o.side === "BUY" ? "text-up" : "text-down"}`}>{o.side}</td>
                <td className="pr-4 font-semibold">{o.ticker}</td>
                <td className="num pr-4">{o.lots}</td>
                <td className="num pr-4">{num(o.price)}</td>
                <td className="num pr-4 text-muted">{num(o.fee)}</td>
                <td className={`num pr-4 ${tone(o.realized_pnl)}`}>{o.realized_pnl == null ? "–" : rp(o.realized_pnl)}</td>
                <td className="pr-4"><Badge>{o.source}</Badge></td>
                <td className="max-w-md pr-4 text-muted">{o.reason}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}
