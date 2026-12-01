"use client";

export function fmt(n: number | string | null | undefined, digits = 0): string {
  if (n === null || n === undefined || n === "") return "—";
  const v = typeof n === "string" ? parseFloat(n) : n;
  if (Number.isNaN(v)) return String(n);
  return v.toLocaleString("en-AE", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function money(n: number | string | null | undefined, currency = "AED"): string {
  if (n === null || n === undefined || n === "") return "—";
  const v = typeof n === "string" ? parseFloat(n) : n;
  if (Number.isNaN(v)) return String(n);
  return `${currency} ${v.toLocaleString("en-AE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function dt(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleString("en-GB", {
    day: "2-digit", month: "short", year: "numeric",
    hour: "2-digit", minute: "2-digit",
  });
}

export function day(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });
}

export const STATE_TONE: Record<string, string> = {
  // greens
  ACTIVE: "emerald", APPROVED: "emerald", COMPLETED: "emerald", PASSED: "emerald",
  SETTLED: "emerald", MATCHED: "emerald", PUBLISHED: "emerald", EXPORTED: "emerald",
  RECEIVED_ON_TIME: "emerald", CONFIRMED: "emerald",
  // blues
  SCHEDULED: "blue", HELD: "blue", DRAFT: "blue", STAGED: "blue", PROPOSED: "blue",
  OPEN: "blue", RECEIVED: "blue", READY: "blue", ASSIGNED: "blue",
  // ambers
  PENDING: "amber", PENDING_INVOICE: "amber", PARTIALLY_PAID: "amber", IN_PROGRESS: "amber",
  NEEDS_REVIEW: "amber", RECEIVED_LATE: "amber", CORRECTION_REQUIRED: "amber",
  SUBMITTED: "amber", UNKNOWN: "amber", DEFERRED: "amber", CANDIDATE: "amber",
  // reds
  FAILED: "red", REJECTED: "red", OVERDUE: "red", EXPIRED: "red", CANCELLED: "red",
  NOT_RECEIVED: "red", SUSPENDED: "red", INCIDENT: "red", RISK: "red",
  // slates
  CLOSED: "slate", NONE: "slate", NOT_APPLICABLE: "slate", INACTIVE: "slate",
  NOT_ELIGIBLE: "slate", RELEASED: "slate",
};

export function tone(s: string | null | undefined): string {
  if (!s) return "slate";
  return STATE_TONE[s] || "slate";
}
