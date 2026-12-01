# Operations Runbook

## Daily rhythm

1. **Morning (operator)** — Dashboard → booking inbox: review `NEEDS_REVIEW` candidates (AI flags
   issues; humans decide). Approve valid bookings → exams appear in Exams & Schedule.
2. **Scheduling (manager)** — Exams → check assignments; use eligible-linguist ranking for gaps;
   transitions: SCHEDULED → READY → IN_PROGRESS → COMPLETED (audit-logged).
3. **Devices (operator)** — Devices page: any non-READY asset with risk flags → raise maintenance
   order; swap device before the exam, never borrow un-enrolled phones.
4. **Recordings (QA)** — after each exam confirm recording existence; unmatched recordings surface
   in Quality page; run analysis against the published checklist; human verify marks.
5. **Results (admin)** — RTA feed or CSV → staged import (dry-run first) → review
   `NEEDS_REVIEW` ambiguous matches → commit batch. Third consecutive verified failure opens one
   investigation case automatically; evidence must carry certainty labels.

## Finance cadence

1. **Month end** — earnings consolidated from completed exams; statements generated per linguist.
2. **Invoice deadline** — 3rd of following month (Dubai). Late submissions defer only their own
   earnings month to `next(original_cycle)`.
3. **Quarterly cycle cut-off** — Finance → cycle preview → create batch (DRAFT) → second finance
   user approves (maker-checker) → export → bank executes outside the system → reconcile with
   scoped transfer reference. Partial settlements defer the residual automatically.
4. **Never** approve your own batch; never settle beyond the approved allocation; currencies are
   never netted.

## Incident handling

- Device/incident APIs (`POST /v1/maintenance/orders`, `POST /v1/incidents`) record events; open
  incidents count on the dashboard and block exam readiness for the assigned asset.
- All transitions and approvals write audit events — the admin audit view is the source of truth
  for "who did what".
