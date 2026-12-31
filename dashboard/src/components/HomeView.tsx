"use client";

import { ArrowRight, CircleCheck } from "lucide-react";
import { num, pct, rp, tone, type Actions, type BibitSummary, type Home, type HomeStep, type Performance, type Plan, type ScreenResult, type Simulation } from "@/lib/api";
import { LangToggle, useLang, type Lang } from "./lang";
import { useLoad } from "./PlanViews";
import { ActionTable } from "./Ranking";
import type { View } from "./Terminal";
import { Btn, Panel } from "./ui";

type T = Record<Lang, string>;
type Go = (v: View) => void;

const day = (iso: string, lang: Lang) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString(lang === "id" ? "id-ID" : "en-GB", { day: "numeric", month: "long", year: "numeric" });

/** {x} becomes the step's items (tickers, a count, years). */
const STEPS: Record<string, { title: T; why: T; button: T }> = {
  health: {
    title: { en: "Fix a data problem: {x}", id: "Perbaiki masalah data: {x}" },
    why: { en: "Prices or jobs are failing, so the numbers here may be wrong.", id: "Harga atau proses otomatis bermasalah, jadi angka di sini bisa salah." },
    button: { en: "See details", id: "Lihat detail" },
  },
  bibit_des: {
    title: { en: "Off the Shariah list, in your Bibit: {x}", id: "Keluar dari daftar syariah, di Bibit Anda: {x}" },
    why: { en: "Your plan says to exit within 30 days, in an orderly way.", id: "Rencana Anda: keluar dalam 30 hari, dengan tertib." },
    button: { en: "Open Bibit", id: "Buka Bibit" },
  },
  proposals: {
    title: { en: "{x} paper orders wait for your approval", id: "{x} order paper menunggu persetujuan Anda" },
    why: { en: "Nothing is bought or sold in the simulation until you approve. They expire after 7 days.", id: "Tidak ada yang dibeli atau dijual di simulasi sebelum Anda setujui. Kedaluwarsa setelah 7 hari." },
    button: { en: "Review orders", id: "Tinjau order" },
  },
  dca: {
    title: { en: "Run this month's paper DCA", id: "Jalankan DCA paper bulan ini" },
    why: { en: "It adds the monthly money and proposes what to buy. In the first 5 business days it also runs by itself at 16:20.", id: "Menambah uang bulanan dan mengusulkan apa yang dibeli. Di 5 hari kerja pertama, ini juga jalan sendiri pukul 16:20." },
    button: { en: "Open Plan → Run DCA", id: "Buka Plan → Run DCA" },
  },
  screen: {
    title: { en: "Run the screener to build your plan", id: "Jalankan screener untuk membentuk rencana" },
    why: { en: "It scores the Shariah stocks and picks the best 12. Until then there is nothing to buy. It takes a few minutes.", id: "Memberi skor saham syariah dan memilih 12 terbaik. Sebelum itu belum ada yang dibeli. Butuh beberapa menit." },
    button: { en: "Open Screener", id: "Buka Screener" },
  },
  bibit_import: {
    title: { en: "Import your Bibit history", id: "Impor riwayat Bibit Anda" },
    why: { en: "Then your real portfolio can be compared with the plan. Skip this if you own no stocks there.", id: "Supaya portofolio asli Anda bisa dibandingkan dengan rencana. Lewati kalau Anda tidak punya saham di sana." },
    button: { en: "Upload PDFs", id: "Upload PDF" },
  },
  bibit_years: {
    title: { en: "Import the missing Bibit year: {x}", id: "Impor tahun Bibit yang belum ada: {x}" },
    why: { en: "Without it, your holdings and returns are incomplete.", id: "Tanpa itu, kepemilikan dan hasil Anda belum lengkap." },
    button: { en: "Upload PDFs", id: "Upload PDF" },
  },
  bibit_exit: {
    title: { en: "Matches your staged-exit rule: {x}", id: "Memenuhi aturan keluar bertahap Anda: {x}" },
    why: { en: "Failed two half-yearly screens and trades above fair value. Your rule allows selling a third after 7 days of thinking.", id: "Dua kali gagal screener setengah tahunan dan harganya di atas nilai wajar. Aturan Anda membolehkan jual sepertiga setelah 7 hari berpikir." },
    button: { en: "Open Bibit", id: "Buka Bibit" },
  },
  plan_paused: {
    title: { en: "The paper plan is not buying: {x}", id: "Rencana paper sedang tidak membeli: {x}" },
    why: { en: "They fail the screener or are above fair value. The money goes to the other stocks or stays as cash.", id: "Gagal screener atau di atas nilai wajar. Uangnya ke saham lain atau tetap jadi kas." },
    button: { en: "See why", id: "Lihat alasannya" },
  },
  bibit_pause: {
    title: { en: "In your Bibit, your rules say hold but don't add: {x}", id: "Di Bibit Anda, menurut aturan Anda tahan dan jangan tambah: {x}" },
    why: { en: "They fail the screener, are above fair value, or are over 15% of your stocks.", id: "Gagal screener, di atas nilai wajar, atau lebih dari 15% saham Anda." },
    button: { en: "See why", id: "Lihat alasannya" },
  },
  bibit_outside: {
    title: { en: "In your Bibit but not in the plan: {x}", id: "Ada di Bibit Anda tapi tidak di rencana: {x}" },
    why: { en: "They pass the screener, so there is no exit signal. The plan just doesn't add to them.", id: "Lolos screener, jadi tidak ada sinyal keluar. Rencana hanya tidak menambahnya." },
    button: { en: "Compare", id: "Bandingkan" },
  },
  plan_changed: {
    title: { en: "The last screen changed the plan: {x}", id: "Screener terakhir mengubah rencana: {x}" },
    why: { en: "+ came in, − went out. A stock leaves when it fails the check or another scores much higher. Leaving means no new buys, not an immediate sale.", id: "+ masuk, − keluar. Saham keluar kalau gagal cek atau ada yang skornya jauh lebih tinggi. Keluar artinya tidak dibeli lagi, bukan langsung dijual." },
    button: { en: "Open Screener", id: "Buka Screener" },
  },
};

