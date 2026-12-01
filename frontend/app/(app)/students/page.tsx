"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card, CardHeader, Table, Td, Spinner, ErrorNote, Bar } from "@/components/ui";

type Student = { id: string; tfn: string; name: string; history_completeness: string };
type Cohort = {
  overall_pass_rate: { numerator: number; denominator: number };
  overall_fail_rate: { numerator: number; denominator: number };
  triple_failure_case_rate: { numerator: number; denominator: number };
};

export default function StudentsPage() {
  const [rows, setRows] = useState<Student[] | null>(null);
  const [cohort, setCohort] = useState<Cohort | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    Promise.all([api<Student[]>("/students"), api<Cohort>("/students/analytics")])
      .then(([a, b]) => { setRows(a); setCohort(b); })
      .catch((e) => setErr(e.message));
  }, []);

  if (err) return <ErrorNote message={err} />;
  if (!rows) return <Spinner />;

  const pct = (x: { numerator: number; denominator: number }) =>
    x.denominator ? Math.round((x.numerator / x.denominator) * 100) : 0;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Students</h1>
        <p className="mt-0.5 text-sm text-slate-500 dark:text-slate-400">
          Registry with per-student verified exam history and completeness flags.
        </p>
      </div>

      {cohort && (
        <div className="grid gap-4 sm:grid-cols-3">
          <Card className="p-5">
            <p className="text-xs uppercase tracking-wide text-slate-400">Overall pass rate</p>
            <p className="mt-1 text-2xl font-semibold">{pct(cohort.overall_pass_rate)}%</p>
            <div className="mt-2"><Bar pct={pct(cohort.overall_pass_rate)} tone="emerald" /></div>
            <p className="mt-1 text-[11px] text-slate-400">{cohort.overall_pass_rate.numerator} / {cohort.overall_pass_rate.denominator}</p>
          </Card>
          <Card className="p-5">
            <p className="text-xs uppercase tracking-wide text-slate-400">Fail rate</p>
            <p className="mt-1 text-2xl font-semibold">{pct(cohort.overall_fail_rate)}%</p>
            <div className="mt-2"><Bar pct={pct(cohort.overall_fail_rate)} tone="red" /></div>
            <p className="mt-1 text-[11px] text-slate-400">{cohort.overall_fail_rate.numerator} / {cohort.overall_fail_rate.denominator}</p>
          </Card>
          <Card className="p-5">
            <p className="text-xs uppercase tracking-wide text-slate-400">Triple-failure case rate</p>
            <p className="mt-1 text-2xl font-semibold">{pct(cohort.triple_failure_case_rate)}%</p>
            <div className="mt-2"><Bar pct={pct(cohort.triple_failure_case_rate)} tone="amber" /></div>
            <p className="mt-1 text-[11px] text-slate-400">{cohort.triple_failure_case_rate.numerator} / {cohort.triple_failure_case_rate.denominator}</p>
          </Card>
        </div>
      )}

      <Card>
        <CardHeader title="Registry" subtitle={`${rows.length} students`} />
        <Table head={["TFN", "Name", "History completeness"]} empty={rows.length === 0}>
          {rows.map((s) => (
            <tr key={s.id} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
              <Td className="font-mono text-xs">{s.tfn}</Td>
              <Td>{s.name}</Td>
              <Td><Bar pct={parseFloat(s.history_completeness) * 100} /></Td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}
