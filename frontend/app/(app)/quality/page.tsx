"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { dt } from "@/lib/format";
import { Card, CardHeader, Badge, Table, Td, Spinner, ErrorNote } from "@/components/ui";

type Recording = {
  id: string; name: string; status: string; match_state: string;
  duration_seconds: number | null; detected_at: string;
};

export default function QualityPage() {
  const [rows, setRows] = useState<Recording[] | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    api<Recording[]>("/recordings").then(setRows).catch((e) => setErr(e.message));
  }, []);

  if (err) return <ErrorNote message={err} />;
  if (!rows) return <Spinner />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Quality &amp; Recordings</h1>
        <p className="mt-0.5 text-sm text-slate-500 dark:text-slate-400">
          Teams recordings detected from SharePoint, matched to exams and analyzed against QA checklists.
        </p>
      </div>
      <Card>
        <CardHeader title="Recordings" subtitle={`${rows.length} recent`} />
        <Table
          head={["Name", "Detected", "Duration", "Status", "Match"]}
          empty={rows.length === 0}
        >
          {rows.map((r) => (
            <tr key={r.id} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
              <Td className="max-w-64 truncate">{r.name}</Td>
              <Td>{dt(r.detected_at)}</Td>
              <Td>{r.duration_seconds ? `${Math.round(r.duration_seconds / 60)} min` : "—"}</Td>
              <Td><Badge value={r.status} /></Td>
              <Td><Badge value={r.match_state} /></Td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}
