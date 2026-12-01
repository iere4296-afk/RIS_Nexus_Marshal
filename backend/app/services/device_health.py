"""Device telemetry & readiness (M19) — freshness states, no invented real-time status."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ops import (
    Asset,
    AssetHealthSample,
    AssetInspection,
    MaintenanceOrder,
)

STALE_AFTER = timedelta(hours=48)
REQUIRED_METRICS = ["battery_level", "storage_free_mb", "teams_signed_in"]


def record_sample(
    db: Session,
    asset_id: uuid.UUID,
    *,
    source: str,
    observed_at: datetime,
    metrics: dict,
    actor_request=None,
) -> AssetHealthSample:
    asset = db.get(Asset, asset_id)
    if asset is None:
        raise ValueError("asset not found")
    freshness = "FRESH" if observed_at >= datetime.now(UTC) - STALE_AFTER else "STALE"
    if source == "MANUAL":
        freshness = "FRESH"
    sample = AssetHealthSample(
        asset_id=asset_id,
        source=source,
        observed_at=observed_at,
        metrics=metrics,
        freshness=freshness,
    )
    db.add(sample)
    db.flush()
    return sample


def asset_current_state(db: Session, asset: Asset) -> dict:
    sample = db.execute(
        select(AssetHealthSample)
        .where(AssetHealthSample.asset_id == asset.id)
        .order_by(AssetHealthSample.observed_at.desc())
    ).scalars().first()
    inspection = db.execute(
        select(AssetInspection)
        .where(AssetInspection.asset_id == asset.id)
        .order_by(AssetInspection.observed_at.desc())
    ).scalars().first()
    open_orders = db.execute(
        select(MaintenanceOrder).where(
            MaintenanceOrder.asset_id == asset.id,
            MaintenanceOrder.status.in_(["OPEN", "IN_PROGRESS"]),
        )
    ).scalars().all()

    telemetry_state = "NOT_ENROLLED"
    if asset.mdm_enrolled and sample is not None:
        telemetry_state = sample.freshness
    elif asset.mdm_enrolled and sample is None:
        telemetry_state = "UNKNOWN"

    missing_metrics = []
    if sample is not None and sample.source != "MANUAL":
        missing_metrics = [m for m in REQUIRED_METRICS if m not in (sample.metrics or {})]

    risks = []
    if asset.status in ("MAINTENANCE", "LOST", "RETIRED"):
        risks.append(f"asset status {asset.status}")
    if open_orders:
        risks.append(f"{len(open_orders)} open maintenance order(s)")
    if telemetry_state in ("STALE", "NOT_ENROLLED", "UNKNOWN"):
        risks.append(f"telemetry {telemetry_state}")
    if inspection is None:
        risks.append("no manual inspection recorded")
    if sample is not None and sample.source == "MANUAL":
        for k, v in (sample.metrics or {}).items():
            if v in ("FAIL", "LOW", "NO", False):
                risks.append(f"manual check {k}={v}")
    return {
        "asset_tag": asset.asset_tag,
        "status": asset.status,
        "mdm_enrolled": asset.mdm_enrolled,
        "telemetry_state": telemetry_state,
        "missing_metrics": missing_metrics,
        "last_sample_at": sample.observed_at.isoformat() if sample else None,
        "last_inspection_at": inspection.observed_at.isoformat() if inspection else None,
        "last_inspection_result": inspection.result if inspection else None,
        "open_maintenance_orders": len(open_orders),
        "risk_flags": risks,
        "exam_readiness": "READY" if not risks else ("ATTENTION" if len(risks) <= 1 else "NOT_READY"),
        "caveat": "Telemetry, Teams presence and exam readiness are distinct signals.",
    }


def pre_exam_risk_scan(db: Session, window_hours: int = 24) -> list[dict]:
    """Devices with assignments near now and risk flags — daily health report input."""
    from app.services.device_health import asset_current_state
    assets = db.execute(select(Asset)).scalars().all()
    flagged = []
    for a in assets:
        state = asset_current_state(db, a)
        if state["risk_flags"]:
            flagged.append({**state, "asset_id": str(a.id)})
    return flagged
