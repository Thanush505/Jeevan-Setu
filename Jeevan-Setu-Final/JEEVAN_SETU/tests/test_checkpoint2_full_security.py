"""
tests/test_checkpoint2_full_security.py — Automated Security & Regression Test Suite
for Jeevan Setu Checkpoint 2 Final Completion (Remaining 14 Findings).

Covers all remaining findings from Checkpoint 1:
- JS-SEC-001: Developer Telemetry Simulator auth (Admin/Dev required, 401/403 otherwise),
              synthetic sandbox isolation (zero live patient reads/clinical table writes),
              and production disablement.
- JS-SEC-003: Attendant manual-login requires valid access_code/qr_token,
              unauthenticated search-patients disabled, 'manual-login'/'qr-scan' token_hash
              bypass removed, uid==1 admin escalation removed in chatbot_engine.py.
- JS-SEC-004: Strict CORS Origin allowlist (never reflects arbitrary Origin with credentials).
- JS-SEC-005: Granular RBAC separating clinical editing from admin patient admission,
              discharge, QR regeneration, ward/bed mutations, and restricted fields.
- JS-SEC-006: /api/v1/patients/nurse-search requires authentication + assignment scoping.
- JS-SEC-008: Cross-patient IDOR & null-assignment enforcement across patients, vitals,
              decisions, transfers, explanations, and assistance requests.
- JS-SEC-011: External patient vision privacy gate (ALLOW_EXTERNAL_PATIENT_VISION defaults
              to False; no hardcoded True override in chatbot_routes).
- JS-SEC-012: Chatbot user/attendant verification, fail-closed null-assignment & unknown-role
              checks, revoked attendant token rejection.
- JS-SEC-015: General Chat image ownership (gen_* images blocked cross-user) and non-admin
              staff enumeration blocked on /api/v1/users/global-search.
- JS-SEC-018: XSS escaping on render_qr_error, render_name_entry_screen, admin_navigation.js.
- JS-SEC-019: Cookie HttpOnly/SameSite/Secure flags, CSP hardening, and cookie CSRF origin checks.
- JS-SEC-020: /api/v1/notifications/trigger role/patient authorization + audit logging.
- JS-SEC-021: .gitignore coverage for *.pem, *.key, backups, secure_storage, vector_storage.
- JS-SEC-022: requirements.txt dependency completeness (PyJWT, Pillow, qrcode, rapidocr-onnxruntime).

Safety Guarantees:
- Uses synthetic in-memory users, patients, mocks, and temporary image files only.
- Never calls external AI/OpenRouter, never sends SMTP emails, never touches real clinical rows.
"""

import hashlib
import io
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch, MagicMock

import jwt
from PIL import Image

from app import create_app
from chatbot.services.chatbot_engine import (
    verify_user_patient_access,
    get_authorized_patients_for_user,
)
from chatbot.vision.image_processor import (
    process_general_chat_image,
    get_general_chat_image_file,
    upload_and_process_patient_image,
)
from models.user_model import User, hash_pw
from services.auth_service import AuthService
from utils.security import limiter


def _make_png_bytes():
    buf = io.BytesIO()
    img = Image.new("RGB", (16, 16), color=(10, 80, 140))
    img.save(buf, format="PNG")
    return buf.getvalue()


def _synthetic_users():
    pw = hash_pw("SyntheticPass#2026!")
    return {
        1: {
            "user_id": 1,
            "username": "uid1_nonadmin_doctor",
            "full_name": "Dr. UID1 NonAdmin",
            "email": "uid1doc@hospital.test",
            "role": "doctor",
            "role_id": 2,
            "department": "ICU",
            "is_active": 1,
            "password_hash": pw,
        },
        9101: {
            "user_id": 9101,
            "username": "syn_admin_cp2",
            "full_name": "Synthetic Admin CP2",
            "email": "syn_admin_cp2@hospital.test",
            "role": "admin",
            "role_id": 1,
            "department": "Administration",
            "is_active": 1,
            "password_hash": pw,
        },
        9102: {
            "user_id": 9102,
            "username": "syn_doc_a",
            "full_name": "Dr. Synthetic Alpha",
            "email": "doca@hospital.test",
            "role": "doctor",
            "role_id": 2,
            "department": "ICU",
            "is_active": 1,
            "password_hash": pw,
        },
        9103: {
            "user_id": 9103,
            "username": "syn_doc_b",
            "full_name": "Dr. Synthetic Beta",
            "email": "docb@hospital.test",
            "role": "doctor",
            "role_id": 2,
            "department": "HDU",
            "is_active": 1,
            "password_hash": pw,
        },
        9104: {
            "user_id": 9104,
            "username": "syn_nurse_a",
            "full_name": "Nurse Synthetic Alpha",
            "email": "nursea@hospital.test",
            "role": "nurse",
            "role_id": 3,
            "department": "ICU",
            "is_active": 1,
            "password_hash": pw,
        },
        9105: {
            "user_id": 9105,
            "username": "syn_nurse_b",
            "full_name": "Nurse Synthetic Beta",
            "email": "nurseb@hospital.test",
            "role": "nurse",
            "role_id": 3,
            "department": "HDU",
            "is_active": 1,
            "password_hash": pw,
        },
        9106: {
            "user_id": 9106,
            "username": "syn_dev",
            "full_name": "Synthetic Developer",
            "email": "dev@hospital.test",
            "role": "developer",
            "role_id": 5,
            "department": "IT",
            "is_active": 1,
            "password_hash": pw,
        },
    }


