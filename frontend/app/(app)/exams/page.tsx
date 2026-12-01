"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { dt } from "@/lib/format";
import { Card, CardHeader, Badge, Table, Td, Spinner, ErrorNote } from "@/components/ui";

type Exam = {
  id: string; exam_ref: string;
  student: { tfn: string; name: string };
  centre: string; language: string; exam_type: string;
  start_utc: string; end_utc: string;
  operational_state: string; official_outcome: string;
  assignment: { linguist_id: string; role: string; state: string }[];
};

export default function ExamsPage() {
  const [rows, setRows] = useState<Exam[] | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    api<Exam[]>("/exams").then(setRows).catch((e) => setErr(e.message));
  }, []);

  if (err) return <ErrorNote message={err} />;
  if (!rows) return <Spinner />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Exams &amp; Schedule</h1>
        <p className="mt-0.5 text-sm text-slate-500 dark:text-slate-400">
          Dubai-timezone scheduling with state machine transitions and explicit assignments.
        </p>
      </div>
      <Card>
        <CardHeader title="Examinations" subtitle={`${rows.length} exams`} />
        <Table
          head={["Exam ref", "Student", "Centre", "Language", "Type", "Start (Dubai)", "State", "Outcome", "Assignments"]}
          empty={rows.length === 0}
        >
          {rows.map((e) => (
            <tr key={e.id} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
              <Td className="font-mono text-xs">{e.exam_ref}</Td>
              <Td>{e.student.name}<span className="ml-1 text-xs text-slate-400">{e.student.tfn}</span></Td>
              <Td>{e.centre}</Td>
              <Td>{e.language}</Td>
              <Td>{e.exam_type}</Td>
              <Td>{dt(e.start_utc)}</Td>
              <Td><Badge value={e.operational_state} /></Td>
              <Td><Badge value={e.official_outcome} /></Td>
              <Td>
                <div className="flex flex-wrap gap-1">
                  {e.assignment.map((a, i) => (
                    <span key={i} className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] text-slate-600 dark:bg-slate-800 dark:text-slate-300">
                      {a.role} · {a.state.toLowerCase()}
                    </span>
                  ))}
                  {e.assignment.length === 0 && <span className="text-slate-400">—</span>}
                </div>
              </Td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}
