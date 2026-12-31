"use client";

import { useEffect, useState } from "react";
import { Check, LoaderCircle } from "lucide-react";
import { num, when, type Pillar, type Plan, type Screen, type Skip } from "@/lib/api";
import type { Lang } from "./lang";
import { SKIP } from "./Ranking";
import { Btn } from "./ui";

const STEP_MS = 1300;
const IDX_LISTED = 900; // "more than 900" companies on the exchange; only used for the first line and its bar

type Stage = { title: string; text: string; count?: string; bar?: number };

/** Replays the last real screen stage by stage: from every IDX company down to the plan it produced. */
export function ScreenFunnel({ screen, plan, lang, played, onDone }: {
  screen: Screen; plan: Plan; lang: Lang; played: boolean; onDone: () => void;
}) {
  const t = (en: string, id: string) => (lang === "id" ? id : en);
  const r = screen.result!, f = screen.funnel!;
  const model = plan.holdings.filter((h) => h.in_model);
  const at = (id: string) => f.stages.find((s) => s.id === id)!;
  const L = plan.limits;
  const W = screen.scoring.weights, total = Object.values(W).reduce((x, y) => x + y, 0);
  const share = (p: Pillar) => num(screen.pillars[p].reduce((x, k) => x + W[k], 0) / total * 100, 0);

  const passed = r.rows.filter((x) => !x.fails.length), unfit = passed.filter((x) => x.skips?.length), fit = passed.length - unfit.length;
  const reasons = (Object.keys(SKIP) as Skip[]).map((k) => [unfit.filter((x) => x.skips!.includes(k)).length, SKIP[k][lang]] as const)
    .filter(([c]) => c > 0).map(([c, why]) => `${c} (${why})`).join(", ");

  const stages: Stage[] = [
    { title: t("Every company on the exchange", "Semua perusahaan di bursa"), count: `${IDX_LISTED}+`, bar: IDX_LISTED,
      text: t("The starting point: all stocks listed on IDX.", "Titik awal: semua saham yang tercatat di BEI.") },
    { title: t("Is it Shariah?", "Apakah syariah?"), ...(r.pool === "any" ? { count: num(r.listed), bar: r.listed } : { count: num(r.des_count), bar: r.des_count }),
      text: r.pool === "any" ? t(`You chose to allow non-Shariah stocks, so the ${num(r.listed! - r.des_count)} stocks outside the DES are screened too.`, `Anda memilih nonsyariah tidak masalah, jadi ${num(r.listed! - r.des_count)} saham di luar DES ikut disaring.`) : t("Only stocks on OJK's official Shariah list (DES) stay.", "Hanya saham di daftar syariah resmi OJK (DES) yang lanjut.") },
    { title: t("What is the goal?", "Apa tujuannya?"),
      text: t("Your plan: invest for 15–20 years and sit through drops of 30–40%. So the next checks look for lasting businesses, not quick price moves. Money you need within about 5 years doesn't belong here.",
        "Rencana Anda: investasi 15–20 tahun dan tahan saat turun 30–40%. Jadi pengecekan berikutnya mencari bisnis yang awet, bukan gerak harga cepat. Uang yang dibutuhkan dalam sekitar 5 tahun tidak cocok di sini.") },
    { title: t("Can you sell it when you need to?", "Bisa dijual saat perlu?"), count: num(at("liquid").left), bar: at("liquid").left,
      text: t("At least Rp5 billion must change hands every day.", "Transaksinya minimal Rp5 miliar per hari.") },
    { title: t("Is it a strong business?", "Apakah bisnisnya kuat?"), count: num(at("business").left), bar: at("business").left,
      text: t("Worth at least Rp5 trillion, and earning 10% or more a year on its owners' money (ROE), combining the 4-year average with the latest year. This is a rough sign of an edge over competitors; the app can't judge a real moat.",
        "Nilainya minimal Rp5 triliun, dan menghasilkan 10% atau lebih per tahun dari modal pemiliknya (ROE), gabungan rata-rata 4 tahun dan tahun terakhir. Ini tanda kasar adanya keunggulan; moat sebenarnya tidak bisa dinilai aplikasi.") },
    { title: t("Do the finances hold up?", "Apakah keuangannya sehat?"), count: num(at("audit").left), bar: at("audit").left,
      text: t("Real cash left over in 3 of the last 4 years, and debt of at most 3 years of operating profit (EBITDA). Banks skip this check.",
        "Ada sisa kas nyata di 3 dari 4 tahun terakhir, dan utang bersih maksimal 3 tahun laba operasional (EBITDA). Bank tidak kena cek ini.") },
    { title: t("What is it worth?", "Berapa nilai wajarnya?"), count: num(at("value").left), bar: at("value").left,
      text: t("A fair value is estimated from past profit and cash flow. If it can't be estimated, the stock stops here.",
        "Nilai wajar diperkirakan dari laba dan arus kas masa lalu. Kalau tidak bisa diperkirakan, sahamnya berhenti di sini.") },
    { title: t("Is today's price good?", "Apakah harganya sedang bagus?"),
      text: t(`Of those: ${f.zones.buy} are well below fair value, ${f.zones.fair} a little below, and ${f.zones["above fair"]} above it. New stocks above fair value wait for a better price.`,
        `Dari yang lolos: ${f.zones.buy} jauh di bawah nilai wajar, ${f.zones.fair} sedikit di bawah, dan ${f.zones["above fair"]} di atasnya. Saham baru yang di atas nilai wajar menunggu harga lebih baik.`) },
    { title: t("Ranking 1: how good is each company?", "Ranking 1: seberapa bagus tiap perusahaan?"), count: num(at("value").left),
      text: t(`Every stock left gets a score out of 100: moat ${share("moat")}%, financial health ${share("health")}%, valuation ${share("value")}%. All of them are listed below.`,
        `Semua saham yang tersisa diberi skor maksimal 100: moat ${share("moat")}%, kesehatan keuangan ${share("health")}%, valuasi ${share("value")}%. Semuanya tampil di bawah.`) },
    ...(screen.investor ? [{ title: t("Does it fit you?", "Cocok untuk Anda?"), count: num(fit), bar: fit,
      text: unfit.length ? t(`Left out because of your answers: ${reasons}. They keep their score but can't enter the plan.`, `Dilewati karena jawaban Anda: ${reasons}. Skornya tetap ada, tapi tidak bisa masuk rencana.`)
        : t("Nothing had to be left out because of your answers.", "Tidak ada yang perlu dilewati karena jawaban Anda.") }] : []),
    { title: t("Ranking 2: together with what you own", "Ranking 2: digabung dengan saham Anda"), count: num(model.length), bar: model.length,
      text: t(`Next, stocks you already hold get ${screen.scoring.own_bonus} points. The top 12 become the plan, with at most 2 per sector and ${screen.max_commodity} commodity ${screen.max_commodity === 1 ? "stock" : "stocks"}, so one bad industry can't sink it.`,
        `Berikutnya, saham yang sudah Anda pegang mendapat ${screen.scoring.own_bonus} poin. 12 teratas menjadi rencana, maksimal 2 per sektor dan ${screen.max_commodity} saham komoditas, supaya satu industri yang jatuh tidak menenggelamkannya.`) },
    { title: t("Guardrails on every order", "Pagar pengaman di setiap order"),
      text: t(`At most ${L.max_stock_cost_pct}% in one stock and ${L.max_sector_pct}% in one sector, ${L.sell_cooldown_days} days to think before selling, and ${plan.autopilot ? "auto-approve is on, so orders in the simulation run without asking you" : "nothing happens until you approve it"}.`,
        `Maksimal ${L.max_stock_cost_pct}% di satu saham dan ${L.max_sector_pct}% di satu sektor, ${L.sell_cooldown_days} hari berpikir sebelum menjual, dan ${plan.autopilot ? "auto-approve sedang menyala, jadi order simulasi jalan tanpa bertanya" : "tidak ada yang terjadi sebelum Anda setujui"}.`) },
  ];

  const count = stages.length;
  const [n, setN] = useState(played ? count : 0); // stages finished
  useEffect(() => {
    if (n >= count) { onDone(); return; }
    const id = setTimeout(() => setN(n + 1), STEP_MS); // also with "reduce motion": the steps appear, only the sliding and fading is off
    return () => clearTimeout(id);
  }, [n, count, onDone]);

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-muted">{t("A replay of the real screen from", "Tayangan ulang screener sungguhan dari")} {when(r.ran_at)}.</p>
        {n < count ? <Btn onClick={() => setN(count)}>{t("Show all now", "Tampilkan semua")}</Btn>
          : <Btn variant="ghost" onClick={() => setN(0)}>{t("Play again", "Putar lagi")}</Btn>}
      </div>
      <ol>
        {stages.map((s, i) => {
          const done = i < n, now = i === n;
          return (
            <li key={i} className={`flex gap-3 transition-opacity duration-500 motion-reduce:transition-none ${done || now ? "" : "opacity-30"}`}>
              <div className="flex flex-col items-center">
                <span className={`grid h-6 w-6 shrink-0 place-items-center rounded-full border ${done ? "border-up text-up" : now ? "border-accent text-accent" : "border-border text-muted"}`}>
                  {done ? <Check className="h-3.5 w-3.5" /> : now ? <LoaderCircle className="h-3.5 w-3.5 animate-spin" /> : <span className="num text-[11px]">{i + 1}</span>}
                </span>
                {i < count - 1 && <span className={`w-px flex-1 ${done ? "bg-up/50" : "bg-border"}`} />}
              </div>
              <div className="min-w-0 flex-1 pb-5">
                <div className="flex flex-wrap items-baseline justify-between gap-x-4">
                  <span className="font-medium">{s.title}</span>
                  {done && s.count && <span className="num font-semibold">{s.count}</span>}
                </div>
                {s.bar != null && (
                  <div className="my-1.5 h-1.5 rounded-full bg-panel-2">
                    <div className="h-full rounded-full bg-accent transition-[width] duration-700 motion-reduce:transition-none" style={{ width: done ? `${(s.bar / IDX_LISTED) * 100}%` : "0%" }} />
                  </div>
                )}
                {(done || now) && <p className="max-w-prose text-sm text-muted">{s.text}</p>}
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
