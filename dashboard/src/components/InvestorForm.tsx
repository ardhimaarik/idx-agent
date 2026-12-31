"use client";

import { useEffect, useState } from "react";
import { TriangleAlert } from "lucide-react";
import { api, rp, type Answers, type Investor } from "@/lib/api";
import type { Lang } from "./lang";

type Draft = { [K in keyof Answers]?: Answers[K] };
type Option = [value: string, label: string];

/** Yahoo's sector names, grouped the way people talk about them. */
const AVOID: [string, string, string][] = [
  ["commodity", "Commodities (coal, metals, palm oil, poultry)", "Komoditas (batu bara, logam, sawit, unggas)"],
  ["Consumer Defensive", "Food and daily goods", "Makanan dan kebutuhan harian"],
  ["Consumer Cyclical", "Retail and leisure", "Ritel dan gaya hidup"],
  ["Communication Services", "Telecom and media", "Telekomunikasi dan media"],
  ["Financial Services", "Shariah banks", "Bank syariah"],
  ["Healthcare", "Healthcare", "Kesehatan"],
  ["Real Estate", "Property", "Properti"],
];

/** Things the answers warn about. They never change which stocks are chosen. */
export function InvestorWarnings({ answers, lang }: { answers: Draft; lang: Lang }) {
  const t = (en: string, id: string) => (lang === "id" ? id : en);
  const list = [
    answers.horizon === "short" && t("Money you need within 5 years doesn't suit stocks: a fall of 30–40% can take years to recover.", "Uang yang dipakai dalam 5 tahun kurang cocok di saham: penurunan 30–40% bisa butuh bertahun-tahun untuk pulih."),
    answers.emergency === false && t("Build an emergency fund first (the plan suggests 6–12 months of expenses), so you never have to sell at a bad time.", "Siapkan dana darurat dulu (rencana ini menyarankan 6–12 bulan pengeluaran), supaya tidak terpaksa jual di waktu yang buruk."),
    answers.debt === true && t("Pay off interest-bearing debt first: its cost is certain, stock returns are not.", "Lunasi dulu utang berbunga: biayanya pasti, sedangkan hasil saham tidak."),
  ].filter(Boolean) as string[];
  if (!list.length) return null;
  return (
    <ul className="max-w-prose space-y-2 rounded-md border border-warn/40 bg-warn/10 p-3 text-sm">
      {list.map((w) => <li key={w} className="flex gap-2"><TriangleAlert className="mt-0.5 h-4 w-4 shrink-0 text-warn" />{w}</li>)}
    </ul>
  );
}

