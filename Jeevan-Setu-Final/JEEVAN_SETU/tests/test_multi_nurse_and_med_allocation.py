"""
Comprehensive tests for Feature 1 (Multiple Nurse Assignment per Patient)
and Feature 2 (Medication-Specific Nurse Allocation).
"""

from datetime import datetime, timedelta
import pytest

from app import create_app
from database.db import db
from models.user_model import User
from services.auth_service import AuthService


@pytest.fixture
def test_app():
    app = create_app()
    app.config.update(
        TESTING=True,
        DEBUG=False,
        ENV="testing",
        IS_PRODUCTION=False,
        SECRET_KEY="s" * 64,
        JWT_SECRET_KEY="j" * 64,
    )
    return app


def _make_headers(app, user_id):
    user = User.get_by_id(user_id)
    assert user is not None, f"Seed user_id={user_id} not found"
    with app.app_context():
        token = AuthService.generate_access_token(user)["access_token"]
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def test_schema_and_legacy_migration_present():
    tables = {
        list(r.values())[0]
        for r in (db.execute_query("SHOW TABLES", fetch=True) or [])
    }
    assert "patient_nurse_assignments" in tables
    assert "medication_nurse_assignments" in tables

    cols = {
        r["Field"]
        for r in (db.execute_query("DESCRIBE medication_orders", fetch=True) or [])
    }
    for col in ("generic_name", "dosage_unit", "administration_schedule", "is_prn", "prn_indication"):
        assert col in cols

    # Legacy single-nurse patient assignments should already be migrated
    unmigrated = db.execute_query(
        """
        SELECT p.patient_id
        FROM patients p
        LEFT JOIN patient_nurse_assignments pna
          ON pna.patient_id = p.patient_id AND pna.nurse_id = p.assigned_nurse AND pna.assignment_status = 'active'
        WHERE p.assigned_nurse IS NOT NULL AND p.status = 'admitted' AND pna.assignment_id IS NULL
        """,
        fetch=True,
    ) or []
    assert len(unmigrated) == 0


