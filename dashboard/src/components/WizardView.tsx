"use client";

import { useState } from "react";
import { Check } from "lucide-react";
import { num, pct, rp, type BibitSummary, type Home, type Plan, type ScreenResult, type ScreenRow } from "@/lib/api";
import { ACTION_CLS, Uploader } from "./BibitView";
import { NextSteps } from "./HomeView";
import { LangToggle, useLang, type Lang } from "./lang";
import { useLoad } from "./PlanViews";
import type { View } from "./Terminal";
import { Badge, Btn, Panel } from "./ui";
import { ZONE_CLS } from "./ValueViews";

const DONE = "wizard-done";
export function wizardDone(): boolean {
  try { return localStorage.getItem(DONE) === "1"; } catch { return true; /* no storage: don't show it every time */ }
}

type T = (en: string, id: string) => string;
type Who = "new" | "bibit";
type StepId = "start" | "how" | "import" | "why" | "compare" | "actions";

const STATUS: Record<string, Record<Lang, string>> = {
  keep: { en: "keep", id: "tahan" }, pause: { en: "pause buys", id: "tunda beli" }, overweight: { en: "over 15%: pause buys", id: "di atas 15%: tunda beli" },
  exit_watch: { en: "failed once: pause buys", id: "gagal 1×: tunda beli" }, exit_wait: { en: "exit: wait for fair value", id: "keluar: tunggu nilai wajar" },
  exit_tranche: { en: "exit in stages", id: "keluar bertahap" }, des_exit: { en: "off Shariah list", id: "keluar daftar syariah" },
  not_in_plan: { en: "not in the plan", id: "tidak di rencana" },
};

function Why({ s, plan, t }: { s: ScreenResult | null; plan: Plan | null; t: T }) {
  if (!s) return <p className="text-sm">{t("The screener has not run yet. You can start it from the Screener page; it takes a few minutes.", "Screener belum pernah jalan. Anda bisa memulainya dari halaman Screener; butuh beberapa menit.")}</p>;
  const by = new Map(s.rows.map((r) => [r.ticker, r]));
  const model = (plan?.holdings ?? []).filter((h) => h.in_model);
  const reason = (r?: ScreenRow) => !r ? t("not traded enough", "kurang ramai diperdagangkan")
    : r.fails.length ? r.fails.map((f) => f.split(" (")[0]).join(" · ")
      : `ROE ${num((r.roe ?? 0) * 100, 0)}% · ${pct(r.discount_pct, 0)} ${t("vs fair value", "vs nilai wajar")}`;
  return (
    <div className="space-y-5">
      <ol className="grid gap-3 sm:grid-cols-3">
        {([[s.des_count, t("on the official Shariah list (DES)", "ada di daftar syariah resmi (DES)")],
          [s.liquid, t("trade at least Rp5 billion a day, so you can sell when you need to", "ditransaksikan minimal Rp5 miliar per hari, jadi bisa dijual saat perlu")],
          [s.passed, t("are also profitable, bring in cash and have modest debt", "juga untung, menghasilkan kas, dan utangnya wajar")]] as const).map(([n, label]) => (
          <li key={label} className="rounded-md bg-panel-2 p-3"><div className="num text-xl font-semibold">{n}</div><div className="text-sm text-muted">{label}</div></li>
        ))}
      </ol>
      <p className="max-w-prose text-sm">{t(
        "The plan's stocks were chosen in your strategy deck, not by the screener. The screener checks them again every June and December. One failure stops new buys; only a second failure can start a sale.",
        "Saham di rencana dipilih dari deck strategi Anda, bukan oleh screener. Screener mengeceknya lagi setiap Juni dan Desember. Satu kali gagal menghentikan pembelian baru; penjualan baru mungkin setelah gagal kedua kali.")}</p>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-muted"><tr>
            <th className="pb-2 pr-4 font-medium">{t("In the plan", "Di rencana")}</th><th className="pb-2 pr-4 font-medium">{t("Screener", "Screener")}</th>
            <th className="pb-2 pr-4 font-medium">{t("Price", "Harga")}</th><th className="pb-2 font-medium">{t("Why", "Alasan")}</th></tr></thead>
          <tbody>{model.map((h) => {
            const r = by.get(h.ticker), ok = !!r && r.fails.length === 0;
            return (
              <tr key={h.ticker} className="border-t border-border align-top">
                <td className="py-2 pr-4 font-semibold">{h.ticker}</td>
                <td className="py-2 pr-4"><Badge cls={ok ? "bg-up/15 text-up" : "bg-warn/15 text-warn"}>{ok ? t("pass", "lolos") : t("fail", "gagal")}</Badge></td>
                <td className="py-2 pr-4">{r?.zone ? <Badge cls={ZONE_CLS[r.zone]}>{r.zone}</Badge> : "–"}</td>
                <td className="min-w-48 py-2 text-muted">{reason(r)}</td>
              </tr>);
          })}</tbody>
        </table>
      </div>
      <p className="text-xs text-muted">{t(
        "\"Buy\" is well below fair value, \"fair\" is a little below it, \"above fair\" is over it. Fair value is an estimate from past profit and cash flow, and it can be wrong.",
        "\"Buy\" artinya jauh di bawah nilai wajar, \"fair\" sedikit di bawahnya, \"above fair\" di atasnya. Nilai wajar adalah perkiraan dari laba dan arus kas masa lalu, dan bisa salah.")}</p>
    </div>
  );
}

