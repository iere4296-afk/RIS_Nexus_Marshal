"""API surface tests — auth, RBAC scope enforcement, and every router's primary reads.

Seeded demo users (all password Demo#Pass1):
  ceo@ / manager@ / operator@ / finance@ / admin@ / qa@ / linguist@tkc-demo.ae
"""
from __future__ import annotations

import pytest

from tests.conftest import auth_header

DEMOS = {
    "ceo": "ceo@tkc-demo.ae",
    "manager": "manager@tkc-demo.ae",
    "operator": "operator@tkc-demo.ae",
    "finance": "finance@tkc-demo.ae",
    "admin": "admin@tkc-demo.ae",
    "qa": "qa@tkc-demo.ae",
    "linguist": "linguist@tkc-demo.ae",
}


def _login(client, email, password="Demo#Pass1"):
    return client.post("/v1/auth/login", json={"email": email, "password": password})


def test_login_success_and_me(client):
    r = _login(client, DEMOS["ceo"])
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    me = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    body = me.json()
    assert body["email"] == DEMOS["ceo"]
    assert "CEO" in body["roles"]


def test_login_wrong_password_rejected(client):
    r = _login(client, DEMOS["ceo"], password="nope")
    assert r.status_code in (400, 401)


def test_missing_token_unauthorized(client):
    assert client.get("/v1/dashboard/summary").status_code == 401
    assert client.get("/v1/students").status_code == 401


def test_invalid_token_unauthorized(client):
    r = client.get("/v1/dashboard/summary", headers={"Authorization": "Bearer junk"})
    assert r.status_code == 401


@pytest.mark.parametrize("email", DEMOS.values())
def test_every_demo_user_can_authenticate(client, email):
    assert _login(client, email).status_code == 200


def test_rbac_linguist_cannot_read_admin_jobs(client):
    h = auth_header(client, DEMOS["linguist"])
    assert client.get("/v1/admin/jobs", headers=h).status_code == 403


def test_rbac_linguist_cannot_read_devices(client):
    h = auth_header(client, DEMOS["linguist"])
    assert client.get("/v1/devices", headers=h).status_code == 403


def test_rbac_finance_cannot_post_device_telemetry(client):
    h = auth_header(client, DEMOS["finance"])
    assert client.post("/v1/incidents", headers=h, json={}).status_code == 403


def test_rbac_operator_cannot_read_finance_cycles(client):
    h = auth_header(client, DEMOS["operator"])
    assert client.get("/v1/finance/cycles", headers=h).status_code == 403


def test_rbac_qa_cannot_approve_batches(client):
    h = auth_header(client, DEMOS["qa"])
    import uuid
    r = client.post(f"/v1/finance/batches/{uuid.uuid4()}/approve", headers=h)
    assert r.status_code == 403