def test_multi_nurse_assignment_and_medication_allocation_end_to_end(test_app):
    client = test_app.test_client()

    admin_row = db.execute_query("SELECT user_id FROM users WHERE role='admin' AND is_active=1 LIMIT 1", fetch=True)
    doc_row = db.execute_query("SELECT user_id FROM users WHERE role='doctor' AND is_active=1 LIMIT 1", fetch=True)
    nurse_rows = db.execute_query(
        "SELECT user_id FROM users WHERE role='nurse' AND is_active=1 ORDER BY user_id ASC LIMIT 5",
        fetch=True,
    )
    assert admin_row and doc_row and len(nurse_rows) >= 5, "Need at least 1 admin, 1 doctor, and 5 active nurses"

    admin_id = admin_row[0]["user_id"]
    doc_id = doc_row[0]["user_id"]
    n1, n2, n3, n4, n_unassigned = [r["user_id"] for r in nurse_rows[:5]]

    h_admin = _make_headers(test_app, admin_id)
    h_doc = _make_headers(test_app, doc_id)
    h_n1 = _make_headers(test_app, n1)
    h_n2 = _make_headers(test_app, n2)
    h_n3 = _make_headers(test_app, n3)
    h_n4 = _make_headers(test_app, n4)
    h_unassigned = _make_headers(test_app, n_unassigned)

    # Create a dedicated test patient directly to avoid bed exhaustion
    ward_row = db.execute_query("SELECT ward_id FROM wards LIMIT 1", fetch=True)
    assert ward_row
    ward_id = ward_row[0]["ward_id"]
    code = f"TEST-MN-{int(datetime.now().timestamp())}"
    pid = db.execute_query(
        """
        INSERT INTO patients (patient_code, name, age, gender, diagnosis, ward_id, assigned_doctor, assigned_nurse, status)
        VALUES (%s, 'Multi Nurse Test Patient', 48, 'Male', 'Sepsis Monitoring', %s, %s, %s, 'admitted')
        """,
        (code, ward_id, doc_id, n1),
    )

    created_order_ids = []
    try:
        # 1. Admin assigns 3 nurses [n1, n2, n3] to the patient
        res = client.put(f"/api/v1/patients/{pid}/nurses", json={"nurse_ids": [n1, n2, n3]}, headers=h_admin)
        assert res.status_code == 200, res.get_json()
        data = res.get_json()["data"]
        assert {n["user_id"] for n in data} == {n1, n2, n3}

        # All 3 assigned nurses can access the patient; unassigned nurse gets 403
        for h in (h_n1, h_n2, h_n3):
            r = client.get(f"/api/v1/patients/{pid}", headers=h)
            assert r.status_code == 200
            r_list = client.get("/api/v1/patients?status=admitted&limit=200", headers=h)
            assert any(p["patient_id"] == pid for p in r_list.get_json()["data"])
            r_search = client.get(f"/api/v1/patients/search?q={code}", headers=h)
            assert any(p["patient_id"] == pid for p in r_search.get_json()["data"])
            r_alerts = client.get("/alerts/api/active", headers=h)
            assert r_alerts.status_code == 200

        assert client.get(f"/api/v1/patients/{pid}", headers=h_unassigned).status_code == 403

        # 2. Admin adds 4th nurse without removing existing 3 + duplicate prevention
        res_add = client.post(f"/api/v1/patients/{pid}/nurses", json={"nurse_ids": [n1, n4]}, headers=h_admin)
        assert res_add.status_code == 200
        assert {n["user_id"] for n in res_add.get_json()["data"]} == {n1, n2, n3, n4}
        assert client.get(f"/api/v1/patients/{pid}", headers=h_n4).status_code == 200

        dup_rows = db.execute_query(
            "SELECT COUNT(*) AS cnt FROM patient_nurse_assignments WHERE patient_id=%s AND nurse_id=%s AND assignment_status='active'",
            (pid, n1),
            fetch=True,
        )
        assert dup_rows[0]["cnt"] == 1

        # 3. Eligible nurses endpoint & rejection of unassigned nurse on medication order
        elig_res = client.get(f"/api/v1/medications/patients/{pid}/eligible-nurses", headers=h_doc)
        assert elig_res.status_code == 200
        assert {n["user_id"] for n in elig_res.get_json()["data"]} == {n1, n2, n3, n4}

        start_str = (datetime.now() - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
        bad_order = client.post(
            "/api/v1/medications/orders",
            json={
                "patient_id": pid,
                "medication_name": "Ceftriaxone",
                "dose": "1 g",
                "route": "IV Infusion",
                "frequency": "BID",
                "start_datetime": start_str,
                "assigned_nurse_ids": [n_unassigned],
            },
            headers=h_doc,
        )
        assert bad_order.status_code == 400

        # 4. Doctor creates Med A (n1, n2) and Med B (n3) on same patient
        res_med_a = client.post(
            "/api/v1/medications/orders",
            json={
                "patient_id": pid,
                "medication_name": "Piperacillin-Tazobactam",
                "generic_name": "Piperacillin",
                "dose": "4.5",
                "dosage_unit": "g",
                "route": "IV Infusion",
                "frequency": "Q8H",
                "administration_schedule": "08:00, 16:00, 00:00",
                "start_datetime": start_str,
                "assigned_nurse_ids": [n1, n2],
            },
            headers=h_doc,
        )
        assert res_med_a.status_code == 201, res_med_a.get_json()
        med_a_id = res_med_a.get_json()["data"]["order_id"]
        created_order_ids.append(med_a_id)

        res_med_b = client.post(
            "/api/v1/medications/orders",
            json={
                "patient_id": pid,
                "medication_name": "Paracetamol",
                "dose": "650 mg",
                "route": "Oral (PO)",
                "frequency": "PRN",
                "is_prn": True,
                "prn_indication": "Fever > 38.5 C",
                "start_datetime": start_str,
                "assigned_nurse_ids": [n3],
            },
            headers=h_doc,
        )
        assert res_med_b.status_code == 201, res_med_b.get_json()
        med_b_id = res_med_b.get_json()["data"]["order_id"]
        created_order_ids.append(med_b_id)

        # Nurse 1 & 2 see Med A, do NOT see Med B
        n1_orders = {o["order_id"] for o in client.get("/api/v1/medications/nurse/orders?active_only=false", headers=h_n1).get_json()["data"]}
        n2_orders = {o["order_id"] for o in client.get("/api/v1/medications/nurse/orders?active_only=false", headers=h_n2).get_json()["data"]}
        n3_orders = {o["order_id"] for o in client.get("/api/v1/medications/nurse/orders?active_only=false", headers=h_n3).get_json()["data"]}
        assert med_a_id in n1_orders and med_b_id not in n1_orders
        assert med_a_id in n2_orders and med_b_id not in n2_orders
        assert med_b_id in n3_orders and med_a_id not in n3_orders

        # Nurse 3 cannot view or administer Med A; Nurse 2 CAN administer Med A
        assert client.get(f"/api/v1/medications/orders/{med_a_id}", headers=h_n3).status_code == 403
        mar_denied = client.post(
            f"/api/v1/medications/orders/{med_a_id}/administer",
            json={"status": "given", "actual_dose": "4.5 g"},
            headers=h_n3,
        )
        assert mar_denied.status_code == 403

        mar_ok = client.post(
            f"/api/v1/medications/orders/{med_a_id}/administer",
            json={"status": "given", "actual_dose": "4.5 g", "reason_or_notes": "Infused cleanly"},
            headers=h_n2,
        )
        assert mar_ok.status_code == 201, mar_ok.get_json()

        # 5. Admin removes Nurse 1 (who has active Med A) -> requires confirmation first
        del_warn = client.delete(f"/api/v1/patients/{pid}/nurses/{n1}", headers=h_admin)
        assert del_warn.status_code == 409
        assert del_warn.get_json()["requires_confirmation"] is True
        assert del_warn.get_json()["active_med_count"] >= 1

        del_ok = client.delete(f"/api/v1/patients/{pid}/nurses/{n1}?confirm=true", headers=h_admin)
        assert del_ok.status_code == 200
        assert client.get(f"/api/v1/patients/{pid}", headers=h_n1).status_code == 403
        n1_orders_after = {o["order_id"] for o in client.get("/api/v1/medications/nurse/orders?active_only=false", headers=h_n1).get_json()["data"]}
        assert med_a_id not in n1_orders_after

        # 6. Doctor modifies Med A to assign Nurse 3 -> Nurse 3 now sees Med A
        mod_res = client.put(
            f"/api/v1/medications/orders/{med_a_id}",
            json={"assigned_nurse_ids": [n2, n3]},
            headers=h_doc,
        )
        assert mod_res.status_code == 200
        n3_orders_after = {o["order_id"] for o in client.get("/api/v1/medications/nurse/orders?active_only=false", headers=h_n3).get_json()["data"]}
        assert med_a_id in n3_orders_after

        # 7. Discontinued order preserves MAR history and shows as discontinued
        disc_res = client.post(
            f"/api/v1/medications/orders/{med_a_id}/discontinue",
            json={"reason": "Course completed"},
            headers=h_doc,
        )
        assert disc_res.status_code == 200
        n2_all = client.get("/api/v1/medications/nurse/orders?active_only=false", headers=h_n2).get_json()["data"]
        med_a_rec = next((o for o in n2_all if o["order_id"] == med_a_id), None)
        assert med_a_rec is not None and med_a_rec["status"] == "discontinued"
        mar_rows = db.execute_query(
            "SELECT COUNT(*) AS cnt FROM medication_administrations WHERE order_id=%s",
            (med_a_id,),
            fetch=True,
        )
        assert mar_rows[0]["cnt"] >= 1

        # Verify audit logs & notifications were recorded
        audit_rows = db.execute_query(
            "SELECT COUNT(*) AS cnt FROM audit_logs WHERE entity_type IN ('patient_nurse_assignment', 'patient_nurse_assignments', 'medication_order')",
            fetch=True,
        )
        assert audit_rows[0]["cnt"] >= 1
        notif_rows = db.execute_query(
            "SELECT COUNT(*) AS cnt FROM notifications WHERE patient_id=%s",
            (pid,),
            fetch=True,
        )
        assert notif_rows[0]["cnt"] >= 1
    finally:
        for oid in created_order_ids:
            db.execute_query("DELETE FROM medication_administrations WHERE order_id=%s", (oid,))
            db.execute_query("DELETE FROM medication_nurse_assignments WHERE order_id=%s", (oid,))
            db.execute_query("DELETE FROM medication_orders WHERE order_id=%s", (oid,))
        db.execute_query("DELETE FROM notifications WHERE patient_id=%s", (pid,))
        db.execute_query("DELETE FROM patient_nurse_assignments WHERE patient_id=%s", (pid,))
        db.execute_query("DELETE FROM patients WHERE patient_id=%s", (pid,))
