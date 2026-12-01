"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { money, dt } from "@/lib/format";
import { Card, CardHeader, Badge, Table, Td, Spinner, ErrorNote } from "@/components/ui";

type Assignment = { assignment_id: string; exam_ref: string; start_dubai: string; centre: string; role: string; state: string; operational_state: string };
type Earning = {
  earnings_month: string; amount: string; currency: string; status: string;
  original_cycle: string; earliest_cycle: string;
  invoice: { submission_state: string; validation_state: string } | null;
  deferrals: { evaluated_cycle: string; next_cycle: string; reason: string }[];
};
type Payment = { earnings_month: string; currency: string; allocated_amount: string; allocation_state: string; settled: { amount: string; settled_at: string; reference_masked: string }[] };

export default function PortalPage() {
  const [assignments, setAssignments] = useState<Assignment[] | null>(null);
  const [earnings, setEarnings] = useState<Earning[]>([]);
  const [payments, setPayments] = useState<Payment[]>([]);
  const [err, setErr] = useState("");

  useEffect(() => {
    Promise.all([
      api<Assignment[]>("/portal/assignments"),
      api<Earning[]>("/portal/earnings"),
      api<Payment[]>("/portal/payments"),
    ]).then(([a, b, c]) => { setAssignments(a); setEarnings(b); setPayments(c); })
      .catch((e) => setErr(e.message));
  }, []);

  if (err) return <ErrorNote message={err} />;
  if (!assignments) return <Spinner />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold">My Portal</h1>
        <p className="mt-0.5 text-sm text-slate-500 dark:text-slate-400">
          Your assignments, monthly statements and settlement history — one logical invoice per earnings month.
        </p>
      </div>

      <Card>
        <CardHeader title="Assignments" subtitle={`${assignments.length} recent`} />
        <Table head={["Exam", "Start (Dubai)", "Centre", "Role", "Assignment", "Exam state"]} empty={assignments.length === 0}>
          {assignments.map((a) => (
            <tr key={a.assignment_id} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
              <Td className="font-mono text-xs">{a.exam_ref}</Td>
              <Td>{dt(a.start_dubai)}</Td>
              <Td>{a.centre}</Td>
              <Td>{a.role}</Td>
              <Td><Badge value={a.state} /></Td>
              <Td><Badge value={a.operational_state} /></Td>
            </tr>
          ))}
        </Table>
      </Card>

      <Card>
        <CardHeader title="Monthly statements" subtitle="Quarterly payment cycle — deadlines are the 3rd of the following month" />
        <Table head={["Month", "Amount", "Status", "Invoice", "Original cycle", "Earliest", "Deferrals"]} empty={earnings.length === 0}>
          {earnings.map((e) => (
            <tr key={e.earnings_month + e.currency} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
              <Td>{e.earnings_month}</Td>
              <Td className="font-medium">{money(e.amount, e.currency)}</Td>
              <Td><Badge value={e.status} /></Td>
              <Td>
                {e.invoice ? (
                  <div className="flex flex-col gap-1">
                    <Badge value={e.invoice.submission_state} />
                    <Badge value={e.invoice.validation_state} />
                  </div>
                ) : <span className="text-slate-400">not received</span>}
              </Td>
              <Td>{e.original_cycle}</Td>
              <Td className="font-medium">{e.earliest_cycle}</Td>
              <Td>
                <div className="flex flex-wrap gap-1">
                  {e.deferrals.map((d, i) => (
                    <span key={i} className="rounded-full bg-amber-50 px-2 py-0.5 text-[10px] text-amber-700 dark:bg-amber-500/10 dark:text-amber-400" title={`${d.evaluated_cycle} → ${d.next_cycle}`}>
                      {d.reason.toLowerCase().replaceAll("_", " ")}
                    </span>
                  ))}
                  {e.deferrals.length === 0 && <span className="text-slate-400">—</span>}
                </div>
              </Td>
            </tr>
          ))}
        </Table>
      </Card>

      <Card>
        <CardHeader title="Payments" subtitle="Allocations and settled transfers — references masked" />
        <Table head={["Month", "Currency", "Allocated", "State", "Settled"]} empty={payments.length === 0}>
          {payments.map((p, i) => (
            <tr key={i} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
              <Td>{p.earnings_month}</Td>
              <Td>{p.currency}</Td>
              <Td className="font-medium">{money(p.allocated_amount, p.currency)}</Td>
              <Td><Badge value={p.allocation_state} /></Td>
              <Td>
                {p.settled.length === 0 ? <span className="text-slate-400">—</span> : (
                  <div className="flex flex-col gap-0.5 text-xs text-slate-500 dark:text-slate-400">
                    {p.settled.map((s, j) => (
                      <span key={j}>{money(s.amount, p.currency)} · {dt(s.settled_at)} · {s.reference_masked}</span>
                    ))}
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
