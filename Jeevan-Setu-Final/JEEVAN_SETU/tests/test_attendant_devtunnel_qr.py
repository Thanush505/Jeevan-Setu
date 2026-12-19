"""
Tests for Attendee/Attendant QR Code URL generation and VS Code Dev Tunnel support.
"""

import base64
from io import BytesIO
from unittest.mock import patch

import pytest

from app import create_app
from config import Config, normalize_base_url, parse_cors_origins
from models.qr_token_model import PatientQRToken
from routes.attendant_routes import get_base_url


DEV_TUNNEL_BASE = "https://p4bbm247-5000.inc1.devtunnels.ms"


@pytest.fixture
def devtunnel_app():
    app = create_app()
    app.config["TESTING"] = True
    app.config["ATTENDEE_PORTAL_BASE_URL"] = DEV_TUNNEL_BASE
    app.config["CORS_ALLOWED_ORIGINS"] = parse_cors_origins(
        is_production=False,
        port=5000,
        external_base_url=DEV_TUNNEL_BASE,
        attendee_portal_base_url=DEV_TUNNEL_BASE,
    )
    return app


def test_configured_env_uses_dev_tunnel_base_url():
    assert normalize_base_url(f"{DEV_TUNNEL_BASE}/") == DEV_TUNNEL_BASE
    assert Config.ATTENDEE_PORTAL_BASE_URL == DEV_TUNNEL_BASE
    assert DEV_TUNNEL_BASE in Config.CORS_ALLOWED_ORIGINS


def test_qr_url_uses_dev_tunnel_even_when_admin_calls_from_localhost(devtunnel_app):
    raw_token = "JS-QR-P1-abcdef1234567890abcdef1234567890abcdef1234567890"
    with devtunnel_app.test_request_context(
        "/api/v1/attendant/qr/generate",
        method="POST",
        base_url="http://127.0.0.1:5000",
    ):
        assert get_base_url() == DEV_TUNNEL_BASE
        access_url = PatientQRToken.build_access_url(raw_token)
        assert access_url == f"{DEV_TUNNEL_BASE}/qr/{raw_token}"
        assert "localhost" not in access_url
        assert "127.0.0.1" not in access_url

        normalized = PatientQRToken.normalize_qr_url(
            f"http://172.20.10.4:5000/qr/{raw_token}"
        )
        assert normalized == f"{DEV_TUNNEL_BASE}/qr/{raw_token}"


def test_qr_png_image_generated_for_dev_tunnel_url():
    raw_token = "JS-QR-P2-11223344556677889900aabbccddeeff1122334455667788"
    url = f"{DEV_TUNNEL_BASE}/qr/{raw_token}"
    data_url = PatientQRToken.generate_qr_image_data_url(url)
    assert data_url.startswith("data:image/png;base64,")
    png_bytes = base64.b64decode(data_url.split(",", 1)[1])
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(png_bytes) > 200


def test_base_url_switching_between_devtunnel_proxy_and_lan(devtunnel_app, monkeypatch):
    monkeypatch.delenv("ATTENDEE_PORTAL_BASE_URL", raising=False)
    devtunnel_app.config["ATTENDEE_PORTAL_BASE_URL"] = ""

    # 1. Explicit Dev Tunnel Host header upgrades to https even without env override
    with patch.object(Config, "ATTENDEE_PORTAL_BASE_URL", ""):
        with devtunnel_app.test_request_context(
            "/api/v1/attendant/qr/generate",
            headers={"Host": "p4bbm247-5000.inc1.devtunnels.ms"},
        ):
            assert PatientQRToken.get_effective_base_url() == DEV_TUNNEL_BASE

        # 2. Production domain behind HTTPS reverse proxy
        with devtunnel_app.test_request_context(
            "/api/v1/attendant/qr/generate",
            headers={
                "Host": "portal.jeevansetu.hospital",
                "X-Forwarded-Proto": "https",
            },
        ):
            assert (
                PatientQRToken.get_effective_base_url()
                == "https://portal.jeevansetu.hospital"
            )

        # 3. Localhost admin request without ATTENDEE_PORTAL_BASE_URL falls back to EXTERNAL_BASE_URL/LAN
        with devtunnel_app.test_request_context(
            "/api/v1/attendant/qr/generate",
            base_url="http://127.0.0.1:5000",
        ):
            effective = PatientQRToken.get_effective_base_url()
            assert "127.0.0.1" not in effective
            assert "localhost" not in effective


