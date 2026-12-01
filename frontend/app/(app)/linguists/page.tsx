"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card, CardHeader, Badge, Table, Td, Spinner, ErrorNote, Bar } from "@/components/ui";

type Linguist = {
  id: string; code: string; name: string; timezone: string; country: string;
  status: string; approval_state: string;
  qa_quality: number; reliability: number; punctuality: number; assignments_30d: number;
};

export default function LinguistsPage() {
  const [rows, setRows] = useState<Linguist[] | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    api<Linguist[]>("/linguists").then(setRows).catch((e) => setErr(e.message));
  }, []);

  if (err) return <ErrorNote message={err} />;
  if (!rows) return <Spinner />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Linguists</h1>
        <p className="mt-0.5 text-sm text-slate-500 dark:text-slate-400">
          Interpreter registry with QA quality, reliability and punctuality scores.
        </p>
      </div>
      <Card>
        <CardHeader title="Registry" subtitle={`${rows.length} linguists`} />
        <Table
          head={["Code", "Name", "Country", "Status", "QA quality", "Reliability", "Punctuality", "30d assignments"]}
          empty={rows.length === 0}
        >
          {rows.map((l) => (
            <tr key={l.id} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
              <Td className="font-mono text-xs">{l.code}</Td>
              <Td>{l.name}</Td>
              <Td>{l.country}</Td>
              <Td><Badge value={l.status} /></Td>
              <Td className="w-32"><Bar pct={l.qa_quality * 20} tone={l.qa_quality >= 4 ? "emerald" : l.qa_quality >= 3 ? "amber" : "red"} /><span className="text-xs text-slate-400">{l.qa_quality.toFixed(1)}/5</span></Td>
              <Td className="w-32"><Bar pct={l.reliability * 20} tone={l.reliability >= 4 ? "emerald" : "amber"} /><span className="text-xs text-slate-400">{l.reliability.toFixed(1)}/5</span></Td>
              <Td className="w-32"><Bar pct={l.punctuality * 20} tone={l.punctuality >= 4 ? "emerald" : "amber"} /><span className="text-xs text-slate-400">{l.punctuality.toFixed(1)}/5</span></Td>
              <Td>{l.assignments_30d}</Td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}
