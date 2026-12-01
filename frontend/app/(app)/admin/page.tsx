"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { dt } from "@/lib/format";
import { Card, CardHeader, Badge, Table, Td, Spinner, ErrorNote, Button } from "@/components/ui";

type Integration = { id: string; provider: string; scope: string; enabled: boolean; mode: string; health_state: string; live_capable: boolean };
type Job = { id: string; type: string; state: string; attempts: number; next_run_at: string | null; last_error: string | null };
type Audit = { at: string; actor: string; action: string; entity_type: string; entity_id: string };
type Notification = { id: string; subject: string; body: string; channel: string; status: string; created_at: string; acknowledged_at: string | null };
type RetentionPolicy = { id: string; data_class: string; version: number; duration_days: number; approval: string | null };
type LegalHold = { id: string; entity_type: string; entity_id: string; reason: string; state: string; created_at: string };
type RetentionRun = { evaluated_at: string; classes: Record<string, { policy_version: number; duration_days: number; flagged_expire_eligible: number; protected_by_legal_hold: number }>; note: string };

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
  const [policies, setPolicies] = useState<RetentionPolicy[]>([]);
  const [holds, setHolds] = useState<LegalHold[]>([]);
  const [run, setRun] = useState<RetentionRun | null>(null);
  const [policyDays, setPolicyDays] = useState("365");
  const [policyApproval, setPolicyApproval] = useState("");
  const [holdType, setHoldType] = useState("RECORDING");
  const [holdId, setHoldId] = useState("");
  const [holdReason, setHoldReason] = useState("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const load = useCallback(() => {
    Promise.all([
      api<Integration[]>("/admin/integrations"),
      api<Job[]>("/admin/jobs"),
      api<Audit[]>("/audit"),
      api<Notification[]>("/notifications"),
      api<RetentionPolicy[]>("/admin/retention/policies"),
      api<LegalHold[]>("/admin/legal-holds"),
    ]).then(([a, b, c, d, e, f]) => { setIntegrations(a); setJobs(b); setAudit(c); setNotifications(d); setPolicies(e); setHolds(f); })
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

  const createPolicy = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg("");
    try {
      const p = await api<RetentionPolicy>("/admin/retention/policies", {
        method: "POST",
        body: { data_class: "RECORDINGS", duration_days: Number(policyDays), approval: policyApproval },
      });
      setMsg(`Retention policy v${p.version} for ${p.data_class} created (${p.duration_days} days).`);
      load();
    } catch (e2) {
      setMsg(e2 instanceof Error ? e2.message : "policy creation failed");
    }
  };

  const evaluate = async () => {
    setMsg("");
    try {
      const r = await api<RetentionRun>("/admin/retention/evaluate", { method: "POST" });
      setRun(r);
      load();
    } catch (e2) {
      setMsg(e2 instanceof Error ? e2.message : "retention evaluation failed");
    }
  };

  const placeHold = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg("");
    try {
      await api("/admin/legal-holds", {
        method: "POST",
        body: { entity_type: holdType, entity_id: holdId, reason: holdReason },
      });
      setMsg("Legal hold placed.");
      setHoldId("");
      setHoldReason("");
      load();
    } catch (e2) {
      setMsg(e2 instanceof Error ? e2.message : "placing hold failed");
    }
  };

  const releaseHold = async (id: string) => {
    setMsg("");
    try {
      await api(`/admin/legal-holds/${id}/release`, { method: "POST" });
      setMsg("Legal hold released.");
      load();
    } catch (e2) {
      setMsg(e2 instanceof Error ? e2.message : "release failed");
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
        <CardHeader title="Data governance & retention (M32)" subtitle="Policies flag recordings as expire-eligible — nothing is ever deleted automatically; legal holds block flagging" />
        <div className="px-5 py-4">
          <div className="grid gap-4 md:grid-cols-2">
            <form onSubmit={createPolicy} className="space-y-2">
              <label className="text-xs font-medium text-slate-500 dark:text-slate-400">New RECORDINGS retention policy (days after detection)</label>
              <div className="flex gap-2">
                <input
                  type="number" min={1} required value={policyDays}
                  onChange={(e) => setPolicyDays(e.target.value)}
                  className="w-28 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm outline-none focus:border-brand-500 dark:border-slate-700 dark:bg-slate-900 dark:text-white"
                />
                <input
                  value={policyApproval} onChange={(e) => setPolicyApproval(e.target.value)}
                  placeholder="Approval reference (optional)"
                  className="flex-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm outline-none focus:border-brand-500 dark:border-slate-700 dark:bg-slate-900 dark:text-white"
                />
                <Button type="submit">Create</Button>
              </div>
            </form>
            <div className="flex items-end gap-2">
              <Button variant="ghost" onClick={evaluate}>Run retention evaluation</Button>
            </div>
          </div>
          {run && (
            <div className="mt-3 rounded-xl bg-slate-50 p-4 text-sm dark:bg-slate-800/50">
              <p className="text-slate-700 dark:text-slate-200">
                Flagged <strong>{run.classes.RECORDINGS?.flagged_expire_eligible ?? 0}</strong> recording(s)
                as <span className="font-mono text-xs">EXPIRE_ELIGIBLE</span> · protected by legal hold:{" "}
                <strong>{run.classes.RECORDINGS?.protected_by_legal_hold ?? 0}</strong> · policy v{run.classes.RECORDINGS?.policy_version} ({run.classes.RECORDINGS?.duration_days} days)
              </p>
              <p className="mt-1 text-xs text-slate-400">{run.note}</p>
            </div>
          )}
          <div className="mt-4">
            <Table head={["Data class", "Version", "Duration (days)", "Approval"]} empty={policies.length === 0}>
              {policies.map((p) => (
                <tr key={p.id}>
                  <Td className="font-mono text-xs">{p.data_class}</Td>
                  <Td>v{p.version}</Td>
                  <Td>{p.duration_days}</Td>
                  <Td className="max-w-48 truncate">{p.approval || "—"}</Td>
                </tr>
              ))}
            </Table>
          </div>
        </div>
      </Card>

      <Card>
        <CardHeader title="Legal holds" subtitle="An ACTIVE hold blocks retention flagging for the referenced entity" />
        <div className="px-5 py-4">
          <form onSubmit={placeHold} className="mb-4 grid gap-2 md:grid-cols-[10rem_1fr_1fr_auto]">
            <select
              value={holdType} onChange={(e) => setHoldType(e.target.value)}
              className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm outline-none focus:border-brand-500 dark:border-slate-700 dark:bg-slate-900 dark:text-white"
            >
              <option value="RECORDING">RECORDING</option>
              <option value="EXAMINATION">EXAMINATION</option>
              <option value="STUDENT">STUDENT</option>
            </select>
            <input
              required value={holdId} onChange={(e) => setHoldId(e.target.value)}
              placeholder="Entity UUID"
              className="rounded-lg border border-slate-200 bg-white px-3 py-2 font-mono text-xs outline-none focus:border-brand-500 dark:border-slate-700 dark:bg-slate-900 dark:text-white"
            />
            <input
              value={holdReason} onChange={(e) => setHoldReason(e.target.value)}
              placeholder="Reason (e.g. litigation, investigation)"
              className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm outline-none focus:border-brand-500 dark:border-slate-700 dark:bg-slate-900 dark:text-white"
            />
            <Button type="submit">Place hold</Button>
          </form>
          <Table head={["Entity", "ID", "Reason", "State", "Since", ""]} empty={holds.length === 0}>
            {holds.slice(0, 10).map((h) => (
              <tr key={h.id} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
                <Td className="font-mono text-xs">{h.entity_type}</Td>
                <Td className="font-mono text-xs">{h.entity_id.slice(0, 8)}</Td>
                <Td className="max-w-48 truncate">{h.reason || "—"}</Td>
                <Td><Badge value={h.state === "ACTIVE" ? "ACTIVE" : "CANCELLED"} label={h.state} /></Td>
                <Td>{dt(h.created_at)}</Td>
                <Td>{h.state === "ACTIVE" && <Button variant="ghost" onClick={() => releaseHold(h.id)}>Release</Button>}</Td>
              </tr>
            ))}
          </Table>
        </div>
      </Card>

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
