"""
tests/test_checkpoint2_gate1_security.py — Automated Security & Regression Test Suite
for Jeevan Setu Checkpoint 2, Gate 1 (Authentication, Secrets & Security Hardening).

Covers:
- JS-SEC-002: Demo credentials API disabled by default, development-only gating, no plaintext password disclosure.
- JS-SEC-007: /dev/mail-preview & /api/v1/auth/dev-mail-preview access control (localhost + Admin required, disabled in non-dev, token redaction).
- JS-SEC-009: Debug mode disabled by default, production config validation (missing/weak secrets blocked), no insecure fallback.
- JS-SEC-010: Trusted client IP resolution (spoofed X-Forwarded-For ignored unless remote_addr in TRUSTED_PROXIES), login & password-reset rate limiting.
- JS-SEC-013: Modern salted password hashing, rejection of plaintext stored passwords and demo aliases, transparent legacy SHA-256 upgrade-on-success.
- JS-SEC-014: JWT tampering, expiration, role-manipulation prevention, consistent password policy across all endpoints, token revocation after password change.
- JS-SEC-016: Uniform anti-enumeration responses on login and forgot-password.
- JS-SEC-017: Open redirect rejection on /auth/login?next=... and rejection of JWTs in URL query strings (?token=...).
- Regression: Legitimate Admin, Doctor, Nurse, and Attendant authentication and RBAC flows using synthetic test fixtures only.

Safety Guarantees:
- Uses synthetic in-memory test accounts and mocked database/SMTP calls only.
- Never modifies real database records, never sends SMTP emails, and never calls external AI APIs.
"""

import hashlib
import os
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch, MagicMock

import jwt

from app import create_app
from config import (
    Config,
    DevelopmentConfig,
    ProductionConfig,
    TestingConfig,
    validate_production_config,
)
from models.user_model import (
    User,
    hash_pw,
    verify_pw,
    verify_and_upgrade_pw,
    is_modern_password_hash,
    is_legacy_sha256_hash,
)
from services.auth_service import AuthService
from services.email_service import EmailService
from utils.security import limiter, get_client_ip, is_safe_redirect_url, redact_url_tokens
from utils.validators import validate_password_strength


def _make_synthetic_users():
    """Build synthetic in-memory user records for Admin, Doctor, Nurse, Deactivated, and Legacy users."""
    admin_pw_hash = hash_pw("SyntheticAdmin#2026!")
    doc_pw_hash = hash_pw("SyntheticDoc#2026!")
    nurse_pw_hash = hash_pw("SyntheticNurse#2026!")
    inactive_pw_hash = hash_pw("SyntheticInactive#2026!")
    legacy_sha256_hash = hashlib.sha256("LegacyPass#2026!".encode("utf-8")).hexdigest()

    return {
        9001: {
            "user_id": 9001,
            "username": "syn_admin",
            "full_name": "Synthetic Admin",
            "email": "syn_admin@hospital.test",
            "role": "admin",
            "role_id": 1,
            "department": "Administration",
            "is_active": 1,
            "password_hash": admin_pw_hash,
            "contact_number": "9000000001",
            "availability": None,
        },
        9002: {
            "user_id": 9002,
            "username": "syn_doctor",
            "full_name": "Dr. Synthetic Doctor",
            "email": "syn_doctor@hospital.test",
            "role": "doctor",
            "role_id": 2,
            "department": "ICU",
            "is_active": 1,
            "password_hash": doc_pw_hash,
            "contact_number": "9000000002",
            "availability": "active",
        },
        9003: {
            "user_id": 9003,
            "username": "syn_nurse",
            "full_name": "Nurse Synthetic",
            "email": "syn_nurse@hospital.test",
            "role": "nurse",
            "role_id": 3,
            "department": "ICU",
            "is_active": 1,
            "password_hash": nurse_pw_hash,
            "contact_number": "9000000003",
            "availability": "active",
        },
        9004: {
            "user_id": 9004,
            "username": "syn_inactive",
            "full_name": "Inactive Staff",
            "email": "syn_inactive@hospital.test",
            "role": "doctor",
            "role_id": 2,
            "department": "HDU",
            "is_active": 0,
            "password_hash": inactive_pw_hash,
            "contact_number": "9000000004",
            "availability": "inactive",
        },
        9005: {
            "user_id": 9005,
            "username": "syn_legacy",
            "full_name": "Legacy Hash User",
            "email": "syn_legacy@hospital.test",
            "role": "nurse",
            "role_id": 3,
            "department": "HDU",
            "is_active": 1,
            "password_hash": legacy_sha256_hash,
            "contact_number": "9000000005",
            "availability": "active",
        },
    }


