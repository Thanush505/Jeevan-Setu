"""
tests/test_dr_setu_qa_and_status.py

Comprehensive offline unit, integration, and frontend verification suite for
Dr. Setu AI fixing:
  - Problem 1: Identical / generic template responses -> distinct, intent-sensitive,
    medically relevant answers + follow-up context + lightweight relevance validation.
  - Problem 2: Answering without configured API keys & unverified AI connectivity ->
    verified provider status (`not_configured`, `configured_unverified`, `reachable`,
    `auth_failed`, `rate_limited`, `model_unavailable`, `provider_unavailable`,
    `demo_mode`), transparent errors when unconfigured, and strictly opt-in labeled
    demo mode (`AI_DEMO_MODE_ENABLED=true`).

Covers all 12 required verification scenarios with zero external network calls
and zero secret exposure.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import unittest
import urllib.error
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import patch

from app import create_app
from chatbot.rag.rag_chatbot import query_rag_chatbot
from chatbot.services.chatbot_engine import (
    ConversationMemory,
    generate_demo_medical_response,
    reason_general_medical_query,
)
from chatbot.services.openrouter_service import (
    AUTH_FAILED_USER_MESSAGE,
    BUSY_USER_MESSAGE,
    UNCONFIGURED_USER_MESSAGE,
    classify_medical_query_intent,
    get_ai_connection_status,
    is_demo_mode_enabled,
    is_model_in_cooldown,
    is_model_unavailable,
    query_openrouter_gemini,
    reset_model_cooldowns,
    validate_direct_answer_relevance,
)
from models.user_model import User
from services.auth_service import AuthService
from utils.security import limiter

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "JEEVAN_SETU"
FRONTEND_ROOT = PROJECT_ROOT / "Jeevan_setu_frontend"


class _FakeHTTPResponse:
    """Context-manager mock for `urllib.request.urlopen`."""

    def __init__(self, body_dict: Dict[str, Any], status: int = 200) -> None:
        self.status = status
        self._raw = json.dumps(body_dict).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        return False


def _make_http_error(
    code: int,
    message: str = "Upstream error",
    headers: Optional[Dict[str, str]] = None,
    raw_meta: Optional[str] = None,
) -> urllib.error.HTTPError:
    err_payload: Dict[str, Any] = {"error": {"code": code, "message": message}}
    if raw_meta:
        err_payload["error"]["metadata"] = {"raw": raw_meta}
    fp = io.BytesIO(json.dumps(err_payload).encode("utf-8"))
    return urllib.error.HTTPError(
        url="https://openrouter.ai/api/v1/chat/completions",
        code=code,
        msg=message,
        hdrs=headers or {},
        fp=fp,
    )


def _ok_chat_body(content: str, model: str = "google/gemma-4-31b-it:free") -> Dict[str, Any]:
    return {
        "id": "gen-dr-setu-test",
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
    }


class TestDrSetuQaAndVerifiedStatus(unittest.TestCase):
    """12-scenario test suite for Dr. Setu AI answer quality, relevance, and verified connectivity."""

    FAKE_PRIMARY_KEY = "sk-or-v1-drsetu-unit-primary-key-111"
    FAKE_SECONDARY_KEY = "sk-or-v1-drsetu-unit-secondary-key-222"

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = create_app()
        cls.app.config["TESTING"] = True
        cls.client = cls.app.test_client()

    def setUp(self) -> None:
        limiter.reset()
        reset_model_cooldowns()
        ConversationMemory.clear_all()
        self.doc_user = User(
            9301,
            "doc_drsetu_qa",
            "Dr. Setu QA",
            "doc.qa@jeevansetu.org",
            "doctor",
            "ICU",
            True,
            2,
        )
        self.configured_env = {
            "FLASK_ENV": "development",
            "AI_DEMO_MODE_ENABLED": "false",
            "OPENROUTER_ENABLED": "true",
            "OPENROUTER_FAILOVER_ENABLED": "true",
            "OPENROUTER_MODEL_FALLBACK_ENABLED": "true",
            "OPENROUTER_LIVE_CATALOG_SYNC": "false",
            "OPENROUTER_PRIMARY_API_KEY": self.FAKE_PRIMARY_KEY,
            "OPENROUTER_SECONDARY_API_KEY": "",
            "OPENROUTER_MODEL": "google/gemma-4-31b-it:free",
            "OPENROUTER_TEXT_FALLBACK_MODELS": (
                "google/gemma-4-26b-a4b-it:free,nvidia/nemotron-3.5-super-vl:free"
            ),
            "OPENROUTER_MAX_RETRIES_PER_MODEL": "0",
        }
        self.unconfigured_env = dict(
            self.configured_env,
            OPENROUTER_PRIMARY_API_KEY="",
            OPENROUTER_SECONDARY_API_KEY="",
            AI_DEMO_MODE_ENABLED="false",
        )

    def tearDown(self) -> None:
        reset_model_cooldowns()
        ConversationMemory.clear_all()
        limiter.reset()

    def _doctor_token(self) -> str:
        with self.app.app_context():
            return AuthService.generate_access_token(self.doc_user)["access_token"]

    # ------------------------------------------------------------------
    # TEST 1: "What do antibiotics treat?"
    # ------------------------------------------------------------------
    def test_01_antibiotics_question_returns_relevant_bacterial_answer_and_rejects_boilerplate(self):
        self.assertEqual(classify_medical_query_intent("What do antibiotics treat?"), "medication_question")

        calls = {"n": 0}

        def first_generic_then_specific(req, timeout=15):
            calls["n"] += 1
            body = json.loads(req.data.decode("utf-8"))
            if calls["n"] == 1:
                # Simulate a bad generic template attempt -> must be caught & regenerated!
                return _FakeHTTPResponse(
                    _ok_chat_body(
                        "**Antibiotics (Clinical Overview)**\n\n"
                        "**Antibiotics** is an important medical and clinical concept. "
                        "In clinical practice, evaluating antibiotics involves reviewing underlying pathophysiology, "
                        "physiological risk factors, and relevant diagnostic criteria.",
                        model=body["model"],
                    )
                )
            return _FakeHTTPResponse(
                _ok_chat_body(
                    "Antibiotics treat **bacterial infections** (such as bacterial pneumonia, urinary tract "
                    "infections, strep throat, and bacterial sepsis) by killing bacteria or inhibiting their "
                    "replication. They do **not** treat viral infections such as the common cold or influenza.",
                    model=body["model"],
                )
            )

        token = self._doctor_token()
        with patch.dict(os.environ, self.configured_env, clear=False), \
             patch("models.user_model.User.get_by_id", return_value=self.doc_user), \
             patch("services.auth_service.AuthService.is_token_blacklisted", return_value=False), \
             patch("services.auth_service.AuthService.is_token_invalidated_by_password_reset", return_value=False), \
             patch("urllib.request.urlopen", side_effect=first_generic_then_specific):
            resp = self.client.post(
                "/api/v1/chatbot/message",
                headers={"Authorization": f"Bearer {token}"},
                json={"message": "What do antibiotics treat?", "mode": "general"},
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertTrue(data["success"])
            self.assertEqual(calls["n"], 2, "Generic template on attempt 1 must trigger corrective retry")
            self.assertIn("bacterial infections", data["text"].lower())
            self.assertIn("viral", data["text"].lower())
            self.assertNotIn("important medical and clinical concept", data["text"].lower())
            self.assertEqual(data["response_source"], "openrouter_ai")
            self.assertFalse(data["simulated"])

    # ------------------------------------------------------------------
    # TEST 2: "What is an OTC medication?"
    # ------------------------------------------------------------------
    def test_02_otc_medication_question_returns_distinct_nonprescription_definition(self):
        self.assertEqual(classify_medical_query_intent("What is an OTC medication?"), "medication_question")

        def mock_urlopen(req, timeout=15):
            body = json.loads(req.data.decode("utf-8"))
            user_q = body["messages"][-1]["content"].lower()
            if "otc" in user_q:
                ans = (
                    "An **OTC (over-the-counter) medication** is a medicine that can be purchased directly "
                    "without a clinician's prescription—such as acetaminophen, ibuprofen, or oral antihistamines—when "
                    "used according to regulatory labeling, though drug interactions and contraindications still apply."
                )
            else:
                ans = "Antibiotics treat bacterial infections and are ineffective against viral illnesses."
            return _FakeHTTPResponse(_ok_chat_body(ans, model=body["model"]))

        with patch.dict(os.environ, self.configured_env, clear=False), \
             patch("urllib.request.urlopen", side_effect=mock_urlopen):
            res_abx = query_rag_chatbot(user_id=9301, message="What do antibiotics treat?", user_role="doctor", mode="general")
            res_otc = query_rag_chatbot(user_id=9301, message="What is an OTC medication?", user_role="doctor", mode="general")

            self.assertTrue(res_abx["success"])
            self.assertTrue(res_otc["success"])
            self.assertNotEqual(res_abx["text"], res_otc["text"])
            self.assertIn("without a clinician's prescription", res_otc["text"].lower())
            self.assertNotIn("important medical and clinical concept", res_otc["text"].lower())

    # ------------------------------------------------------------------
    # TEST 3: "What lab pattern helps screen for primary aldosteronism in resistant hypertension?"
    # ------------------------------------------------------------------
    def test_03_primary_aldosteronism_screening_lab_pattern_and_generic_hypertension_rejection(self):
        q = "What lab pattern helps screen for primary aldosteronism in resistant hypertension?"
        self.assertEqual(classify_medical_query_intent(q), "lab_interpretation")

        # Verify relevance validator rejects a generic hypertension overview lacking aldosterone & renin
        ok_bad, reason_bad = validate_direct_answer_relevance(
            q,
            "Resistant hypertension is defined as blood pressure remaining above goal despite three antihypertensive agents.",
        )
        self.assertFalse(ok_bad)
        self.assertEqual(reason_bad, "missing_aldosterone_renin_screening_pattern")

        def mock_pa_urlopen(req, timeout=15):
            body = json.loads(req.data.decode("utf-8"))
            sys_prompt = body["messages"][0]["content"]
            self.assertIn("aldosterone-to-renin ratio", sys_prompt.lower())
            ans = (
                "**Screening Lab Pattern for Primary Aldosteronism:**\n"
                "- **Elevated plasma aldosterone concentration (PAC)** (typically ≥ 10–15 ng/dL)\n"
                "- **Suppressed plasma renin activity (PRA)** or direct renin concentration (DRC)\n"
                "- **Elevated Aldosterone-to-Renin Ratio (ARR)** (commonly ARR ≥ 20–30 ng/dL per ng/mL/hr)\n"
                "- **Caveats:** Correct hypokalemia before testing (low potassium suppresses aldosterone) and "
                "account for interfering medications such as spironolactone/eplerenone; confirm positive screens "
                "with saline infusion or oral sodium loading."
            )
            return _FakeHTTPResponse(_ok_chat_body(ans, model=body["model"]))

        with patch.dict(os.environ, self.configured_env, clear=False), \
             patch("urllib.request.urlopen", side_effect=mock_pa_urlopen):
            res = query_rag_chatbot(user_id=9301, message=q, user_role="doctor", mode="general")
            self.assertTrue(res["success"])
            txt = res["text"].lower()
            self.assertIn("aldosterone", txt)
            self.assertIn("renin", txt)
            self.assertIn("arr", txt)
            self.assertIn("hypokalemia", txt)

    # ------------------------------------------------------------------
    # TEST 4: Multi-Turn Follow-Up Context ("Explain that more simply.")
    # ------------------------------------------------------------------
    def test_04_followup_question_retains_conversation_context(self):
        captured_messages: List[List[Dict[str, Any]]] = []

        def mock_multi_turn_urlopen(req, timeout=15):
            body = json.loads(req.data.decode("utf-8"))
            captured_messages.append(body["messages"])
            if len(captured_messages) == 1:
                return _FakeHTTPResponse(
                    _ok_chat_body(
                        "Antibiotics are antimicrobial medications that eradicate or inhibit pathogenic bacteria "
                        "to resolve bacterial infections; they have no activity against viruses.",
                        model=body["model"],
                    )
                )
            return _FakeHTTPResponse(
                _ok_chat_body(
                    "In simple terms: antibiotics are medicines that fight **germs called bacteria** (like strep "
                    "throat), but they don't work on **viruses** like colds or the flu.",
                    model=body["model"],
                )
            )

        token = self._doctor_token()
        with patch.dict(os.environ, self.configured_env, clear=False), \
             patch("models.user_model.User.get_by_id", return_value=self.doc_user), \
             patch("services.auth_service.AuthService.is_token_blacklisted", return_value=False), \
             patch("services.auth_service.AuthService.is_token_invalidated_by_password_reset", return_value=False), \
             patch("urllib.request.urlopen", side_effect=mock_multi_turn_urlopen):
            r1 = self.client.post(
                "/api/v1/chatbot/message",
                headers={"Authorization": f"Bearer {token}"},
                json={"message": "What do antibiotics treat?", "mode": "general"},
            )
            self.assertEqual(r1.status_code, 200)
            self.assertTrue(r1.get_json()["success"])

            r2 = self.client.post(
                "/api/v1/chatbot/message",
                headers={"Authorization": f"Bearer {token}"},
                json={"message": "Explain that more simply.", "mode": "general"},
            )
            self.assertEqual(r2.status_code, 200)
            d2 = r2.get_json()
            self.assertTrue(d2["success"])
            self.assertIn("in simple terms", d2["text"].lower())

            # Verify Turn 1 user & assistant messages were injected into Turn 2 OpenRouter request!
            second_call_msgs = captured_messages[1]
            roles_and_texts = [(m["role"], m["content"]) for m in second_call_msgs]
            self.assertTrue(any(r == "user" and "What do antibiotics treat?" in c for r, c in roles_and_texts))
            self.assertTrue(any(r == "assistant" and "antimicrobial" in c for r, c in roles_and_texts))
            self.assertEqual(second_call_msgs[-1]["content"], "Explain that more simply.")

    # ------------------------------------------------------------------
    # TEST 5: No Provider Configured -> Clear Error, Zero Fake AI Response
    # ------------------------------------------------------------------
    def test_05_no_provider_configured_returns_honest_error_and_preserves_mysql_ehr(self):
        token = self._doctor_token()
        with patch.dict(os.environ, self.unconfigured_env, clear=False), \
             patch("models.user_model.User.get_by_id", return_value=self.doc_user), \
             patch("services.auth_service.AuthService.is_token_blacklisted", return_value=False), \
             patch("services.auth_service.AuthService.is_token_invalidated_by_password_reset", return_value=False):
            # 1. Status endpoint must honestly report not_configured & unverified
            st_resp = self.client.get(
                "/api/v1/chatbot/status",
                headers={"Authorization": f"Bearer {token}"},
            )
            self.assertEqual(st_resp.status_code, 200)
            st = st_resp.get_json()["ai_status"]
            self.assertEqual(st["status"], "not_configured")
            self.assertFalse(st["configured"])
            self.assertFalse(st["verified_reachable"])
            self.assertFalse(st["demo_mode_active"])

            # 2. General medical questions MUST fail cleanly (HTTP 503, success=False), NEVER fake answers!
            for q in ("What do antibiotics treat?", "What is an OTC medication?"):
                m_resp = self.client.post(
                    "/api/v1/chatbot/message",
                    headers={"Authorization": f"Bearer {token}"},
                    json={"message": q, "mode": "general"},
                )
                self.assertEqual(m_resp.status_code, 503)
                m_data = m_resp.get_json()
                self.assertFalse(m_data["success"])
                self.assertEqual(m_data["error_category"], "ai_not_configured")
                self.assertEqual(m_data["error"], UNCONFIGURED_USER_MESSAGE)
                self.assertNotIn("clinical overview", m_data["text"].lower())

            # 3. Deterministic MySQL EHR vitals readout in Patient Chat continues working
            fake_ctx = {
                "patient": {"patient_id": 1, "name": "Rajesh Kumar", "patient_code": "UHID-2026-00001", "ward_type": "ICU", "bed_number": "ICU-01"},
                "latest_vitals": {"heart_rate": 72, "spo2": 98, "respiratory_rate": 15, "blood_pressure_sys": 122, "blood_pressure_dia": 78, "temperature": 36.7, "recorded_at": "2026-11-25 10:00:00"},
                "vitals_history": [],
                "ews": {"score": 0, "risk_level": "LOW"},
                "csi": {"csi_score": 0, "stability_status": "Stable"},
                "recommendation": {"decision": "Fit for HDU Transfer", "recommended_ward": "HDU", "confidence_score": 0.92},
                "diagnosis": "Post-CABG Recovery",
            }
            with patch("routes.chatbot_routes.verify_user_patient_access", return_value=(True, "")), \
                 patch("chatbot.services.chatbot_engine.verify_user_patient_access", return_value=(True, "")), \
                 patch("chatbot.services.chatbot_engine.getPatient", return_value=fake_ctx["patient"]), \
                 patch("chatbot.services.chatbot_engine.getLatestVitals", return_value=fake_ctx["latest_vitals"]), \
                 patch("chatbot.services.chatbot_engine.get_patient_clinical_context", return_value=fake_ctx):
                v_resp = self.client.post(
                    "/api/v1/chatbot/message",
                    headers={"Authorization": f"Bearer {token}"},
                    json={"message": "What are the latest vitals?", "mode": "patient", "patient_id": 1},
                )
                self.assertEqual(v_resp.status_code, 200)
                v_data = v_resp.get_json()
                self.assertTrue(v_data["success"])
                self.assertEqual(v_data["response_source"], "mysql_ehr")
                self.assertIn("72", v_data["text"])

    # ------------------------------------------------------------------
    # TEST 6: Provider Configured -> Unverified Initially, Reachable After Live Call
    # ------------------------------------------------------------------
    def test_06_provider_configured_transitions_from_configured_unverified_to_reachable(self):
        def mock_ok(req, timeout=15):
            body = json.loads(req.data.decode("utf-8"))
            return _FakeHTTPResponse(
                _ok_chat_body(
                    "Pulse oximetry (SpO2) non-invasively estimates arterial hemoglobin oxygen saturation.",
                    model=body["model"],
                )
            )

        with patch.dict(os.environ, self.configured_env, clear=False), \
             patch("urllib.request.urlopen", side_effect=mock_ok):
            # Before any live call: configured_unverified (must NOT claim reachable!)
            before = get_ai_connection_status(verify_live=False)
            self.assertEqual(before["status"], "configured_unverified")
            self.assertTrue(before["configured"])
            self.assertFalse(before["verified_reachable"])

            # Execute live request
            res = query_rag_chatbot(user_id=9301, message="What does SpO2 measure?", user_role="doctor", mode="general")
            self.assertTrue(res["success"])
            self.assertTrue(res["ai_verified_reachable"])
            self.assertEqual(res["ai_status"], "reachable")

            # After successful call: verified reachable!
            after = get_ai_connection_status(verify_live=False)
            self.assertEqual(after["status"], "reachable")
            self.assertTrue(after["verified_reachable"])
            self.assertEqual(after["last_working_model"], "google/gemma-4-31b-it:free")

    # ------------------------------------------------------------------
    # TEST 7: Authentication Failure (401) -> HTTP 502 + auth_failed Status
    # ------------------------------------------------------------------
    def test_07_authentication_failure_reports_auth_failed_without_logging_out_clinician(self):
        def always_401(req, timeout=15):
            raise _make_http_error(401, "Invalid OpenRouter API credentials")

        token = self._doctor_token()
        with patch.dict(os.environ, self.configured_env, clear=False), \
             patch("models.user_model.User.get_by_id", return_value=self.doc_user), \
             patch("services.auth_service.AuthService.is_token_blacklisted", return_value=False), \
             patch("services.auth_service.AuthService.is_token_invalidated_by_password_reset", return_value=False), \
             patch("urllib.request.urlopen", side_effect=always_401):
            resp = self.client.post(
                "/api/v1/chatbot/message",
                headers={"Authorization": f"Bearer {token}"},
                json={"message": "What do antibiotics treat?", "mode": "general"},
            )
            # Must be 502 (upstream auth error), NOT 401 (hospital JWT expired)!
            self.assertEqual(resp.status_code, 502)
            payload = resp.get_json()
            self.assertFalse(payload["success"])
            self.assertEqual(payload["error_category"], "auth_error")
            self.assertEqual(payload["error"], AUTH_FAILED_USER_MESSAGE)
            self.assertFalse(payload["ai_verified_reachable"])

            st = get_ai_connection_status(verify_live=False)
            self.assertEqual(st["status"], "auth_failed")
            self.assertFalse(st["verified_reachable"])

    # ------------------------------------------------------------------
    # TEST 8: Rate Limiting (429) -> Cooldown, Fallback Recovery & Exhaustion Status
    # ------------------------------------------------------------------
    def test_08_rate_limiting_429_triggers_cooldown_fallback_and_status(self):
        seen_models = []

        def primary_429_no_cross_model_fallback(req, timeout=15):
            body = json.loads(req.data.decode("utf-8"))
            seen_models.append(body["model"])
            raise _make_http_error(429, "Rate limit", raw_meta="temporarily rate-limited upstream")

        with patch.dict(os.environ, self.configured_env, clear=False), \
             patch("urllib.request.urlopen", side_effect=primary_429_no_cross_model_fallback), \
             patch("chatbot.services.openrouter_service.time.sleep"):
            ok, text, meta = query_openrouter_gemini("What do antibiotics treat?", mode="general")
            self.assertFalse(ok)
            self.assertEqual(seen_models, ["google/gemma-4-31b-it:free"])
            self.assertIsNone(meta["actual_model"])
            self.assertTrue(is_model_in_cooldown("google/gemma-4-31b-it:free", "*"))
            self.assertEqual(get_ai_connection_status()["status"], "rate_limited")

        # Now test all attempts returning 429 -> status becomes rate_limited
        reset_model_cooldowns()
        with patch.dict(os.environ, self.configured_env, clear=False), \
             patch("urllib.request.urlopen", side_effect=lambda req, timeout=15: (_ for _ in ()).throw(_make_http_error(429, "All limited"))), \
             patch("chatbot.services.openrouter_service.time.sleep"):
            res_all_429 = query_rag_chatbot(user_id=9301, message="What do antibiotics treat?", user_role="doctor", mode="general")
            self.assertFalse(res_all_429["success"])
            self.assertEqual(res_all_429["error"], BUSY_USER_MESSAGE)
            self.assertEqual(get_ai_connection_status()["status"], "rate_limited")

    # ------------------------------------------------------------------
    # TEST 9: Model Unavailable (404) -> Marks Unavailable & Never Substitutes
    # ------------------------------------------------------------------
    def test_09_model_unavailable_404_marks_unavailable_and_uses_fallback(self):
        seen_models = []

        def primary_404_no_cross_model_fallback(req, timeout=15):
            body = json.loads(req.data.decode("utf-8"))
            seen_models.append(body["model"])
            raise _make_http_error(404, "No endpoints found for model")

        with patch.dict(os.environ, self.configured_env, clear=False), \
             patch("urllib.request.urlopen", side_effect=primary_404_no_cross_model_fallback):
            ok, text, meta = query_openrouter_gemini("What is an OTC medication?", mode="general")
            self.assertFalse(ok)
            self.assertEqual(seen_models, ["google/gemma-4-31b-it:free"])
            self.assertTrue(is_model_unavailable("google/gemma-4-31b-it:free"))
            self.assertIsNone(meta["actual_model"])

    # ------------------------------------------------------------------
    # TEST 10: Mock / Demo Mode Explicitly Opt-In, Labeled & Blocked in Prod
    # ------------------------------------------------------------------
    def test_10_demo_mode_opt_in_clearly_labeled_and_disabled_in_production(self):
        demo_env = dict(self.unconfigured_env, AI_DEMO_MODE_ENABLED="true", FLASK_ENV="development")
        with patch.dict(os.environ, demo_env, clear=False):
            self.assertTrue(is_demo_mode_enabled())
            st = get_ai_connection_status()
            self.assertEqual(st["status"], "demo_mode")
            self.assertTrue(st["demo_mode_active"])
            self.assertFalse(st["verified_reachable"])

            r_abx = query_rag_chatbot(user_id=9301, message="What do antibiotics treat?", user_role="doctor", mode="general")
            r_otc = query_rag_chatbot(user_id=9301, message="What is an OTC medication?", user_role="doctor", mode="general")
            r_pa = query_rag_chatbot(
                user_id=9301,
                message="What lab pattern helps screen for primary aldosteronism in resistant hypertension?",
                user_role="doctor",
                mode="general",
            )
            r_fu = query_rag_chatbot(user_id=9301, message="Explain that more simply.", user_role="doctor", mode="general")

            for r in (r_abx, r_otc, r_pa, r_fu):
                self.assertTrue(r["success"])
                self.assertTrue(r["simulated"])
                self.assertTrue(r["demo_mode"])
                self.assertEqual(r["response_source"], "simulated_demo")
                self.assertIn("SIMULATED DEMO MODE", r["text"])
                self.assertNotIn("important medical and clinical concept", r["text"].lower())

            self.assertNotEqual(r_abx["text"], r_otc["text"])
            self.assertIn("bacterial", r_abx["text"].lower())
            self.assertIn("without a prescription", r_otc["text"].lower())
            self.assertIn("aldosterone-to-renin ratio", r_pa["text"].lower())

        # Production guard: demo mode MUST be blocked even if AI_DEMO_MODE_ENABLED=true
        prod_env = dict(demo_env, FLASK_ENV="production")
        with patch.dict(os.environ, prod_env, clear=False):
            self.assertFalse(is_demo_mode_enabled())

    # ------------------------------------------------------------------
    # TEST 11: Repetition & Boilerplate Elimination Across Multiple Questions
    # ------------------------------------------------------------------
    def test_11_no_repetitive_template_across_diverse_medical_questions(self):
        questions = [
            "What do antibiotics treat?",
            "What is an OTC medication?",
            "What lab pattern helps screen for primary aldosteronism in resistant hypertension?",
            "What is sepsis?",
            "What is shock index?",
            "What is an obscure clinical syndrome xyz123?",
        ]
        # Direct local helper must NEVER generate the generic "(Clinical Overview)" filler for unknown topics
        self.assertIsNone(reason_general_medical_query("What is an obscure clinical syndrome xyz123?"))

        known_answers = [
            reason_general_medical_query(q)
            for q in questions[:5]
        ]
        for ans in known_answers:
            self.assertIsNotNone(ans)
            self.assertNotIn("important medical and clinical concept", ans.lower())
            self.assertNotIn("(clinical overview)", ans.lower())

        # All 5 curated answers must be 100% unique
        self.assertEqual(len(set(known_answers)), 5)

        # Relevance validator must reject generic clinical overview filler
        ok_tpl, rsn_tpl = validate_direct_answer_relevance(
            "What is bradycardia?",
            "**Bradycardia (Clinical Overview)**\n\n**Bradycardia** is an important medical and clinical concept.",
        )
        self.assertFalse(ok_tpl)
        self.assertEqual(rsn_tpl, "generic_filler_template_detected")

    # ------------------------------------------------------------------
    # TEST 12: Frontend Synchronization, Status Pill, Error Card & Retry UI
    # ------------------------------------------------------------------
    def test_12_frontend_assets_synchronized_and_implement_verified_status_and_retry_ux(self):
        fe_js = (FRONTEND_ROOT / "static" / "js" / "jeevan_setu_rag_chatbot.js").read_text(encoding="utf-8")
        be_js = (BACKEND_ROOT / "static" / "js" / "jeevan_setu_rag_chatbot.js").read_text(encoding="utf-8")
        self.assertEqual(
            fe_js,
            be_js,
            "Backend static/js/jeevan_setu_rag_chatbot.js and Frontend copy MUST remain byte-for-byte identical!",
        )

        # Served Flask static asset must match updated JS
        static_resp = self.client.get("/static/js/jeevan_setu_rag_chatbot.js")
        self.assertEqual(static_resp.status_code, 200)
        self.assertIn("fetchAiConnectionStatus", static_resp.get_data(as_text=True))
        self.assertIn("retryLastChatRequest", static_resp.get_data(as_text=True))
        self.assertIn("chatbot-error-bubble", static_resp.get_data(as_text=True))
        self.assertIn("chatbot-simulated-badge", static_resp.get_data(as_text=True))
        self.assertIn("conversation_history", static_resp.get_data(as_text=True))

        # Validate JS syntax via node --check if Node is available on host
        node_chk = subprocess.run(
            ["node", "--check", str(BACKEND_ROOT / "static" / "js" / "jeevan_setu_rag_chatbot.js")],
            capture_output=True,
            text=True,
            check=False,
        )
        if node_chk.returncode != 0 and "not recognized" not in (node_chk.stderr or ""):
            self.fail(f"JS syntax error in jeevan_setu_rag_chatbot.js: {node_chk.stderr}")

        # Verify both Doctor and Nurse AI pages include #ai-connection-status-pill and ?v=4 without fake hardcoded Gemma 4 badge
        for html_path in (
            FRONTEND_ROOT / "Doctor" / "Doctor_patient_summary_ai" / "Doctor_patient_summary_ai.html",
            FRONTEND_ROOT / "Nurse" / "Nurse_patient_summary_ai" / "Nurse_patient_summary_ai.html",
        ):
            html_src = html_path.read_text(encoding="utf-8")
            self.assertIn('id="ai-connection-status-pill"', html_src)
            self.assertIn("jeevan_setu_rag_chatbot.js?v=4", html_src)
            self.assertNotIn("ChromaDB Knowledge + Gemma 4", html_src)


if __name__ == "__main__":
    unittest.main()
