"use client";

import { useCallback, useEffect, useState } from "react";
import { Check, LoaderCircle } from "lucide-react";
import { rp, type Actions, type BibitSummary, type Home, type Plan, type Screen } from "@/lib/api";
import { Uploader } from "./BibitView";
import { NextSteps } from "./HomeView";
import { LangToggle, useLang } from "./lang";
import { useLoad } from "./PlanViews";
import { ActionTable, RankingTable } from "./Ranking";
import { InvestorForm, InvestorWarnings } from "./InvestorForm";
import { ScreenFunnel } from "./ScreenFunnel";
import type { View } from "./Terminal";
import { Btn, Panel } from "./ui";

const DONE = "wizard-done-3"; // raise the number when the steps change, so everyone sees the new version once
export function wizardDone(): boolean {
  try { return localStorage.getItem(DONE) === "1"; } catch { return true; /* no storage: don't show it every time */ }
}

type T = (en: string, id: string) => string;
type Who = "new" | "bibit";
type StepId = "start" | "how" | "you" | "import" | "why" | "plan" | "actions";

export function WizardView({ tick, at, go, onImported }: { tick: number; at: number; go: (page: View | `wizard/${number}`) => void; onImported: () => void }) {
  const [lang, choose] = useLang();
  const t: T = (en, id) => (lang === "id" ? id : en);
  const [who, setWho] = useState<Who | null>(null);
  const [played, setPlayed] = useState(false);
  const funnelDone = useCallback(() => setPlayed(true), []);
  const [plan] = useLoad<Plan>("/plan", tick);
  const [bibit] = useLoad<BibitSummary>("/bibit", tick);
  const [poll, setPoll] = useState(0);
  const [screen] = useLoad<Screen>("/screen", tick + poll);
  const running = screen?.running ?? false;
  useEffect(() => { // a new screen takes a few minutes: look again until it is done, then load everything that depends on it
    if (!running) return;
    const id = setInterval(() => setPoll((n) => n + 1), 5000);
    return () => { clearInterval(id); onImported(); };
  }, [running, onImported]);
  const [actions] = useLoad<Actions>("/actions", tick);
  const [home] = useLoad<Home>("/home", tick);

  const steps: [StepId, string][] = [
    ["start", t("Start", "Mulai")], ["how", t("How it works", "Cara kerja")],
    ["you", t("About you", "Data Anda")],
    ["why", t("Screening", "Penyaringan")],
    ...(who === "bibit" ? [["import", t("Your portfolio", "Portofolio Anda")] as [StepId, string]] : []),
    ["plan", t("Your plan", "Rencana Anda")], ["actions", t("What to do", "Tindakan")],
  ];
  const i = who ? Math.min(Math.max(at, 0), steps.length - 1) : 0; // the step is in the address; after a refresh, choose again
  const step = steps[i][0];
  const leave = (v: View) => { try { localStorage.setItem(DONE, "1"); } catch { /* private mode */ } go(v); };
  const move = (n: number) => go(`wizard/${n}`);
  const pick = (w: Who) => { setWho(w); move(1); };
  const title: Record<StepId, string> = {
    start: t("Welcome. Let's set you up in about five minutes.", "Selamat datang. Mari mulai, sekitar lima menit."),
    how: t("One simple routine, repeated every month", "Satu rutinitas sederhana, diulang tiap bulan"),
    you: t("A few questions about you", "Beberapa pertanyaan tentang Anda"),
    import: t("Bring in what you already own", "Masukkan saham yang sudah Anda punya"),
    why: t("From every listed company to a ranking", "Dari semua perusahaan di bursa sampai jadi peringkat"),
    plan: t("Your plan, and what to do with each stock", "Rencana Anda, dan sinyal untuk tiap saham"),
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
            <li><b className="font-semibold">{t("Check.", "Cek.")}</b> {t("In June and December the screener tests every Shariah stock, scores the healthy ones, and the best 12 become the plan.", "Setiap Juni dan Desember, screener menguji semua saham syariah, memberi skor yang sehat, dan 12 terbaik menjadi rencana.")}</li>
            <li><b className="font-semibold">{t("Buy.", "Beli.")}</b> {t(`Every month the simulation adds ${plan ? rp(plan.dca.monthly_contribution) : "money"} and buys whichever plan stocks are furthest below their target. Stocks that cost more than fair value wait.`, `Tiap bulan simulasi menambah ${plan ? rp(plan.dca.monthly_contribution) : "uang"} dan membeli saham rencana yang paling jauh di bawah targetnya. Saham yang harganya di atas nilai wajar menunggu dulu.`)}</li>
            <li><b className="font-semibold">{t("Approve.", "Setujui.")}</b> {t("The app only proposes. You approve or reject each order.", "Aplikasi hanya mengusulkan. Anda yang menyetujui atau menolak tiap order.")}</li>
            <li><b className="font-semibold">{t("Leave slowly.", "Keluar pelan-pelan.")}</b> {t("A stock that fails twice, or is beaten by a much better one twice, is sold in thirds, and only at a fair price. One that leaves the Shariah list is sold within 30 days.", "Saham yang dua kali gagal, atau dua kali kalah jauh dari saham lain, dijual sepertiga demi sepertiga, dan hanya di harga wajar. Saham yang keluar dari daftar syariah dijual dalam 30 hari.")}</li>
          </ol>
          <Panel title={t("Two portfolios, kept apart", "Dua portofolio, terpisah")}>
            <p className="max-w-prose text-sm">{t(
              "The paper account is the simulation that follows the plan. Your Bibit portfolio is real; the app can only read the PDFs you upload, and it never trades there.",
              "Akun paper adalah simulasi yang mengikuti rencana. Portofolio Bibit Anda itu asli; aplikasi hanya bisa membaca PDF yang Anda upload, dan tidak pernah bertransaksi di sana.")}</p>
          </Panel>
        </div>
      )}

      {step === "you" && <InvestorForm lang={lang} onBack={() => move(i - 1)} onSkip={() => move(i + 1)}
        onSaved={() => { setPlayed(false); onImported(); move(i + 1); }} />}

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

      {step === "why" && running && (
        <p role="status" className="flex max-w-prose items-start gap-3 text-sm"><LoaderCircle className="mt-0.5 h-5 w-5 shrink-0 animate-spin text-accent" />
          {t("Screening the stocks with your answers. This takes a few minutes; you can leave this page open or come back later.", "Sedang menyaring saham dengan jawaban Anda. Butuh beberapa menit; halaman ini boleh dibiarkan terbuka atau ditinggal dulu.")}</p>)}
      {step === "why" && !running && screen?.missing_pool && (
        <p className="max-w-prose rounded-md border border-warn/40 bg-warn/10 p-3 text-sm">{t("Non-Shariah stocks aren't in this result yet, because the last screen couldn't include them. Run it again on the Screener page.", "Saham nonsyariah belum ada di hasil ini, karena penyaringan terakhir belum bisa memasukkannya. Jalankan lagi di halaman Screener.")}</p>)}
      {step === "why" && !running && (screen ? (
        <div className="space-y-6">
          {screen.funnel && <ScreenFunnel screen={screen} lang={lang} played={played} onDone={funnelDone} />}
          {!screen.result && <p className="text-sm">{t("The screener builds the ranking. Start it from the Screener page; it takes a few minutes.", "Screener yang membentuk peringkatnya. Mulai dari halaman Screener; butuh beberapa menit.")}</p>}
          {played && screen.result && (
            <section className="space-y-3">
              <h2 className="font-semibold">{t(`Ranking 1: the ${screen.result.passed} stocks that passed`, `Ranking 1: ${screen.result.passed} saham yang lolos`)}</h2>
              <RankingTable screen={screen} lang={lang} />
            </section>)}
        </div>
      ) : <p className="text-sm text-muted">{t("Loading…", "Memuat…")}</p>)}
      {step === "plan" && (actions && screen ? (
        <div className="space-y-4">
          <p className="max-w-prose text-sm">{actions.source === "bibit"
            ? t(`This is ranking 2: ${100 - screen.scoring.own_bonus}% of the company score, plus ${screen.scoring.own_bonus} points for stocks you already own in Bibit. Percentages are shares of all your stocks.`,
              `Ini ranking 2: ${100 - screen.scoring.own_bonus}% dari skor perusahaan, ditambah ${screen.scoring.own_bonus} poin untuk saham yang sudah Anda punya di Bibit. Persentasenya adalah porsi dari seluruh saham Anda.`)
            : t("No Bibit portfolio is imported, so no stock gets points for being owned. Percentages are shares of the paper account.", "Portofolio Bibit belum diimpor, jadi tidak ada saham yang mendapat poin kepemilikan. Persentasenya adalah porsi dari akun paper.")}</p>
          <p className="max-w-prose text-sm">{t(`The top 12 become the plan, with at most 2 per sector and ${screen.max_commodity} commodity ${screen.max_commodity === 1 ? "stock" : "stocks"}, so one bad industry can't sink it.`,
            `12 teratas menjadi rencana, maksimal 2 per sektor dan ${screen.max_commodity} saham komoditas, supaya satu industri yang jatuh tidak menenggelamkannya.`)}
            {plan && <> {t(`Every order also has guardrails: at most ${plan.limits.max_stock_cost_pct}% in one stock and ${plan.limits.max_sector_pct}% in one sector, ${plan.limits.sell_cooldown_days} days to think before selling, and ${plan.autopilot ? "auto-approve is on, so orders in the simulation run without asking you" : "nothing happens until you approve it"}.`,
              `Setiap order juga punya pagar pengaman: maksimal ${plan.limits.max_stock_cost_pct}% di satu saham dan ${plan.limits.max_sector_pct}% di satu sektor, ${plan.limits.sell_cooldown_days} hari berpikir sebelum menjual, dan ${plan.autopilot ? "auto-approve sedang menyala, jadi order simulasi jalan tanpa bertanya" : "tidak ada yang terjadi sebelum Anda setujui"}.`)}</>}</p>
          {screen.investor && <InvestorWarnings answers={screen.investor} lang={lang} />}
          <ActionTable actions={actions} lang={lang} />
        </div>
      ) : <p className="text-sm text-muted">{t("Loading prices…", "Memuat harga…")}</p>)}
      {step === "actions" && (home
        ? <NextSteps home={home} lang={lang} go={leave} />
        : <p className="text-sm text-muted">{t("Checking your plan and prices…", "Mengecek rencana dan harga…")}</p>)}

      {step !== "start" && step !== "you" && (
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
