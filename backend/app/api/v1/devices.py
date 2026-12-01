from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import get_db
from app.core.security import require_scope
from app.models.ops import (
    Asset,
    AssetAssignment,
    AssetHealthSample,
    AssetInspection,
    Incident,
    MaintenanceOrder,
)
from app.models.registry import Centre
from app.services.device_health import asset_current_state, record_sample

router = APIRouter(tags=["devices"])


@router.get("/devices")
def list_devices(db: Session = Depends(get_db), user=Depends(require_scope("devices"))):
    rows = db.execute(select(Asset).order_by(Asset.asset_tag)).scalars().all()
    centre_map = {c.id: c for c in db.execute(select(Centre)).scalars().all()}
    out = []
    for a in rows:
        assignment = db.execute(
            select(AssetAssignment).where(
                AssetAssignment.asset_id == a.id,
                AssetAssignment.end_utc.is_(None),
            )
        ).scalars().first()
        state = asset_current_state(db, a)
        out.append({
            "id": str(a.id),
            "asset_tag": a.asset_tag,
            "model": a.model,
            "status": a.status,
            "mdm_enrolled": a.mdm_enrolled,
            "centre": centre_map[assignment.centre_id].code if assignment else None,
            "teams_account": str(a.teams_account_id) if a.teams_account_id else None,
            "health": state,
        })
    return out


class DeviceCreate(BaseModel):
    asset_tag: str
    model: str = ""
    serial: str = ""
    imei: str = ""
    mdm_enrolled: bool = False
    teams_account_id: uuid.UUID | None = None


@router.post("/devices", status_code=201)
def create_device(body: DeviceCreate, request: Request, db: Session = Depends(get_db),
                  user=Depends(require_scope("devices"))):
    exists = db.execute(select(Asset).where(Asset.asset_tag == body.asset_tag)).scalar_one_or_none()
    if exists:
        raise HTTPException(409, "asset tag already registered")
    asset = Asset(asset_tag=body.asset_tag, model=body.model, serial=body.serial,
                  imei=body.imei, mdm_enrolled=body.mdm_enrolled,
                  teams_account_id=body.teams_account_id, status="IN_STOCK")
    db.add(asset)
    db.flush()
    audit(db, request, "device.created", "asset", asset.id, {"asset_tag": asset.asset_tag})
    db.commit()
    return {"id": str(asset.id), "asset_tag": asset.asset_tag, "status": asset.status}


class TransferBody(BaseModel):
    centre_id: uuid.UUID
    teams_account_id: uuid.UUID | None = None


@router.post("/devices/{device_id}/transfer")
def transfer(device_id: uuid.UUID, body: TransferBody, request: Request,
             db: Session = Depends(get_db), user=Depends(require_scope("devices"))):
    asset = db.get(Asset, device_id)
    if asset is None:
        raise HTTPException(404, "asset not found")
    if asset.status == "RETIRED":
        raise HTTPException(422, "retired assets cannot be transferred")
    current = db.execute(
        select(AssetAssignment).where(
            AssetAssignment.asset_id == asset.id, AssetAssignment.end_utc.is_(None)
        )
    ).scalars().first()
    now = datetime.now(UTC)
    if current:
        current.end_utc = now
    db.add(AssetAssignment(
        asset_id=asset.id, centre_id=body.centre_id,
        teams_account_id=body.teams_account_id or (asset.teams_account_id if asset else None),
        start_utc=now,
    ))
    asset.status = "ASSIGNED"
    audit(db, request, "device.transferred", "asset", asset.id,
          {"centre": str(body.centre_id)})
    db.commit()
    return {"asset_tag": asset.asset_tag, "status": asset.status}


class InspectionBody(BaseModel):
    checks: dict
    result: str = "PASS"
    notes: str = ""