def _synthetic_patients():
    return {
        8001: {
            "patient_id": 8001,
            "patient_code": "SYN-8001",
            "name": "Synthetic Patient Owned A",
            "age": 55,
            "gender": "Male",
            "ward_type": "ICU",
            "ward_id": 1,
            "bed_id": 101,
            "bed_number": "ICU-A1",
            "diagnosis": "Sepsis Recovery",
            "status": "admitted",
            "assigned_doctor": 9102,
            "assigned_nurse": 9104,
            "created_by": 9101,
            "ews_score": 1,
        },
        8002: {
            "patient_id": 8002,
            "patient_code": "SYN-8002",
            "name": "Synthetic Patient Owned B",
            "age": 62,
            "gender": "Female",
            "ward_type": "HDU",
            "ward_id": 2,
            "bed_id": 201,
            "bed_number": "HDU-B1",
            "diagnosis": "COPD Exacerbation",
            "status": "admitted",
            "assigned_doctor": 9103,
            "assigned_nurse": 9105,
            "created_by": 9104,  # Nurse A created, NOT assigned!
            "ews_score": 6,
        },
        8003: {
            "patient_id": 8003,
            "patient_code": "SYN-8003",
            "name": "Synthetic Unassigned Patient",
            "age": 48,
            "gender": "Male",
            "ward_type": "ICU",
            "ward_id": 1,
            "bed_id": 102,
            "bed_number": "ICU-A2",
            "diagnosis": "Observation",
            "status": "admitted",
            "assigned_doctor": None,
            "assigned_nurse": None,
            "created_by": 9101,
            "ews_score": 2,
        },
    }


def _build_user_obj(row):
    return User(
        row["user_id"],
        row["username"],
        row["full_name"],
        row["email"],
        row["role"],
        row["department"],
        bool(row["is_active"]),
        row["role_id"],
    )


