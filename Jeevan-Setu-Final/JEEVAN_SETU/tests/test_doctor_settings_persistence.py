"""
Tests A-L for Doctor Settings save, database persistence, authorization, and live UI reflection.
"""

from pathlib import Path
from unittest.mock import patch

import pytest

from app import create_app
from database.db import db
from models.user_model import User
from services.auth_service import AuthService


FRONTEND_SETTINGS_HTML = (
    Path(__file__).resolve().parents[2]
    / "Jeevan_setu_frontend"
    / "Doctor"
    / "Doctor_settings_jeevan"
    / "Doctor_settings_jeevan.html"
)


@pytest.fixture
def settings_app():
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


@pytest.fixture
def temp_doctor():
    uid = User.create(
        username="__test_doc_settings__",
        password="DocSettingsPass#2026!",
        full_name="Dr. Initial Name",
        email="doc.settings.probe@jeevansetu.test",
        role="doctor",
        department="Critical Care",
        specialization="Intensivist",
        contact_number="+91 90000 11111",
    )
    user_obj = User.get_by_id(uid)
    doc_rows = db.execute_query("SELECT doctor_id FROM doctors WHERE user_id = %s", (uid,), fetch=True)
    doctor_id = doc_rows[0]["doctor_id"]
    yield {"user_id": uid, "doctor_id": doctor_id, "user": user_obj}
    db.execute_query("DELETE FROM user_preferences WHERE user_id = %s", (uid,))
    db.execute_query("DELETE FROM audit_logs WHERE user_id = %s", (uid,))
    db.execute_query("DELETE FROM token_blacklist WHERE user_id = %s", (uid,))
    db.execute_query("DELETE FROM doctors WHERE user_id = %s", (uid,))
    db.execute_query("DELETE FROM users WHERE user_id = %s", (uid,))


