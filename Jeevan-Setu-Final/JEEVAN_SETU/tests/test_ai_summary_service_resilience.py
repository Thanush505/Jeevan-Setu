"""
Focused tests for Jeevan Setu Doctor & Nurse Patient Summary AI resilience:
- Strict single-model policy (inclusionai/lingsante-3.1-air-vl)
- Structured provider error metadata (provider_name, limit_source, provider_error, http_status)
- Short cooldown on single-model upstream 429 so manual retries aren't blocked for 45s
- Retry-After header handling & key-scoped 429 backoff
- Auth failure (401), provider unavailable (503), and socket timeout handling
- Active medications rendered into controlled patient context
- Doctor vs. Nurse summary framing & RBAC isolation
"""

import io
import json
import os
import urllib.error
import unittest
from unittest.mock import patch

from app import create_app
from chatbot.services import openrouter_service as ors
from chatbot.services import chatbot_engine as ce


def _fake_resp(payload_dict, status=200):
    class _R:
        def __init__(self):
            self.status = status
            self._b = json.dumps(payload_dict).encode("utf-8")

        def read(self):
            return self._b

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    return _R()


def _http_err(code, body_dict, headers=None):
    return urllib.error.HTTPError(
        ors.OPENROUTER_ENDPOINT,
        code,
        f"HTTP {code}",
        headers or {},
        io.BytesIO(json.dumps(body_dict).encode("utf-8")),
    )