const items = (x: string[]) => (x.length > 6 ? `${x.slice(0, 6).join(", ")} +${x.length - 6}` : x.join(", "));

export function NextSteps({ home, lang, go }: { home: Home; lang: Lang; go: Go }) {
  const t = (en: string, id: string) => (lang === "id" ? id : en);
  const todo = home.steps.filter((s) => s.level === "do");
  const know = home.steps.filter((s) => s.level === "know");
  const text = (s: HomeStep) => STEPS[s.id].title[lang].replace("{x}", items(s.items));
  return (
    <div className="space-y-4">
      <Panel title={t("To do now", "Lakukan sekarang")}>
        {todo.length === 0 && (
          <p className="flex items-start gap-2 text-sm"><CircleCheck className="mt-0.5 h-4 w-4 shrink-0 text-up" />
            {t("Nothing to do. That is normal for a long-term plan: most days need no action.", "Tidak ada yang perlu dilakukan. Itu normal untuk rencana jangka panjang: hampir setiap hari memang tidak perlu tindakan.")}</p>
        )}
        <ol className="divide-y divide-border">
          {todo.map((s, i) => (
            <li key={s.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3 first:pt-0 last:pb-0">
              <div className="min-w-0 flex-1 basis-64">
                <div className="font-medium">{text(s)}</div>
                <div className="text-sm text-muted">{STEPS[s.id].why[lang]}</div>
              </div>
              <Btn variant={i === 0 ? "primary" : "default"} onClick={() => go(s.view as View)}>{STEPS[s.id].button[lang]}</Btn>
            </li>
          ))}
        </ol>
        <p className="mt-3 border-t border-border pt-3 text-xs text-muted">
          {t("Coming up", "Berikutnya")}: DCA {day(home.next.dca, lang)} · {t("next half-yearly screen", "screener setengah tahunan")} {day(home.next.screen, lang)}
        </p>
      </Panel>
      {know.length > 0 && (
        <Panel title={t("Good to know · no action needed", "Perlu diketahui · tidak perlu tindakan")}>
          <ul className="space-y-3">
            {know.map((s) => (
              <li key={s.id} className="text-sm">
                <button className="text-left font-medium hover:text-accent" onClick={() => go(s.view as View)}>{text(s)}</button>
                <div className="text-muted">{STEPS[s.id].why[lang]}</div>
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </div>
  );
}

function Card({ title, value, cls = "", children, onClick }: { title: string; value: string; cls?: string; children: React.ReactNode; onClick: () => void }) {
  return (
    <button onClick={onClick} className="group flex flex-col rounded-lg border border-border bg-panel p-4 text-left hover:border-muted">
      <span className="flex w-full items-center justify-between text-sm font-medium">{title}<ArrowRight className="h-4 w-4 text-muted group-hover:text-accent" /></span>
      <span className={`num mt-2 text-xl font-semibold ${cls}`}>{value}</span>
      <span className="mt-1 text-sm text-muted">{children}</span>
    </button>
  );
}

export function HomeView({ tick, go }: { tick: number; go: Go }) {
  const [lang, choose] = useLang();
  const t = (en: string, id: string) => (lang === "id" ? id : en);
  const [home, homeErr] = useLoad<Home>("/home", tick);
  const [plan] = useLoad<Plan>("/plan", tick);
  const [bibit] = useLoad<BibitSummary>("/bibit", tick);
  const [screen] = useLoad<{ result: ScreenResult | null }>("/screen", tick);
  const [actions] = useLoad<Actions>("/actions", tick);
  const [perf] = useLoad<Performance>("/performance", tick);
  const [sim] = useLoad<Simulation>("/simulate?years=20", 0);

  const s = screen?.result;
  const model = plan?.holdings.filter((h) => h.in_model) ?? [];
  const paused = model.filter((h) => h.buy_pause).length;
  const d = perf?.dca;
  const gap = d && d.plan_return_pct != null && d.ihsg_return_pct != null ? d.plan_return_pct - d.ihsg_return_pct : null;
  const bn = (n: number) => `Rp${num(n / 1e9, 1)} ${t("billion", "miliar")}`;
  const last = <X,>(a: X[]) => a[a.length - 1];

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="mr-auto text-xl font-semibold">{t("Where you stand today", "Posisi Anda hari ini")}</h1>
        <Btn variant="ghost" onClick={() => go("wizard")}>{t("Replay the introduction", "Ulangi panduan awal")}</Btn>
        <LangToggle lang={lang} choose={choose} />
      </div>

      {home ? <NextSteps home={home} lang={lang} go={go} />
        : <Panel title={t("To do now", "Lakukan sekarang")}><p className="text-sm text-muted">{homeErr ?? t("Checking your plan and prices… the first time can take a minute.", "Mengecek rencana dan harga… pertama kali bisa sampai satu menit.")}</p></Panel>}

      {actions && actions.rows.length > 0 && <Panel title={t("Signal per stock", "Sinyal per saham")}><ActionTable actions={actions} lang={lang} /></Panel>}

      <section>
        <h2 className="mb-3 font-semibold">{t("How it all connects", "Bagaimana semuanya terhubung")}</h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <Card title={t("1. Screener: what is healthy?", "1. Screener: mana yang sehat?")} onClick={() => go("screener")}
            value={s ? t(`${s.passed} of ${s.des_count} pass`, `${s.passed} dari ${s.des_count} lolos`) : "–"}>
            {s ? t(`${s.liquid} Shariah stocks trade enough to be checked.`, `${s.liquid} saham syariah cukup ramai untuk dicek.`)
              : t("No screen has run yet.", "Screener belum pernah dijalankan.")}
          </Card>
          <Card title={t("2. Plan: what do we buy?", "2. Rencana: apa yang dibeli?")} onClick={() => go("plan")}
            value={plan ? t(`${model.length - paused} of ${model.length} buyable`, `${model.length - paused} dari ${model.length} bisa dibeli`) : "–"}>
            {t(`${paused} paused by the screener or by price. The rest share the monthly DCA.`, `${paused} ditahan karena screener atau harga. Sisanya berbagi DCA bulanan.`)}
          </Card>
          <Card title={t("3. Paper account (simulated)", "3. Akun paper (simulasi)")} onClick={() => go("overview")} value={plan ? rp(plan.nav) : "–"}>
            {plan && t(`${plan.counts.holdings} stocks. ${pct(plan.return_pct, 1)} on ${rp(plan.invested)} put in.`, `${plan.counts.holdings} saham. ${pct(plan.return_pct, 1)} dari ${rp(plan.invested)} yang disetor.`)}
          </Card>
          <Card title={t("Your Bibit portfolio (real)", "Portofolio Bibit (asli)")} onClick={() => go("bibit")}
            value={bibit && !bibit.empty ? rp(bibit.totals.market_value) : bibit ? t("Not imported", "Belum diimpor") : "–"}>
            {bibit && !bibit.empty ? <>
              <span className={tone(bibit.totals.unrealized)}>{rp(bibit.totals.unrealized)}</span> {t("unrealized", "belum direalisasi")} · {rp(bibit.totals.dividends)} {t("dividends", "dividen")}
              {bibit.missing_years.length > 0 && <span className="block text-warn">{t("Incomplete: missing", "Belum lengkap: kurang")} {bibit.missing_years.join(", ")}</span>}
            </> : t("Upload your PDFs to compare it with the plan.", "Upload PDF untuk membandingkannya dengan rencana.")}
          </Card>
          <Card title={t("4. Performance: is it working?", "4. Performa: apakah berhasil?")} onClick={() => go("performance")} cls={d && d.days >= 90 ? tone(gap) : ""}
            value={gap == null ? "–" : t(`${num(gap, 1)} pp vs IHSG`, `${num(gap, 1)} poin vs IHSG`)}>
            {d && d.days < 365 ? t(`Paper account, only ${d.days} days old. Too early to judge; wait at least a year.`, `Akun paper, baru ${d.days} hari. Terlalu dini untuk dinilai; tunggu minimal setahun.`)
              : t("Paper account against the same money in IHSG.", "Akun paper dibanding uang yang sama di IHSG.")}
          </Card>
          <Card title={t("5. Simulation: where could it lead?", "5. Simulasi: bisa sampai mana?")} onClick={() => go("simulator")} value={sim ? `≈ ${bn(last(sim.real_p50))}` : "–"}>
            {sim && t(`Middle outcome in 20 years, in today's money. 8 in 10 runs end between ${bn(last(sim.real_p10))} and ${bn(last(sim.real_p90))}. Not a forecast.`,
              `Hasil tengah dalam 20 tahun, dengan nilai uang hari ini. 8 dari 10 simulasi berakhir antara ${bn(last(sim.real_p10))} dan ${bn(last(sim.real_p90))}. Bukan ramalan.`)}
          </Card>
        </div>
      </section>
      <p className="text-xs text-muted">{t("The app applies the rules you chose. It is not financial advice, and it never trades your Bibit account.", "Aplikasi ini menerapkan aturan yang Anda pilih. Ini bukan nasihat keuangan, dan tidak pernah bertransaksi di akun Bibit Anda.")}</p>
    </div>
  );
}