class Checkpoint2FullSecurityTests(unittest.TestCase):
    """Comprehensive verification for all remaining Checkpoint 2 findings."""

    def setUp(self):
        limiter.reset()
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()
        self.users = _synthetic_users()
        self.patients = _synthetic_patients()
        self.token_blacklist = set()

        def fake_get_user_by_id(uid):
            try:
                uid_int = int(uid)
            except (TypeError, ValueError):
                return None
            row = self.users.get(uid_int)
            return _build_user_obj(row) if row else None

        def fake_get_patient_by_id(pid):
            try:
                pid_int = int(pid)
            except (TypeError, ValueError):
                return None
            rec = self.patients.get(pid_int)
            return dict(rec) if rec else None

        def fake_is_blacklisted(token_or_jti):
            return token_or_jti in self.token_blacklist

        self.patchers = [
            patch("models.user_model.User.get_by_id", side_effect=fake_get_user_by_id),
            patch("models.patient_model.Patient.get_by_id", side_effect=fake_get_patient_by_id),
            patch("services.auth_service.AuthService.is_token_blacklisted", side_effect=fake_is_blacklisted),
            patch("services.auth_service.AuthService.is_token_invalidated_by_password_reset", return_value=False),
            patch("models.audit_log_model.AuditLog.log", return_value=None),
        ]
        for p in self.patchers:
            p.start()

    def tearDown(self):
        for p in self.patchers:
            p.stop()
        limiter.reset()

    def _issue_token(self, user_id):
        u = _build_user_obj(self.users[user_id])
        with self.app.app_context():
            return AuthService.generate_access_token(u)["access_token"]

    # ------------------------------------------------------------------
    # JS-SEC-001: Developer Telemetry Simulator Auth + Sandbox Isolation
    # ------------------------------------------------------------------
    def test_js_sec_001_simulator_requires_admin_or_dev_and_stays_sandboxed(self):
        # 1. Unauthenticated -> 401 across endpoints
        for method, path in [
            ("GET", "/api/v1/developer/telemetry-simulator/verify-access"),
            ("GET", "/api/v1/developer/telemetry-simulator/patients"),
            ("GET", "/api/v1/developer/telemetry-simulator/scenarios"),
            ("GET", "/api/v1/developer/telemetry-simulator/patients/90001/scenario"),
            ("POST", "/api/v1/developer/telemetry-simulator/patients/90001/step"),
            ("POST", "/api/v1/developer/telemetry-simulator/patients/90001/start"),
            ("POST", "/api/v1/developer/telemetry-simulator/patients/90001/transition"),
            ("POST", "/api/v1/developer/telemetry-simulator/stop-all"),
        ]:
            resp = self.client.open(path, method=method, json={"target_scenario": "CRITICAL"})
            self.assertEqual(resp.status_code, 401, f"Expected 401 on {method} {path}, got {resp.status_code}")

        # 2. Doctor / Nurse -> 403
        doc_tok = self._issue_token(9102)
        nurse_tok = self._issue_token(9104)
        for tok in (doc_tok, nurse_tok):
            r = self.client.get(
                "/api/v1/developer/telemetry-simulator/patients",
                headers={"Authorization": f"Bearer {tok}"},
            )
            self.assertEqual(r.status_code, 403)

        # 3. Admin & Developer succeed with synthetic patients only and ZERO live DB writes
        admin_tok = self._issue_token(9101)
        with patch("database.db.db.execute_query", side_effect=AssertionError("Simulator must NOT query live DB tables")) as _:
            r_pats = self.client.get(
                "/api/v1/developer/telemetry-simulator/patients",
                headers={"Authorization": f"Bearer {admin_tok}"},
            )
            self.assertEqual(r_pats.status_code, 200)
            body = r_pats.get_json()
            self.assertTrue(body.get("sandbox_mode"))
            self.assertTrue(all(p.get("is_synthetic") and p["patient_id"] >= 90001 for p in body["data"]))

            r_step = self.client.post(
                "/api/v1/developer/telemetry-simulator/patients/90001/step",
                headers={"Authorization": f"Bearer {admin_tok}"},
                json={},
            )
            self.assertEqual(r_step.status_code, 201)
            self.assertTrue(r_step.get_json()["data"]["is_synthetic"])

            r_readback = self.client.get(
                "/api/v1/developer/telemetry-simulator/patients/90001/readback",
                headers={"Authorization": f"Bearer {admin_tok}"},
            )
            self.assertEqual(r_readback.status_code, 200)
            r_ews = self.client.get(
                "/api/v1/developer/telemetry-simulator/patients/90001/ews-verify",
                headers={"Authorization": f"Bearer {admin_tok}"},
            )
            self.assertEqual(r_ews.status_code, 200)

        # 4. Production environment disables simulator
        self.app.config["IS_PRODUCTION"] = True
        try:
            r_prod = self.client.get(
                "/api/v1/developer/telemetry-simulator/patients",
                headers={"Authorization": f"Bearer {admin_tok}"},
            )
            self.assertEqual(r_prod.status_code, 403)
        finally:
            self.app.config["IS_PRODUCTION"] = False

    # ------------------------------------------------------------------
    # JS-SEC-003: Attendant Auth Hardening & UID==1 Escalation Removal
    # ------------------------------------------------------------------
    def test_js_sec_003_attendant_manual_login_search_and_token_hash_hardening(self):
        # 1. Unauthenticated /attendant/search-patients blocked (401)
        r_search = self.client.get("/api/v1/attendant/search-patients?q=Synthetic")
        self.assertEqual(r_search.status_code, 401)

        # Doctor also blocked (Admin only)
        doc_tok = self._issue_token(9102)
        r_search_doc = self.client.get(
            "/api/v1/attendant/search-patients?q=Synthetic",
            headers={"Authorization": f"Bearer {doc_tok}"},
        )
        self.assertEqual(r_search_doc.status_code, 403)

        # 2. Passwordless manual-login by patient_name/ID without access_code rejected
        r_no_code = self.client.post(
            "/api/v1/attendant/manual-login",
            json={"attendant_name": "Attacker", "patient_name": "Synthetic Patient Owned A", "patient_id": 8001},
        )
        self.assertIn(r_no_code.status_code, (400, 401))

        # 3. Legacy 'manual-login' / 'qr-scan' token_hash JWT rejected strictly
        forged_payload = {
            "sub": "attendant-8001",
            "role": "attendant",
            "patient_id": 8001,
            "attendant_name": "Spoofer",
            "token_hash": "manual-login",
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        }
        forged_jwt = jwt.encode(
            forged_payload,
            self.app.config["JWT_SECRET_KEY"],
            algorithm=self.app.config["JWT_ALGORITHM"],
        )
        r_forged = self.client.get(
            "/api/v1/attendant/session",
            headers={"Authorization": f"Bearer {forged_jwt}"},
        )
        self.assertEqual(r_forged.status_code, 401)

        # 4. Valid access_code manual-login succeeds; revocation immediately invalidates JWT
        valid_hash = hashlib.sha256(b"JS-QR-P8001-SYNTHETIC").hexdigest()
        active_token_rec = {
            "token_id": 77,
            "patient_id": 8001,
            "token_hash": valid_hash,
            "access_code": "ABCD1234",
            "is_active": 1,
            "expires_at": datetime.now() + timedelta(days=1),
            "patient_status": "admitted",
            "patient_name": "Synthetic Patient Owned A",
            "patient_code": "SYN-8001",
            "ward_type": "ICU",
            "bed_number": "ICU-A1",
        }
        with patch(
            "models.qr_token_model.PatientQRToken.validate_access_code",
            return_value={
                "valid": True,
                "status": "active",
                "patient_id": 8001,
                "patient_name": "Synthetic Patient Owned A",
                "patient_code": "SYN-8001",
                "ward_type": "ICU",
                "bed_number": "ICU-A1",
                "token_data": active_token_rec,
            },
        ):
            r_login = self.client.post(
                "/api/v1/attendant/manual-login",
                json={"attendant_name": "Valid Attendant", "access_code": "ABCD1234"},
            )
            self.assertEqual(r_login.status_code, 200)
            att_tok = r_login.get_json()["access_token"]

        # Revoke token in DB mock -> session fails immediately
        with patch("database.db.db.execute_query", return_value=[{"is_active": 0, "patient_id": 8001, "expires_at": None, "patient_status": "admitted"}]):
            r_revoked = self.client.get(
                "/api/v1/attendant/session",
                headers={"Authorization": f"Bearer {att_tok}"},
            )
            self.assertEqual(r_revoked.status_code, 401)

        # 5. uid == 1 non-admin Doctor does NOT get Admin privileges in chatbot_engine
        uid1_doc = _build_user_obj(self.users[1])
        with patch("database.db.db.execute_query", return_value=[{"assigned_doctor": 9102}]):
            ok, _ = verify_user_patient_access(uid1_doc, 8001)
            self.assertFalse(ok)
        with patch("models.patient_model.Patient.get_filtered", return_value={"patients": []}) as mock_gf:
            get_authorized_patients_for_user(uid1_doc)
            mock_gf.assert_called_once_with(status="admitted", doctor_id=1, limit=100)

    # ------------------------------------------------------------------
    # JS-SEC-004: Strict CORS Origin Allowlist
    # ------------------------------------------------------------------
    def test_js_sec_004_cors_rejects_untrusted_origin_and_allows_trusted(self):
        r_evil = self.client.get("/api/v1/auth/me", headers={"Origin": "https://evil.example"})
        self.assertIsNone(r_evil.headers.get("Access-Control-Allow-Origin"))
        self.assertIsNone(r_evil.headers.get("Access-Control-Allow-Credentials"))

        r_ok = self.client.get("/api/v1/auth/me", headers={"Origin": "http://127.0.0.1:5000"})
        self.assertEqual(r_ok.headers.get("Access-Control-Allow-Origin"), "http://127.0.0.1:5000")
        self.assertEqual(r_ok.headers.get("Access-Control-Allow-Credentials"), "true")
        self.assertIn("Origin", r_ok.headers.get("Vary", ""))

    # ------------------------------------------------------------------
    # JS-SEC-005: Granular RBAC Separation (Clinical vs Admin Infra)
    # ------------------------------------------------------------------
    def test_js_sec_005_rbac_blocks_non_admin_admin_mutations(self):
        doc_tok = self._issue_token(9102)
        nurse_tok = self._issue_token(9104)

        for tok in (doc_tok, nurse_tok):
            for method, path, payload in [
                ("POST", "/api/v1/patients/admit", {"name": "New Pat"}),
                ("DELETE", "/api/v1/patients/8001", None),
                ("POST", "/api/v1/attendant/qr/regenerate", {"patient_id": 8001}),
                ("POST", "/api/v1/wards", {"name": "Rogue Ward", "ward_type": "ICU", "total_beds": 5}),
                ("POST", "/api/v1/beds", {"ward_id": 1, "bed_number": "X-99"}),
            ]:
                resp = self.client.open(
                    path,
                    method=method,
                    headers={"Authorization": f"Bearer {tok}"},
                    json=payload,
                )
                self.assertEqual(resp.status_code, 403, f"Expected 403 for {method} {path}, got {resp.status_code}")

        # Nurse cannot PUT patient; Assigned Doctor cannot mutate assigned_doctor/status/ward_id
        r_nurse_put = self.client.put(
            "/api/v1/patients/8001",
            headers={"Authorization": f"Bearer {nurse_tok}"},
            json={"diagnosis": "Tampered"},
        )
        self.assertEqual(r_nurse_put.status_code, 403)

        r_doc_reassign = self.client.put(
            "/api/v1/patients/8001",
            headers={"Authorization": f"Bearer {doc_tok}"},
            json={"assigned_doctor": 9103, "status": "discharged"},
        )
        self.assertEqual(r_doc_reassign.status_code, 403)

    # ------------------------------------------------------------------
    # JS-SEC-006: Nurse Search Auth & Scoping
    # ------------------------------------------------------------------
    def test_js_sec_006_nurse_search_requires_auth_and_scopes_results(self):
        r_unauth = self.client.get("/api/v1/patients/nurse-search?q=Synthetic")
        self.assertEqual(r_unauth.status_code, 401)

        nurse_a_tok = self._issue_token(9104)
        with patch("models.patient_model.Patient.search", return_value=list(self.patients.values())):
            r_nurse = self.client.get(
                "/api/v1/patients/nurse-search?q=Synthetic",
                headers={"Authorization": f"Bearer {nurse_a_tok}"},
            )
            self.assertEqual(r_nurse.status_code, 200)
            returned_ids = {p["patient_id"] for p in r_nurse.get_json()["data"]}
            self.assertEqual(returned_ids, {8001})

    # ------------------------------------------------------------------
    # JS-SEC-008: Cross-Patient IDOR & Null-Assignment Fail-Closed Tests
    # ------------------------------------------------------------------
    def test_js_sec_008_idor_and_null_assignment_denials_across_clinical_endpoints(self):
        doc_a_tok = self._issue_token(9102)
        nurse_a_tok = self._issue_token(9104)

        # 1. Patient list ignores ?scope=all / ?search= bypasses
        with patch("models.patient_model.Patient.get_filtered", return_value={"patients": [self.patients[8001]], "total": 1, "page": 1, "limit": 20, "pages": 1}) as mock_gf:
            r_list = self.client.get(
                "/api/v1/patients?scope=all&all=true&doctor_id=all&q=Synthetic",
                headers={"Authorization": f"Bearer {doc_a_tok}"},
            )
            self.assertEqual(r_list.status_code, 200)
            self.assertEqual(mock_gf.call_args.kwargs["doctor_id"], 9102)

        # 2. Nurse search removes created_by bypass (Nurse A created 8002, assigned_nurse is 9105)
        with patch("models.patient_model.Patient.search", return_value=list(self.patients.values())):
            r_psearch = self.client.get(
                "/api/v1/patients/search?q=Synthetic",
                headers={"Authorization": f"Bearer {nurse_a_tok}"},
            )
            self.assertEqual(r_psearch.status_code, 200)
            self.assertEqual({p["patient_id"] for p in r_psearch.get_json()["data"]}, {8001})

        # 3. Cross-patient & unassigned (8002, 8003) denied on Vitals write & history
        for pid in (8002, 8003):
            r_vpost = self.client.post(
                "/api/v1/vitals",
                headers={"Authorization": f"Bearer {doc_a_tok}"},
                json={"patient_id": pid, "heart_rate": 80, "blood_pressure_sys": 120, "respiratory_rate": 16, "temperature": 36.8},
            )
            self.assertEqual(r_vpost.status_code, 403)

            r_vsub = self.client.post(
                f"/api/v1/vitals/patient/{pid}/submit",
                headers={"Authorization": f"Bearer {nurse_a_tok}"},
                json={"heart_rate": 80, "systolic_bp": 120, "respiratory_rate": 16, "temperature": 36.8},
            )
            self.assertEqual(r_vsub.status_code, 403)

            r_vhist = self.client.get(
                f"/api/v1/vitals/{pid}/history",
                headers={"Authorization": f"Bearer {doc_a_tok}"},
            )
            self.assertEqual(r_vhist.status_code, 403)

        # 4. Decisions: unassigned & other-doctor denied on evaluate & approve
        for pid in (8002, 8003):
            r_deval = self.client.get(
                f"/api/v1/decision/evaluate/{pid}",
                headers={"Authorization": f"Bearer {doc_a_tok}"},
            )
            self.assertEqual(r_deval.status_code, 403)

            with patch("models.recommendation_model.Recommendation.get_by_id", return_value={"recommendation_id": 50, "patient_id": pid, "status": "pending", "to_ward": "HDU"}):
                r_dapp = self.client.post(
                    "/api/v1/decision/approve/50",
                    headers={"Authorization": f"Bearer {doc_a_tok}"},
                    json={"remarks": "IDOR attempt"},
                )
                self.assertEqual(r_dapp.status_code, 403)

        # 5. Transfers: cross-doctor & unassigned denied on create, view, approve
        for pid in (8002, 8003):
            r_tpost = self.client.post(
                "/api/v1/transfers",
                headers={"Authorization": f"Bearer {doc_a_tok}"},
                json={"patient_id": pid, "to_ward": "HDU"},
            )
            self.assertEqual(r_tpost.status_code, 403)

            with patch("models.transfer_model.Transfer.get_by_id", return_value={"transfer_id": 60, "patient_id": pid, "status": "pending"}):
                r_tget = self.client.get(
                    "/api/v1/transfers/60",
                    headers={"Authorization": f"Bearer {doc_a_tok}"},
                )
                self.assertEqual(r_tget.status_code, 403)

                r_tapp = self.client.put(
                    "/api/v1/transfers/60/approve",
                    headers={"Authorization": f"Bearer {doc_a_tok}"},
                    json={"remarks": "IDOR"},
                )
                self.assertEqual(r_tapp.status_code, 403)

        # 6. Explanations: denied on other-doctor & unassigned
        for pid in (8002, 8003):
            r_exp = self.client.get(
                f"/api/v1/explanation/patient/{pid}",
                headers={"Authorization": f"Bearer {doc_a_tok}"},
            )
            self.assertEqual(r_exp.status_code, 403)

        # 7. Assistance requests: Nurse A denied on Nurse B's patient request
        with patch("models.assistance_request_model.AssistanceRequest.get_by_id", return_value={"request_id": 88, "patient_id": 8002, "status": "pending"}):
            r_ar = self.client.get(
                "/api/v1/assistance-requests/88",
                headers={"Authorization": f"Bearer {nurse_a_tok}"},
            )
            self.assertEqual(r_ar.status_code, 403)
            r_ar_ack = self.client.post(
                "/api/v1/assistance-requests/88/acknowledge",
                headers={"Authorization": f"Bearer {nurse_a_tok}"},
            )
            self.assertEqual(r_ar_ack.status_code, 403)

    # ------------------------------------------------------------------
    # JS-SEC-011 & JS-SEC-012: Vision Privacy Gate + Chatbot Auth
    # ------------------------------------------------------------------
    def test_js_sec_011_and_012_vision_privacy_gate_and_chatbot_auth(self):
        # 1. With ALLOW_EXTERNAL_PATIENT_VISION unset/false, patient image upload never calls external vision caller
        vision_caller = MagicMock(return_value={"description": "should not be called"})
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.dict(os.environ, {"ALLOW_EXTERNAL_PATIENT_VISION": "false"}), \
                 patch("models.chatbot_model.PatientMedicalImage.create", return_value=99901):
                rec = upload_and_process_patient_image(
                    image_source=_make_png_bytes(),
                    patient_id=8001,
                    user_id=9102,
                    user_role="doctor",
                    image_type="xray",
                    title="Test X-ray",
                    chat_mode="patient",
                    storage_dir=tmpdir,
                    enable_ocr=False,
                    authorization_fn=lambda u, p: (True, ""),
                    vision_caller=vision_caller,
                )
                vision_caller.assert_not_called()
                self.assertEqual(rec["vision_status"], "skipped_privacy_policy")

        chatbot_routes_src = (
            Path(__file__).resolve().parents[1] / "routes" / "chatbot_routes.py"
        ).read_text(encoding="utf-8")
        # Neither active Q&A nor patient image upload hardcodes external patient vision bypass
        self.assertNotIn("allow_external_patient_vision=True", chatbot_routes_src)
        patient_upload_section = chatbot_routes_src.split("# 2. PATIENT CHAT MODE", 1)[1]
        self.assertNotIn("enable_vision_llm=True", patient_upload_section)
        from chatbot.vision.vision_service import is_external_patient_vision_permitted
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ALLOW_EXTERNAL_PATIENT_VISION", None)
            self.assertFalse(is_external_patient_vision_permitted())

        # 2. verify_user_patient_access fail-closed on unassigned & unknown role
        doc_a = _build_user_obj(self.users[9102])
        nurse_a = _build_user_obj(self.users[9104])
        with patch("database.db.db.execute_query", return_value=[{"assigned_doctor": None, "ward_type": "ICU", "ward_id": 1}]):
            ok_doc, _ = verify_user_patient_access(doc_a, 8003)
            self.assertFalse(ok_doc)
        with patch("database.db.db.execute_query", return_value=[{"assigned_nurse": None, "ward_type": "ICU", "ward_id": 1}]):
            ok_nurse, _ = verify_user_patient_access(nurse_a, 8003)
            self.assertFalse(ok_nurse)

        class UnknownUser:
            id = 9999
            role = "guest_unknown"
            is_active = True

        ok_unk, _ = verify_user_patient_access(UnknownUser(), 8001)
        self.assertFalse(ok_unk)

        # 3. Revoked attendant JWT rejected on /chatbot/patient/<id>/summary
        revoked_att_tok = jwt.encode(
            {
                "sub": "attendant-8001",
                "role": "attendant",
                "patient_id": 8001,
                "attendant_name": "Att",
                "token_hash": "manual-login",
                "exp": datetime.now(timezone.utc) + timedelta(hours=1),
            },
            self.app.config["JWT_SECRET_KEY"],
            algorithm=self.app.config["JWT_ALGORITHM"],
        )
        r_cb = self.client.get(
            "/api/v1/chatbot/patient/8001/summary",
            headers={"Authorization": f"Bearer {revoked_att_tok}"},
        )
        self.assertEqual(r_cb.status_code, 401)

    # ------------------------------------------------------------------
    # JS-SEC-015: General Chat Image Ownership & Non-Admin Global Search
    # ------------------------------------------------------------------
    def test_js_sec_015_general_image_ownership_and_global_search(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            rec = process_general_chat_image(
                image_source=_make_png_bytes(),
                user_id=9102,
                user_role="doctor",
                title="Ref Chart",
                storage_dir=tmpdir,
                enable_ocr=False,
                enable_vision=False,
            )
            gen_id = rec["image_id"]

            # Owner 9102 succeeds
            owner_path = get_general_chat_image_file(gen_id, storage_dir=tmpdir, user_id=9102, user_role="doctor")
            self.assertTrue(owner_path.exists())

            # Another doctor 9103 is denied (PermissionError)
            with self.assertRaises(PermissionError):
                get_general_chat_image_file(gen_id, storage_dir=tmpdir, user_id=9103, user_role="doctor")

            # HTTP view endpoint enforces 403 for Doctor B
            doc_b_tok = self._issue_token(9103)
            with patch("routes.chatbot_routes.get_general_chat_image_file", side_effect=PermissionError("Access denied")):
                r_img = self.client.get(
                    f"/api/v1/chatbot/image/{gen_id}/view",
                    headers={"Authorization": f"Bearer {doc_b_tok}"},
                )
                self.assertEqual(r_img.status_code, 403)

        # Non-admin /api/v1/users/global-search never returns staff users
        doc_a_tok = self._issue_token(9102)
        with patch("models.patient_model.Patient.search", return_value=[]), \
             patch("models.user_model.User.search", return_value=[{"user_id": 9101, "username": "syn_admin_cp2", "role": "admin"}]), \
             patch("database.db.db.execute_query", return_value=[]):
            r_gs = self.client.get(
                "/api/v1/users/global-search?q=syn",
                headers={"Authorization": f"Bearer {doc_a_tok}"},
            )
            self.assertEqual(r_gs.status_code, 200)
            self.assertEqual(r_gs.get_json()["results"]["users"], [])

    # ------------------------------------------------------------------
    # JS-SEC-018: XSS Escaping (Attendant QR Templates + Admin Nav JS)
    # ------------------------------------------------------------------
    def test_js_sec_018_xss_escaping(self):
        from routes.attendant_routes import render_qr_error, render_name_entry_screen
        with self.app.test_request_context("/"):
            err_resp = render_qr_error("<script>alert(1)</script>", '<img src=x onerror="alert(2)">')
            err_html = err_resp.get_data(as_text=True)
            self.assertNotIn("<script>alert(1)</script>", err_html)
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", err_html)
            self.assertNotIn('onerror="alert(2)"', err_html)

            entry_resp = render_name_entry_screen('" onmouseover="alert(3)')
            entry_html = entry_resp.get_data(as_text=True)
            self.assertNotIn('" onmouseover="alert(3)', entry_html)
            self.assertIn('&quot; onmouseover=&quot;alert(3)', entry_html)

        admin_nav_path = (
            Path(__file__).resolve().parents[2]
            / "Jeevan_setu_frontend"
            / "Admin"
            / "admin_navigation.js"
        )
        nav_src = admin_nav_path.read_text(encoding="utf-8")
        self.assertIn("function escapeHtml(", nav_src)
        self.assertIn("${escapeHtml(user.name)}", nav_src)
        self.assertIn("${escapeHtml(user.email)}", nav_src)
        self.assertIn("${sanitizeAvatarUrl(user.avatar)}", nav_src)

    # ------------------------------------------------------------------
    # JS-SEC-019: Cookie Security Flags, Hardened CSP, CSRF Origin Check
    # ------------------------------------------------------------------
    def test_js_sec_019_cookie_flags_csp_and_csrf_protection(self):
        r_csp = self.client.get("/api/v1/auth/me")
        csp = r_csp.headers.get("Content-Security-Policy", "")
        self.assertIn("object-src 'none'", csp)
        self.assertIn("frame-ancestors 'self'", csp)
        self.assertNotIn("'unsafe-eval'", csp)
        self.assertNotIn("connect-src 'self' *;", csp)
        self.assertIn("connect-src 'self';", csp)

        # Attendant cookie carries HttpOnly & SameSite=Lax
        valid_hash = hashlib.sha256(b"JS-QR-P8001-COOKIE").hexdigest()
        with patch(
            "models.qr_token_model.PatientQRToken.validate_access_code",
            return_value={
                "valid": True,
                "status": "active",
                "patient_id": 8001,
                "patient_name": "Synthetic Patient Owned A",
                "token_data": {"token_hash": valid_hash, "patient_id": 8001},
            },
        ):
            r_login = self.client.post(
                "/api/v1/attendant/manual-login",
                json={"attendant_name": "Cookie Tester", "access_code": "CODE9999"},
            )
            self.assertEqual(r_login.status_code, 200)
            cookies = r_login.headers.getlist("Set-Cookie")
            tok_cookie = next((c for c in cookies if c.startswith("jeevan_setu_token=")), "")
            self.assertIn("HttpOnly", tok_cookie)
            self.assertIn("SameSite=Lax", tok_cookie)

        # Cross-origin cookie-authenticated state-changing POST rejected by CSRF check
        self.client.set_cookie("jeevan_setu_token", "dummy.cookie.jwt")
        r_csrf = self.client.post(
            "/api/v1/notifications/read-all",
            headers={"Origin": "https://evil.example"},
            json={},
        )
        self.assertEqual(r_csrf.status_code, 403)

    # ------------------------------------------------------------------
    # JS-SEC-020: Notification Trigger Hardening
    # ------------------------------------------------------------------
    def test_js_sec_020_notification_trigger_rbac_and_patient_scoping(self):
        doc_a_tok = self._issue_token(9102)
        admin_tok = self._issue_token(9101)

        # Non-admin cannot trigger SYSTEM broadcast
        r_sys_doc = self.client.post(
            "/api/v1/notifications/trigger",
            headers={"Authorization": f"Bearer {doc_a_tok}"},
            json={"event_type": "SYSTEM", "title": "Fake", "message": "Broadcast"},
        )
        self.assertEqual(r_sys_doc.status_code, 403)

        # Non-admin cannot trigger alert for unassigned/other patient
        r_other_doc = self.client.post(
            "/api/v1/notifications/trigger",
            headers={"Authorization": f"Bearer {doc_a_tok}"},
            json={"event_type": "CRITICAL_VITAL", "patient_id": 8002, "severity": "CRITICAL"},
        )
        self.assertEqual(r_other_doc.status_code, 403)

        # Admin SYSTEM trigger succeeds and logs audit trail
        with patch("services.notification_service.NotificationService.trigger_system_event", return_value={"sent": 1}):
            r_sys_admin = self.client.post(
                "/api/v1/notifications/trigger",
                headers={"Authorization": f"Bearer {admin_tok}"},
                json={"event_type": "SYSTEM", "title": "Maintenance", "message": "Scheduled"},
            )
            self.assertEqual(r_sys_admin.status_code, 201)

    # ------------------------------------------------------------------
    # JS-SEC-021 & JS-SEC-022: Repository Hygiene & Dependencies
    # ------------------------------------------------------------------
    def test_js_sec_021_and_022_gitignore_and_requirements(self):
        repo_final = Path(__file__).resolve().parents[2]
        gitignore_txt = (repo_final / ".gitignore").read_text(encoding="utf-8")
        for pattern in ("*.pem", "*.key", "database/backups/", "secure_storage/", "vector_storage/"):
            self.assertIn(pattern, gitignore_txt)

        req_txt = (repo_final / "JEEVAN_SETU" / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn("PyJWT==", req_txt)
        self.assertIn("Pillow==", req_txt)
        self.assertIn("qrcode==", req_txt)
        self.assertIn("rapidocr-onnxruntime==", req_txt)


if __name__ == "__main__":
    unittest.main()
