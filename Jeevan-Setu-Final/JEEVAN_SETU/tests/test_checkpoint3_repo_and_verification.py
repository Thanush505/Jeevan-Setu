"""
tests/test_checkpoint3_repo_and_verification.py — Checkpoint 3 Repository Safety,
Git Hygiene, Controlled Verification, and Core Clinical Calculation Regression Suite.

Safety Guarantees:
- Zero database mutations, zero external AI/OpenRouter calls, zero SMTP calls.
- Never modifies .env, never prints secret values, never deletes backups/storage/certs.
"""

import re
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app
from models.user_model import User
from services.auth_service import AuthService
from services.decision_service import evaluate
from services.ews_service import calculate_ews
from utils.security import limiter

REPO_ROOT = Path(__file__).resolve().parents[3]
PROJECT_PARENT = REPO_ROOT / "Jeevan-Setu-Final"
APP_ROOT = PROJECT_PARENT / "JEEVAN_SETU"


def _make_user(uid, role, role_id, is_active=True):
    return User(
        uid,
        f"syn_{role}_{uid}",
        f"Synthetic {role.title()}",
        f"syn_{role}_{uid}@hospital.test",
        role,
        "Critical Care",
        is_active,
        role_id,
    )


class Checkpoint3RepoAndVerificationTests(unittest.TestCase):
    """Repository safety, Git index hygiene, controlled verification, and clinical regression."""

    def setUp(self):
        limiter.reset()
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self):
        limiter.reset()

    def _issue_token(self, user):
        with self.app.app_context():
            return AuthService.generate_access_token(user)["access_token"]

    # ------------------------------------------------------------------
    # 1. Repository Safety & Git Index Hygiene
    # ------------------------------------------------------------------
    def test_gitignore_ignores_sensitive_files_and_preserves_legitimate_sources(self):
        ignored_targets = [
            "Jeevan-Setu-Final/.env",
            "Jeevan-Setu-Final/JEEVAN_SETU/cert.pem",
            "Jeevan-Setu-Final/JEEVAN_SETU/key.pem",
            "Jeevan-Setu-Final/JEEVAN_SETU/database/backups/mysql/backup_manifest.json",
            "Jeevan-Setu-Final/JEEVAN_SETU/database/backups/mysql/jeevan_setu_full_20261122_161854.sql.gz",
            "Jeevan-Setu-Final/JEEVAN_SETU/secure_storage/patient_images/patient_1/patient_1_xray_68f32c6b63c2.png",
            "Jeevan-Setu-Final/JEEVAN_SETU/vector_storage/chroma.sqlite3",
            "Jeevan-Setu-Final/JEEVAN_SETU/logs/system.log",
        ]
        for rel in ignored_targets:
            res = subprocess.run(
                ["git", "check-ignore", rel],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, f"Expected {rel} to be ignored by .gitignore")

        allowed_targets = [
            "Jeevan-Setu-Final/JEEVAN_SETU/database/schema.sql",
            "Jeevan-Setu-Final/JEEVAN_SETU/database/migrations/001_initial_schema.sql",
            "Jeevan-Setu-Final/JEEVAN_SETU/database/migrations/014_create_medication_orders_and_mar.sql",
            "Jeevan-Setu-Final/JEEVAN_SETU/knowledge_base",
            "Jeevan-Setu-Final/JEEVAN_SETU/requirements.txt",
            "Jeevan-Setu-Final/.env.example",
            "Jeevan-Setu-Final/JEEVAN_SETU/.env.example",
        ]
        for rel in allowed_targets:
            res = subprocess.run(
                ["git", "check-ignore", rel],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(res.returncode, 0, f"Legitimate project file {rel} must NOT be ignored")

    def test_sensitive_files_removed_from_git_index_and_preserved_on_disk(self):
        tracked = subprocess.run(
            ["git", "ls-files"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=True,
        ).stdout.splitlines()

        sensitive_re = re.compile(
            r"\.(pem|key|sql\.gz|dump|bak)$|(^|/)(\.env($|\.))|database/backups/|secure_storage/|vector_storage/"
        )
        still_tracked = [p for p in tracked if sensitive_re.search(p) and not p.endswith(".env.example")]
        self.assertEqual(still_tracked, [], f"Sensitive files still tracked in Git index: {still_tracked}")

        # Verify local physical copies of backups, TLS files, and images were NOT deleted
        preserved_paths = [
            APP_ROOT / "cert.pem",
            APP_ROOT / "key.pem",
            APP_ROOT / "database" / "backups" / "mysql" / "backup_manifest.json",
            APP_ROOT / "database" / "backups" / "mysql" / "pre_med_mar_014_20261122_175518.sql.gz",
            APP_ROOT / "secure_storage" / "patient_images" / "patient_1" / "patient_1_xray_68f32c6b63c2.png",
        ]
        for p in preserved_paths:
            self.assertTrue(p.is_file() and p.stat().st_size > 0, f"Physical file missing or empty: {p}")

    def test_env_examples_contain_only_placeholders_never_real_secrets(self):
        sensitive_keys = {
            "SECRET_KEY",
            "JWT_SECRET_KEY",
            "JWT_SECRET",
            "DB_PASSWORD",
            "SMTP_PASSWORD",
            "OPENROUTER_PRIMARY_API_KEY",
            "OPENROUTER_SECONDARY_API_KEY",
        }
        for env_ex in [
            PROJECT_PARENT / ".env.example",
            APP_ROOT / ".env.example",
            PROJECT_PARENT / "telemetry_simulator" / ".env.example",
        ]:
            for line in env_ex.read_text(encoding="utf-8").splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#") or "=" not in stripped:
                    continue
                key, val = stripped.split("=", 1)
                if key.strip() in sensitive_keys:
                    self.assertEqual(val.strip(), "", f"{env_ex.name} has non-empty secret placeholder for {key}")

    # ------------------------------------------------------------------
    # 2. Controlled Verification Additions (command_center, inactive user, General Chat)
    # ------------------------------------------------------------------
    def test_command_center_read_only_and_inactive_user_rejected(self):
        cc_user = _make_user(9201, "command_center", 6, is_active=True)
        inactive_doc = _make_user(9202, "doctor", 2, is_active=False)
        patient_rec = {
            "patient_id": 8801,
            "name": "Synthetic ReadOnly Patient",
            "status": "admitted",
            "assigned_doctor": 9102,
            "assigned_nurse": 9104,
            "ews_score": 1,
        }

        cc_tok = self._issue_token(cc_user)
        inactive_tok = self._issue_token(inactive_doc)

        def get_u(uid):
            return {9201: cc_user, 9202: inactive_doc}.get(int(uid))

        with patch("models.user_model.User.get_by_id", side_effect=get_u), \
             patch("models.patient_model.Patient.get_by_id", return_value=patient_rec), \
             patch("services.auth_service.AuthService.is_token_blacklisted", return_value=False), \
             patch("services.auth_service.AuthService.is_token_invalidated_by_password_reset", return_value=False), \
             patch("models.audit_log_model.AuditLog.log", return_value=None):

            # Command center: read allowed, mutations denied
            r_get = self.client.get("/api/v1/patients/8801", headers={"Authorization": f"Bearer {cc_tok}"})
            self.assertEqual(r_get.status_code, 200)

            r_put = self.client.put(
                "/api/v1/patients/8801",
                headers={"Authorization": f"Bearer {cc_tok}"},
                json={"diagnosis": "Unauthorized mutation"},
            )
            self.assertEqual(r_put.status_code, 403)

            r_del = self.client.delete("/api/v1/patients/8801", headers={"Authorization": f"Bearer {cc_tok}"})
            self.assertEqual(r_del.status_code, 403)

            # Inactive user JWT rejected
            r_inact = self.client.get("/api/v1/patients/8801", headers={"Authorization": f"Bearer {inactive_tok}"})
            self.assertEqual(r_inact.status_code, 403)

            # General Chat rejects patient clinical images endpoint when mode=general
            r_gen_img = self.client.get(
                "/api/v1/chatbot/patient/8801/images?mode=general",
                headers={"Authorization": f"Bearer {cc_tok}"},
            )
            self.assertIn(r_gen_img.status_code, (401, 403))

    # ------------------------------------------------------------------
    # 3. Core EWS & Decision Logic Non-Regression (Pure Functions)
    # ------------------------------------------------------------------
    def test_core_ews_and_clinical_decision_logic_preserved(self):
        stable = calculate_ews(respiratory_rate=16, heart_rate=74, systolic_bp=120, temperature=36.8)
        self.assertEqual(stable["total_score"], 0)
        dec_stable = evaluate(stable["total_score"])
        self.assertEqual(dec_stable["condition"], "Stable")
        self.assertEqual(dec_stable["recommendation"], "Fit for HDU Transfer")

        mod = calculate_ews(respiratory_rate=22, heart_rate=102, systolic_bp=110, temperature=38.2)
        self.assertIn(mod["total_score"], (3, 4))
        dec_mod = evaluate(3)
        self.assertEqual(dec_mod["condition"], "Moderate Risk")
        self.assertEqual(dec_mod["recommendation"], "Re-evaluate")

        crit = calculate_ews(respiratory_rate=34, heart_rate=148, systolic_bp=60, temperature=39.8)
        self.assertGreaterEqual(crit["total_score"], 7)
        dec_crit = evaluate(crit["total_score"])
        self.assertEqual(dec_crit["condition"], "Critical")
        self.assertEqual(dec_crit["recommendation"], "Keep in ICU")


if __name__ == "__main__":
    unittest.main()
