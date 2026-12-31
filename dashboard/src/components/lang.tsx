"use client";

import { useEffect, useState } from "react";
import { Languages } from "lucide-react";

export type Lang = "en" | "id";

function load(): Lang {
  try { return localStorage.getItem("guide-lang") === "id" ? "id" : "en"; } catch { return "en"; }
}

/** The language of Home, the wizard and the guide; one choice, remembered in this browser. */
export function useLang(): [Lang, (l: Lang) => void] {
  const [lang, setLang] = useState<Lang>("en");
  useEffect(() => { setLang(load()); }, []);
  return [lang, (l) => { setLang(l); try { localStorage.setItem("guide-lang", l); } catch { /* private mode */ } }];
}

export function LangToggle({ lang, choose }: { lang: Lang; choose: (l: Lang) => void }) {
  return (
    <div className="flex items-center gap-1 rounded-md border border-border bg-panel p-1" role="group" aria-label="Language">
      <Languages className="mx-1 h-4 w-4 text-muted" />
      {(["en", "id"] as const).map((l) => (
        <button key={l} onClick={() => choose(l)} aria-pressed={lang === l}
          className={`flex-1 whitespace-nowrap rounded px-2 py-1 text-xs font-medium ${lang === l ? "bg-accent text-white" : "text-muted hover:text-text"}`}>
          {l === "en" ? "English" : "Bahasa Indonesia"}
        </button>
      ))}
    </div>
  );
}