function Compare({ plan, bibit, lang, t }: { plan: Plan | null; bibit: BibitSummary | null; lang: Lang; t: T }) {
  if (!plan || !bibit) return <p className="text-sm text-muted">{t("Loading prices…", "Memuat harga…")}</p>;
  const real = bibit.empty ? [] : bibit.positions;
  const stocks = plan.holdings.filter((h) => h.in_model || h.lots > 0);
  const paperTotal = stocks.reduce((a, h) => a + h.market_value, 0) || 1;
  const targetTotal = stocks.reduce((a, h) => a + h.target_pct, 0) || 1;
  const rows = [...new Set([...stocks.map((h) => h.ticker), ...real.map((p) => p.ticker)])].map((k) => {
    const h = stocks.find((x) => x.ticker === k), p = real.find((x) => x.ticker === k);
    return { k, target: (h?.target_pct ?? 0) / targetTotal * 100, paper: (h?.market_value ?? 0) / paperTotal * 100, real: p?.weight_pct ?? 0, h, p };
  });
  const missing = rows.filter((r) => r.target > 0 && !r.p).map((r) => r.k);
  return (
    <div className="space-y-4">
      <p className="max-w-prose text-sm">{t(
        "Each column adds up to 100% of its stocks, so the shapes can be compared even though the amounts differ. A young portfolio is rarely close to target; the monthly DCA closes the gap with new money, not by selling.",
        "Tiap kolom berjumlah 100% dari sahamnya, jadi komposisinya bisa dibandingkan walau jumlah uangnya berbeda. Portofolio yang masih baru jarang dekat dengan target; DCA bulanan menutup selisihnya dengan uang baru, bukan dengan menjual.")}</p>
      {!bibit.empty && <p className="text-sm"><b className="font-medium">Bibit {rp(bibit.totals.market_value)}</b> · {t("paper stocks", "saham paper")} {rp(paperTotal === 1 ? 0 : paperTotal)}
        {missing.length > 0 && <> · {t("in the plan but not in your Bibit", "ada di rencana tapi tidak di Bibit Anda")}: {missing.join(", ")}</>}</p>}
      {!bibit.empty && bibit.missing_years.length > 0 && <p className="text-sm text-warn">{t("Your Bibit column is incomplete: missing", "Kolom Bibit belum lengkap: kurang")} {bibit.missing_years.join(", ")}.</p>}
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-muted"><tr>
            <th className="pb-2 pr-4 font-medium">{t("Stock", "Saham")}</th><th className="pb-2 pr-4 text-right font-medium">{t("Plan target", "Target rencana")}</th>
            <th className="pb-2 pr-4 text-right font-medium">Paper</th>{!bibit.empty && <th className="pb-2 pr-4 text-right font-medium">{t("Your Bibit", "Bibit Anda")}</th>}
            <th className="pb-2 font-medium">{t("Under your rules", "Menurut aturan Anda")}</th></tr></thead>
          <tbody>{rows.map(({ k, target, paper, real: w, h, p }) => {
            const a = p?.status.action ?? (h?.buy_pause ? "pause" : null);
            return (
              <tr key={k} className="border-t border-border">
                <td className="py-2 pr-4"><span className="font-semibold">{k}</span></td>
                <td className="num py-2 pr-4 text-right">{target ? `${num(target, 1)}%` : "–"}</td>
                <td className="num py-2 pr-4 text-right">{paper ? `${num(paper, 1)}%` : "–"}</td>
                {!bibit.empty && <td className="num py-2 pr-4 text-right font-semibold">{w ? `${num(w, 1)}%` : "–"}</td>}
                <td className="py-2">{a ? <Badge cls={`inline-block ${ACTION_CLS[a]}`}>{STATUS[a][lang]}</Badge> : <span className="text-muted">{t("can be bought", "bisa dibeli")}</span>}</td>
              </tr>);
          })}</tbody>
        </table>
      </div>
    </div>
  );
}

