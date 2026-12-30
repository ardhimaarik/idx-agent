"use client";

import { RefreshCw } from "lucide-react";

export function Panel({ title, right, children, className = "" }: { title?: string; right?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <section className={`rounded-lg border border-border bg-panel ${className}`}>
      {title && (
        <header className="flex items-center justify-between gap-2 border-b border-border px-4 py-2.5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-muted">{title}</h2>
          {right}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function Stat({ label, value, sub, subTone }: { label: string; value: string; sub?: string; subTone?: string }) {
  return (
    <div className="rounded-lg border border-border bg-panel px-4 py-3">
      <div className="text-xs uppercase tracking-wider text-muted">{label}</div>
      <div className="num mt-1 text-xl font-semibold">{value}</div>
      {sub && <div className={`num text-sm ${subTone ?? "text-muted"}`}>{sub}</div>}
    </div>
  );
}

export function Btn({ children, onClick, busy, variant = "default", title }: { children: React.ReactNode; onClick: () => void; busy?: boolean; variant?: "default" | "primary" | "ghost"; title?: string }) {
  const styles = {
    default: "border border-border bg-panel-2 hover:border-muted",
    primary: "bg-accent text-white hover:opacity-90",
    ghost: "text-muted hover:text-text",
  }[variant];
  return (
    <button title={title} disabled={busy} onClick={onClick}
      className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition disabled:opacity-50 ${styles}`}>
      {busy && <RefreshCw className="h-3.5 w-3.5 animate-spin" />}{children}
    </button>
  );
}

export const Badge = ({ children, cls = "" }: { children: React.ReactNode; cls?: string }) => (
  <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide ${cls || "bg-panel-2 text-muted"}`}>{children}</span>
);