def test_qr_redirect_and_attendant_portal_work_with_devtunnel_headers(devtunnel_app):
    raw_token = "JS-QR-P1-testtoken123456"
    mock_validation = {
        "valid": True,
        "patient_id": 1,
        "patient_code": "UHID-2026-00001",
        "patient_name": "Rajesh Kumar",
        "token_data": {"token_hash": "hash123"},
    }
    client = devtunnel_app.test_client()

    with patch.object(PatientQRToken, "validate_token", return_value=mock_validation):
        resp = client.get(
            f"/qr/{raw_token}",
            headers={
                "Host": "p4bbm247-5000.inc1.devtunnels.ms",
                "X-Forwarded-Proto": "https",
            },
        )
        assert resp.status_code == 200
        body = resp.get_data(as_text=True)
        assert "/api/v1/attendant/qr-access/verify" in body
        assert "http://localhost" not in body
        assert "http://127.0.0.1" not in body

    portal_resp = client.get(
        "/Attendant/attendant_access.html",
        headers={
            "Host": "p4bbm247-5000.inc1.devtunnels.ms",
            "X-Forwarded-Proto": "https",
        },
    )
    assert portal_resp.status_code == 200


def test_devtunnel_origin_allowed_by_cors_and_csrf_while_untrusted_rejected(devtunnel_app):
    client = devtunnel_app.test_client()

    # Trusted Dev Tunnel Origin receives CORS header and passes CSRF check
    ok_resp = client.post(
        "/api/v1/attendant/validate-token",
        json={"token": ""},
        headers={
            "Host": "p4bbm247-5000.inc1.devtunnels.ms",
            "X-Forwarded-Proto": "https",
            "Origin": DEV_TUNNEL_BASE,
        },
    )
    assert ok_resp.status_code == 400  # Reached endpoint validation (not 403 CSRF)
    assert ok_resp.headers.get("Access-Control-Allow-Origin") == DEV_TUNNEL_BASE

    # Untrusted Origin is NOT reflected in CORS and is blocked by CSRF when cookie is present
    client.set_cookie(
        "jeevan_setu_token",
        "dummy-cookie",
        domain="p4bbm247-5000.inc1.devtunnels.ms",
    )
    bad_resp = client.post(
        "/api/v1/attendant/validate-token",
        json={"token": "abc"},
        headers={
            "Host": "p4bbm247-5000.inc1.devtunnels.ms",
            "X-Forwarded-Proto": "https",
            "Origin": "https://evil.example",
        },
    )
    assert bad_resp.status_code == 403
    assert bad_resp.headers.get("Access-Control-Allow-Origin") is None


def test_end_to_end_qr_scan_name_submit_redirect_and_patient_details(devtunnel_app):
    from database.db import db
    from models.patient_model import Patient

    client = devtunnel_app.test_client()
    dt_headers = {
        "Host": "p4bbm247-5000.inc1.devtunnels.ms",
        "X-Forwarded-Proto": "https",
        "Origin": DEV_TUNNEL_BASE,
    }

    # Fetch an existing admitted patient from DB for real E2E QR token verification
    admitted = db.execute_query(
        "SELECT patient_id, name FROM patients WHERE status = 'admitted' ORDER BY patient_id ASC LIMIT 1",
        fetch="one",
    )
    assert admitted is not None
    pid = admitted["patient_id"]

    # Generate/get active QR token for this patient
    qr_info = PatientQRToken.generate_token(pid, base_url=DEV_TUNNEL_BASE)
    raw_token = qr_info.get("raw_token")
    if not raw_token:
        # Force fresh token if existing active row didn't return raw_token
        qr_info = PatientQRToken.generate_token(pid, base_url=DEV_TUNNEL_BASE, force=True)
        raw_token = qr_info["raw_token"]
    assert qr_info["access_url"] == f"{DEV_TUNNEL_BASE}/qr/{raw_token}"

    # 1. Scan QR -> Attendant Name Entry screen renders valid JS (no Python 'and' syntax bug)
    scan_resp = client.get(f"/qr/{raw_token}", headers=dt_headers)
    assert scan_resp.status_code == 200
    html = scan_resp.get_data(as_text=True)
    assert "if res.ok and" not in html
    assert "if (res.ok && data.success && data.access_granted) {" in html

    # 2. Submit Attendant Name -> Access granted + redirect_url to mobile patient update page
    verify_resp = client.post(
        "/api/v1/attendant/qr-access/verify",
        json={"token": raw_token, "attendant_name": "Rahul Kumar"},
        headers=dt_headers,
    )
    assert verify_resp.status_code == 200
    v_json = verify_resp.get_json()
    assert v_json["success"] is True
    assert v_json["access_granted"] is True
    assert v_json["patient_id"] == pid
    assert v_json["redirect_url"] == f"/Attendant/patient_update_mobile_view_replica/patient_update_mobile_view_replica.html?patient_id={pid}"
    access_token = v_json["access_token"]

    # 3. Redirect destination loads 200 on Dev Tunnel
    mobile_resp = client.get(v_json["redirect_url"], headers=dt_headers)
    assert mobile_resp.status_code == 200

    # 4 & 5. Mobile page loads the exact patient details for the scanned QR
    pt_resp = client.get(
        f"/api/v1/attendant/patient?patient_id={pid}",
        headers={**dt_headers, "Authorization": f"Bearer {access_token}"},
    )
    assert pt_resp.status_code == 200
    pt_data = pt_resp.get_json()["data"]
    assert pt_data["patient_id"] == pid
    assert pt_data["name"] == admitted["name"]

    # 7. Invalid QR rejected
    bad_scan = client.get("/qr/JS-QR-INVALID-TOKEN-000", headers=dt_headers)
    assert bad_scan.status_code in (403, 404)
    assert client.get(f"/api/v1/attendant/patient?patient_id={pid}").status_code == 401


