"use client";

import { CircleHelp, ExternalLink } from "lucide-react";
import { useState } from "react";
import { api, num, type Actions, type ActionSignal, type Criterion, type Pillar, type Pool, type Screen, type Scoring, type Skip } from "@/lib/api";
import { useLang, type Lang } from "./lang";
import { Badge, Btn, Panel } from "./ui";
import { ZONE_CLS } from "./ValueViews";

type T = Record<Lang, string>;
export const PILLAR: Record<Pillar, T> = {
  moat: { en: "Moat", id: "Moat" }, health: { en: "Financial health", id: "Kesehatan" }, value: { en: "Valuation", id: "Valuasi" },
};
export const CRITERION: Record<Criterion, T> = {
  roe_avg: { en: "ROE, 4-year average", id: "ROE rata-rata 4 tahun" }, margin: { en: "Profit margin", id: "Margin laba" },
  roe_now: { en: "ROE, latest", id: "ROE terakhir" }, stable: { en: "Stable margin", id: "Margin stabil" }, growth: { en: "Profit growth", id: "Pertumbuhan laba" },
  debt: { en: "Low debt", id: "Utang rendah" }, cash: { en: "Profit turns into cash", id: "Laba jadi kas" }, cover: { en: "Can pay its interest", id: "Mampu bayar bunga" },
  liquid: { en: "Can pay short-term bills", id: "Mampu bayar utang jangka pendek" }, fair: { en: "Price vs fair value", id: "Harga vs nilai wajar" }, yield: { en: "Dividend", id: "Dividen" },
};
// not the zone names: "buy" next to a "hold" signal would contradict it
const PRICE = { buy: { en: "cheap", id: "murah" }, fair: { en: "fair", id: "wajar" }, "above fair": { en: "expensive", id: "mahal" } };
export const SKIP: Record<Skip, T> = {
  lot: { en: "one lot is too expensive for your monthly amount", id: "1 lot terlalu mahal untuk setoran Anda" },
  debt: { en: "too much debt for a careful plan", id: "utangnya terlalu besar untuk rencana hati-hati" },
  shariah: { en: "debt above 30% of market value (stricter Shariah)", id: "utang di atas 30% nilai pasar (syariah lebih ketat)" },
  sector: { en: "a sector you avoid", id: "sektor yang Anda hindari" },
};
const PILLARS = Object.keys(PILLAR) as Pillar[];
const SIGNAL: Record<ActionSignal, { label: T; why: T; cls: string }> = {
  sell: { label: { en: "sell in stages", id: "jual bertahap" }, why: { en: "meets your exit rule", id: "memenuhi aturan keluar Anda" }, cls: "bg-down/15 text-down" },
  strong_buy: { label: { en: "strong buy", id: "beli kuat" }, why: { en: "high score, below target", id: "skor tinggi, di bawah target" }, cls: "bg-up/25 text-up" },
  buy: { label: { en: "buy", id: "beli" }, why: { en: "in the plan, below target", id: "di rencana, di bawah target" }, cls: "bg-up/15 text-up" },
  wait: { label: { en: "wait", id: "tunggu" }, why: { en: "above fair value", id: "di atas nilai wajar" }, cls: "bg-warn/15 text-warn" },
  enough: { label: { en: "enough", id: "cukup" }, why: { en: "already at or above target", id: "sudah mencapai target" }, cls: "" },
  hold: { label: { en: "hold", id: "simpan" }, why: { en: "healthy but not in the plan: don't add", id: "sehat tapi tidak di rencana: jangan tambah" }, cls: "" },
  stop: { label: { en: "stop buying", id: "stop beli" }, why: { en: "fails the screener, not time to sell yet", id: "gagal screener, belum waktunya jual" }, cls: "bg-warn/15 text-warn" },
};

export const NonShariah = ({ lang }: { lang: Lang }) => <span className="block text-xs font-normal text-warn">{lang === "id" ? "nonsyariah" : "non-Shariah"}</span>;