class TestAiSummaryServiceResilience(unittest.TestCase):
    MODEL = "inclusionai/lingsante-3.1-air-vl"

    def setUp(self):
        ors.reset_model_cooldowns()
        self._env = patch.dict(
            os.environ,
            {
                "OPENROUTER_ENABLED": "true",
                "OPENROUTER_PRIMARY_API_KEY": "sk-or-test-primary-key",
                "OPENROUTER_SECONDARY_API_KEY": "sk-or-test-secondary-key",
                "OPENROUTER_MODEL": self.MODEL,
                "OPENROUTER_MODEL_FALLBACK_ENABLED": "false",
                "OPENROUTER_MAX_RETRIES_PER_MODEL": "1",
                "OPENROUTER_MODEL_COOLDOWN_SECONDS": "45",
            },
            clear=False,
        )
        self._env.start()
        self.addCleanup(self._env.stop)

    def test_default_timeout_is_30s(self):
        with patch.dict(os.environ, {"OPENROUTER_TIMEOUT_SECONDS": ""}, clear=False):
            self.assertEqual(ors.get_openrouter_timeout(), 30)

    def test_doctor_and_nurse_context_include_medications_and_role_framing(self):
        ctx = {
            "patient": {"patient_id": 1, "name": "Rajesh Kumar", "age": 58, "gender": "Male", "ward_type": "ICU", "bed_number": "ICU-01"},
            "latest_vitals": {"heart_rate": 102, "spo2": 93, "blood_pressure_sys": 110, "blood_pressure_dia": 70, "respiratory_rate": 22, "temperature": 37.8},
            "ews": {"score": 5, "risk_level": "HIGH"},
            "recommendation": {"recommendation_text": "Keep in ICU", "reason": "High EWS"},
            "alerts": [{"alert_type": "HIGH_EWS", "title": "High EWS Alert", "message": "EWS reached 5", "status": "ACTIVE"}],
            "medications": [
                {
                    "order_id": 10,
                    "medication_name": "Piperacillin-Tazobactam",
                    "dose": "4.5",
                    "dosage_unit": "g",
                    "route": "IV",
                    "frequency": "q8h",
                    "status": "active",
                    "instructions": "Infuse over 30 minutes",
                }
            ],
        }
        doc_ctx = ors.build_controlled_patient_context(ctx, user_role="doctor", user_question="Give patient summary")
        nurse_ctx = ors.build_controlled_patient_context(ctx, user_role="nurse", user_question="Give nursing summary")

        self.assertIn("ACTIVE MEDICATION ORDERS (MAR)", doc_ctx)
        self.assertIn("Piperacillin-Tazobactam", doc_ctx)
        self.assertIn("SUMMARY FOCUS (DOCTOR)", doc_ctx)
        self.assertNotIn("Active MAR medication orders/dosages", doc_ctx)

        self.assertIn("ACTIVE MEDICATION ORDERS (MAR)", nurse_ctx)
        self.assertIn("Piperacillin-Tazobactam", nurse_ctx)
        self.assertIn("SUMMARY FOCUS (NURSE)", nurse_ctx)
        self.assertIn("CANNOT approve transfers", nurse_ctx)

    def test_upstream_429_preserves_provider_metadata_and_uses_short_cooldown(self):
        err_body = {
            "error": {
                "message": "Provider returned error",
                "code": 429,
                "metadata": {
                    "raw": "google/gemma-4-31b-it:free is temporarily rate-limited upstream. Please retry shortly.",
                    "provider_name": "Google AI Studio",
                    "limit_source": "upstream_provider_shared_pool",
                    "remedy_hint": "Retry shortly or add BYOK key.",
                },
            }
        }
        seen_models = []

        def fake_urlopen(req, timeout=30):
            body = json.loads(req.data.decode("utf-8"))
            seen_models.append(body["model"])
            raise _http_err(429, err_body)

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            ok, msg, meta = ors.query_openrouter_gemini(
                "Summarize patient vitals and medications.",
                patient_context={"patient": {"patient_id": 1, "name": "Test"}, "latest_vitals": {"heart_rate": 88}},
                user_role="doctor",
                mode="patient",
            )

        self.assertFalse(ok)
        self.assertEqual(set(seen_models), {self.MODEL})
        self.assertEqual(meta["requested_model"], self.MODEL)
        self.assertIsNone(meta["actual_model"])
        self.assertEqual(meta["http_status"], 429)
        self.assertEqual(meta["provider_name"], "Google AI Studio")
        self.assertEqual(meta["limit_source"], "upstream_provider_shared_pool")
        self.assertIn("Google AI Studio", msg)
        self.assertIn("429", msg)
        # Cooldown should be <= 5.0s instead of 45.0s in strict single-model mode
        rem = ors.get_cooldown_remaining(self.MODEL, "*")
        self.assertGreater(rem, 0.0)
        self.assertLessEqual(rem, 5.1)

    def test_auth_error_401_does_not_switch_models_or_fabricate_response(self):
        err_body = {"error": {"message": "Invalid API key", "code": 401}}
        with patch("urllib.request.urlopen", side_effect=_http_err(401, err_body)):
            ok, msg, meta = ors.query_openrouter_gemini(
                "Give clinical summary",
                patient_context={"patient": {"patient_id": 1, "name": "Test"}},
                user_role="nurse",
                mode="patient",
            )
        self.assertFalse(ok)
        self.assertEqual(meta["error"], "auth_error")
        self.assertEqual(meta["http_status"], 401)
        self.assertEqual(meta["requested_model"], self.MODEL)
        self.assertIsNone(meta["actual_model"])
        self.assertIn("authentication", msg.lower())

    def test_503_and_timeout_return_clean_errors(self):
        with patch("urllib.request.urlopen", side_effect=_http_err(503, {"error": {"message": "Upstream unavailable"}})):
            ok, _, meta = ors.query_openrouter_gemini("Summarize", mode="general")
        self.assertFalse(ok)
        self.assertEqual(meta["error"], "server_error")
        self.assertEqual(meta["http_status"], 503)

        ors.reset_model_cooldowns()
        with patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")), \
             patch("chatbot.services.openrouter_service.time.sleep"):
            ok, msg, meta = ors.query_openrouter_gemini("Summarize", mode="general")
        self.assertFalse(ok)
        self.assertEqual(meta["error"], "timeout")
        self.assertIn("timeout", msg.lower())

    def test_retry_after_header_parsed_and_respected(self):
        err_body = {"error": {"message": "Rate limit exceeded"}}
        with patch(
            "urllib.request.urlopen",
            side_effect=_http_err(429, err_body, headers={"Retry-After": "12"}),
        ):
            ok, _, meta = ors.query_openrouter_gemini("Summarize", mode="general")
        self.assertFalse(ok)
        self.assertEqual(meta["http_status"], 429)
        self.assertEqual(meta["retry_after"], 12.0)

    def test_valid_response_succeeds_for_doctor_and_nurse_without_fallback(self):
        seen_roles = []

        def fake_urlopen(req, timeout=30):
            body = json.loads(req.data.decode("utf-8"))
            self.assertEqual(body["model"], self.MODEL)
            self.assertEqual(timeout, 30)
            sys_text = "\n".join(m["content"] for m in body["messages"] if m["role"] == "system")
            if "SUMMARY FOCUS (DOCTOR)" in sys_text:
                seen_roles.append("doctor")
                content = "Comprehensive clinical summary: EWS is 5 (HIGH), HR 102 bpm, active Piperacillin-Tazobactam IV q8h, keep in ICU."
            else:
                seen_roles.append("nurse")
                content = "Nursing summary: Current observations show EWS 5, HR 102 bpm; monitor SpO2, administer scheduled Piperacillin-Tazobactam IV q8h, escalate alerts."
            return _fake_resp({"model": self.MODEL, "choices": [{"message": {"content": content}}]})

        ctx = {
            "patient": {"patient_id": 1, "name": "Rajesh Kumar"},
            "latest_vitals": {"heart_rate": 102, "spo2": 93},
            "ews": {"score": 5, "risk_level": "HIGH"},
            "medications": [{"medication_name": "Piperacillin-Tazobactam", "dose": "4.5", "dosage_unit": "g", "route": "IV", "frequency": "q8h", "status": "active"}],
        }
        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            ok_d, txt_d, meta_d = ors.query_openrouter_gemini("Give patient summary", patient_context=ctx, user_role="doctor", mode="patient")
            ok_n, txt_n, meta_n = ors.query_openrouter_gemini("Give nursing summary", patient_context=ctx, user_role="nurse", mode="patient")

        self.assertTrue(ok_d)
        self.assertTrue(ok_n)
        self.assertEqual(seen_roles, ["doctor", "nurse"])
        self.assertEqual(meta_d["actual_model"], self.MODEL)
        self.assertEqual(meta_n["actual_model"], self.MODEL)
        self.assertFalse(meta_d["is_fallback"])
        self.assertFalse(meta_n["is_fallback"])
        self.assertIn("Piperacillin-Tazobactam", txt_d)
        self.assertIn("Piperacillin-Tazobactam", txt_n)

    def test_large_and_missing_context_do_not_crash(self):
        with patch("urllib.request.urlopen", return_value=_fake_resp({
            "model": self.MODEL,
            "choices": [{"message": {"content": "Summary grounded in available EHR context; unrecorded fields noted."}}],
        })):
            ok_empty, _, _ = ors.query_openrouter_gemini("Give summary", patient_context={}, user_role="doctor", mode="patient")
            large_meds = [{"medication_name": f"Med{i}", "dose": "10", "dosage_unit": "mg", "route": "PO", "frequency": "OD", "status": "active", "instructions": "x" * 300} for i in range(40)]
            ok_large, _, _ = ors.query_openrouter_gemini("Give summary", patient_context={"patient": {"patient_id": 1, "name": "Test"}, "medications": large_meds}, user_role="doctor", mode="patient")
        self.assertTrue(ok_empty)
        self.assertTrue(ok_large)

    def test_chatbot_routes_propagate_error_metadata_and_rbac(self):
        app = create_app()
        app.config["TESTING"] = True
        client = app.test_client()

        # Unauthenticated summary & message rejected with 401 (require_auth bypasses TESTING legacy helper)
        self.assertEqual(client.get("/chatbot/patient/1/summary").status_code, 401)
        self.assertEqual(client.post("/chatbot/message", json={"message": "hi", "mode": "general", "require_auth": True}).status_code, 401)

        # Authenticated doctor & nurse mock error propagation through /chatbot/message
        err_body = {
            "error": {
                "message": "Provider returned error",
                "code": 429,
                "metadata": {
                    "raw": "google/gemma-4-31b-it:free is temporarily rate-limited upstream.",
                    "provider_name": "Google AI Studio",
                    "limit_source": "upstream_provider_shared_pool",
                },
            }
        }
        def _raise_429(*a, **kw):
            raise _http_err(429, err_body, headers={"Retry-After": "6"})

        with patch("urllib.request.urlopen", side_effect=_raise_429) as mock_open:
            res = client.post("/chatbot/message", json={"message": "Explain EWS score", "mode": "general"})
        # Must preserve HTTP 429 (not mask as 503), set Retry-After, and NOT rotate keys on shared pool limit
        self.assertEqual(res.status_code, 429)
        self.assertEqual(res.headers.get("Retry-After"), "6")
        self.assertEqual(mock_open.call_count, 1)
        data = res.get_json()
        self.assertFalse(data["success"])
        self.assertEqual(data["requested_model"], self.MODEL)
        self.assertIsNone(data["actual_model"])
        self.assertEqual(data["http_status"], 429)
        self.assertEqual(data["provider_name"], "Google AI Studio")
        self.assertEqual(data["limit_source"], "upstream_provider_shared_pool")

        # HTTP 503 -> 503
        ors.reset_model_cooldowns()
        def _raise_503(*a, **kw):
            raise _http_err(503, {"error": {"message": "Upstream service unavailable", "code": 503}})
        with patch("urllib.request.urlopen", side_effect=_raise_503), \
             patch("chatbot.services.openrouter_service.time.sleep"):
            r503 = client.post("/chatbot/message", json={"message": "Explain EWS score", "mode": "general"})
        self.assertEqual(r503.status_code, 503)
        self.assertEqual(r503.get_json()["http_status"], 503)

        # HTTP 502 -> 502
        ors.reset_model_cooldowns()
        def _raise_502(*a, **kw):
            raise _http_err(502, {"error": {"message": "Bad gateway", "code": 502}})
        with patch("urllib.request.urlopen", side_effect=_raise_502), \
             patch("chatbot.services.openrouter_service.time.sleep"):
            r502 = client.post("/chatbot/message", json={"message": "Explain EWS score", "mode": "general"})
        self.assertEqual(r502.status_code, 502)
        self.assertEqual(r502.get_json()["http_status"], 502)

        # Provider HTTP 401 -> Flask 502 (does not log out user) with json http_status=401
        ors.reset_model_cooldowns()
        def _raise_401(*a, **kw):
            raise _http_err(401, {"error": {"message": "Invalid API key", "code": 401}})
        with patch("urllib.request.urlopen", side_effect=_raise_401):
            r401 = client.post("/chatbot/message", json={"message": "Explain EWS score", "mode": "general"})
        self.assertEqual(r401.status_code, 502)
        self.assertEqual(r401.get_json()["http_status"], 401)
        self.assertEqual(r401.get_json()["error_category"], "auth_error")

        # HTTP 200 -> 200 with exact model
        ors.reset_model_cooldowns()
        with patch("urllib.request.urlopen", return_value=_fake_resp({
            "model": self.MODEL,
            "choices": [{"message": {"content": "Early Warning Score (EWS) aggregates vital sign deviations to detect clinical deterioration early."}}],
        })):
            r200 = client.post("/chatbot/message", json={"message": "Explain EWS score", "mode": "general"})
        self.assertEqual(r200.status_code, 200)
        self.assertTrue(r200.get_json()["success"])
        self.assertEqual(r200.get_json()["actual_model"], self.MODEL)

    def test_get_active_medications_returns_list_safely(self):
        res = ce.getActiveMedications(1)
        self.assertIsInstance(res, list)


if __name__ == "__main__":
    unittest.main()
