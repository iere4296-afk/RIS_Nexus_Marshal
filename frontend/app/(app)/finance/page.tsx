"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { money, dt, day } from "@/lib/format";
import { Card, CardHeader, Badge, Table, Td, Spinner, ErrorNote, Button, Stat } from "@/components/ui";

type Contract = { id: string; linguist: string; version: number; currency: string; state: string; effective_from: string };
type Cycle = { payout_month: string; state: string; cutoff_at: string | null; transfer_date: string | null; close_at: string | null };
type Invoice = { id: string; linguist: string; earnings_month: string; submission_state: string; validation_state: string; on_time: boolean | null; first_received_at: string | null };
type Deferral = { id: string; earnings_month: string; evaluated_cycle: string; next_cycle: string; reason: string; amount: string; currency: string; detail: string };

export default function FinancePage() {
  const [contracts, setContracts] = useState<Contract[] | null>(null);
  const [cycles, setCycles] = useState<Cycle[]>([]);
  const [invoices, setInvoices] = useState<Invoice[]>([]);
  const [deferrals, setDeferrals] = useState<Deferral[]>([]);
  const [previewCycle, setPreviewCycle] = useState("2027-03");
  const [preview, setPreview] = useState<{ eligible: Record<string, string>[]; cycle: string } | null>(null);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const load = useCallback(() => {
    Promise.all([
      api<Contract[]>("/finance/contracts"),
      api<Cycle[]>("/finance/cycles"),
      api<Invoice[]>("/finance/invoices"),
      api<Deferral[]>("/finance/deferrals"),
    ]).then(([a, b, c, d]) => { setContracts(a); setCycles(b); setInvoices(c); setDeferrals(d); })
      .catch((e) => setErr(e.message));
  }, []);
  useEffect(load, [load]);

  const runPreview = useCallback(() => {
    setPreview(null);
    api<{ eligible: Record<string, string>[]; cycle: string }>(`/finance/cycles/${previewCycle}/preview`)
      .then(setPreview).catch((e) => setErr(e.message));
  }, [previewCycle]);
  useEffect(runPreview, [runPreview]);

  const createBatch = async () => {
    setMsg("");
    try {
      const res = await api<{ id: string; state: string }>(`/finance/cycles/${previewCycle}/batches`, { method: "POST", body: {} });
      setMsg(`Batch ${res.id.slice(0, 8)} created (${res.state}). Approve it as another user (maker-checker).`);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "failed");
    }
  };

  if (err && !contracts) return <ErrorNote message={err} />;
  if (!contracts) return <Spinner />;

  const open = invoices.filter((i) => i.validation_state !== "APPROVED").length;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Finance</h1>
        <p className="mt-0.5 text-sm text-slate-500 dark:text-slate-400">
          Accrual → invoice → quarterly cycle → batch → settlement. Maker-checker on every approval; original cycles immutable.
        </p>
      </div>
      {msg && <p className="rounded-lg bg-brand-50 px-4 py-2.5 text-sm text-brand-700 dark:bg-brand-500/10 dark:text-brand-300">{msg}</p>}
      {err && <ErrorNote message={err} />}

      <div className="grid gap-4 sm:grid-cols-3">
        <Stat label="Contracts" value={contracts.length} hint="effective-dated, versioned" />
        <Stat label="Invoices awaiting approval" value={open} accent={open ? "amber" : "emerald"} />
        <Stat label="Deferral records" value={deferrals.length} hint="append-only timeline" accent="violet" />
      </div>

      <Card>
        <CardHeader
          title="Payment cycles"
          subtitle="Quarterly payout cycles — Dubai calendar, December earnings roll to next year"
          action={
            <div className="flex items-center gap-2">
              <select
                value={previewCycle}
                onChange={(e) => setPreviewCycle(e.target.value)}
                className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-900"
              >
                {["2026-12", "2027-03", "2027-06", "2027-09", "2027-12", "2028-03"].map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
              <Button variant="ghost" onClick={createBatch}>Create batch</Button>
            </div>
          }
        />
        <Table head={["Payout month", "State", "Cut-off", "Transfer date", "Close"]} empty={cycles.length === 0}>
          {cycles.map((c) => (
            <tr key={c.payout_month} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
              <Td className="font-medium">{c.payout_month}</Td>
              <Td><Badge value={c.state} /></Td>
              <Td>{c.cutoff_at ? dt(c.cutoff_at) : "—"}</Td>
              <Td>{c.transfer_date ? day(c.transfer_date) : "—"}</Td>
              <Td>{c.close_at ? dt(c.close_at) : "—"}</Td>
            </tr>
          ))}
        </Table>
      </Card>

      {preview && (
        <Card>
          <CardHeader title={`Cycle preview — ${preview.cycle}`} subtitle="Eligible balances at this cut-off" />
          <Table head={["Earnings month", "Linguist", "Currency", "Amount", "Original", "Earliest"]} empty={preview.eligible.length === 0}>
            {preview.eligible.map((e, i) => (
              <tr key={i}>
                <Td>{e.earnings_month}</Td>
                <Td className="font-mono text-xs">{e.linguist_id.slice(0, 8)}</Td>
                <Td>{e.currency}</Td>
                <Td className="font-medium">{money(e.amount, e.currency)}</Td>
                <Td>{e.original_cycle}</Td>
                <Td>{e.earliest_cycle}</Td>
              </tr>
            ))}
          </Table>
        </Card>
      )}

      <div className="grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader title="Invoices" subtitle={`${invoices.length} recent`} />
          <Table head={["Linguist", "Month", "Submission", "Validation", "First received"]} empty={invoices.length === 0}>
            {invoices.slice(0, 12).map((i) => (
              <tr key={i.id} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
                <Td className="font-mono text-xs">{i.linguist}</Td>
                <Td>{i.earnings_month}</Td>
                <Td><Badge value={i.submission_state} /></Td>
                <Td><Badge value={i.validation_state} /></Td>
                <Td>{i.first_received_at ? dt(i.first_received_at) : "—"}</Td>
              </tr>
            ))}
          </Table>
        </Card>
        <Card>
          <CardHeader title="Deferral timeline" subtitle="Every advance recorded with reason and policy version" />
          <Table head={["Month", "Evaluated", "Next", "Reason", "Amount"]} empty={deferrals.length === 0}>
            {deferrals.slice(0, 12).map((d) => (
              <tr key={d.id} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
                <Td>{d.earnings_month}</Td>
                <Td>{d.evaluated_cycle}</Td>
                <Td className="font-medium">{d.next_cycle}</Td>
                <Td><Badge value={d.reason} /></Td>
                <Td>{money(d.amount, d.currency)}</Td>
              </tr>
            ))}
          </Table>
        </Card>
      </div>

      <Card>
        <CardHeader title="Linguist contracts" subtitle="Published and draft versions" />
        <Table head={["Linguist", "Version", "Currency", "State", "Effective from"]} empty={contracts.length === 0}>
          {contracts.map((c) => (
            <tr key={c.id} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
              <Td className="font-mono text-xs">{c.linguist}</Td>
              <Td>v{c.version}</Td>
              <Td>{c.currency}</Td>
              <Td><Badge value={c.state} /></Td>
              <Td>{day(c.effective_from)}</Td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}