/** Ranking 1: every stock that passed the screen. */
export function RankingTable({ screen, lang }: { screen: Screen; lang: Lang }) {
  const t = (en: string, id: string) => (lang === "id" ? id : en);
  const rows = (screen.result?.rows ?? []).filter((r) => !r.fails.length).sort((a, b) => b.score - a.score);
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-left text-xs text-muted"><tr>
          {["#", t("Stock", "Saham"), t("Score", "Skor"), ...PILLARS.map((p) => PILLAR[p][lang]), t("Price", "Harga")].map((h) => <th key={h} className="pb-2 pr-4 font-medium">{h}</th>)}</tr></thead>
        <tbody className="num">{rows.map((r, i) => (
          <tr key={r.ticker} className="border-t border-border">
            <td className="py-1.5 pr-4 text-muted">{i + 1}</td><td className="pr-4 font-sans font-semibold">{r.ticker}{r.des === false && <NonShariah lang={lang} />}{r.skips?.map((k) => <span key={k} className="block text-xs font-normal text-muted">{SKIP[k][lang]}</span>)}</td>
            <td className="pr-4 font-semibold">{num(r.score, 0)}</td>
            {PILLARS.map((p) => <td key={p} className="pr-4 text-muted">{r.pillars[p] == null ? "–" : num(r.pillars[p], 0)}</td>)}
            <td className="font-sans">{r.zone ? <Badge cls={ZONE_CLS[r.zone]}>{PRICE[r.zone][lang]}</Badge> : "–"}</td>
          </tr>))}</tbody>
      </table>
    </div>
  );
}

/** Ranking 2 against what is held: one signal per stock, most urgent first. */
export function ActionTable({ actions, lang }: { actions: Actions; lang: Lang }) {
  const t = (en: string, id: string) => (lang === "id" ? id : en);
  if (!actions.rows.length) return <p className="text-sm">{t("No signals yet: run the screener first.", "Belum ada sinyal: jalankan screener dulu.")}</p>;
  return (
    <div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-muted"><tr>
            <th className="pb-2 pr-4 font-medium">{t("Stock", "Saham")}</th><th className="pb-2 pr-4 font-medium">{t("Signal", "Sinyal")}</th>
            <th className="pb-2 pr-4 text-right font-medium">{t("Final score", "Skor akhir")}</th><th className="pb-2 pr-4 text-right font-medium">Target</th>
            <th className="pb-2 pr-4 text-right font-medium">{actions.source === "bibit" ? t("Your Bibit", "Bibit Anda") : "Paper"}</th><th className="pb-2 font-medium">{t("Price", "Harga")}</th></tr></thead>
          <tbody>{actions.rows.map((r) => (
            <tr key={r.ticker} className="border-t border-border">
              <td className="py-2 pr-4 font-semibold">{r.ticker}{r.des === false && <NonShariah lang={lang} />}</td>
              <td className="py-2 pr-4"><Badge cls={`inline-block ${SIGNAL[r.signal].cls}`}>{SIGNAL[r.signal].label[lang]}</Badge> <span className="text-xs text-muted">{SIGNAL[r.signal].why[lang]}</span></td>
              <td className="num py-2 pr-4 text-right" title={r.score != null ? `${t("before the ownership points", "sebelum poin kepemilikan")}: ${num(r.score, 0)}` : undefined}>{num(r.final, 0)}</td>
              <td className="num py-2 pr-4 text-right">{r.in_plan ? `${num(r.target_pct, 1)}%` : "–"}</td>
              <td className="num py-2 pr-4 text-right">{r.owned ? `${num(r.held_pct, 1)}%` : "–"}</td>
              <td className="py-2">{r.zone ? <Badge cls={ZONE_CLS[r.zone]}>{PRICE[r.zone][lang]}</Badge> : "–"}</td>
            </tr>))}</tbody>
        </table>
      </div>
      <p className="mt-3 max-w-prose text-xs text-muted">{actions.pool === "any" ? t(
        "Signals apply your own rules; they are not financial advice. In our 2024–2026 test of all stocks, 5–11% of buy signals fell more than 20% within 6 months, against 34% of stocks that failed the filter. For non-Shariah stocks alone, the typical buy signal still lost a little money. There were too few cases to test the sell signal. The app never trades your Bibit account.",
        "Sinyal menerapkan aturan Anda sendiri; bukan nasihat keuangan. Di uji kami untuk semua saham 2024–2026, 5–11% sinyal beli turun lebih dari 20% dalam 6 bulan, dibanding 34% untuk saham yang gagal filter. Khusus saham nonsyariah, sinyal beli umumnya masih sedikit rugi. Kasus untuk menguji sinyal jual terlalu sedikit. Aplikasi tidak pernah bertransaksi di akun Bibit Anda.") : t(
        "Signals apply your own rules; they are not financial advice. In our 2024–2026 test, 3–14% of buy signals fell more than 20% within 6 months, against 33% of stocks that failed the filter. A higher average return is not proven, and there were too few cases to test the sell signal. The app never trades your Bibit account.",
        "Sinyal menerapkan aturan Anda sendiri; bukan nasihat keuangan. Di uji kami untuk 2024–2026, 3–14% sinyal beli turun lebih dari 20% dalam 6 bulan, dibanding 33% untuk saham yang gagal filter. Rata-rata hasil yang lebih tinggi belum terbukti, dan kasus untuk menguji sinyal jual terlalu sedikit. Aplikasi tidak pernah bertransaksi di akun Bibit Anda.")}</p>
    </div>
  );
}