def test_attendant_mobile_html_has_no_windo_typo_and_resilient_fetch(devtunnel_app):
    client = devtunnel_app.test_client()
    resp = client.get(
        "/Attendant/patient_update_mobile_view_replica/patient_update_mobile_view_replica.html",
        headers={
            "Host": "p4bbm247-5000.inc1.devtunnels.ms",
            "X-Forwarded-Proto": "https",
        },
    )
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)

    # Fatal typo removed; guarded AutoRefreshManager indicator call present
    assert "windoAuthManager" not in body
    assert "window.AutoRefreshManager.attachIndicator('#attendant-sync-indicator-wrap')" in body

    # Same-origin relative API URL (no hardcoded localhost/127.0.0.1 API calls)
    assert "'/api/v1/attendant/patient'" in body
    assert "http://localhost" not in body
    assert "http://127.0.0.1" not in body
    assert "credentials: 'same-origin'" in body

    # Non-destructive timeout/network/server error banner + Retry control
    assert "attendant-load-error-banner" in body
    assert "window.retryAttendantLoad" in body


def test_attendant_patient_api_edge_cases_and_db_failure(devtunnel_app):
    from database.db import db
    from models.patient_model import Patient

    client = devtunnel_app.test_client()
    dt_headers = {
        "Host": "p4bbm247-5000.inc1.devtunnels.ms",
        "X-Forwarded-Proto": "https",
        "Origin": DEV_TUNNEL_BASE,
    }

    admitted = db.execute_query(
        "SELECT patient_id, name FROM patients WHERE status = 'admitted' ORDER BY patient_id ASC LIMIT 1",
        fetch="one",
    )
    assert admitted is not None
    pid = admitted["patient_id"]

    qr_info = PatientQRToken.generate_token(pid, base_url=DEV_TUNNEL_BASE)
    raw_token = qr_info.get("raw_token")
    if not raw_token:
        qr_info = PatientQRToken.generate_token(pid, base_url=DEV_TUNNEL_BASE, force=True)
        raw_token = qr_info["raw_token"]

    v_resp = client.post(
        "/api/v1/attendant/qr-access/verify",
        json={"token": raw_token, "attendant_name": "Test Attendant"},
        headers=dt_headers,
    )
    assert v_resp.status_code == 200
    token = v_resp.get_json()["access_token"]

    # 1. Invalid Bearer token -> 401
    bad_tok = client.get(
        f"/api/v1/attendant/patient?patient_id={pid}",
        headers={**dt_headers, "Authorization": "Bearer invalid.jwt.token"},
    )
    assert bad_tok.status_code == 401

    # 2. Valid token + cookie (simulating Mobile Safari without Authorization header) -> 200 with full fields
    client.set_cookie("jeevan_setu_token", token, domain="p4bbm247-5000.inc1.devtunnels.ms")
    ok_resp = client.get(f"/api/v1/attendant/patient?patient_id={pid}", headers=dt_headers)
    assert ok_resp.status_code == 200
    data = ok_resp.get_json()["data"]
    for key in ("patient_id", "name", "age", "gender", "admission_date", "ward_type", "bed_number", "total_score", "latest_vitals"):
        assert key in data

    # 3. Cross-patient tampering -> 403
    tamper = client.get(f"/api/v1/attendant/patient?patient_id={pid + 9999}", headers=dt_headers)
    assert tamper.status_code == 403

    # 4. Non-existent patient -> 404
    with patch.object(Patient, "get_by_id", return_value=None):
        nf = client.get(f"/api/v1/attendant/patient?patient_id={pid}", headers=dt_headers)
        assert nf.status_code == 404

    # 5. Simulated MySQL outage -> graceful JSON 503
    with patch.object(Patient, "get_by_id", side_effect=RuntimeError("DB down")):
        err = client.get(f"/api/v1/attendant/patient?patient_id={pid}", headers=dt_headers)
        assert err.status_code == 503
        err_json = err.get_json()
        assert err_json["success"] is False
        assert "Unable to retrieve patient data" in err_json["error"]
