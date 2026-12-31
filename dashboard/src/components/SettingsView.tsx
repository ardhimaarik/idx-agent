"use client";

import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, ExternalLink, KeyRound, Send, XCircle } from "lucide-react";
import { api, post, rp } from "@/lib/api";
import { Btn, Panel } from "./ui";

type Masked = { set: boolean; hint: string };
type Config = {
  values: Record<string, string | Masked>;
  llm: { provider: string | null; model: string | null };
  agent_enabled: boolean;
  telegram: { running: boolean; username: string | null; chat_linked: boolean; pairing_active: boolean; error: string | null };
  env_file: string;
};
type Result = { ok: boolean; message: string };

const input = "w-full rounded-md border border-border bg-panel-2 px-3 py-2 text-sm outline-none focus:border-accent";

const PROVIDER_FIELDS: Record<string, { key: string; label: string; secret?: boolean; placeholder?: string }[]> = {
  anthropic: [
    { key: "ANTHROPIC_API_KEY", label: "Anthropic API key", secret: true, placeholder: "sk-ant-…" },
    { key: "CLAUDE_MODEL", label: "Model", placeholder: "claude-opus-5-5" },
  ],
  openrouter: [
    { key: "OPENROUTER_API_KEY", label: "OpenRouter API key", secret: true, placeholder: "sk-or-…" },
    { key: "OPENROUTER_MODEL", label: "Model", placeholder: "anthropic/claude-opus-5.5" },
  ],
  gateway: [
    { key: "LLM_BASE_URL", label: "Base URL (Anthropic-compatible)", placeholder: "https://gateway.example.com" },
    { key: "LLM_API_KEY", label: "API key", secret: true },
    { key: "LLM_MODEL", label: "Model", placeholder: "claude-opus-5-5" },
  ],
};

function SecretField({ label, current, value, onChange, onClear, placeholder }: {
  label: string; current?: Masked; value: string; onChange: (v: string) => void; onClear: () => void; placeholder?: string;
}) {
  return (
    <label className="block space-y-1">
      <span className="flex items-center justify-between text-xs text-muted">
        <span>{label}</span>
        {current?.set && (
          <span className="flex items-center gap-2">
            <span className="num text-up">saved {current.hint}</span>
            <button type="button" className="text-down hover:underline" onClick={onClear}>remove</button>
          </span>
        )}
      </span>
      <input type="password" autoComplete="off" spellCheck={false} value={value} onChange={(e) => onChange(e.target.value)}
        placeholder={current?.set ? "Leave blank to keep the saved key" : placeholder} className={input} />
    </label>
  );
}

function ResultLine({ r }: { r: Result | null }) {
  if (!r) return null;
  return (
    <p className={`flex items-start gap-1.5 text-xs ${r.ok ? "text-up" : "text-down"}`}>
      {r.ok ? <CheckCircle2 className="mt-px h-3.5 w-3.5 shrink-0" /> : <XCircle className="mt-px h-3.5 w-3.5 shrink-0" />}
      <span className="break-all">{r.message}</span>
    </p>
  );
}

type Paper = { starting_cash: number; monthly_contribution: number; started: boolean };

/** Paper money: no secrets, so this works from any computer that can open the dashboard. */
export function SimulationSettings({ onSaved }: { onSaved: () => void }) {
  const [paper, setPaper] = useState<Paper | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result | null>(null);
  useEffect(() => {
    api<Paper>("/paper").then(setPaper).catch((e) => setResult({ ok: false, message: (e as Error).message }));
  }, []);

  const save = async () => {
    if (!paper) return;
    setBusy(true);
    try {
      const p = await api<Paper>("/paper", { method: "PUT", body: JSON.stringify({ starting_cash: paper.starting_cash, monthly_contribution: paper.monthly_contribution }) });
      setPaper(p);
      setResult({ ok: true, message: p.started
        ? "Saved. The monthly amount counts from the next DCA; the starting balance after you reset the paper account (Orders page)."
        : `Saved. The paper account now holds ${rp(p.starting_cash)}.` });
      onSaved();
    } catch (e) { setResult({ ok: false, message: (e as Error).message }); }
    setBusy(false);
  };
  const field = (key: "starting_cash" | "monthly_contribution", label: string) => paper && (
    <label className="block space-y-1">
      <span className="flex justify-between text-xs text-muted"><span>{label}</span><span className="num">{rp(paper[key])}</span></span>
      <input type="number" min={0} step="any" value={paper[key]} onChange={(e) => setPaper({ ...paper, [key]: Number(e.target.value) })} className={`num ${input}`} />
    </label>
  );
  return (
    <Panel title="Simulation money">
      <form className="max-w-xl space-y-3" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <div className="grid gap-3 sm:grid-cols-2">
          {field("starting_cash", "Starting balance (Rp)")}
          {field("monthly_contribution", "Added every month (Rp)")}
        </div>
        <button type="submit" disabled={busy || !paper} className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50">{busy ? "Saving…" : "Save"}</button>
        <ResultLine r={result} />
        <p className="text-xs text-muted">Paper money only. To change your other answers, open <a href="#wizard" className="text-accent hover:underline">Introduction → About you</a>. The first DCA invests the starting balance together with that month&apos;s amount.
          {paper?.started && " The account is already in use, so a new starting balance waits for the next reset: changing it now would falsify your return so far."}</p>
      </form>
    </Panel>
  );
}