@router.post("/devices/{device_id}/inspection")
def inspection(device_id: uuid.UUID, body: InspectionBody, request: Request,
               db: Session = Depends(get_db), user=Depends(require_scope("devices"))):
    asset = db.get(Asset, device_id)
    if asset is None:
        raise HTTPException(404, "asset not found")
    ins = AssetInspection(
        asset_id=asset.id,
        inspector_id=getattr(request.state, "user", None) and request.state.user.id,
        observed_at=datetime.now(UTC),
        checks=body.checks,
        result=body.result,
        notes=body.notes,
    )
    db.add(ins)
    record_sample(db, asset.id, source="MANUAL",
                  observed_at=datetime.now(UTC), metrics=body.checks,
                  actor_request=request)
    db.flush()
    audit(db, request, "device.inspection", "asset_inspection", ins.id,
          {"result": body.result})
    db.commit()
    return {"inspection_id": str(ins.id), "result": ins.result,
            "health": asset_current_state(db, asset)}


class TelemetryBody(BaseModel):
    source: str = "MDM_MOCK"
    observed_at: datetime | None = None
    metrics: dict = {}


@router.post("/devices/{device_id}/telemetry")
def telemetry(device_id: uuid.UUID, body: TelemetryBody, request: Request,
              db: Session = Depends(get_db), user=Depends(require_scope("devices"))):
    asset = db.get(Asset, device_id)
    if asset is None:
        raise HTTPException(404, "asset not found")
    from app.integrations.mock_adapters import mock_mdm_telemetry
    metrics = body.metrics or mock_mdm_telemetry(asset.asset_tag, asset.mdm_ref)
    sample = record_sample(db, asset.id, source=body.source,
                           observed_at=body.observed_at or datetime.now(UTC),
                           metrics=metrics, actor_request=request)
    db.commit()
    return {"sample_id": str(sample.id), "freshness": sample.freshness, "metrics": metrics}


@router.get("/devices/{device_id}/health")
def device_health(device_id: uuid.UUID, db: Session = Depends(get_db),
                  user=Depends(require_scope("devices"))):
    asset = db.get(Asset, device_id)
    if asset is None:
        raise HTTPException(404, "asset not found")
    samples = db.execute(
        select(AssetHealthSample).where(AssetHealthSample.asset_id == asset.id)
        .order_by(AssetHealthSample.observed_at.desc()).limit(20)
    ).scalars().all()
    return {
        "current": asset_current_state(db, asset),
        "samples": [{"source": s.source, "observed_at": s.observed_at,
                     "freshness": s.freshness, "metrics": s.metrics} for s in samples],
    }


class MaintenanceBody(BaseModel):
    issue: str


@router.post("/maintenance/orders", status_code=201)
def create_maintenance(body: MaintenanceBody, request: Request,
                       db: Session = Depends(get_db), user=Depends(require_scope("devices"))):
    asset_id = request.query_params.get("asset_id")
    if not asset_id:
        raise HTTPException(422, "asset_id query parameter required")
    asset = db.get(Asset, uuid.UUID(asset_id))
    if asset is None:
        raise HTTPException(404, "asset not found")
    order = MaintenanceOrder(asset_id=asset.id, issue=body.issue, status="OPEN")
    db.add(order)
    asset.status = "MAINTENANCE"
    db.flush()
    audit(db, request, "maintenance.opened", "maintenance_order", order.id, {})
    db.commit()
    return {"order_id": str(order.id), "status": order.status, "asset_status": asset.status}


class IncidentBody(BaseModel):
    exam_id: uuid.UUID | None = None
    asset_id: uuid.UUID | None = None
    centre_id: uuid.UUID | None = None
    category: str = "GENERAL"
    severity: str = "MEDIUM"
    description: str = ""


@router.post("/incidents", status_code=201)
def create_incident(body: IncidentBody, request: Request, db: Session = Depends(get_db),
                    user=Depends(require_scope("devices"))):
    inc = Incident(**body.model_dump())
    db.add(inc)
    db.flush()
    audit(db, request, "incident.created", "incident", inc.id, {"severity": inc.severity})
    db.commit()
    return {"id": str(inc.id), "status": inc.status}
