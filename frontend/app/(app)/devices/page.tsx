"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card, CardHeader, Badge, Table, Td, Spinner, ErrorNote, Bar } from "@/components/ui";

type Device = {
  id: string; asset_tag: string; model: string; status: string;
  mdm_enrolled: boolean; centre: string | null; teams_account: string | null;
  health: {
    exam_readiness: string; risk_flags: string[]; battery_pct: number | null;
    mdm_enrolled: boolean; open_incidents: number;
  };
};

export default function DevicesPage() {
  const [rows, setRows] = useState<Device[] | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    api<Device[]>("/devices").then(setRows).catch((e) => setErr(e.message));
  }, []);

  if (err) return <ErrorNote message={err} />;
  if (!rows) return <Spinner />;

  const ready = rows.filter((d) => d.health.exam_readiness === "READY").length;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Devices</h1>
        <p className="mt-0.5 text-sm text-slate-500 dark:text-slate-400">
          Asset lifecycle, MDM enrolment, Teams accounts and exam readiness.
        </p>
      </div>
      <Card className="p-5">
        <div className="flex items-center gap-4">
          <div className="flex-1">
            <p className="text-xs uppercase tracking-wide text-slate-400">Fleet readiness</p>
            <p className="mt-1 text-2xl font-semibold">{ready}/{rows.length} ready</p>
          </div>
          <div className="w-64"><Bar pct={(ready / Math.max(1, rows.length)) * 100} tone={ready === rows.length ? "emerald" : "amber"} /></div>
        </div>
      </Card>
      <Card>
        <CardHeader title="Assets" subtitle={`${rows.length} devices`} />
        <Table
          head={["Tag", "Model", "Centre", "Teams", "MDM", "Battery", "Readiness", "Risk flags", "Incidents"]}
          empty={rows.length === 0}
        >
          {rows.map((d) => (
            <tr key={d.id} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
              <Td className="font-mono text-xs">{d.asset_tag}</Td>
              <Td>{d.model}</Td>
              <Td>{d.centre ?? "—"}</Td>
              <Td>{d.teams_account ? "linked" : "—"}</Td>
              <Td><Badge value={d.health.mdm_enrolled ? "ACTIVE" : "NOT_ELIGIBLE"} label={d.health.mdm_enrolled ? "enrolled" : "not enrolled"} /></Td>
              <Td>{d.health.battery_pct !== null ? `${Math.round(d.health.battery_pct)}%` : "—"}</Td>
              <Td><Badge value={d.health.exam_readiness} /></Td>
              <Td>
                <div className="flex flex-wrap gap-1">
                  {d.health.risk_flags.length === 0 && <span className="text-slate-400">—</span>}
                  {d.health.risk_flags.map((f) => (
                    <span key={f} className="rounded-full bg-amber-50 px-2 py-0.5 text-[10px] text-amber-700 ring-1 ring-inset ring-amber-600/20 dark:bg-amber-500/10 dark:text-amber-400">
                      {f.toLowerCase().replaceAll("_", " ")}
                    </span>
                  ))}
                </div>
              </Td>
              <Td>{d.health.open_incidents}</Td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}
