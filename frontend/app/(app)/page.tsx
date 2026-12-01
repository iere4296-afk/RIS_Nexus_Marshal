"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { money, dt } from "@/lib/format";
import { Card, CardHeader, Stat, Badge, Bar, Spinner, ErrorNote, Button } from "@/components/ui";

type Summary = {
  exams_today: { total: number; by_state: Record<string, number> };
  booking_inbox: { pending: number };
  students: { total: number };
  linguists: { total: number; active: number };
  devices: { total: number; ready: number; at_risk: number };
  investigations: { open: number };
  incidents: { open: number };
  student_analytics: {
    overall_pass_rate: { numerator: number; denominator: number };
    triple_failure_case_rate: { numerator: number; denominator: number };
  };
  finance_outstanding_by_currency: Record<string, string>;
  jobs_pending: number;
  operational_alerts: { severity: string; type: string; message: string; ref?: string }[];
};

export default function DashboardPage() {
  const [s, setS] = useState<Summary | null>(null);
  const [reports, setReports] = useState<{ as_of: string; data: Record<string, unknown> }[]>([]);
  const [err, setErr] = useState("");
  const [regen, setRegen] = useState("");

  useEffect(() => {
    Promise.all([api<Summary>("/dashboard/summary"), api<typeof reports>("/reports/daily")])
      .then(([a, b]) => { setS(a); setReports(b); })
      .catch((e) => setErr(e.message));
  }, []);

  const regenerate = async () => {
    setRegen("");
    try {
      await api("/reports/daily/2026-12-01/regenerate", { method: "POST" });
      setRegen("Daily report regeneration queued.");
    } catch (e) {
      setRegen(e instanceof Error ? e.message : "failed");
    }
  };

  if (err) return <ErrorNote message={err} />;
  if (!s) return <Spinner />;

  const pass = s.student_analytics.overall_pass_rate;
  const passPct = pass.denominator ? Math.round((pass.numerator / pass.denominator) * 100) : 0;

  return (
    <div className="space-y-6">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="text-xl font-semibold">Command Centre</h1>
          <p className="mt-0.5 text-sm text-slate-500 dark:text-slate-400">
            Live operational picture · generated {dt(new Date().toISOString())}
          </p>
        </div>
        <Button variant="ghost" onClick={regenerate}>Regenerate daily report</Button>
      </div>
      {regen && <p className="text-xs text-brand-600 dark:text-brand-400">{regen}</p>}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Exams (24h window)" value={s.exams_today.total}
              hint={Object.entries(s.exams_today.by_state).map(([k, v]) => `${k.toLowerCase()} ${v}`).join(" · ") || "no exams"} />
        <Stat label="Booking inbox pending" value={s.booking_inbox.pending}
              hint="Outlook intake awaiting decision" accent="violet" />
        <Stat label="Devices ready" value={`${s.devices.ready}/${s.devices.total}`}
              hint={`${s.devices.at_risk} at risk`} accent={s.devices.at_risk ? "amber" : "emerald"} />
        <Stat label="Open investigations" value={s.investigations.open}
              hint={`${s.incidents.open} open incidents`} accent={s.investigations.open ? "red" : "emerald"} />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader title="Operational alerts" subtitle="Requires attention now" />
          <div className="divide-y divide-slate-50 dark:divide-slate-800/60">
            {s.operational_alerts.length === 0 && (
              <p className="px-5 py-10 text-center text-sm text-slate-400">No alerts — all clear.</p>
            )}
            {s.operational_alerts.map((a, i) => (
              <div key={i} className="flex items-start gap-3 px-5 py-3.5">
                <Badge value={a.severity === "WARNING" ? "PENDING" : "FAILED"} />
                <div className="min-w-0">
                  <p className="text-sm text-slate-700 dark:text-slate-300">{a.message}</p>
                  <p className="text-[11px] text-slate-400">{a.type}</p>
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card>
          <CardHeader title="Student outcomes" subtitle="Explicit denominators — no silent exclusions" />
          <div className="space-y-5 px-5 py-5">
            <div>
              <div className="mb-1.5 flex items-baseline justify-between">
                <span className="text-sm text-slate-600 dark:text-slate-300">Overall pass rate</span>
                <span className="text-lg font-semibold">{passPct}%</span>
              </div>
              <Bar pct={passPct} tone="emerald" />
              <p className="mt-1 text-[11px] text-slate-400">{pass.numerator} of {pass.denominator} verified attempts</p>
            </div>
            <div>
              <p className="text-sm text-slate-600 dark:text-slate-300">Registry</p>
              <dl className="mt-2 grid grid-cols-3 gap-2 text-center">
                {[["Students", s.students.total], ["Linguists", s.linguists.total], ["Active", s.linguists.active]].map(([k, v]) => (
                  <div key={k as string} className="rounded-xl bg-slate-50 px-2 py-3 dark:bg-slate-800/50">
                    <p className="text-lg font-semibold">{v as number}</p>
                    <p className="text-[10px] uppercase tracking-wide text-slate-400">{k as string}</p>
                  </div>
                ))}
              </dl>
            </div>
          </div>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader title="Finance outstanding by currency" subtitle="Unpaid obligations — never netted across currencies" />
          <div className="flex flex-wrap gap-4 px-5 py-5">
            {Object.entries(s.finance_outstanding_by_currency).length === 0 && (
              <p className="text-sm text-slate-400">No outstanding obligations.</p>
            )}
            {Object.entries(s.finance_outstanding_by_currency).map(([cur, amt]) => (
              <div key={cur} className="rounded-2xl border border-slate-100 px-5 py-4 dark:border-slate-800">
                <p className="text-[11px] uppercase tracking-wide text-slate-400">{cur}</p>
                <p className="mt-1 text-xl font-semibold">{money(amt, cur)}</p>
              </div>
            ))}
          </div>
        </Card>
        <Card>
          <CardHeader title="Latest daily report" subtitle="Pre-computed snapshot" />
          {reports.length === 0 ? (
            <p className="px-5 py-10 text-center text-sm text-slate-400">No snapshot yet — regenerate one.</p>
          ) : (
            <pre className="max-h-64 overflow-auto whitespace-pre-wrap px-5 py-4 text-[11px] leading-relaxed text-slate-600 dark:text-slate-300">
              {JSON.stringify(reports[0].data, null, 2)}
            </pre>
          )}
        </Card>
      </div>
    </div>
  );
}