export function WizardView({ tick, go, onImported }: { tick: number; go: (v: View) => void; onImported: () => void }) {
  const [lang, choose] = useLang();
  const t: T = (en, id) => (lang === "id" ? id : en);
  const [who, setWho] = useState<Who | null>(null);
  const [i, setI] = useState(0);
  const [plan] = useLoad<Plan>("/plan", tick);
  const [bibit] = useLoad<BibitSummary>("/bibit", tick);
  const [screen] = useLoad<{ result: ScreenResult | null }>("/screen", tick);
  const [home] = useLoad<Home>("/home", tick);

  const steps: [StepId, string][] = [
    ["start", t("Start", "Mulai")], ["how", t("How it works", "Cara kerja")],
    ...(who === "bibit" ? [["import", t("Your portfolio", "Portofolio Anda")] as [StepId, string]] : []),
    ["why", t("Why these stocks", "Kenapa saham ini")], ["compare", t("Compare", "Bandingkan")], ["actions", t("What to do", "Tindakan")],
  ];
  const step = steps[i][0];
  const leave = (v: View) => { try { localStorage.setItem(DONE, "1"); } catch { /* private mode */ } go(v); };
  const move = (n: number) => { setI(n); window.scrollTo(0, 0); };
  const pick = (w: Who) => { setWho(w); move(1); };
  const title: Record<StepId, string> = {
    start: t("Welcome. Let's set you up in about five minutes.", "Selamat datang. Mari mulai, sekitar lima menit."),
    how: t("One simple routine, repeated every month", "Satu rutinitas sederhana, diulang tiap bulan"),
    import: t("Bring in what you already own", "Masukkan saham yang sudah Anda punya"),
    why: t("Why these stocks, and which ones are on hold", "Kenapa saham ini, dan mana yang ditahan"),
    compare: t("The plan next to what you hold today", "Rencana, di samping yang Anda pegang sekarang"),
    actions: t("Your next steps", "Langkah Anda berikutnya"),
  };
  const choices: [string, string, () => void][] = [
    [t("I'm starting from zero", "Saya mulai dari nol"), t("No stocks yet. Learn how the plan works first.", "Belum punya saham. Pelajari dulu cara kerja rencananya."), () => pick("new")],
    [t("I already own stocks in Bibit", "Saya sudah punya saham di Bibit"), t("Import the history and compare it with the plan.", "Impor riwayatnya dan bandingkan dengan rencana."), () => pick("bibit")],
    [t("I've used this app before", "Saya sudah pernah pakai aplikasi ini"), t("Skip to Home and see what needs doing.", "Langsung ke Home dan lihat apa yang perlu dilakukan."), () => leave("home")],
  ];

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <ol className="mr-auto flex flex-wrap gap-x-4 gap-y-1 text-sm">
          {steps.map(([id, label], n) => (
            <li key={id}>
              <button disabled={n > i} aria-current={n === i ? "step" : undefined} onClick={() => move(n)}
                className={`flex items-center gap-1.5 py-1 ${n === i ? "font-semibold text-text" : n < i ? "text-muted hover:text-text" : "text-muted/60"}`}>
                {n < i ? <Check className="h-3.5 w-3.5 text-up" /> : <span className="num text-xs">{n + 1}</span>}{label}
              </button>
            </li>
          ))}
        </ol>
        <LangToggle lang={lang} choose={choose} />
      </div>

      <h1 className="text-2xl font-semibold">{title[step]}</h1>

      {step === "start" && (
        <div className="space-y-5">
          <p className="max-w-prose">{t(
            "IDX Agent helps you follow a long-term plan for Shariah stocks: buy a little every month, check the companies twice a year, and avoid emotional selling. Its buying and selling is simulated (\"paper\"), so no real money moves.",
            "IDX Agent membantu Anda menjalankan rencana jangka panjang untuk saham syariah: beli sedikit tiap bulan, cek perusahaannya dua kali setahun, dan hindari menjual karena emosi. Jual belinya hanya simulasi (\"paper\"), jadi tidak ada uang sungguhan yang bergerak.")}</p>
          <div>
            <h2 className="mb-2 font-semibold">{t("Which one is you?", "Anda yang mana?")}</h2>
            <div className="divide-y divide-border rounded-lg border border-border bg-panel">
              {choices.map(([label, sub, act]) => (
                <button key={label} onClick={act} className="block w-full px-4 py-3 text-left first:rounded-t-lg last:rounded-b-lg hover:bg-panel-2">
                  <span className="block font-medium">{label}</span><span className="block text-sm text-muted">{sub}</span>
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {step === "how" && (
        <div className="space-y-5">
          <ol className="max-w-prose list-decimal space-y-3 pl-5">
            <li><b className="font-semibold">{t("Check.", "Cek.")}</b> {t("In June and December the screener tests every Shariah stock for profit, cash flow and debt.", "Setiap Juni dan Desember, screener menguji semua saham syariah: laba, arus kas, dan utang.")}</li>
            <li><b className="font-semibold">{t("Buy.", "Beli.")}</b> {t(`Every month the simulation adds ${plan ? rp(plan.dca.monthly_contribution) : "money"} and buys whichever plan stocks are furthest below their target. Stocks that fail the check or cost more than fair value wait.`, `Tiap bulan simulasi menambah ${plan ? rp(plan.dca.monthly_contribution) : "uang"} dan membeli saham rencana yang paling jauh di bawah targetnya. Saham yang gagal cek atau harganya di atas nilai wajar menunggu dulu.`)}</li>
            <li><b className="font-semibold">{t("Approve.", "Setujui.")}</b> {t("The app only proposes. You approve or reject each order.", "Aplikasi hanya mengusulkan. Anda yang menyetujui atau menolak tiap order.")}</li>
            <li><b className="font-semibold">{t("Leave slowly.", "Keluar pelan-pelan.")}</b> {t("A stock that fails twice is sold in thirds, and only at a fair price. One that leaves the Shariah list is sold within 30 days.", "Saham yang gagal dua kali dijual sepertiga demi sepertiga, dan hanya di harga wajar. Saham yang keluar dari daftar syariah dijual dalam 30 hari.")}</li>
          </ol>
          <Panel title={t("Two portfolios, kept apart", "Dua portofolio, terpisah")}>
            <p className="max-w-prose text-sm">{t(
              "The paper account is the simulation that follows the plan. Your Bibit portfolio is real; the app can only read the PDFs you upload, and it never trades there.",
              "Akun paper adalah simulasi yang mengikuti rencana. Portofolio Bibit Anda itu asli; aplikasi hanya bisa membaca PDF yang Anda upload, dan tidak pernah bertransaksi di sana.")}</p>
          </Panel>
        </div>
      )}

      {step === "import" && (
        <div className="space-y-4">
          {bibit && !bibit.empty && (
            <p className="flex items-start gap-2 text-sm"><Check className="mt-0.5 h-4 w-4 shrink-0 text-up" /><span>
              {t(`Already imported: ${bibit.count} transactions, ${bibit.positions.length} stocks worth ${rp(bibit.totals.market_value)}. Add more files or continue.`,
                `Sudah diimpor: ${bibit.count} transaksi, ${bibit.positions.length} saham senilai ${rp(bibit.totals.market_value)}. Tambah file lain atau lanjut.`)}
              {bibit.missing_years.length > 0 && <span className="block text-warn">{t("Missing year:", "Tahun yang kurang:")} {bibit.missing_years.join(", ")}</span>}</span></p>
          )}
          <Uploader onDone={onImported} lang={lang} />
          <p className="text-sm text-muted">{t("No file at hand? Continue now and upload later on the Bibit page.", "Belum ada filenya? Lanjut saja dan upload nanti di halaman Bibit.")}</p>
        </div>
      )}

      {step === "why" && (screen ? <Why s={screen.result} plan={plan} t={t} /> : <p className="text-sm text-muted">{t("Loading…", "Memuat…")}</p>)}
      {step === "compare" && <Compare plan={plan} bibit={bibit} lang={lang} t={t} />}
      {step === "actions" && (home
        ? <NextSteps home={home} lang={lang} go={leave} />
        : <p className="text-sm text-muted">{t("Checking your plan and prices…", "Mengecek rencana dan harga…")}</p>)}

      {step !== "start" && (
        <div className="flex flex-wrap items-center gap-2 border-t border-border pt-4">
          <Btn onClick={() => move(i - 1)}>{t("Back", "Kembali")}</Btn>
          {step === "actions" ? <Btn variant="primary" onClick={() => leave("home")}>{t("Finish and open Home", "Selesai dan buka Home")}</Btn>
            : <Btn variant="primary" onClick={() => move(i + 1)}>{t("Continue", "Lanjut")}</Btn>}
          {step !== "actions" && <Btn variant="ghost" onClick={() => leave("home")}>{t("Skip", "Lewati")}</Btn>}
        </div>
      )}
    </div>
  );
}
