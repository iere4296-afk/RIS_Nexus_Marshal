"""Synthetic demonstration seed: roles, users, centres, languages, linguists, devices,
students, bookings (incl. repeated-failure candidate), contracts, obligations.

Run: python -m app.seeds.seed_demo
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.security import hash_password
from app.models.finance import (
    ContractFeeRule,
    FxQuote,
    LinguistContract,
    PaymentCycle,
)
from app.models.iam import (
    Organization,
    PolicyVersion,
    ProviderConnection,
    Role,
    RoleAssignment,
    User,
)
from app.models.ops import Asset, AssetAssignment, AssetHealthSample, AssetInspection, TeamsAccount
from app.models.registry import (
    Centre,
    CentreAlias,
    ExamType,
    Language,
    LanguageAlias,
    Linguist,
    LinguistQualification,
    LinguistWorkHours,
    Student,
)
from app.services.finance import (
    ensure_cycle,
)
from app.services.media_qa import seed_default_checklist

DUBAI = timezone(timedelta(hours=4))


def seed(db: Session) -> dict:
    org = db.execute(select(Organization)).scalars().first()
    if org is None:
        org = Organization(code="TKC", name="The Kreative Company", timezone="Asia/Dubai")
        db.add(org)

    roles = ["CEO", "RIS_MANAGER", "OPERATOR", "FINANCE", "ADMIN", "QA_REVIEWER", "LINGUIST"]
    for code in roles:
        if not db.execute(select(Role).where(Role.code == code)).scalar_one_or_none():
            db.add(Role(code=code, description=f"{code} role"))

    users_spec = [
        ("ceo@tkc-demo.ae", "CEO", "Noura Al Mansouri"),
        ("manager@tkc-demo.ae", "RIS_MANAGER", "Kareem Haddad"),
        ("operator@tkc-demo.ae", "OPERATOR", "Layla Fazil"),
        ("finance@tkc-demo.ae", "FINANCE", "Omar Siddiqui"),
        ("admin@tkc-demo.ae", "ADMIN", "System Administrator"),
        ("qa@tkc-demo.ae", "QA_REVIEWER", "Ines Moreau"),
        ("linguist@tkc-demo.ae", "LINGUIST", "Farah Qureshi (portal)"),
    ]
    user_map: dict[str, User] = {}
    for email, role, name in users_spec:
        user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
        if user is None:
            user = User(
                email=email,
                identity_subject=email,
                full_name=name,
                password_hash=hash_password("Demo#Pass1"),
                organization_id=org.id,
            )
            db.add(user)
            db.flush()
        if not db.execute(
            select(RoleAssignment).where(
                RoleAssignment.user_id == user.id, RoleAssignment.role_code == role
            )
        ).scalar_one_or_none():
            db.add(RoleAssignment(user_id=user.id, role_code=role, scope="*"))
        user_map[email] = user

    languages = [
        ("urdu", "Urdu", ""), ("arabic", "Arabic", ""), ("hindi", "Hindi", ""),
        ("tagalog", "Tagalog", ""), ("french", "French", ""), ("bengali", "Bengali", ""),
    ]
    lang_map = {}
    for code, name, dialect in languages:
        lang = db.execute(select(Language).where(Language.code == code)).scalar_one_or_none()
        if lang is None:
            lang = Language(code=code, name=name, dialect=dialect)
            db.add(lang)
            db.flush()
        lang_map[code] = lang
        for alias in {name.lower(), code}:
            if not db.execute(
                select(LanguageAlias).where(LanguageAlias.normalized_alias == alias)
            ).scalar_one_or_none():
                db.add(LanguageAlias(normalized_alias=alias, language_id=lang.id,
                                     approved_by="demo-owner"))

    exam_types = [
        ("light_vehicle", "Light Vehicle Theory", 30),
        ("motorcycle", "Motorcycle Theory", 30),
        ("heavy_truck", "Heavy Truck Theory", 45),
        ("heavy_bus", "Heavy Bus Theory", 45),
    ]
    type_map = {}
    for code, name, dur in exam_types:
        et = db.execute(select(ExamType).where(ExamType.code == code)).scalar_one_or_none()
        if et is None:
            et = ExamType(code=code, name=name, default_duration_minutes=dur, buffer_minutes=15)
            db.add(et)
            db.flush()
        type_map[code] = et

    centres_spec = [
        ("al_qouz", "Al Qouz Driving Centre", "Al Qouz"),
        ("deira", "Deira Driving Centre", "Deira"),
        ("bur_dubai", "Bur Dubai Driving Centre", "Bur Dubai"),
        ("jumeirah", "Jumeirah Driving Centre", "Jumeirah"),
        ("al_ain_route", "Al Ain Route Driving Centre", "Al Ain Road"),
    ]
    centre_map = {}
    for code, name, district in centres_spec:
        c = db.execute(select(Centre).where(Centre.code == code)).scalar_one_or_none()
        if c is None:
            c = Centre(code=code, name=name, district=district)
            db.add(c)
            db.flush()
        centre_map[code] = c
        for alias in {name.lower(), code.replace("_", " "), code}:
            if not db.execute(
                select(CentreAlias).where(CentreAlias.normalized_alias == alias)
            ).scalar_one_or_none():
                db.add(CentreAlias(normalized_alias=alias, centre_id=c.id, source="demo"))

    linguists_spec = [
        ("L01", "Farah Qureshi", "Asia/Dubai", "Pakistan", "urdu", ["light_vehicle", "motorcycle"], 4.6, 4.4, 4.5),
        ("L02", "Hassan El Sayed", "Africa/Cairo", "Egypt", "arabic",
         ["light_vehicle", "heavy_truck", "heavy_bus"], 4.2, 4.0, 3.8),
        ("L03", "Meera Patel", "Asia/Kolkata", "India", "hindi", ["light_vehicle", "motorcycle"], 3.9, 4.1, 4.0),
        ("L04", "Jose Rizal", "Asia/Manila", "Philippines", "tagalog", ["light_vehicle"], 4.0, 3.7, 3.9),
        ("L05", "Amel Bernard", "Europe/Paris", "France", "french", ["light_vehicle", "heavy_bus"], 3.5, 3.5, 3.4),
        ("L06", "Rahim Uddin", "Asia/Dhaka", "Bangladesh", "bengali", ["light_vehicle"], 3.8, 3.6, 3.7),
        ("L07", "Sana Mirza", "Asia/Dubai", "Pakistan", "urdu", ["light_vehicle", "heavy_truck"], 4.4, 4.3, 4.2),
    ]
    ling_map = {}
    for i, (code, name, tz, country, lang_code, quals, qa, rel, punct) in enumerate(linguists_spec):
        ling = db.execute(select(Linguist).where(Linguist.code == code)).scalar_one_or_none()
        if ling is None:
            ling = Linguist(code=code, name=name, timezone=tz, country=country,
                            qa_quality=qa, reliability=rel, punctuality=punct,
                            assignments_30d=i % 4, baseline_sample_size=5)
            db.add(ling)
            db.flush()
        ling_map[code] = ling
        for et_code in quals:
            if not db.execute(
                select(LinguistQualification).where(
                    LinguistQualification.linguist_id == ling.id,
                    LinguistQualification.language_id == lang_map[lang_code].id,
                    LinguistQualification.exam_type_id == type_map[et_code].id,
                )
            ).scalar_one_or_none():
                db.add(LinguistQualification(
                    linguist_id=ling.id, language_id=lang_map[lang_code].id,
                    exam_type_id=type_map[et_code].id, status="VERIFIED",
                    valid_from=datetime(2025, 1, 1).date(),
                ))
        for weekday in range(6):  # Mon-Sat 07:00-19:00 local
            if not db.execute(
                select(LinguistWorkHours).where(
                    LinguistWorkHours.linguist_id == ling.id,
                    LinguistWorkHours.weekday == weekday,
                )
            ).scalar_one_or_none():
                db.add(LinguistWorkHours(linguist_id=ling.id, weekday=weekday,
                                         start_local="07:00", end_local="19:00", zone=tz))

    # Portal linguist user linked to L01
    ling_user = user_map["linguist@tkc-demo.ae"]
    ling_user.linguist_id = ling_map["L01"].id

    accounts = [("teams-device-alqouz@tkc-demo.ae", "Teams call account — Al Qouz"),
                ("teams-device-deira@tkc-demo.ae", "Teams call account — Deira"),
                ("teams-device-burdubai@tkc-demo.ae", "Teams call account — Bur Dubai")]
    account_map = {}
    for ref, name in accounts:
        acc = db.execute(select(TeamsAccount).where(TeamsAccount.principal_ref == ref)).scalar_one_or_none()
        if acc is None:
            acc = TeamsAccount(principal_ref=ref, display_name=name, capacity=1)
            db.add(acc)
            db.flush()
        account_map[ref.split("@")[0]] = acc

    devices_spec = [
        ("DXB-PH-001", "al_qouz", "Samsung A14", True, 30, "PASS"),
        ("DXB-PH-002", "al_qouz", "Samsung A14", True, 55, "PASS"),
        ("DXB-PH-003", "deira", "Xiaomi Redmi 12", False, None, None),
        ("DXB-PH-004", "bur_dubai", "Samsung A15", True, 12, "ATTENTION"),
        ("DXB-PH-005", "jumeirah", "Samsung A14", True, 70, "PASS"),
        ("DXB-PH-006", None, "Xiaomi Redmi 12", False, None, None),
    ]
    for tag, centre_code, model, enrolled, battery, inspection in devices_spec:
        asset = db.execute(select(Asset).where(Asset.asset_tag == tag)).scalar_one_or_none()
        if asset is None:
            asset = Asset(asset_tag=tag, model=model, mdm_enrolled=enrolled, status="IN_STOCK")
            if centre_code:
                asset.status = "ASSIGNED"
                asset.teams_account_id = account_map[f"teams-device-{centre_code.replace('_', '')}"].id \
                    if f"teams-device-{centre_code.replace('_', '')}" in account_map else None
            db.add(asset)
            db.flush()
            if centre_code:
                db.add(AssetAssignment(asset_id=asset.id, centre_id=centre_map[centre_code].id,
                                       start_utc=datetime.now(UTC) - timedelta(days=30)))
            if battery is not None:
                db.add(AssetHealthSample(
                    asset_id=asset.id, source="MDM_MOCK",
                    observed_at=datetime.now(UTC) - timedelta(hours=2),
                    metrics={"battery_level": battery, "storage_free_mb": 4200,
                             "teams_signed_in": True},
                    freshness="FRESH",
                ))
            if inspection is not None:
                db.add(AssetInspection(
                    asset_id=asset.id, observed_at=datetime.now(UTC) - timedelta(days=1),
                    checks={"screen": "OK", "teams_app": "OK", "stand": "OK"},
                    result=inspection,
                ))

    students_spec = [
        ("004821377", "Ahmed Rashid", "COMPLETE"),
        ("005117902", "Fatima Noor", "COMPLETE"),
        ("009503114", "Priya Kumar", "COMPLETE"),
        ("007765432", "Marco Reyes", "PARTIAL"),
        ("006201458", "Elena Petrova", "COMPLETE"),  # triple-failure candidate
    ]
    student_map = {}
    for tfn, name, completeness in students_spec:
        st = db.execute(select(Student).where(Student.authority == "RTA", Student.tfn == tfn)).scalar_one_or_none()
        if st is None:
            st = Student(tfn=tfn, name=name, history_completeness=completeness)
            db.add(st)
            db.flush()
        student_map[tfn] = st

    # Contracts + finance demo (AED 1000/month linguist; EUR linguist for currency split)
    now = datetime(2026, 12, 1, tzinfo=UTC)
    contract = db.execute(
        select(LinguistContract).where(LinguistContract.linguist_id == ling_map["L01"].id)
    ).scalar_one_or_none()
    if contract is None:
        contract = LinguistContract(
            linguist_id=ling_map["L01"].id, version=1, currency="AED",
            effective_from=datetime(2026, 11, 1, tzinfo=UTC),
            state="PUBLISHED",
        )
        db.add(contract)
        db.flush()
        db.add(ContractFeeRule(contract_id=contract.id, service_state="COMPLETED",
                               role="PRIMARY", amount=Decimal("1000"), amount_type="FIXED"))
        eur_contract = LinguistContract(
            linguist_id=ling_map["L05"].id, version=1, currency="EUR",
            effective_from=datetime(2026, 11, 1, tzinfo=UTC),
            state="PUBLISHED",
        )
        db.add(eur_contract)
        db.flush()
        db.add(ContractFeeRule(contract_id=eur_contract.id, service_state="COMPLETED",
                               role="PRIMARY", amount=Decimal("250"), amount_type="FIXED"))
        db.add(FxQuote(base_currency="EUR", quote_currency="AED", rate=Decimal("3.9725"),
                       source="manual-demo", observed_at=now))

    if not db.execute(select(PaymentCycle).limit(1)).scalar_one_or_none():
        for month in ("2027-03", "2027-06", "2027-09", "2027-12", "2026-12"):
            ensure_cycle(db, month)

    # Policy versions
    for key, payload in (
        ("eligibility", {"weights": {"qa_quality": 35, "reliability": 25, "punctuality": 20,
                                     "workload": 15, "flexibility": 5},
                         "buffer_minutes": 15}),
        ("invoice_cutoff", {"day": 3, "timezone": "Asia/Dubai",
                            "note": "proposed default pending finance approval"}),
        ("reassignment_exclusion", {"scope": "SAME_LANGUAGE",
                                    "trigger": "THREE_CONSECUTIVE_FAILURES"}),
    ):
        if not db.execute(select(PolicyVersion).where(PolicyVersion.key == key)).scalar_one_or_none():
            db.add(PolicyVersion(key=key, version=1, payload=payload,
                                 effective_at=datetime(2026, 11, 1, tzinfo=UTC)))

    for provider, scope in (("graph", "outlook"), ("graph", "teams"), ("graph", "onedrive"),
                            ("mdm", "intune"), ("ai", "speech")):
        if not db.execute(
            select(ProviderConnection).where(ProviderConnection.provider == provider,
                                             ProviderConnection.scope == scope)
        ).scalar_one_or_none():
            db.add(ProviderConnection(provider=provider, scope=scope, mode="mock", enabled=False))

    seed_default_checklist(db)
    db.commit()
    return {"users": len(users_spec), "linguists": len(ling_map), "centres": len(centre_map),
            "students": len(student_map)}


def main() -> None:
    db = SessionLocal()
    try:
        print(seed(db))
    finally:
        db.close()


if __name__ == "__main__":
    main()
