"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { dt } from "@/lib/format";
import { Card, CardHeader, Badge, Table, Td, Spinner, ErrorNote, Button } from "@/components/ui";

type Integration = { id: string; provider: string; scope: string; enabled: boolean; mode: string; health_state: string; live_capable: boolean };
type Job = { id: string; type: string; state: string; attempts: number; next_run_at: string | null; last_error: string | null };
type Audit = { at: string; actor: string; action: string; entity_type: string; entity_id: string };
type Notification = { id: string; subject: string; body: string; channel: string; status: string; created_at: string; acknowledged_at: string | null };

const ASSISTANT_PROMPTS = [
  "What is our outstanding liability?",
  "How many bookings arrived this week?",
  "Any devices at risk before tomorrow's exams?",
];

export default function AdminPage() {
  const [integrations, setIntegrations] = useState<Integration[] | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [audit, setAudit] = useState<Audit[]>([]);
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<{ answer: string; tool_used: string; evidence: unknown[]; certainty: string } | null>(null);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const load = useCallback(() => {
    Promise.all([
      api<Integration[]>("/admin/integrations"),
      api<Job[]>("/admin/jobs"),
      api<Audit[]>("/audit"),
      api<Notification[]>("/notifications"),
    ]).then(([a, b, c, d]) => { setIntegrations(a); setJobs(b); setAudit(c); setNotifications(d); })
      .catch((e) => setErr(e.message));
  }, []);
  useEffect(load, [load]);

  const testIntegration = async (provider: string, scope: string) => {
    setMsg("");
    try {
      const r = await api<{ ok: boolean; detail: string }>(`/admin/integrations/${provider}/${scope}/test`, { method: "POST" });
      setMsg(`${provider}/${scope}: ${r.ok ? "healthy" : "unhealthy"} — ${r.detail}`);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "test failed");
    }
  };

  const ask = async (q: string) => {
    setQuestion(q);
    setAnswer(null);
    try {
      const r = await api<typeof answer>(`/assistant/query?q=${encodeURIComponent(q)}`);
      setAnswer(r);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "assistant failed");
    }
  };

  if (err && !integrations) return <ErrorNote message={err} />;
  if (!integrations) return <Spinner />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Administration</h1>
        <p className="mt-0.5 text-sm text-slate-500 dark:text-slate-400">
          Integration gates, background jobs, audit trail and the grounded assistant.
        </p>
      </div>
      {msg && <p className="rounded-lg bg-brand-50 px-4 py-2.5 text-sm text-brand-700 dark:bg-brand-500/10 dark:text-brand-300">{msg}</p>}
      {err && <ErrorNote message={err} />}

      <Card>
        <CardHeader title="Integration gates" subtitle="Live mode is blocked until credentials and permissions are granted (see docs/integrations-runbook.md)" />
        <Table head={["Provider", "Scope", "Mode", "Health", "Live-capable", ""]} empty={integrations.length === 0}>
          {integrations.map((c) => (
            <tr key={c.id} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
              <Td className="font-medium capitalize">{c.provider.replaceAll("_", " ")}</Td>
              <Td className="font-mono text-xs">{c.scope}</Td>
              <Td><Badge value={c.mode === "LIVE" ? "ACTIVE" : "DRAFT"} label={c.mode} /></Td>
              <Td><Badge value={c.health_state === "HEALTHY" ? "ACTIVE" : c.health_state} /></Td>
              <Td>{c.live_capable ? "yes" : "no"}</Td>
              <Td><Button variant="ghost" onClick={() => testIntegration(c.provider, c.scope)}>Test</Button></Td>
            </tr>
          ))}
        </Table>
      </Card>

      <div className="grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader title="Background jobs" subtitle="Idempotent queue with retry and dead-letter" />
          <Table head={["Type", "State", "Attempts", "Next run"]} empty={jobs.length === 0}>
            {jobs.slice(0, 10).map((j) => (
              <tr key={j.id}>
                <Td className="font-mono text-xs">{j.type}</Td>
                <Td><Badge value={j.state} /></Td>
                <Td>{j.attempts}</Td>
                <Td>{j.next_run_at ? dt(j.next_run_at) : "—"}</Td>
              </tr>
            ))}
          </Table>
        </Card>
        <Card>
          <CardHeader title="Notifications" subtitle={`${notifications.length} for you`} />
          <Table head={["Subject", "Channel", "Status", "When"]} empty={notifications.length === 0}>
            {notifications.slice(0, 10).map((n) => (
              <tr key={n.id}>
                <Td className="max-w-56 truncate">{n.subject}</Td>
                <Td>{n.channel}</Td>
                <Td><Badge value={n.status === "SENT" ? "ACTIVE" : n.status} /></Td>
                <Td>{dt(n.created_at)}</Td>
              </tr>
            ))}
          </Table>
        </Card>
      </div>

      <Card>
        <CardHeader title="Assistant" subtitle="Read-only, grounded on real system data — no arbitrary SQL" />
        <div className="px-5 py-4">
          <div className="mb-3 flex flex-wrap gap-2">
            {ASSISTANT_PROMPTS.map((p) => (
              <button key={p} onClick={() => ask(p)}
                      className="rounded-full border border-slate-200 px-3 py-1.5 text-xs text-slate-600 transition hover:border-brand-400 hover:text-brand-600 dark:border-slate-700 dark:text-slate-300">
                {p}
              </button>
            ))}
          </div>
          <form onSubmit={(e) => { e.preventDefault(); if (question.trim()) ask(question); }} className="flex gap-2">
            <input
              value={question} onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask about operations, bookings, devices, finance…"
              className="flex-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm outline-none focus:border-brand-500 dark:border-slate-700 dark:bg-slate-900 dark:text-white"
            />
            <Button type="submit">Ask</Button>
          </form>
          {answer && (
            <div className="mt-4 rounded-xl bg-slate-50 p-4 dark:bg-slate-800/50">
              <div className="mb-1 flex items-center gap-2 text-[11px] text-slate-400">
                <Badge value={answer.certainty === "DATA" ? "ACTIVE" : "UNKNOWN"} label={answer.certainty} />
                tool: <span className="font-mono">{answer.tool_used}</span>
              </div>
              <p className="whitespace-pre-wrap text-sm text-slate-700 dark:text-slate-200">{answer.answer}</p>
              {answer.evidence.length > 0 && (
                <details className="mt-2">
                  <summary className="cursor-pointer text-xs text-brand-600 dark:text-brand-400">Evidence ({answer.evidence.length})</summary>
                  <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap text-[11px] text-slate-500 dark:text-slate-400">
                    {JSON.stringify(answer.evidence, null, 2)}
                  </pre>
                </details>
              )}
            </div>
          )}
        </div>
      </Card>

      <Card>
        <CardHeader title="Audit trail" subtitle={`${audit.length} recent events — append-only`} />
        <Table head={["When", "Actor", "Action", "Entity"]} empty={audit.length === 0}>
          {audit.slice(0, 15).map((a, i) => (
            <tr key={i} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
              <Td>{dt(a.at)}</Td>
              <Td>{a.actor}</Td>
              <Td className="font-mono text-xs">{a.action}</Td>
              <Td className="font-mono text-xs">{a.entity_type} · {a.entity_id.slice(0, 8)}</Td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}