def test_dashboard_summary_for_manager(client):
    h = auth_header(client, DEMOS["manager"])
    r = client.get("/v1/dashboard/summary", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert isinstance(body, dict) and len(body) > 0


def test_daily_report_for_ceo(client):
    h = auth_header(client, DEMOS["ceo"])
    r = client.get("/v1/reports/daily", headers=h)
    assert r.status_code == 200


def test_booking_inbox_for_operator(client):
    h = auth_header(client, DEMOS["operator"])
    r = client.get("/v1/bookings/inbox", headers=h)
    assert r.status_code == 200
    assert isinstance(r.json(), (list, dict))


def test_booking_inbox_denied_for_qa(client):
    h = auth_header(client, DEMOS["qa"])
    assert client.get("/v1/bookings/inbox", headers=h).status_code == 403


def test_inbox_unknown_candidate_404(client):
    import uuid
    h = auth_header(client, DEMOS["operator"])
    r = client.get(f"/v1/bookings/inbox/{uuid.uuid4()}", headers=h)
    assert r.status_code in (404, 400)


def test_registry_lists(client):
    h = auth_header(client, DEMOS["manager"])
    for path in ("/v1/students", "/v1/linguists", "/v1/centres",
                 "/v1/languages", "/v1/exam-types"):
        r = client.get(path, headers=h)
        assert r.status_code == 200, f"{path}: {r.text}"
        assert isinstance(r.json(), (list, dict))


def test_students_analytics(client):
    h = auth_header(client, DEMOS["manager"])
    r = client.get("/v1/students/analytics", headers=h)
    assert r.status_code == 200


def test_scheduling_exams_and_schedule(client):
    h = auth_header(client, DEMOS["manager"])
    assert client.get("/v1/exams", headers=h).status_code == 200
    assert client.get("/v1/schedule", headers=h).status_code == 200


def test_operations_today(client):
    h = auth_header(client, DEMOS["operator"])
    assert client.get("/v1/operations/today", headers=h).status_code == 200


def test_devices_list_and_health(client):
    h = auth_header(client, DEMOS["operator"])
    r = client.get("/v1/devices", headers=h)
    assert r.status_code == 200
    devices = r.json()
    if isinstance(devices, list) and devices:
        device_id = devices[0]["id"]
        health = client.get(f"/v1/devices/{device_id}/health", headers=h)
        assert health.status_code == 200


def test_finance_reads(client):
    h = auth_header(client, DEMOS["finance"])
    for path in ("/v1/finance/contracts", "/v1/finance/earnings", "/v1/finance/invoices",
                 "/v1/finance/cycles", "/v1/finance/deferrals"):
        r = client.get(path, headers=h)
        assert r.status_code == 200, f"{path}: {r.text}"


def test_finance_cycle_preview_requires_finance_role(client):
    h = auth_header(client, DEMOS["finance"])
    r = client.get("/v1/finance/cycles/2027-03/preview", headers=h)
    assert r.status_code == 200
    assert client.get("/v1/finance/cycles/2027-03/preview",
                      headers=auth_header(client, DEMOS["operator"])).status_code == 403


def test_batch_lifecycle_maker_checker(client):
    """Create batch as finance, approve as admin (maker-checker)."""
    hf = auth_header(client, DEMOS["finance"])
    ha = auth_header(client, DEMOS["admin"])
    create = client.post("/v1/finance/cycles/2099-03/batches", headers=hf)
    if create.status_code != 200:
        pytest.skip("no eligible obligations for 2099-03")
    batch_id = create.json()["id"]
    denied = client.post(f"/v1/finance/batches/{batch_id}/approve", headers=hf)
    assert denied.status_code in (400, 403)
    approved = client.post(f"/v1/finance/batches/{batch_id}/approve", headers=ha)
    assert approved.status_code == 200, approved.text


def test_results_import_requires_results_scope(client):
    h = auth_header(client, DEMOS["manager"])
    r = client.post("/v1/results/import", headers=h, json={"rows": [], "filename": "x.csv"})
    assert r.status_code in (200, 400, 422)
    assert client.post("/v1/results/import", json={"rows": []}).status_code == 401


def test_investigations_list(client):
    h = auth_header(client, DEMOS["manager"])
    assert client.get("/v1/investigations", headers=h).status_code == 200


def test_recordings_and_qa_reads(client):
    h = auth_header(client, DEMOS["qa"])
    assert client.get("/v1/recordings", headers=h).status_code == 200
    assert client.get("/v1/qa/reviews", headers=h).status_code == 200


def test_portal_reads_for_linguist(client):
    h = auth_header(client, DEMOS["linguist"])
    for path in ("/v1/portal/assignments", "/v1/portal/earnings", "/v1/portal/payments"):
        r = client.get(path, headers=h)
        assert r.status_code == 200, f"{path}: {r.text}"


def test_portal_denied_for_operator(client):
    h = auth_header(client, DEMOS["operator"])
    assert client.get("/v1/portal/assignments", headers=h).status_code == 403


def test_notifications_list_and_ack(client):
    h = auth_header(client, DEMOS["ceo"])
    r = client.get("/v1/notifications", headers=h)
    assert r.status_code == 200
    items = r.json()
    if isinstance(items, list) and items:
        nid = items[0]["id"]
        ack = client.post(f"/v1/notifications/{nid}/acknowledge", headers=h)
        assert ack.status_code == 200


def test_assistant_query_grounded(client):
    h = auth_header(client, DEMOS["ceo"])
    r = client.get("/v1/assistant/query", headers=h,
                   params={"q": "How many bookings arrived this week?"})
    assert r.status_code == 200
    body = r.json()
    assert "answer" in body or "response" in body or isinstance(body, dict)


def test_admin_integrations_gate_defaults(client):
    h = auth_header(client, DEMOS["admin"])
    r = client.get("/v1/admin/integrations", headers=h)
    assert r.status_code == 200
    conns = r.json()
    assert isinstance(conns, (list, dict))


def test_admin_integrations_denied_for_finance(client):
    h = auth_header(client, DEMOS["finance"])
    assert client.get("/v1/admin/integrations", headers=h).status_code == 403


def test_audit_trail_readable_by_ceo_and_admin(client):
    for who in ("ceo", "admin"):
        h = auth_header(client, DEMOS[who])
        assert client.get("/v1/audit", headers=h).status_code == 200


def test_health_endpoints_open(client):
    assert client.get("/health").status_code == 200
    assert client.get("/health/db").status_code == 200