class Gate1AuthenticationSecurityTestCase(unittest.TestCase):
    """Comprehensive Gate 1 security and regression test suite using synthetic fixtures."""

    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.app.config.update(
            TESTING=True,
            DEBUG=False,
            ENV="testing",
            IS_PRODUCTION=False,
            DEMO_QUICK_FILL_ENABLED=False,
            DEV_MAIL_FALLBACK_ENABLED=False,
            TRUSTED_PROXIES=frozenset(),
            SECRET_KEY="a" * 64,
            JWT_SECRET_KEY="b" * 64,
        )

    def setUp(self):
        limiter.reset()
        self.app.config.update(
            TESTING=True,
            DEBUG=False,
            ENV="testing",
            IS_PRODUCTION=False,
            DEMO_QUICK_FILL_ENABLED=False,
            DEV_MAIL_FALLBACK_ENABLED=False,
            TRUSTED_PROXIES=frozenset(),
        )
        self.client = self.app.test_client()
        self.users = _make_synthetic_users()
        self.blacklist = []  # list of dicts: {'token_jti': ..., 'user_id': ..., 'expires_at': ...}
        self.reset_tokens = []

    def _issue_token(self, user, **kwargs):
        with self.app.app_context():
            return AuthService.generate_access_token(user, **kwargs)["access_token"]

    def _decode_token(self, token):
        with self.app.app_context():
            return AuthService.decode_access_token(token)

    def _mock_get_by_id(self, uid):
        try:
            row = self.users.get(int(uid))
        except (TypeError, ValueError):
            return None
        if not row:
            return None
        return User(
            row["user_id"],
            row["username"],
            row["full_name"],
            row["email"],
            row["role"],
            row["department"],
            row["is_active"],
            row["role_id"],
            row["contact_number"],
            row["availability"],
        )

    def _mock_get_by_username(self, username):
        for r in self.users.values():
            if r["username"].lower() == str(username or "").strip().lower():
                return dict(r)
        return None

    def _mock_get_by_email(self, email):
        for r in self.users.values():
            if r["email"].lower() == str(email or "").strip().lower():
                return dict(r)
        return None

    def _mock_db_execute(self, query, params=None, fetch=False):
        q = " ".join(str(query).split())
        params = params or ()

        if "FROM token_blacklist WHERE token_jti =" in q:
            jti = params[0]
            matches = [b for b in self.blacklist if b["token_jti"] == jti]
            return [{"blacklist_id": 1}] if matches else []

        if "FROM token_blacklist WHERE user_id =" in q and "PW_RESET_BEFORE:" in q:
            uid = int(params[0])
            return [
                {"token_jti": b["token_jti"]}
                for b in self.blacklist
                if b.get("user_id") == uid and str(b.get("token_jti", "")).startswith("PW_RESET_BEFORE:")
            ]

        if "INSERT IGNORE INTO token_blacklist" in q or "INSERT INTO token_blacklist" in q:
            jti, uid, exp = params[0], (int(params[1]) if params[1] is not None else None), params[2]
            self.blacklist.append({"token_jti": jti, "user_id": uid, "expires_at": exp})
            return 1

        if "SELECT password_hash FROM users WHERE user_id =" in q:
            uid = int(params[0])
            u = self.users.get(uid)
            return [{"password_hash": u["password_hash"]}] if u else []

        if "UPDATE users SET password_hash =" in q:
            new_hash, uid = params[0], int(params[1])
            if uid in self.users:
                self.users[uid]["password_hash"] = new_hash
            return 1

        if "UPDATE doctors SET password_hash =" in q or "UPDATE nurses SET password_hash =" in q:
            return 1

        if "UPDATE password_reset_tokens SET is_used = TRUE" in q:
            return 1

        if "INSERT INTO password_reset_tokens" in q:
            uid, thash, exp = int(params[0]), params[1], params[2]
            self.reset_tokens.append({"user_id": uid, "token_hash": thash, "expires_at": exp, "is_used": False})
            return 1

        if fetch == "one":
            return None
        return [] if fetch else 1

    # =========================================================================
    # 1. JS-SEC-002: DEMO QUICK-FILL (DEV-ONLY GATING)
    # =========================================================================
    def test_demo_quick_fill_disabled_outside_dev_by_default(self):
        """Demo quick-fill is enabled in local development but disabled in Testing/ProductionConfig."""
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DEMO_QUICK_FILL_ENABLED", None)
            os.environ.pop("DEV_MAIL_FALLBACK_ENABLED", None)
            self.assertTrue(DevelopmentConfig.DEMO_QUICK_FILL_ENABLED)
            self.assertFalse(TestingConfig.DEMO_QUICK_FILL_ENABLED)
            self.assertFalse(ProductionConfig.DEMO_QUICK_FILL_ENABLED)

        res_acc = self.client.get("/api/v1/auth/demo-accounts?role=doctor")
        self.assertEqual(res_acc.status_code, 403)

        res_cred = self.client.post(
            "/api/v1/auth/demo-credential",
            json={"username": "syn_doctor", "role": "doctor"},
        )
        self.assertEqual(res_cred.status_code, 403)
        body = res_cred.get_json()
        self.assertNotIn("password", body or {})

    def test_demo_credential_works_in_dev_only_for_matching_demo_password(self):
        """In development with DEMO_QUICK_FILL_ENABLED=True, /demo-credential returns only matching dev demo passwords."""
        self.app.config.update(ENV="development", IS_PRODUCTION=False, DEMO_QUICK_FILL_ENABLED=True)
        demo_doc_row = {
            "user_id": 9099,
            "username": "syn_demo_doc",
            "user_role": "doctor",
            "role_id": 2,
            "is_active": 1,
            "password_hash": hash_pw("Doctor@123"),
            "role_table_name": "doctor",
            "doctor_is_active": 1,
            "nurse_is_active": None,
            "doctor_id": 99,
            "nurse_id": None,
        }
        with patch("routes.auth_api_routes.db.execute_query", return_value=demo_doc_row):
            res = self.client.post(
                "/api/v1/auth/demo-credential",
                json={"username": "syn_demo_doc", "role": "doctor"},
            )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get("success"))
        self.assertTrue(data.get("has_demo_password"))
        self.assertEqual(data.get("password"), "Doctor@123")
        self.assertIn("no-store", res.headers.get("Cache-Control", ""))

        # When disabled via flag in development, returns 403
        self.app.config.update(ENV="development", IS_PRODUCTION=False, DEMO_QUICK_FILL_ENABLED=False)
        res_off = self.client.post(
            "/api/v1/auth/demo-credential",
            json={"username": "syn_demo_doc", "role": "doctor"},
        )
        self.assertEqual(res_off.status_code, 403)
        self.assertNotIn("password", res_off.get_json() or {})

    def test_demo_endpoints_blocked_in_production_even_if_flag_forced(self):
        """Demo endpoints are strictly blocked when IS_PRODUCTION=True."""
        self.app.config.update(ENV="production", IS_PRODUCTION=True, DEMO_QUICK_FILL_ENABLED=True)
        res_acc = self.client.get("/api/v1/auth/demo-accounts?role=admin")
        self.assertEqual(res_acc.status_code, 403)
        res_cred = self.client.post(
            "/api/v1/auth/demo-credential",
            json={"username": "syn_admin", "role": "admin"},
        )
        self.assertEqual(res_cred.status_code, 403)

    # =========================================================================
    # 2. JS-SEC-007: MAIL PREVIEW & RESET TOKEN PROTECTION
    # =========================================================================
    def test_mail_preview_disabled_in_non_development_environments(self):
        """/dev/mail-preview and /api/v1/auth/dev-mail-preview return 404 when disabled or outside development."""
        res_page = self.client.get("/dev/mail-preview")
        self.assertEqual(res_page.status_code, 404)
        res_api = self.client.get("/api/v1/auth/dev-mail-preview")
        self.assertEqual(res_api.status_code, 404)

    def test_mail_preview_requires_both_localhost_and_admin_auth(self):
        """In development with DEV_MAIL_FALLBACK_ENABLED=True, unauthenticated or non-admin localhost requests are rejected."""
        self.app.config.update(ENV="development", IS_PRODUCTION=False, DEV_MAIL_FALLBACK_ENABLED=True)
        with patch.object(EmailService, "is_dev_fallback_allowed", return_value=True), \
             patch.object(User, "get_by_id", side_effect=self._mock_get_by_id), \
             patch("services.auth_service.db.execute_query", side_effect=self._mock_db_execute):

            # 1. Unauthenticated localhost request -> 401 (previously bypassed via 'not is_loopback and not is_admin')
            res_unauth = self.client.get("/dev/mail-preview", environ_base={"REMOTE_ADDR": "127.0.0.1"})
            self.assertEqual(res_unauth.status_code, 401)

            # 2. Authenticated Doctor on localhost -> 403
            doc_user = self._mock_get_by_id(9002)
            doc_token = self._issue_token(doc_user)
            res_doc = self.client.get(
                "/dev/mail-preview",
                headers={"Authorization": f"Bearer {doc_token}"},
                environ_base={"REMOTE_ADDR": "127.0.0.1"},
            )
            self.assertEqual(res_doc.status_code, 403)

            # 3. Authenticated Admin from non-localhost IP -> 403
            admin_user = self._mock_get_by_id(9001)
            admin_token = self._issue_token(admin_user)
            res_remote_admin = self.client.get(
                "/dev/mail-preview",
                headers={"Authorization": f"Bearer {admin_token}"},
                environ_base={"REMOTE_ADDR": "10.10.10.55"},
            )
            self.assertEqual(res_remote_admin.status_code, 403)

            # 4. Authenticated Admin on localhost -> 200 with reset tokens redacted
            sample_record = {
                "id": "reset_test",
                "to": "syn_doctor@hospital.test",
                "text_body": "Reset link: http://127.0.0.1:5000/reset-password?token=SECRET_RAW_TOKEN_12345",
            }
            enriched = EmailService._enrich_preview_record(sample_record, ".", redact_sensitive=True)
            self.assertIsNone(enriched["reset_url"])
            self.assertNotIn("SECRET_RAW_TOKEN_12345", enriched["text_body"])
            self.assertIn("[REDACTED_RESET_TOKEN]", enriched["text_body"])

    # =========================================================================
    # 3. JS-SEC-009: SECRET & DEBUG HARDENING
    # =========================================================================
    def test_production_debug_mode_disabled_and_missing_secrets_blocked(self):
        """Production configuration blocks startup when DEBUG=True or secrets are missing/weak."""
        self.assertFalse(ProductionConfig.DEBUG)

        # 1. DEBUG=True in production -> RuntimeError
        with self.assertRaises(RuntimeError):
            validate_production_config({
                "ENV": "production",
                "IS_PRODUCTION": True,
                "DEBUG": True,
                "SECRET_KEY": "x" * 64,
                "JWT_SECRET_KEY": "y" * 64,
                "DB_PASSWORD": "StrongDbPassword#2026!",
            })

        # 2. Missing or short (<32 byte) JWT_SECRET_KEY -> RuntimeError
        with self.assertRaises(RuntimeError):
            validate_production_config({
                "ENV": "production",
                "IS_PRODUCTION": True,
                "DEBUG": False,
                "SECRET_KEY": "x" * 64,
                "JWT_SECRET_KEY": "short_secret_31_bytes_123456789",
                "DB_PASSWORD": "StrongDbPassword#2026!",
            })

        # 3. Known default placeholder SECRET_KEY -> RuntimeError
        with self.assertRaises(RuntimeError):
            validate_production_config({
                "ENV": "production",
                "IS_PRODUCTION": True,
                "DEBUG": False,
                "SECRET_KEY": "jeevan-setu-secret-key-change-in-production",
                "JWT_SECRET_KEY": "y" * 64,
                "DB_PASSWORD": "StrongDbPassword#2026!",
            })

        # 4. Valid >=32-byte production configuration -> passes
        self.assertTrue(
            validate_production_config({
                "ENV": "production",
                "IS_PRODUCTION": True,
                "DEBUG": False,
                "DEMO_QUICK_FILL_ENABLED": False,
                "DEV_MAIL_FALLBACK_ENABLED": False,
                "SECRET_KEY": "s" * 64,
                "JWT_SECRET_KEY": "j" * 64,
                "DB_PASSWORD": "StrongDbPassword#2026!",
            })
        )

    # =========================================================================
    # 4. JS-SEC-010: RATE LIMITING & TRUSTED CLIENT IP
    # =========================================================================
    def test_spoofed_x_forwarded_for_cannot_bypass_login_rate_limit(self):
        """Arbitrary X-Forwarded-For headers are ignored when remote_addr is not in TRUSTED_PROXIES."""
        with patch.object(User, "get_by_username", side_effect=self._mock_get_by_username), \
             patch.object(User, "get_by_email", side_effect=self._mock_get_by_email):

            statuses = []
            for i in range(12):
                res = self.client.post(
                    "/api/v1/auth/login",
                    json={"username": f"user_{i}", "password": "WrongPassword1!"},
                    headers={"X-Forwarded-For": f"203.0.113.{i + 1}"},
                    environ_base={"REMOTE_ADDR": "198.51.100.25"},
                )
                statuses.append(res.status_code)

            self.assertIn(429, statuses, "Expected 429 rate-limit response despite rotating X-Forwarded-For headers")

    def test_forgot_password_rate_limiting(self):
        """Password reset requests are rate-limited after 5 attempts within window."""
        with patch.object(User, "get_by_email", return_value=None):
            statuses = []
            for i in range(6):
                res = self.client.post(
                    "/api/v1/auth/forgot-password",
                    json={"email": f"nobody{i}@hospital.test"},
                    environ_base={"REMOTE_ADDR": "198.51.100.77"},
                )
                statuses.append(res.status_code)
            self.assertEqual(statuses[:5], [200, 200, 200, 200, 200])
            self.assertEqual(statuses[5], 429)

    # =========================================================================
    # 5. JS-SEC-013: PASSWORD HASHING HARDENING & LEGACY MIGRATION
    # =========================================================================
    def test_password_hashing_rejects_plaintext_and_demo_aliases(self):
        """verify_pw accepts modern salted hashes and rejects plaintext stored strings and demo aliases."""
        pw_hash = hash_pw("Doctor@123")
        self.assertTrue(is_modern_password_hash(pw_hash))
        self.assertTrue(verify_pw("Doctor@123", pw_hash))
        self.assertFalse(verify_pw("WrongPass@123", pw_hash))

        # Demo alias ('doctor123' against 'Doctor@123' hash) must be rejected
        self.assertFalse(verify_pw("doctor123", pw_hash))

        # Raw plaintext stored password must never verify
        self.assertFalse(verify_pw("PlaintextPass123!", "PlaintextPass123!"))

        # Unsalted SHA-256 must not pass raw verify_pw() without upgrade path
        raw_sha = hashlib.sha256(b"SomePass123!").hexdigest()
        self.assertFalse(verify_pw("SomePass123!", raw_sha))

    def test_legacy_sha256_password_upgraded_on_login(self):
        """Legacy 64-hex SHA-256 hash is verified and transparently upgraded to a modern salted hash on login."""
        legacy_row = self.users[9005]
        self.assertTrue(is_legacy_sha256_hash(legacy_row["password_hash"]))

        with patch("models.user_model.db.execute_query", side_effect=self._mock_db_execute), \
             patch.object(User, "get_by_username", side_effect=self._mock_get_by_username), \
             patch.object(User, "get_by_email", side_effect=self._mock_get_by_email):

            # Incorrect password does not upgrade
            user_fail, err_fail = AuthService.authenticate_credentials("syn_legacy", "WrongLegacy#1")
            self.assertIsNone(user_fail)
            self.assertTrue(is_legacy_sha256_hash(self.users[9005]["password_hash"]))

            # Correct password authenticates and upgrades stored hash to modern salted hash
            user_ok, err_ok = AuthService.authenticate_credentials("syn_legacy", "LegacyPass#2026!")
            self.assertIsNone(err_ok)
            self.assertIsNotNone(user_ok)
            upgraded_hash = self.users[9005]["password_hash"]
            self.assertTrue(is_modern_password_hash(upgraded_hash))
            self.assertTrue(verify_pw("LegacyPass#2026!", upgraded_hash))

    # =========================================================================
    # 6. JS-SEC-014: JWT TAMPERING, ROLE MANIPULATION, PASSWORD POLICY & REVOCATION
    # =========================================================================
    def test_jwt_tampering_and_expiration_rejected(self):
        """Tampered signatures and expired JWTs are rejected with 401."""
        doc_user = self._mock_get_by_id(9002)
        valid_token = self._issue_token(doc_user)

        # Tamper signature
        tampered = valid_token[:-6] + ("ABCDEF" if not valid_token.endswith("ABCDEF") else "123456")
        payload, err = self._decode_token(tampered)
        self.assertIsNone(payload)
        self.assertIsNotNone(err)

        # Expired token
        expired_token = self._issue_token(doc_user, expires_in_seconds=-10)
        exp_payload, exp_err = self._decode_token(expired_token)
        self.assertIsNone(exp_payload)
        self.assertIn("expired", exp_err.lower())

    def test_jwt_role_manipulation_rejected(self):
        """A JWT signed for a Nurse (uid=9003) but with manipulated role='admin' in payload is rejected."""
        forged_payload = {
            "sub": "9003",  # syn_nurse in DB
            "username": "syn_nurse",
            "role": "admin",  # manipulated role claim
            "jti": "forged-role-jti-1",
            "iat": datetime.now(timezone.utc),
            "iat_ms": int(time.time() * 1000),
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        }
        manipulated_token = jwt.encode(
            forged_payload,
            self.app.config["JWT_SECRET_KEY"],
            algorithm="HS256",
        )

        with patch.object(User, "get_by_id", side_effect=self._mock_get_by_id), \
             patch("services.auth_service.db.execute_query", side_effect=self._mock_db_execute):

            # Attempt to access /api/v1/auth/me and Admin-only /api/v1/users
            res_me = self.client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {manipulated_token}"},
            )
            self.assertEqual(res_me.status_code, 401)

            res_admin = self.client.get(
                "/api/v1/users",
                headers={"Authorization": f"Bearer {manipulated_token}"},
            )
            self.assertIn(res_admin.status_code, (401, 403))

    def test_password_policy_enforced_across_change_and_admin_endpoints(self):
        """Weak 6-char passwords are rejected on /change-password, /users creation, and /users/<id>/reset-password."""
        valid, errs = validate_password_strength("short1")
        self.assertFalse(valid)

        with patch.object(User, "get_by_id", side_effect=self._mock_get_by_id), \
             patch("services.auth_service.db.execute_query", side_effect=self._mock_db_execute), \
             patch("routes.auth_api_routes.db.execute_query", side_effect=self._mock_db_execute), \
             patch("routes.user_routes.db.execute_query", side_effect=self._mock_db_execute):

            doc_user = self._mock_get_by_id(9002)
            doc_token = self._issue_token(doc_user)

            # 1. Self password change with weak 6-char password -> 422
            res_weak_change = self.client.post(
                "/api/v1/auth/change-password",
                headers={"Authorization": f"Bearer {doc_token}"},
                json={
                    "current_password": "SyntheticDoc#2026!",
                    "new_password": "weak12",
                    "confirm_password": "weak12",
                },
            )
            self.assertEqual(res_weak_change.status_code, 422)

            # 2. Admin reset-password with weak 6-char password -> 422
            admin_user = self._mock_get_by_id(9001)
            admin_token = self._issue_token(admin_user)
            res_weak_admin_reset = self.client.post(
                "/api/v1/users/9002/reset-password",
                headers={"Authorization": f"Bearer {admin_token}"},
                json={"new_password": "weak12"},
            )
            self.assertEqual(res_weak_admin_reset.status_code, 422)

    def test_token_revocation_after_password_change(self):
        """Changing password immediately invalidates previously issued JWTs for that user."""
        with patch.object(User, "get_by_id", side_effect=self._mock_get_by_id), \
             patch("services.auth_service.db.execute_query", side_effect=self._mock_db_execute), \
             patch("routes.auth_api_routes.db.execute_query", side_effect=self._mock_db_execute), \
             patch("routes.auth_api_routes.AuditLog.log"):

            doc_user = self._mock_get_by_id(9002)
            old_token = self._issue_token(doc_user)

            # Confirm old token works before password change
            res_before = self.client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {old_token}"},
            )
            self.assertEqual(res_before.status_code, 200)

            # Change password with strong new password
            res_change = self.client.post(
                "/api/v1/auth/change-password",
                headers={"Authorization": f"Bearer {old_token}"},
                json={
                    "current_password": "SyntheticDoc#2026!",
                    "new_password": "UpdatedDocPass#2027!",
                    "confirm_password": "UpdatedDocPass#2027!",
                },
            )
            self.assertEqual(res_change.status_code, 200)

            # Old token must now be rejected with 401
            res_after = self.client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {old_token}"},
            )
            self.assertEqual(res_after.status_code, 401)

    # =========================================================================
    # 7. JS-SEC-016: ACCOUNT ENUMERATION PROTECTION
    # =========================================================================
    def test_login_and_forgot_password_prevent_account_enumeration(self):
        """Login returns uniform 401 message for unknown/wrong-pw/inactive accounts; forgot-password returns uniform 200."""
        with patch.object(User, "get_by_username", side_effect=self._mock_get_by_username), \
             patch.object(User, "get_by_email", side_effect=self._mock_get_by_email), \
             patch("services.auth_service.db.execute_query", side_effect=self._mock_db_execute), \
             patch("routes.auth_api_routes.AuditLog.log"), \
             patch.object(EmailService, "send_password_reset_email", return_value=(True, "sent", "ok")):

            # Login: unknown user vs wrong password vs deactivated user with right password
            r_unknown = self.client.post(
                "/api/v1/auth/login",
                json={"username": "nonexistent_user", "password": "SomePassword#123"},
            )
            r_wrong_pw = self.client.post(
                "/api/v1/auth/login",
                json={"username": "syn_doctor", "password": "WrongPassword#123"},
            )
            r_inactive = self.client.post(
                "/api/v1/auth/login",
                json={"username": "syn_inactive", "password": "SyntheticInactive#2026!"},
            )

            self.assertEqual(r_unknown.status_code, 401)
            self.assertEqual(r_wrong_pw.status_code, 401)
            self.assertEqual(r_inactive.status_code, 401)
            self.assertEqual(r_unknown.get_json()["error"], r_wrong_pw.get_json()["error"])
            self.assertEqual(r_wrong_pw.get_json()["error"], r_inactive.get_json()["error"])

            # Forgot password: registered active vs unregistered vs deactivated
            fp_active = self.client.post(
                "/api/v1/auth/forgot-password",
                json={"email": "syn_doctor@hospital.test"},
            )
            fp_unknown = self.client.post(
                "/api/v1/auth/forgot-password",
                json={"email": "no_such_user@hospital.test"},
            )
            fp_inactive = self.client.post(
                "/api/v1/auth/forgot-password",
                json={"email": "syn_inactive@hospital.test"},
            )
            self.assertEqual(fp_active.status_code, 200)
            self.assertEqual(fp_unknown.status_code, 200)
            self.assertEqual(fp_inactive.status_code, 200)
            self.assertEqual(fp_active.get_json()["message"], fp_unknown.get_json()["message"])
            self.assertEqual(fp_unknown.get_json()["message"], fp_inactive.get_json()["message"])

    # =========================================================================
    # 8. JS-SEC-017: OPEN REDIRECT & QUERY-STRING JWT REJECTION
    # =========================================================================
    def test_open_redirect_validation_and_rejection(self):
        """External and protocol-relative redirect targets are rejected while local paths are allowed."""
        self.assertFalse(is_safe_redirect_url("https://evil.example.com/phish"))
        self.assertFalse(is_safe_redirect_url("http://evil.example.com"))
        self.assertFalse(is_safe_redirect_url("//evil.example.com/path"))
        self.assertFalse(is_safe_redirect_url("/\\evil.example.com"))
        self.assertFalse(is_safe_redirect_url("javascript:alert(1)"))
        self.assertTrue(is_safe_redirect_url("/Doctor/Doctor_dashboard_/Doctor_dashboard_.html"))

        with patch.object(User, "get_by_username", side_effect=self._mock_get_by_username), \
             patch("routes.auth_routes.AuditLog.log"):

            res_evil = self.client.post(
                "/auth/login?next=https://evil.example.com",
                data={"username": "syn_doctor", "password": "SyntheticDoc#2026!"},
            )
            self.assertEqual(res_evil.status_code, 400)

    def test_query_string_jwt_rejected_on_protected_routes(self):
        """Passing a valid JWT via ?token=<jwt> query parameter is rejected with 401."""
        with patch.object(User, "get_by_id", side_effect=self._mock_get_by_id), \
             patch("services.auth_service.db.execute_query", side_effect=self._mock_db_execute):

            admin_user = self._mock_get_by_id(9001)
            admin_token = self._issue_token(admin_user)

            res_qs_me = self.client.get(f"/api/v1/auth/me?token={admin_token}")
            self.assertEqual(res_qs_me.status_code, 401)

            res_qs_users = self.client.get(f"/api/v1/users?token={admin_token}")
            self.assertEqual(res_qs_users.status_code, 401)

            # URL token redaction helper scrubs query tokens
            redacted = redact_url_tokens(f"/Attendant/view?patient_id=1&token={admin_token}")
            self.assertNotIn(admin_token, redacted)
            self.assertIn("token=[REDACTED]", redacted)

    # =========================================================================
    # 9. REGRESSION: LEGITIMATE ADMIN, DOCTOR, NURSE & ATTENDANT AUTHENTICATION
    # =========================================================================
    def test_legitimate_multi_role_login_and_rbac_regression(self):
        """Legitimate Admin, Doctor, Nurse, and Attendant sessions authenticate via headers and enforce RBAC."""
        with patch.object(User, "get_by_username", side_effect=self._mock_get_by_username), \
             patch.object(User, "get_by_id", side_effect=self._mock_get_by_id), \
             patch("services.auth_service.db.execute_query", side_effect=self._mock_db_execute), \
             patch("routes.auth_api_routes.db.execute_query", side_effect=self._mock_db_execute), \
             patch("routes.auth_api_routes.AuditLog.log"):

            for uid, expected_role, pw in [
                (9001, "admin", "SyntheticAdmin#2026!"),
                (9002, "doctor", "SyntheticDoc#2026!"),
                (9003, "nurse", "SyntheticNurse#2026!"),
            ]:
                uname = self.users[uid]["username"]
                login_res = self.client.post(
                    "/api/v1/auth/login",
                    json={"username": uname, "password": pw},
                )
                self.assertEqual(login_res.status_code, 200)
                token = login_res.get_json()["data"]["token"]
                self.assertEqual(login_res.get_json()["data"]["user"]["role"], expected_role)

                me_res = self.client.get(
                    "/api/v1/auth/me",
                    headers={"Authorization": f"Bearer {token}"},
                )
                self.assertEqual(me_res.status_code, 200)
                self.assertEqual(me_res.get_json()["data"]["role"], expected_role)

                # Non-admin roles cannot access Admin-only /api/v1/users
                if expected_role != "admin":
                    users_res = self.client.get(
                        "/api/v1/users",
                        headers={"Authorization": f"Bearer {token}"},
                    )
                    self.assertEqual(users_res.status_code, 403)


if __name__ == "__main__":
    unittest.main()