export function InvestorForm({ lang, onSaved, onBack, onSkip }: { lang: Lang; onSaved: () => void; onBack: () => void; onSkip: () => void }) {
  const t = (en: string, id: string) => (lang === "id" ? id : en);
  const [d, setD] = useState<Draft>({ avoid: [] });
  const [money, setMoney] = useState({ starting_cash: 0, monthly_contribution: 0 });
  const [started, setStarted] = useState(false);
  const [state, setState] = useState<"loading" | "ready" | "saving">("loading");
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    api<Investor>("/investor").then((r) => {
      if (r.answers) setD(r.answers);
      setMoney({ starting_cash: r.starting_cash, monthly_contribution: r.monthly_contribution });
      setStarted(r.started); setState("ready");
    }).catch((e) => { setErr((e as Error).message); setState("ready"); });
  }, []);

  const save = async () => {
    setState("saving"); setErr(null);
    try {
      await api("/investor", { method: "PUT", body: JSON.stringify({ ...d, ...money }) });
      onSaved();
    } catch (e) { setErr((e as Error).message); setState("ready"); }
  };
  const radios = (name: keyof Answers, legend: string, options: Option[], hint?: string) => (
    <fieldset>
      <legend className="mb-2 font-medium">{legend}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map(([value, label]) => (
          <label key={value} className="flex cursor-pointer items-center gap-2 rounded-md border border-border bg-panel px-3 py-2 text-sm has-checked:border-accent has-checked:bg-accent/10">
            <input type="radio" required name={name} className="accent-[var(--accent)]" checked={String(d[name]) === value}
              onChange={() => setD({ ...d, [name]: value === "true" ? true : value === "false" ? false : value })} />{label}
          </label>
        ))}
      </div>
      {hint && <p className="mt-1.5 max-w-prose text-xs text-muted">{hint}</p>}
    </fieldset>
  );
  const amount = (key: keyof typeof money, label: string) => (
    <label className="block space-y-1 text-sm">
      <span className="flex justify-between gap-2"><span>{label}</span><span className="num text-muted">{rp(money[key])}</span></span>
      <input type="number" min={0} step="any" required inputMode="numeric" value={money[key]} onChange={(e) => setMoney({ ...money, [key]: Number(e.target.value) })}
        className="num w-full rounded-md border border-border bg-panel-2 px-3 py-2 outline-none focus:border-accent" />
    </label>
  );
  const yesNo: Option[] = [["true", t("Yes", "Ya")], ["false", t("No", "Tidak")]];
  if (state === "loading") return <p className="text-sm text-muted">{t("Loading…", "Memuat…")}</p>;

  return (
    <form className="space-y-6" onSubmit={(e) => { e.preventDefault(); save(); }}>
      <p className="max-w-prose text-sm">{t(
        "The next step screens the stocks and leaves out what doesn't fit you. This app has one plan, so your answers change it for everyone who uses this dashboard. They are stored only on the computer that runs the app.",
        "Langkah berikutnya menyaring saham dan melewati yang tidak cocok untuk Anda. Aplikasi ini hanya punya satu rencana, jadi jawaban Anda mengubahnya untuk semua yang memakai dashboard ini. Jawabannya hanya disimpan di komputer yang menjalankan aplikasi.")}</p>
      {radios("horizon", t("When will you need this money?", "Kapan uang ini akan dipakai?"),
        [["short", t("Within 5 years", "Kurang dari 5 tahun")], ["mid", t("In 5–10 years", "5–10 tahun lagi")], ["long", t("After 10 years", "Lebih dari 10 tahun")]])}
      {radios("emergency", t("Do you have an emergency fund?", "Sudah punya dana darurat?"), yesNo)}
      {radios("debt", t("Do you have interest-bearing debt, such as a credit card or online loan?", "Ada utang berbunga, misalnya kartu kredit atau pinjol?"), yesNo)}
      <InvestorWarnings answers={d} lang={lang} />
      <fieldset>
        <legend className="mb-2 font-medium">{t("How much will the simulation invest?", "Berapa yang diinvestasikan di simulasi?")}</legend>
        <div className="grid max-w-xl gap-3 sm:grid-cols-2">
          {amount("starting_cash", t("Starting amount (Rp)", "Modal awal (Rp)"))}
          {amount("monthly_contribution", t("Every month (Rp)", "Setiap bulan (Rp)"))}
        </div>
        <p className="mt-1.5 max-w-prose text-xs text-muted">{t("Paper money, not real money. Stocks where one lot (100 shares) costs more than a quarter of the monthly amount are left out.", "Uang simulasi, bukan uang asli. Saham yang harga 1 lot-nya (100 lembar) lebih dari seperempat setoran bulanan dilewati.")}
          {started && ` ${t("The paper account is already in use, so a new starting amount waits for the next reset.", "Akun paper sudah dipakai, jadi modal awal yang baru menunggu reset berikutnya.")}`}</p>
      </fieldset>
      {radios("drop", t("Your stocks fall 30%. What do you do?", "Saham Anda turun 30%. Apa yang Anda lakukan?"),
        [["sell", t("Sell, I couldn't take it", "Jual, saya tidak tahan")], ["hold", t("Hold", "Tahan")], ["buy", t("Buy more", "Tambah")]],
        d.drop === "sell" ? t("Then the plan is more careful: companies with little debt, and at most 1 commodity stock instead of 3. It can still fall 30%.", "Rencananya jadi lebih hati-hati: perusahaan dengan utang kecil, dan maksimal 1 saham komoditas, bukan 3. Tetap bisa turun 30%.") : undefined)}
      {radios("shariah", t("Should the stocks be Shariah-compliant?", "Apakah sahamnya harus syariah?"),
        [["des", t("Yes, on OJK's official list (DES)", "Ya, sesuai daftar resmi OJK (DES)")], ["strict", t("Yes, and stricter: debt at most 30% of market value", "Ya, dan lebih ketat: utang maksimal 30% dari nilai pasar")],
          ["any", t("No, non-Shariah is fine", "Tidak, nonsyariah tidak masalah")]],
        d.shariah === "any" ? t("Stocks outside the DES are screened too, including conventional banks and tobacco. This needs a new screen of a few minutes. If you later choose Shariah again, the app proposes selling the non-Shariah stocks in the paper account.",
          "Saham di luar DES ikut disaring, termasuk bank konvensional dan rokok. Ini butuh penyaringan baru selama beberapa menit. Kalau nanti Anda memilih syariah lagi, aplikasi akan mengusulkan menjual saham nonsyariah di akun paper.")
        : d.shariah === "strict" ?         t("On the DES, plus the debt limit used by the AAOIFI standard. It is an estimate, not a fatwa: the data doesn't separate Shariah financing from interest-bearing loans, and says nothing about non-halal income. Banks are judged by the DES only.",
          "Harus ada di DES, ditambah batas utang seperti di standar AAOIFI. Ini perkiraan, bukan fatwa: datanya tidak memisahkan pembiayaan syariah dari utang berbunga, dan tidak memuat pendapatan nonhalal. Bank hanya dinilai dari DES.") : undefined)}
      <fieldset>
        <legend className="mb-2 font-medium">{t("Anything you want to avoid? (optional)", "Ada yang ingin dihindari? (opsional)")}</legend>
        <div className="flex flex-wrap gap-2">
          {AVOID.map(([value, en, id]) => (
            <label key={value} className="flex cursor-pointer items-center gap-2 rounded-md border border-border bg-panel px-3 py-2 text-sm has-checked:border-accent has-checked:bg-accent/10">
              <input type="checkbox" className="accent-[var(--accent)]" checked={d.avoid?.includes(value) ?? false}
                onChange={(e) => setD({ ...d, avoid: e.target.checked ? [...(d.avoid ?? []), value] : d.avoid?.filter((x) => x !== value) })} />{t(en, id)}
            </label>
          ))}
        </div>
      </fieldset>
      {err && <p role="alert" className="text-sm text-down">{err}</p>}
      <div className="flex flex-wrap items-center gap-2 border-t border-border pt-4">
        <button type="button" onClick={onBack} className="rounded-md border border-border bg-panel-2 px-3 py-1.5 text-sm font-medium hover:border-muted">{t("Back", "Kembali")}</button>
        <button type="submit" disabled={state === "saving"} className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50">
          {state === "saving" ? t("Screening…", "Menyaring…") : t("Save and screen", "Simpan dan saring")}</button>
        <button type="button" onClick={onSkip} className="px-3 py-1.5 text-sm font-medium text-muted hover:text-text">{t("Continue without saving", "Lanjut tanpa menyimpan")}</button>
      </div>
    </form>
  );
}
