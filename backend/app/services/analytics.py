"""Student performance analytics (M16) — explicit denominators per §7.5."""
from __future__ import annotations

import uuid
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ops import Examination
from app.models.registry import Student
from app.services.investigations import verified_attempt_sequence


def _rate(numerator: int, denominator: int) -> dict:
    if denominator == 0:
        return {"numerator": 0, "denominator": 0, "rate": None, "caveat": "N/A (denominator zero)"}
    return {
        "numerator": numerator,
        "denominator": denominator,
        "rate": round(numerator / denominator, 4),
        "caveat": None,
    }


def student_analytics(db: Session, student_id: uuid.UUID) -> dict:
    seq = verified_attempt_sequence(db, student_id)
    decided = [s for s in seq if s["outcome"] in ("PASSED", "FAILED")]
    passed = sum(1 for s in decided if s["outcome"] == "PASSED")
    failed = sum(1 for s in decided if s["outcome"] == "FAILED")
    by_ordinal: dict[int, dict[str, int]] = defaultdict(lambda: {"PASSED": 0, "FAILED": 0})
    first_pass_ordinal = None
    for i, s in enumerate(decided, start=1):
        by_ordinal[i][s["outcome"]] += 1
        if s["outcome"] == "PASSED" and first_pass_ordinal is None:
            first_pass_ordinal = i
    attempts_to_first_pass = first_pass_ordinal if first_pass_ordinal else 0
    complete = all(
        e.official_outcome in ("PASSED", "FAILED")
        for e, in db.execute(select(Examination.official_outcome).where(Examination.student_id == student_id))
    )
    return {
        "student_id": str(student_id),
        "history_completeness_flag": "COMPLETE" if complete else "PARTIAL",
        "overall_pass_rate": _rate(passed, passed + failed),
        "overall_fail_rate": _rate(failed, passed + failed),
        "attempt_ordinal_rates": {
            str(o): _rate(c["PASSED"], c["PASSED"] + c["FAILED"])
            for o, c in sorted(by_ordinal.items())
        },
        "attempts_to_first_pass": attempts_to_first_pass or None,
        "incomplete_history_caveat": None if complete else
            "Some attempts lack an official outcome; rates use decided attempts only.",
    }


def cohort_analytics(db: Session, from_month: str | None = None, to_month: str | None = None) -> dict:
    students = db.execute(select(Student)).scalars().all()
    cohort = {}
    for st in students:
        seq = verified_attempt_sequence(db, st.id)
        decided = [s for s in seq if s["outcome"] in ("PASSED", "FAILED")]
        if not decided:
            continue
        cohort[str(st.id)] = {"name": st.name, "tfn": st.tfn, "decided": decided}

    total_decided = sum(len(c["decided"]) for c in cohort.values())
    total_failed = sum(1 for c in cohort.values() for s in c["decided"] if s["outcome"] == "FAILED")
    total_passed = sum(1 for c in cohort.values() for s in c["decided"] if s["outcome"] == "PASSED")
    first_pass_ordinals = []
    candidates_with_first_pass = 0
    triple = 0
    for c in cohort.values():
        for i, s in enumerate(c["decided"], start=1):
            if s["outcome"] == "PASSED":
                candidates_with_first_pass += 1
                first_pass_ordinals.append(i)
                break
        streak = 0
        hit3 = False
        for s in c["decided"]:
            streak = streak + 1 if s["outcome"] == "FAILED" else 0
            if streak >= 3:
                hit3 = True
        triple += 1 if hit3 else 0

    return {
        "metric_version": "v1",
        "candidate_count": len(cohort),
        "decided_attempts": total_decided,
        "overall_pass_rate": _rate(total_passed, total_decided),
        "overall_fail_rate": _rate(total_failed, total_decided),
        "first_attempt_pass_rate": _rate(
            sum(1 for c in cohort.values() if c["decided"] and c["decided"][0]["outcome"] == "PASSED"),
            sum(1 for c in cohort.values() if c["decided"] and len(c["decided"]) >= 1),
        ),
        "distribution_attempts_to_first_pass": {
            str(n): sum(1 for o in first_pass_ordinals if o == n)
            for n in sorted(set(first_pass_ordinals))
        },
        "average_attempts_to_first_pass": round(
            sum(first_pass_ordinals) / len(first_pass_ordinals), 3
        ) if first_pass_ordinals else None,
        "average_failures_per_candidate": round(total_failed / len(cohort), 3) if cohort else None,
        "triple_failure_case_rate": _rate(triple, len(cohort)),
        "caveat": "Historical-period reporting; excludes cancelled and non-attempt exams.",
    }