const LIMITS: [Exclude<keyof Scoring, "weights">, string][] = [
  ["own_bonus", "Points for a stock you own"], ["strong", "Strong buy from score"], ["weak", "Too weak for the plan below"], ["gap", "Points more needed to replace a plan stock"],
];

const POOLS: [Pool, string][] = [["des", "Shariah stocks only"], ["any", "All stocks"]];

const RESEARCH = "https://github.com/ardhimaarik/idx-agent/blob/main/docs/RESEARCH.md#6-how-the-scoring-weights-and-signals-were-tested-31-december-2026";

function WhyWeights({ pool }: { pool: Pool }) {
  const [lang] = useLang();
  const t = (en: string, id: string) => (lang === "id" ? id : en);
  return (
    <div id="why-weights" className="mb-5 max-w-prose space-y-2 rounded-md bg-panel-2 p-4 text-sm">
      <p className="font-semibold">{t("Why these weights?", "Kenapa bobotnya begini?")}</p>
      <ul className="list-disc space-y-1 pl-5">
        {pool === "any" ? <>
          <li><b>{t("Valuation 70%.", "Valuasi 70%.")}</b> {t("With non-Shariah stocks included, more weight on dividends and price did slightly better over 3, 6 and 12 months, in both halves of the test.", "Dengan saham nonsyariah ikut dihitung, bobot dividen dan harga yang lebih besar sedikit lebih baik untuk 3, 6, dan 12 bulan, di kedua paruh periode uji.")}</li>
          <li><b>{t("Moat 15%, financial health 15%.", "Moat 15%, kesehatan keuangan 15%.")}</b> {t("Even less weight tested better, but these two are what keeps fragile companies out. Banks have no health score, so their moat and valuation count for more.", "Bobot yang lebih kecil lagi hasil ujinya lebih baik, tapi keduanya yang menahan perusahaan rapuh. Bank tidak punya skor kesehatan, jadi moat dan valuasinya lebih menentukan.")}</li>
        </> : <>
        <li><b>{t("Valuation 50%.", "Valuasi 50%.")}</b> {t("Dividends and a price below fair value went together with better returns more than any other criterion we tested.", "Dividen dan harga di bawah nilai wajar paling sering diikuti hasil yang lebih baik dibanding kriteria lain yang kami uji.")}</li>
        <li><b>{t("Moat 25%, financial health 25%.", "Moat 25%, kesehatan keuangan 25%.")}</b> {t("They hardly predicted returns in our test. They are here to avoid fragile companies.", "Hampir tidak memprediksi hasil di uji kami. Keduanya dipakai untuk menghindari perusahaan yang rapuh.")}</li>
        </>}
        <li><b>{t("10 points if you own it.", "10 poin kalau sudah punya.")}</b> {t("Switching stocks costs money. This number and the replacement gap are judgement, not test results.", "Ganti saham ada biayanya. Angka ini dan batas selisih untuk mengganti saham adalah pertimbangan, bukan hasil uji.")}</li>
      </ul>
      <p className="text-muted">{pool === "any" ? t("Tested on May 2024 to December 2026 only, with 17 non-Shariah stocks that ever passed. The advantage is about as large as luck, so these are reasonable weights, not proven best ones.",
        "Hanya diuji untuk Mei 2024 sampai Desember 2026, dengan 17 saham nonsyariah yang pernah lolos. Keunggulannya kira-kira sebesar faktor kebetulan, jadi bobot ini masuk akal, bukan terbukti terbaik.") : t("Tested on 2016–2026 for prices and dividends, but only 2024–2026 for the other criteria. The differences between weightings were about as large as luck, so these are reasonable weights, not proven best ones.",
        "Harga dan dividen diuji untuk 2016–2026, tapi kriteria lainnya hanya 2024–2026. Selisih antar bobot kira-kira sebesar faktor kebetulan, jadi bobot ini masuk akal, bukan terbukti terbaik.")}</p>
      <a href={RESEARCH} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-medium text-accent hover:underline">
        {t("Full test and data on GitHub", "Uji lengkap dan datanya di GitHub")} <ExternalLink className="h-3.5 w-3.5" /></a>
    </div>
  );
}

