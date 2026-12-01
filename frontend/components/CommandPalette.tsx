"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";

type Item = { label: string; hint: string; href: string; keywords: string };

const NAV: Item[] = [
  { label: "Dashboard", hint: "KPIs and daily report", href: "/", keywords: "home kpi overview" },
  { label: "Booking Inbox", hint: "Outlook intake candidates", href: "/bookings", keywords: "bookings inbox outlook intake tfn" },
  { label: "Students", hint: "Registry and analytics", href: "/students", keywords: "students registry tfn analytics" },
  { label: "Exams & Schedule", hint: "Assignments and scheduling", href: "/exams", keywords: "exams schedule assignment linguist" },
  { label: "Linguists", hint: "Registry and quality scores", href: "/linguists", keywords: "linguists interpreters registry" },
  { label: "Devices", hint: "Assets, health, maintenance", href: "/devices", keywords: "devices assets mdm telemetry maintenance" },
  { label: "Quality & QA", hint: "Recordings and reviews", href: "/quality", keywords: "recordings qa transcription quality" },
  { label: "Results & Investigations", hint: "RTA imports, triple failures", href: "/results", keywords: "results rta investigations failures" },
  { label: "Finance", hint: "Contracts, invoices, cycles, batches", href: "/finance", keywords: "finance contracts invoices payments cycles deferrals accruals" },
  { label: "Linguist Portal", hint: "Assignments, earnings, invoices", href: "/portal", keywords: "portal self-service linguist earnings" },
  { label: "Administration", hint: "Integrations, jobs, audit, notifications", href: "/admin", keywords: "admin integrations jobs audit settings notifications migration" },
];

export default function CommandPalette() {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [idx, setIdx] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const router = useRouter();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((o) => !o);
      }
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (open) setTimeout(() => inputRef.current?.focus(), 30);
    else { setQ(""); setIdx(0); }
  }, [open]);

  const results = NAV.filter(
    (i) => !q || `${i.label} ${i.hint} ${i.keywords}`.toLowerCase().includes(q.toLowerCase())
  );

  const go = (href: string) => { setOpen(false); router.push(href); };

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-slate-950/40 pt-[15vh] backdrop-blur-sm"
         onClick={() => setOpen(false)}>
      <div className="w-full max-w-xl overflow-hidden rounded-2xl bg-white shadow-2xl ring-1 ring-slate-200 dark:bg-slate-900 dark:ring-slate-700"
           onClick={(e) => e.stopPropagation()}>
        <input
          ref={inputRef}
          value={q}
          onChange={(e) => { setQ(e.target.value); setIdx(0); }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") { e.preventDefault(); setIdx((i) => Math.min(i + 1, results.length - 1)); }
            if (e.key === "ArrowUp") { e.preventDefault(); setIdx((i) => Math.max(i - 1, 0)); }
            if (e.key === "Enter" && results[idx]) go(results[idx].href);
          }}
          placeholder="Search modules, or ask: outstanding liability, today's exams…"
          className="w-full border-b border-slate-100 bg-transparent px-5 py-4 text-sm outline-none placeholder:text-slate-400 dark:border-slate-800 dark:text-slate-100"
        />
        <ul className="max-h-80 overflow-y-auto p-2">
          {results.length === 0 && (
            <li className="px-4 py-6 text-center text-sm text-slate-400">No matches</li>
          )}
          {results.map((r, i) => (
            <li key={r.href}>
              <button
                onMouseEnter={() => setIdx(i)}
                onClick={() => go(r.href)}
                className={`flex w-full items-center justify-between rounded-xl px-4 py-2.5 text-left text-sm ${
                  i === idx ? "bg-brand-50 text-brand-700 dark:bg-brand-500/10 dark:text-brand-300"
                            : "text-slate-700 dark:text-slate-300"}`}
              >
                <span>
                  <span className="font-medium">{r.label}</span>
                  <span className="ml-2 text-xs text-slate-400">{r.hint}</span>
                </span>
                <span className="text-[10px] text-slate-400">↵</span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