def _auth_headers(app, user_obj):
    with app.app_context():
        tok = AuthService.generate_access_token(user_obj)["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_a_b_c_d_e_g_doctor_profile_fields_persist_in_db_and_me_endpoint(settings_app, temp_doctor):
    client = settings_app.test_client()
    hdrs = _auth_headers(settings_app, temp_doctor["user"])
    uid = temp_doctor["user_id"]

    # Test A: Full Name
    r_name = client.put(
        "/api/v1/auth/profile",
        json={"full_name": "Dr. Updated Name"},
        headers=hdrs,
    )
    assert r_name.status_code == 200
    assert r_name.get_json()["data"]["full_name"] == "Dr. Updated Name"

    # Test B: Specialty
    r_spec = client.put(
        "/api/v1/auth/profile",
        json={"full_name": "Dr. Updated Name", "specialization": "Neurocritical Care"},
        headers=hdrs,
    )
    assert r_spec.status_code == 200
    assert r_spec.get_json()["data"]["specialization"] == "Neurocritical Care"

    # Test C: Email validation + uniqueness + persistence
    r_bad_email = client.put(
        "/api/v1/auth/profile",
        json={"full_name": "Dr. Updated Name", "email": "not-an-email"},
        headers=hdrs,
    )
    assert r_bad_email.status_code == 422

    r_dup_email = client.put(
        "/api/v1/auth/profile",
        json={"full_name": "Dr. Updated Name", "email": "dr.mehta@jeevansetu.com"},
        headers=hdrs,
    )
    assert r_dup_email.status_code == 409

    # Test D: Phone validation
    r_bad_phone = client.put(
        "/api/v1/auth/profile",
        json={"full_name": "Dr. Updated Name", "phone_number": "abc"},
        headers=hdrs,
    )
    assert r_bad_phone.status_code == 422

    # Test E: Multiple fields saved together without overwriting one another
    r_multi = client.put(
        "/api/v1/auth/profile",
        json={
            "full_name": "Dr. Final Verified",
            "specialization": "Cardiac ICU",
            "email": "doc.final.probe@jeevansetu.test",
            "phone_number": "+91 98888 77777",
        },
        headers=hdrs,
    )
    assert r_multi.status_code == 200
    multi_data = r_multi.get_json()["data"]
    assert multi_data["full_name"] == "Dr. Final Verified"
    assert multi_data["specialization"] == "Cardiac ICU"
    assert multi_data["email"] == "doc.final.probe@jeevansetu.test"
    assert multi_data["phone_number"] == "+91 98888 77777"
    assert "password_hash" not in str(multi_data)

    # Verify authoritative MySQL persistence in both users and doctors tables
    u_row = db.execute_query("SELECT full_name, email, contact_number FROM users WHERE user_id = %s", (uid,), fetch=True)[0]
    d_row = db.execute_query("SELECT full_name, email, specialization FROM doctors WHERE user_id = %s", (uid,), fetch=True)[0]
    assert u_row["full_name"] == "Dr. Final Verified"
    assert u_row["email"] == "doc.final.probe@jeevansetu.test"
    assert u_row["contact_number"] == "+91 98888 77777"
    assert d_row["full_name"] == "Dr. Final Verified"
    assert d_row["email"] == "doc.final.probe@jeevansetu.test"
    assert d_row["specialization"] == "Cardiac ICU"

    # Test G: Fresh GET /api/v1/auth/me reflects DB values after reload
    r_me = client.get("/api/v1/auth/me", headers=hdrs)
    assert r_me.status_code == 200
    me_data = r_me.get_json()["data"]
    assert me_data["full_name"] == "Dr. Final Verified"
    assert me_data["specialization"] == "Cardiac ICU"
    assert me_data["doctor_details"]["specialization"] == "Cardiac ICU"
    assert me_data["email"] == "doc.final.probe@jeevansetu.test"
    assert me_data["phone_number"] == "+91 98888 77777"


def test_h_i_j_authentication_authorization_and_backend_failure(settings_app, temp_doctor):
    client = settings_app.test_client()
    hdrs = _auth_headers(settings_app, temp_doctor["user"])
    uid = temp_doctor["user_id"]

    # Test H: Unauthenticated requests rejected (401)
    assert client.put("/api/v1/auth/profile", json={"full_name": "Hacker"}).status_code == 401
    assert client.put("/api/v1/auth/preferences", json={"theme": "dark"}).status_code == 401

    # Test I: Cross-doctor modification rejected (403)
    r_cross_user = client.put(
        "/api/v1/auth/profile",
        json={"user_id": 2, "full_name": "Tampered"},
        headers=hdrs,
    )
    assert r_cross_user.status_code == 403

    r_cross_doc = client.put(
        "/api/v1/auth/profile",
        json={"doctor_id": 1, "full_name": "Tampered"},
        headers=hdrs,
    )
    assert r_cross_doc.status_code == 403

    # Test J: Simulated DB failure returns 500 without false success or overwriting existing DB values
    with patch("routes.auth_api_routes.db.transaction", side_effect=RuntimeError("Simulated DB outage")):
        r_fail = client.put(
            "/api/v1/auth/profile",
            json={"full_name": "Should Not Persist"},
            headers=hdrs,
        )
        assert r_fail.status_code == 500
        assert r_fail.get_json()["success"] is False

    u_row = db.execute_query("SELECT full_name FROM users WHERE user_id = %s", (uid,), fetch=True)[0]
    assert u_row["full_name"] == "Dr. Initial Name"


def test_l_app_and_clinical_preferences_persist_without_clobbering(settings_app, temp_doctor):
    client = settings_app.test_client()
    hdrs = _auth_headers(settings_app, temp_doctor["user"])

    r1 = client.put(
        "/api/v1/auth/preferences",
        json={
            "sound_alerts": False,
            "ews_alerts": True,
            "theme": "dark",
            "default_ward_view": "Cardiology Wing",
            "patient_list_density": "Comfortable (Rounding)",
            "auto_refresh": False,
        },
        headers=hdrs,
    )
    assert r1.status_code == 200
    d1 = r1.get_json()["data"]
    assert d1["sound_alerts"] is False
    assert d1["theme"] == "dark"
    assert d1["default_ward_view"] == "Cardiology Wing"
    assert d1["patient_list_density"] == "Comfortable (Rounding)"
    assert d1["auto_refresh"] is False

    # Partial update preserves previously saved settings
    r2 = client.put("/api/v1/auth/preferences", json={"theme": "light"}, headers=hdrs)
    assert r2.status_code == 200
    d2 = r2.get_json()["data"]
    assert d2["theme"] == "light"
    assert d2["sound_alerts"] is False
    assert d2["default_ward_view"] == "Cardiology Wing"
    assert d2["auto_refresh"] is False

    # GET /api/v1/auth/me returns persisted preferences
    r_me = client.get("/api/v1/auth/me", headers=hdrs)
    assert r_me.status_code == 200
    prefs = r_me.get_json()["data"]["preferences"]
    assert prefs["default_ward_view"] == "Cardiology Wing"
    assert prefs["patient_list_density"] == "Comfortable (Rounding)"
    assert prefs["auto_refresh"] is False


def test_f_k_doctor_settings_frontend_wiring_cancel_and_duplicate_guard():
    html = FRONTEND_SETTINGS_HTML.read_text(encoding="utf-8")
    # No hardcoded Dr. Arjun Mehta placeholder values
    assert "Dr. Arjun Mehta" not in html
    assert "arjun.mehta@jeevansetu.org" not in html

    # Proper IDs & API wiring
    for token in (
        'id="btn-save-settings"',
        'id="btn-cancel-settings"',
        'id="full-name"',
        'id="specialization"',
        'id="email"',
        'id="phone-number"',
        "/api/v1/auth/me",
        "/api/v1/auth/profile",
        "/api/v1/auth/preferences",
        "/api/v1/auth/change-password",
        "JeevanSetuPortalHeader.persistCanonicalUser",
        "JeevanSetuPortalHeader.applyPortalProfileToDOM",
        "if (isSaving) return;",
        "function handleCancel()",
        "applySnapshotToUI(lastSavedSnapshot);",
    ):
        assert token in html, f"Missing expected frontend wiring token: {token}"