export function ScoringPanel({ screen, onSaved }: { screen: Screen; onSaved: (s: Screen) => void }) {
  const [pool, setPool] = useState(screen.scoring_pool);
  const [cfg, setCfg] = useState(screen.scoring);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [why, setWhy] = useState(false);
  const total = Object.values(cfg.weights).reduce((a, b) => a + b, 0) || 1;
  const inUse = pool === screen.scoring_pool;
  const show = (p: Pool) => { setPool(p); setCfg(screen.scorings[p]); setMsg(null); };
  const send = async (reset: boolean) => {
    setBusy(true);
    try {
      const s = await api<Screen>(`/scoring?pool=${pool}`, reset ? { method: "DELETE" } : { method: "PUT", body: JSON.stringify(cfg) });
      setCfg(s.scorings[pool]); onSaved(s);
      setMsg((reset ? "Tested defaults restored. " : "Saved. ") + (inUse ? "The plan was chosen again." : "Not used by your current plan."));
    } catch (e) { setMsg((e as Error).message); }
    setBusy(false);
  };
  const input = (value: number, set: (n: number) => void, label: string) => (
    <label key={label} className="flex items-center justify-between gap-3 py-1 text-sm"><span>{label}</span>
      <input type="number" min={0} max={100} value={value} onChange={(e) => set(Math.max(0, Number(e.target.value)))}
        className="num w-20 shrink-0 rounded-md border border-border bg-panel-2 px-2 py-1 text-right" /></label>
  );
  return (
    <Panel title="Scoring weights" right={
      <button onClick={() => setWhy(!why)} aria-expanded={why} aria-controls="why-weights" aria-label="Why these weights?" title="Why these weights?"
        className="-m-1.5 rounded-md p-1.5 text-muted hover:text-text"><CircleHelp className="h-5 w-5" /></button>}>
      <div role="group" aria-label="Which weights" className="mb-4 flex flex-wrap items-center gap-2">
        {POOLS.map(([p, label]) => (
          <button key={p} onClick={() => show(p)} aria-pressed={p === pool}
            className={`rounded-md border px-3 py-1.5 text-sm ${p === pool ? "border-accent bg-accent/10 font-semibold" : "border-border text-muted hover:text-text"}`}>
            {label}{p === screen.scoring_pool && <span className="font-normal text-muted"> · in use</span>}</button>))}
      </div>
      {why && <WhyWeights pool={pool} />}
      <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-4">
        {PILLARS.map((p) => (
          <div key={p}>
            <h3 className="mb-1 text-sm font-semibold">{PILLAR[p].en} <span className="num text-muted">{num(screen.pillars[p].reduce((a, k) => a + cfg.weights[k], 0) / total * 100, 0)}%</span></h3>
            {screen.pillars[p].map((k) => input(cfg.weights[k], (n) => setCfg({ ...cfg, weights: { ...cfg.weights, [k]: n } }), CRITERION[k].en))}
          </div>
        ))}
        <div>
          <h3 className="mb-1 text-sm font-semibold">Limits</h3>
          {LIMITS.map(([k, label]) => input(cfg[k], (n) => setCfg({ ...cfg, [k]: n }), label))}
        </div>
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <Btn variant="primary" busy={busy} onClick={() => send(false)}>{inUse ? "Save and rank again" : "Save"}</Btn>
        <Btn busy={busy} onClick={() => send(true)}>Restore tested defaults</Btn>
        {msg && <span className="text-sm text-accent">{msg}</span>}
      </div>
      <p className="mt-3 max-w-prose text-xs text-muted">Which set is used follows your Shariah answer in the introduction. Weights are relative; they don&apos;t have to add up to 100. Saving the set in use picks the plan from scratch and changes what the monthly DCA buys,
        but sells nothing. The test results in docs/RESEARCH.md only hold for the defaults. Tuning weights to the latest winners usually makes results worse.</p>
    </Panel>
  );
}
