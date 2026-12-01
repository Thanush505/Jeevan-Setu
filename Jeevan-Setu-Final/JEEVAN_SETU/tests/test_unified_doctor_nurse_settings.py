"""
Tests for Unified Doctor & Nurse Settings UI/UX, Nurse profile & preference persistence,
and session revocation (/api/v1/auth/revoke-sessions).
"""

from pathlib import Path
import pytest

from app import create_app
from database.db import db
from models.user_model import User
from services.auth_service import AuthService


FRONTEND_ROOT = Path(__file__).resolve().parents[2] / "Jeevan_setu_frontend"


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


def test_doctor_and_nurse_settings_share_unified_ui_and_assets():
    doc_html = (FRONTEND_ROOT / "Doctor" / "Doctor_settings_jeevan" / "Doctor_settings_jeevan.html").read_text(encoding="utf-8")
    nurse_html = (FRONTEND_ROOT / "Nurse" / "Nurse_settings" / "Nurse_settings.html").read_text(encoding="utf-8")
    css = (FRONTEND_ROOT / "static" / "css" / "unified_settings.css").read_text(encoding="utf-8")
    js = (FRONTEND_ROOT / "static" / "js" / "unified_settings.js").read_text(encoding="utf-8")

    for html in (doc_html, nurse_html):
        for token in (
            "unified_settings.css",
            "unified_settings.js",
            'data-settings-tab="profile"',
            'data-settings-tab="security"',
            'data-settings-tab="app"',
            'data-settings-tab="clinical"',
            'data-settings-tab="notifications"',
            'id="btn-save-settings"',
            'id="btn-cancel-settings"',
            'id="btn-reset-preferences"',
            'id="btn-revoke-sessions"',
            'id="change-password-form"',
            'id="password-strength-label"',
        ):
            assert token in html, f"Missing unified token {token}"

    # Nurse-specific fields present only on Nurse Settings
    assert 'id="ward-assignment"' in nurse_html
    assert 'id="nurse-shift"' in nurse_html
    assert 'id="ward-assignment"' not in doc_html

    # Shared Light & Dark theme support
    assert "html.light" in css
    assert "/api/v1/auth/revoke-sessions" in js


def test_nurse_profile_preferences_and_revoke_sessions(settings_app):
    uid = User.create(
        username="__test_nurse_unified_settings__",
        password="NurseSettingsPass#2026!",
        full_name="Nurse Initial Probe",
        email="nurse.unified.probe@jeevansetu.test",
        role="nurse",
        department="ICU",
        specialization="Critical Care Nursing",
        contact_number="+91 90000 22222",
    )
    user_obj = User.get_by_id(uid)
    client = settings_app.test_client()
    with settings_app.app_context():
        tok = AuthService.generate_access_token(user_obj)["access_token"]
    hdrs = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}

    try:
        # 1. Nurse profile update including ward_assignment & shift
        r_prof = client.put(
            "/api/v1/auth/profile",
            headers=hdrs,
            json={
                "full_name": "Sr. Nurse Updated Probe",
                "specialization": "Cardiac ICU Nursing",
                "qualification": "M.Sc. Critical Care Nursing",
                "email": "nurse.unified.updated@jeevansetu.test",
                "phone_number": "+91 9876543210",
                "ward_assignment": "ICU-A",
                "shift": "Night",
            },
        )
        assert r_prof.status_code == 200, r_prof.get_json()
        pdata = r_prof.get_json()["data"]
        assert pdata["full_name"] == "Sr. Nurse Updated Probe"
        assert pdata["nurse_details"]["ward_assignment"] == "ICU-A"
        assert pdata["nurse_details"]["shift"] == "Night"

        # 2. Nurse preferences persistence
        r_pref = client.put(
            "/api/v1/auth/preferences",
            headers=hdrs,
            json={
                "theme": "dark",
                "sound_alerts": False,
                "critical_patient_alerts": True,
                "ews_alerts": True,
                "task_notifications": False,
                "default_ward_view": "HDU - Step-Down Unit",
                "patient_list_density": "Detailed (Clinical Cards)",
                "auto_refresh": True,
            },
        )
        assert r_pref.status_code == 200
        pr = r_pref.get_json()["data"]
        assert pr["theme"] == "dark"
        assert pr["sound_alerts"] is False
        assert pr["task_notifications"] is False
        assert pr["default_ward_view"] == "HDU - Step-Down Unit"

        # 3. GET /api/v1/auth/me reflects both saved profile and saved preferences
        r_me = client.get("/api/v1/auth/me", headers=hdrs)
        assert r_me.status_code == 200
        me = r_me.get_json()["data"]
        assert me["full_name"] == "Sr. Nurse Updated Probe"
        assert me["nurse_details"]["ward_assignment"] == "ICU-A"
        assert me["preferences"]["theme"] == "dark"

        # 4. Revoke sessions invalidates current token
        r_rev = client.post("/api/v1/auth/revoke-sessions", headers=hdrs)
        assert r_rev.status_code == 200
        assert client.get("/api/v1/auth/me", headers=hdrs).status_code == 401
    finally:
        db.execute_query("DELETE FROM user_preferences WHERE user_id = %s", (uid,))
        db.execute_query("DELETE FROM audit_logs WHERE user_id = %s", (uid,))
        db.execute_query("DELETE FROM token_blacklist WHERE user_id = %s", (uid,))
        db.execute_query("DELETE FROM nurses WHERE user_id = %s", (uid,))
        db.execute_query("DELETE FROM users WHERE user_id = %s", (uid,))
