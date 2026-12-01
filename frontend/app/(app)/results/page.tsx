"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card, CardHeader, Badge, Table, Td, Spinner, ErrorNote, Button } from "@/components/ui";

type Investigation = {
  id: string; student_id: string; state: string; owner_id: string | null;
  attempts: { exam_id: string; recording_status: string; review_status: string }[];
  evidence: { source_type: string; certainty: string; observation: string }[];
};
type ResultBatch = { id: string; filename?: string; state?: string; total_rows?: number };

export default function ResultsPage() {
  const [cases, setCases] = useState<Investigation[] | null>(null);
  const [batches, setBatches] = useState<ResultBatch[]>([]);
  const [err, setErr] = useState("");

  useEffect(() => {
    Promise.all([api<Investigation[]>("/investigations"), api<ResultBatch[]>("/results/batches")])
      .then(([a, b]) => { setCases(a); setBatches(b); })
      .catch((e) => setErr(e.message));
  }, []);

  const importResults = async () => {
    setErr("");
    try {
      await api("/results/import", {
        method: "POST",
        body: { rows: [], filename: "manual-entry.csv", mode: "DRY_RUN" },
      });
    } catch (e) {
      setErr(e instanceof Error ? e.message : "import failed");
    }
  };

  if (err && !cases) return <ErrorNote message={err} />;
  if (!cases) return <Spinner />;

  return (
    <div className="space-y-6">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="text-xl font-semibold">Results &amp; Investigations</h1>
          <p className="mt-0.5 text-sm text-slate-500 dark:text-slate-400">
            RTA result imports, auto-matching and three-consecutive-failure investigation cases.
          </p>
        </div>
        <Button variant="ghost" onClick={importResults}>Import results (dry run)</Button>
      </div>

      <Card>
        <CardHeader title="Investigation cases" subtitle={`${cases.length} cases`} />
        <Table head={["Case", "Student", "State", "Attempts", "Evidence"]} empty={cases.length === 0}>
          {cases.map((c) => (
            <tr key={c.id} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
              <Td className="font-mono text-xs">{c.id.slice(0, 8)}</Td>
              <Td className="font-mono text-xs">{c.student_id.slice(0, 8)}</Td>
              <Td><Badge value={c.state} /></Td>
              <Td>
                <div className="flex gap-1">
                  {c.attempts.map((a, i) => (
                    <span key={i} className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] dark:bg-slate-800" title={a.exam_id}>
                      {a.recording_status.toLowerCase()}
                    </span>
                  ))}
                  {c.attempts.length === 0 && <span className="text-slate-400">—</span>}
                </div>
              </Td>
              <Td>
                <div className="flex flex-wrap gap-1">
                  {c.evidence.map((e, i) => (
                    <span key={i} className="rounded-full bg-violet-50 px-2 py-0.5 text-[10px] text-violet-700 dark:bg-violet-500/10 dark:text-violet-300" title={e.observation}>
                      {e.certainty.toLowerCase()}
                    </span>
                  ))}
                  {c.evidence.length === 0 && <span className="text-slate-400">—</span>}
                </div>
              </Td>
            </tr>
          ))}
        </Table>
      </Card>

      <Card>
        <CardHeader title="Result import batches" subtitle={`${batches.length} batches`} />
        <Table head={["Batch", "File", "State", "Rows"]} empty={batches.length === 0}>
          {batches.map((b) => (
            <tr key={b.id} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
              <Td className="font-mono text-xs">{b.id.slice(0, 8)}</Td>
              <Td>{b.filename ?? "—"}</Td>
              <Td><Badge value={b.state} /></Td>
              <Td>{b.total_rows ?? "—"}</Td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}