export function SettingsView({ onSaved }: { onSaved: () => void }) {
  const [cfg, setCfg] = useState<Config | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [draft, setDraft] = useState<Record<string, string | null>>({});
  const [provider, setProvider] = useState("auto");
  const [busy, setBusy] = useState<string | null>(null);
  const [aiResult, setAiResult] = useState<Result | null>(null);
  const [tgResult, setTgResult] = useState<Result | null>(null);
  const [pair, setPair] = useState<{ code: string; link: string } | null>(null);

  const load = useCallback(async () => {
    try {
      const c = await api<Config>("/config");
      setCfg(c);
      setProvider((c.values.LLM_PROVIDER as string) || "auto");
      setErr(null);
      return c;
    } catch (e) {
      setErr((e as Error).message);
      return null;
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  // While a pairing code is live, poll until the bot reports a linked chat.
  useEffect(() => {
    if (!pair) return;
    const id = setInterval(async () => {
      const c = await load();
      if (c?.telegram.chat_linked) {
        setPair(null);
        setTgResult({ ok: true, message: "Telegram paired. Only that chat can control the bot." });
        onSaved();
      }
    }, 3000);
    return () => clearInterval(id);
  }, [pair, load, onSaved]);

  const save = async (keys: string[], label: string, setResult: (r: Result) => void) => {
    const values: Record<string, string | null> = {};
    for (const k of keys) if (k in draft) values[k] = draft[k];
    if (keys.includes("LLM_PROVIDER")) values.LLM_PROVIDER = provider;
    setBusy(label);
    try {
      const r = await api<Config & { changed: string[] }>("/config", { method: "PUT", body: JSON.stringify({ values }) });
      setCfg(r);
      setDraft((d) => Object.fromEntries(Object.entries(d).filter(([k]) => !keys.includes(k))));
      setResult({ ok: true, message: r.changed.length ? `Saved: ${r.changed.join(", ")}` : "Nothing changed" });
      onSaved();
    } catch (e) {
      setResult({ ok: false, message: (e as Error).message });
    } finally {
      setBusy(null);
    }
  };

  const call = async (label: string, path: string, setResult: (r: Result) => void) => {
    setBusy(label);
    try { setResult(await post<Result>(path)); } catch (e) { setResult({ ok: false, message: (e as Error).message }); } finally { setBusy(null); }
  };

  if (err) return <div className="text-sm text-down">{err}</div>;
  if (!cfg) return <div className="text-muted">Loading settings…</div>;

  const v = cfg.values;
  const set = (k: string) => (val: string) => setDraft((d) => ({ ...d, [k]: val }));
  const draftVal = (k: string) => (draft[k] ?? "") as string;
  const shown = provider === "auto" ? ["anthropic", "openrouter"] : [provider];
  const aiKeys = ["LLM_PROVIDER", ...Object.values(PROVIDER_FIELDS).flat().map((f) => f.key)];
  const tg = cfg.telegram;

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel title="AI research agent" right={
        <span className={`text-xs ${cfg.agent_enabled ? "text-up" : "text-muted"}`}>
          {cfg.agent_enabled ? `Active · ${cfg.llm.provider} · ${cfg.llm.model}` : "Off"}
        </span>
      }>
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); save(aiKeys, "ai", setAiResult); }}>
          <label className="block space-y-1">
            <span className="text-xs text-muted">Provider</span>
            <select value={provider} onChange={(e) => setProvider(e.target.value)} className={input}>
              <option value="auto">Auto (use whichever key is set)</option>
              <option value="anthropic">Anthropic (direct)</option>
              <option value="openrouter">OpenRouter</option>
              <option value="gateway">Other Anthropic-compatible gateway</option>
            </select>
          </label>
          {shown.map((p) => (
            <fieldset key={p} className="space-y-2 rounded-md border border-border p-3">
              <legend className="px-1 text-xs font-semibold uppercase tracking-wider text-muted">{p}</legend>
              {PROVIDER_FIELDS[p].map((f) => f.secret ? (
                <SecretField key={f.key} label={f.label} current={v[f.key] as Masked} value={draftVal(f.key)}
                  onChange={set(f.key)} onClear={() => setDraft((d) => ({ ...d, [f.key]: null }))} placeholder={f.placeholder} />
              ) : (
                <label key={f.key} className="block space-y-1">
                  <span className="text-xs text-muted">{f.label}</span>
                  <input value={draft[f.key] ?? (v[f.key] as string) ?? ""} onChange={(e) => set(f.key)(e.target.value)}
                    placeholder={f.placeholder} className={input} />
                </label>
              ))}
            </fieldset>
          ))}
          {Object.entries(draft).some(([, val]) => val === null) && (
            <p className="text-xs text-warn">Marked for removal: {Object.entries(draft).filter(([, val]) => val === null).map(([k]) => k).join(", ")}. Save to apply.</p>
          )}
          <div className="flex flex-wrap gap-2">
            <button type="submit" disabled={busy === "ai"} className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50">
              {busy === "ai" ? "Saving…" : "Save"}
            </button>
            <Btn busy={busy === "ai-test"} onClick={() => call("ai-test", "/config/llm-test", setAiResult)}>Test AI (tiny request)</Btn>
          </div>
          <ResultLine r={aiResult} />
        </form>
      </Panel>

      <Panel title="Telegram bot" right={
        <span className={`text-xs ${tg.running && tg.chat_linked ? "text-up" : "text-muted"}`}>
          {tg.running ? `@${tg.username}${tg.chat_linked ? " · paired" : " · not paired"}` : "Off"}
        </span>
      }>
        <div className="space-y-3">
          <ol className="list-decimal space-y-1 pl-5 text-xs text-muted">
            <li>In Telegram, open <b>@BotFather</b>, send <code>/newbot</code>, and copy the token.</li>
            <li>Paste it below and save. The bot starts right away.</li>
            <li>Click <b>Connect my Telegram</b> and press Start in the chat that opens.</li>
          </ol>
          <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); save(["TELEGRAM_BOT_TOKEN"], "tg", setTgResult); }}>
            <SecretField label="Bot token" current={v.TELEGRAM_BOT_TOKEN as Masked} value={draftVal("TELEGRAM_BOT_TOKEN")}
              onChange={set("TELEGRAM_BOT_TOKEN")} onClear={() => setDraft((d) => ({ ...d, TELEGRAM_BOT_TOKEN: null }))}
              placeholder="123456789:AA…" />
            <button type="submit" disabled={busy === "tg"} className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50">
              {busy === "tg" ? "Saving…" : "Save token"}
            </button>
          </form>
          {tg.error && <p className="text-xs text-down">Bot could not start: {tg.error}</p>}
          <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
            <Btn busy={busy === "pair"} onClick={async () => {
              setBusy("pair");
              try { setPair(await post<{ code: string; link: string }>("/config/telegram/pair")); setTgResult(null); }
              catch (e) { setTgResult({ ok: false, message: (e as Error).message }); }
              finally { setBusy(null); }
            }}><KeyRound className="h-3.5 w-3.5" />{tg.chat_linked ? "Re-pair Telegram" : "Connect my Telegram"}</Btn>
            <Btn busy={busy === "tg-test"} onClick={() => call("tg-test", "/config/telegram/test", setTgResult)}>
              <Send className="h-3.5 w-3.5" />Send test message
            </Btn>
          </div>
          {pair && (
            <div className="space-y-1 rounded-md border border-accent/40 bg-accent/10 p-3 text-sm">
              <a href={pair.link} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-semibold text-accent hover:underline">
                Open @{tg.username} in Telegram <ExternalLink className="h-3.5 w-3.5" />
              </a>
              <p className="text-xs text-muted">
                Press <b>Start</b>, or send <code className="num">/start {pair.code}</code> to the bot. The code works once and expires in 10 minutes. Waiting…
              </p>
            </div>
          )}
          <ResultLine r={tgResult} />
        </div>
      </Panel>

      <p className="text-xs text-muted lg:col-span-2">
        Keys are saved on this computer in <code>{cfg.env_file}</code> (readable only by your user) and are never shown again in full.
        This page only works from this computer. Don&apos;t paste keys into chats or screenshots; if one leaks, revoke it and save a new one.
      </p>
    </div>
  );
}
