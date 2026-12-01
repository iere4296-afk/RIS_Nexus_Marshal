"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { dt } from "@/lib/format";
import { Card, CardHeader, Badge, Table, Td, Spinner, ErrorNote, Button } from "@/components/ui";

type Candidate = {
  id: string; sender: string; subject: string; received_at: string | null;
  intent: string; extracted: Record<string, unknown>; confidence: number;
  state: string; validation_issues: Record<string, unknown>;
};

export default function BookingsPage() {
  const [rows, setRows] = useState<Candidate[] | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");

  const load = useCallback(() => {
    api<Candidate[]>("/bookings/inbox").then(setRows).catch((e) => setErr(e.message));
  }, []);
  useEffect(load, [load]);

  const act = async (id: string, action: "approve" | "reject") => {
    setBusy(id);
    try {
      await api(`/bookings/inbox/${id}/${action}`, { method: "POST", body: {} });
      load();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "action failed");
    } finally {
      setBusy("");
    }
  };

  if (err) return <ErrorNote message={err} />;
  if (!rows) return <Spinner />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Booking Inbox</h1>
        <p className="mt-0.5 text-sm text-slate-500 dark:text-slate-400">
          Outlook-native intake — one email chain per exam, duplicate detection, human decision on every candidate.
        </p>
      </div>
      <Card>
        <CardHeader title="Candidates" subtitle={`${rows.length} recent`} />
        <Table
          head={["Received", "Sender", "Subject", "Intent", "Confidence", "State", ""]}
          empty={rows.length === 0}
        >
          {rows.map((c) => (
            <tr key={c.id} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
              <Td>{dt(c.received_at)}</Td>
              <Td className="max-w-40 truncate">{c.sender}</Td>
              <Td className="max-w-64 truncate">{c.subject}</Td>
              <Td><Badge value={c.intent} /></Td>
              <Td>
                <span className={`font-medium ${c.confidence >= 0.8 ? "text-emerald-600" : c.confidence >= 0.5 ? "text-amber-600" : "text-red-500"}`}>
                  {(c.confidence * 100).toFixed(0)}%
                </span>
              </Td>
              <Td><Badge value={c.state} /></Td>
              <Td>
                {(c.state === "PARSED" || c.state === "NEEDS_REVIEW") && (
                  <div className="flex gap-2">
                    <Button variant="ghost" disabled={busy === c.id} onClick={() => act(c.id, "approve")}>Approve</Button>
                    <Button variant="ghost" disabled={busy === c.id} onClick={() => act(c.id, "reject")}>Reject</Button>
                  </div>
                )}
              </Td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}
