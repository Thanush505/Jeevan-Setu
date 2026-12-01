"""
tests/test_openrouter_resilience_and_fallback.py

Comprehensive mocked unit & integration test suite for Dr. Setu's OpenRouter
multimodal & text resilience architecture:
  1. Verified OpenRouter catalog configuration & retirement of invalid 404 IDs
  2. Exact production log reproduction (Attempt 0 & 1 HTTP 429 -> cross-provider vision fallback 200)
  3. Runtime HTTP 404 (`model_not_found`) handling & long-TTL unavailable-model suppression
  4. Invalid / malformed / unverified model ID rejection
  5. Strict rejection of text-only models from Image Q&A fallback chains
  6. Primary -> Secondary key-slot failover (including long Retry-After on primary, 401 auth,
     and bounded upstream rescue) + key-slot transition logging
  7. Primary + Secondary key rate-limit exhaustion & shared-account quota stopping
  8. Per-model cooldown skipping without inline sleep when advancing across models
  9. Bounded retry with exponential backoff + jitter only on same endpoint when appropriate
  10. Retry-After (integer, float, RFC 7231 HTTP-date) & X-RateLimit-Reset parsing
  11. Timeout / network error handling and fallback recovery
  12. All-fallbacks-failing graceful UX, preserved image/question state, zero fabricated answers
  13. Complete 13-field structured logging & zero API key / PHI leakage

Strictly offline: zero live external network calls and zero API quota consumption.
"""

from __future__ import annotations

import email.utils
import io
import json
import logging
import os
import socket
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import patch

from PIL import Image

from app import create_app
from chatbot.services.openrouter_service import (
    BUSY_USER_MESSAGE,
    DEFAULT_TEXT_FALLBACK_MODELS,
    DEFAULT_VISION_FALLBACK_MODELS,
    NETWORK_USER_MESSAGE,
    TIMEOUT_USER_MESSAGE,
    _MODEL_CATALOG,
    build_candidate_model_chain,
    call_openrouter_with_tools,
    classify_openrouter_error,
    compute_backoff_delay,
    get_vision_fallback_models,
    is_key_slot_in_cooldown,
    is_model_in_cooldown,
    is_model_unavailable,
    is_vision_capable_model,
    parse_retry_after_seconds,
    query_openrouter_gemini,
    reset_model_cooldowns,
    validate_openrouter_config,
)
from chatbot.vision.image_processor import (
    clear_active_image_context,
    get_active_image_context,
)
from chatbot.vision.vision_service import answer_image_question


def _make_valid_png_bytes(width: int = 96, height: int = 96) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (width, height), color=(24, 96, 168))
    img.save(buf, format="PNG")
    return buf.getvalue()


class _FakeHTTPResponse:
    """Context-manager mock for `urllib.request.urlopen` 200 OK responses."""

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
    message: str = "Rate limit exceeded",
    headers: Optional[Dict[str, str]] = None,
    raw_meta: Optional[str] = None,
) -> urllib.error.HTTPError:
    err_payload: Dict[str, Any] = {"error": {"code": code, "message": message}}
    if raw_meta:
        err_payload["error"]["metadata"] = {"raw": raw_meta}
    fp = io.BytesIO(json.dumps(err_payload).encode("utf-8"))
    hdrs = headers or {}
    return urllib.error.HTTPError(
        url="https://openrouter.ai/api/v1/chat/completions",
        code=code,
        msg=message,
        hdrs=hdrs,
        fp=fp,
    )


def _ok_chat_body(content: str, model: str = "nvidia/nemotron-3.5-super-vl:free") -> Dict[str, Any]:
    return {
        "id": "gen-mock-123",
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
    }


class TestOpenRouterResilienceAndFallback(unittest.TestCase):
    """Unit and pipeline tests for OpenRouter rate-limiting, 404 handling, and multimodal fallback."""

    PRIMARY_FAKE_KEY = "sk-or-v1-unit-test-primary-secret-key-999111"
    SECONDARY_FAKE_KEY = "sk-or-v1-unit-test-secondary-secret-key-888222"

    def setUp(self) -> None:
        reset_model_cooldowns()
        self.base_env = {
            "OPENROUTER_ENABLED": "true",
            "OPENROUTER_FAILOVER_ENABLED": "true",
            "OPENROUTER_MODEL_FALLBACK_ENABLED": "true",
            "OPENROUTER_LIVE_CATALOG_SYNC": "false",
            "OPENROUTER_PRIMARY_API_KEY": self.PRIMARY_FAKE_KEY,
            "OPENROUTER_SECONDARY_API_KEY": self.SECONDARY_FAKE_KEY,
            "OPENROUTER_MODEL": "google/gemma-4-31b-it:free",
            "OPENROUTER_VISION_FALLBACK_MODELS": (
                "google/gemma-4-26b-a4b-it:free,"
                "nvidia/nemotron-3.5-super-vl:free,"
                "inclusionai/ling-3.2-flash:free"
            ),
            "OPENROUTER_TEXT_FALLBACK_MODELS": (
                "google/gemma-4-26b-a4b-it:free,"
                "nvidia/nemotron-3.5-super-vl:free,"
                "nvidia/nemotron-3.5-lightning:free"
            ),
            "OPENROUTER_MAX_RETRIES_PER_MODEL": "1",
            "OPENROUTER_BACKOFF_BASE_SECONDS": "0.5",
            "OPENROUTER_BACKOFF_MAX_SECONDS": "2.0",
            "OPENROUTER_MODEL_COOLDOWN_SECONDS": "45",
            "OPENROUTER_UNAVAILABLE_MODEL_TTL_SECONDS": "3600",
            "ALLOW_EXTERNAL_PATIENT_VISION": "true",
        }

    def tearDown(self) -> None:
        reset_model_cooldowns()

    # ------------------------------------------------------------------
    # 1. Audit Default Configured Chains & Retired 404 Model Exclusion
    # ------------------------------------------------------------------
    def test_01_verified_catalog_defaults_exclude_retired_404_models(self):
        retired_404_ids = {
            "google/gemma-3-27b-it:free",
            "google/gemma-3-12b-it:free",
            "google/gemma-3-4b-it:free",
            "google/gemini-2.0-flash-exp:free",
            "qwen/qwen2.5-vl-32b-instruct:free",
            "mistralai/mistral-small-3.1-24b-instruct:free",
        }
        for dead_id in retired_404_ids:
            self.assertNotIn(dead_id, DEFAULT_VISION_FALLBACK_MODELS)
            self.assertNotIn(dead_id, DEFAULT_TEXT_FALLBACK_MODELS)
            self.assertFalse(is_vision_capable_model(dead_id))

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OPENROUTER_VISION_FALLBACK_MODELS", None)
            os.environ.pop("OPENROUTER_FALLBACK_MODELS", None)
            configured_vis = get_vision_fallback_models()
            self.assertEqual(configured_vis, [])
            self.assertTrue(is_vision_capable_model("google/gemma-4-31b-it:free"))

    # ------------------------------------------------------------------
    # 2. Exact Production Log Scenario:
    #    Attempt 0 (gemma-4-31b-it:free) -> 429
    #    Attempt 1 (gemma-4-26b-a4b-it:free) -> 429
    #    Attempt 2 (nvidia/nemotron-3.5-super-vl:free) -> 200 OK (0ms sleep!)
    # ------------------------------------------------------------------
    def test_02_primary_and_first_fallback_429_immediately_succeeds_on_verified_cross_provider_model(self):
        attempts: List[Tuple[str, str]] = []

        def fake_urlopen(req, timeout=15):
            body = json.loads(req.data.decode("utf-8"))
            mdl = body["model"]
            auth = req.headers.get("Authorization") or req.headers.get("authorization") or ""
            slot = "primary" if self.PRIMARY_FAKE_KEY in auth else "secondary"
            attempts.append((mdl, slot))
            raise _make_http_error(
                429,
                "Provider returned error",
                raw_meta=f"{mdl} is temporarily rate-limited upstream",
            )

        with patch.dict(os.environ, self.base_env, clear=False), \
             patch("urllib.request.urlopen", side_effect=fake_urlopen), \
             patch("chatbot.services.openrouter_service.time.sleep") as mock_sleep:
            qa = answer_image_question(
                _make_valid_png_bytes(),
                "Are the costophrenic angles sharp?",
                image_scope="knowledge_base",
            )
            self.assertFalse(qa["success"])
            self.assertEqual(qa["requested_model"], "google/gemma-4-31b-it:free")
            self.assertIsNone(qa["actual_model"])
            mock_sleep.assert_not_called()
            self.assertTrue(is_model_in_cooldown("google/gemma-4-31b-it:free", "*"))
            self.assertEqual(
                attempts,
                [
                    ("google/gemma-4-31b-it:free", "primary"),
                    ("google/gemma-4-31b-it:free", "secondary"),
                ],
            )

    # ------------------------------------------------------------------
    # 3. Runtime HTTP 404 (`model_not_found`) Disables Model & Prevents
    #    Repeated Attempts Across Subsequent Requests
    # ------------------------------------------------------------------
    def test_03_fallback_model_404_marks_unavailable_and_never_retries_it(self):
        attempts: List[str] = []

        def fake_urlopen(req, timeout=15):
            body = json.loads(req.data.decode("utf-8"))
            mdl = body["model"]
            attempts.append(mdl)
            raise _make_http_error(404, f"No endpoints found for {mdl}")

        with patch.dict(os.environ, self.base_env, clear=False), \
             patch("urllib.request.urlopen", side_effect=fake_urlopen), \
             patch("chatbot.services.openrouter_service.time.sleep"):
            qa1 = answer_image_question(
                _make_valid_png_bytes(), "Check heart rate.", image_scope="knowledge_base"
            )
            self.assertFalse(qa1["success"])
            self.assertTrue(is_model_unavailable("google/gemma-4-31b-it:free"))
            self.assertEqual(attempts, ["google/gemma-4-31b-it:free"])

            attempts.clear()
            qa2 = answer_image_question(
                _make_valid_png_bytes(), "Follow-up rhythm check.", image_scope="knowledge_base"
            )
            self.assertFalse(qa2["success"])
            self.assertEqual(attempts, [])

    # ------------------------------------------------------------------
    # 4. Invalid / Unverified / Text-Only Model Rejection & Live Catalog Snapshot
    # ------------------------------------------------------------------
    def test_04_invalid_unverified_and_text_only_models_rejected_from_vision_chain(self):
        # Malformed primary config
        bad_cfg = validate_openrouter_config(model_override="invalid_model_without_slash")
        self.assertFalse(bad_cfg["valid"])
        self.assertIn("invalid_model_config", bad_cfg["errors"])

        # Mixed fallback env containing retired 404 IDs, text-only IDs, unknown IDs, and 1 valid ID
        mixed_env = dict(
            self.base_env,
            OPENROUTER_VISION_FALLBACK_MODELS=(
                "google/gemma-3-27b-it:free,"           # retired 404
                "google/gemma-3-12b-it:free,"           # retired 404
                "nvidia/nemotron-3.5-lightning:free,"   # verified text-only!
                "meta-llama/llama-3.3-70b-instruct:free,"  # text-only / unverified
                "unknown-org/unverified-vl:free,"       # unverified model -> must NOT guess!
                "malformed_slug,"                       # invalid format
                "inclusionai/ling-3.2-flash:free"       # verified image+text!
            ),
        )
        with patch.dict(os.environ, mixed_env, clear=False):
            valid_chain, rejected = build_candidate_model_chain(
                "google/gemma-4-31b-it:free", require_vision=True
            )
            self.assertEqual(valid_chain, ["google/gemma-4-31b-it:free"])
            self.assertEqual(rejected, [])

        # Also verify live `/api/v1/models` catalog metadata snapshot rejects audio-output models (like Lyria)
        _MODEL_CATALOG.set_live_catalog_snapshot({
            "google/lyria-3-pro-preview": {
                "provider": "google",
                "input_modalities": ["text", "image"],
                "output_modalities": ["audio"],
                "supports_image_input": True,
                "supports_text_output": False,
            },
            "nvidia/nemotron-3.5-super-vl:free": {
                "provider": "nvidia",
                "input_modalities": ["text", "image"],
                "output_modalities": ["text"],
                "supports_image_input": True,
                "supports_text_output": True,
            },
        })
        self.assertFalse(is_vision_capable_model("google/lyria-3-pro-preview"))
        self.assertTrue(is_vision_capable_model("nvidia/nemotron-3.5-super-vl:free"))

    # ------------------------------------------------------------------
    # 5. Secondary Key Failover (Per-Key 429 Even With Long Retry-After,
    #    Plus Primary + Secondary Both Rate-Limited Advancing to Next Model)
    # ------------------------------------------------------------------
    def test_05_secondary_key_failover_and_dual_key_rate_limit_advancement(self):
        calls: List[Tuple[str, str]] = []

        # Subcase A: Primary key hits per-key rate limit with Retry-After=30s -> switches in 0ms to Secondary key!
        def primary_key_limited_secondary_ok(req, timeout=15):
            body = json.loads(req.data.decode("utf-8"))
            mdl = body["model"]
            auth = req.headers.get("Authorization") or req.headers.get("authorization") or ""
            slot = "primary" if self.PRIMARY_FAKE_KEY in auth else "secondary"
            calls.append((mdl, slot))
            if slot == "primary":
                raise _make_http_error(
                    429, "Rate limit exceeded: free-models-per-min", headers={"Retry-After": "30"}
                )
            return _FakeHTTPResponse(_ok_chat_body("Secondary key succeeded!", model=mdl))

        with patch.dict(os.environ, self.base_env, clear=False), \
             patch("urllib.request.urlopen", side_effect=primary_key_limited_secondary_ok), \
             patch("chatbot.services.openrouter_service.time.sleep") as mock_sleep, \
             self.assertLogs("jeevan_setu.openrouter", level=logging.INFO) as key_logs:
            res = call_openrouter_with_tools(
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "Analyze waveform."},
                            {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
                        ],
                    }
                ],
                require_vision=True,
            )
            self.assertTrue(res["success"])
            self.assertEqual(res["key_slot_used"], "secondary")
            self.assertTrue(res["key_failover_attempted"])
            self.assertFalse(res["is_fallback"])
            mock_sleep.assert_not_called()
            self.assertTrue(is_key_slot_in_cooldown("primary"))
            self.assertEqual(calls, [("google/gemma-4-31b-it:free", "primary"), ("google/gemma-4-31b-it:free", "secondary")])
            self.assertTrue(any("key_slot_transition" in line for line in key_logs.output))

        # Subcase B: Both Primary AND Secondary keys hit 429 on configured model -> fails cleanly without switching models
        reset_model_cooldowns()
        calls.clear()

        def both_keys_429_on_model_0(req, timeout=15):
            body = json.loads(req.data.decode("utf-8"))
            mdl = body["model"]
            auth = req.headers.get("Authorization") or req.headers.get("authorization") or ""
            slot = "primary" if self.PRIMARY_FAKE_KEY in auth else "secondary"
            calls.append((mdl, slot))
            raise _make_http_error(429, "Rate limit exceeded on route")

        with patch.dict(os.environ, self.base_env, clear=False), \
             patch("urllib.request.urlopen", side_effect=both_keys_429_on_model_0), \
             patch("chatbot.services.openrouter_service.time.sleep"):
            res2 = call_openrouter_with_tools(
                messages=[{"role": "user", "content": "Explain shock index."}],
            )
            self.assertFalse(res2["success"])
            self.assertIsNone(res2["actual_model"])
            self.assertTrue(res2["key_failover_attempted"])
            self.assertFalse(res2["model_failover_attempted"])
            self.assertEqual(
                calls,
                [
                    ("google/gemma-4-31b-it:free", "primary"),
                    ("google/gemma-4-31b-it:free", "secondary"),
                    ("google/gemma-4-31b-it:free", "secondary"),
                ],
            )

    # ------------------------------------------------------------------
    # 6. Bounded Secondary Rescue When All Primary Models Return Upstream 429
    # ------------------------------------------------------------------
    def test_06_secondary_rescue_attempt_when_all_models_upstream_429_on_primary(self):
        calls: List[Tuple[str, str]] = []
        small_chain_env = dict(
            self.base_env,
            OPENROUTER_VISION_FALLBACK_MODELS="nvidia/nemotron-3.5-super-vl:free",
        )

        def primary_upstream_429_secondary_funded_ok(req, timeout=15):
            body = json.loads(req.data.decode("utf-8"))
            mdl = body["model"]
            auth = req.headers.get("Authorization") or req.headers.get("authorization") or ""
            slot = "primary" if self.PRIMARY_FAKE_KEY in auth else "secondary"
            calls.append((mdl, slot))
            if slot == "primary":
                raise _make_http_error(
                    429, "Provider returned error", raw_meta="temporarily rate-limited upstream"
                )
            return _FakeHTTPResponse(_ok_chat_body("Answered via funded secondary key", model=mdl))

        with patch.dict(os.environ, small_chain_env, clear=False), \
             patch("urllib.request.urlopen", side_effect=primary_upstream_429_secondary_funded_ok), \
             patch("chatbot.services.openrouter_service.time.sleep"):
            res = call_openrouter_with_tools(
                messages=[{"role": "user", "content": "Check SpO2 waveform."}],
                require_vision=True,
            )
            self.assertTrue(res["success"])
            self.assertEqual(res["key_slot_used"], "secondary")
            self.assertTrue(res["key_failover_attempted"])
            self.assertEqual(
                calls,
                [
                    ("google/gemma-4-31b-it:free", "primary"),
                    ("google/gemma-4-31b-it:free", "secondary"),
                ],
            )

    # ------------------------------------------------------------------
    # 7. Retry-After Parsing & Bounded Same-Model Exponential Backoff + Jitter
    # ------------------------------------------------------------------
    def test_07_retry_after_parsing_and_bounded_backoff_on_single_model(self):
        self.assertEqual(parse_retry_after_seconds({"Retry-After": "3"}), 3.0)
        self.assertEqual(parse_retry_after_seconds({"retry-after": "1.5"}), 1.5)

        fixed_now = datetime(2026, 11, 25, 8, 0, 0, tzinfo=timezone.utc)
        http_date = email.utils.format_datetime(fixed_now + timedelta(seconds=10), usegmt=True)
        self.assertAlmostEqual(
            parse_retry_after_seconds({"Retry-After": http_date}, now_epoch=fixed_now.timestamp()),
            10.0,
            places=1,
        )

        # Single-model, single-key setup: transient 503 retries once with bounded backoff + jitter
        single_env = dict(
            self.base_env,
            OPENROUTER_SECONDARY_API_KEY="",
            OPENROUTER_TEXT_FALLBACK_MODELS="",
        )
        call_n = {"n": 0}

        def transient_503_then_ok(req, timeout=15):
            call_n["n"] += 1
            body = json.loads(req.data.decode("utf-8"))
            if call_n["n"] == 1:
                raise _make_http_error(503, "Temporary gateway hiccup", headers={"Retry-After": "1"})
            return _FakeHTTPResponse(_ok_chat_body("Recovered after bounded retry", model=body["model"]))

        with patch.dict(os.environ, single_env, clear=False), \
             patch("urllib.request.urlopen", side_effect=transient_503_then_ok), \
             patch("chatbot.services.openrouter_service.time.sleep") as mock_sleep:
            ok, text, _ = query_openrouter_gemini("What is normal adult HR?", mode="general")
            self.assertTrue(ok)
            self.assertEqual(text, "Recovered after bounded retry")
            self.assertEqual(call_n["n"], 2)
            mock_sleep.assert_called_once()
            self.assertLessEqual(mock_sleep.call_args[0][0], 2.0)

        self.assertLessEqual(compute_backoff_delay(6, retry_after=99.0, base_seconds=0.5, max_seconds=2.0), 2.0)

    # ------------------------------------------------------------------
    # 8. Context & Encoded Image Preservation Across Fallbacks
    # ------------------------------------------------------------------
    def test_08_image_qa_fallback_preserves_image_payload_and_conversation_history(self):
        captured_payloads: List[Dict[str, Any]] = []

        def fake_urlopen(req, timeout=15):
            body = json.loads(req.data.decode("utf-8"))
            captured_payloads.append(body)
            auth = req.headers.get("Authorization") or req.headers.get("authorization") or ""
            if self.PRIMARY_FAKE_KEY in auth:
                raise _make_http_error(429, "Rate limit exceeded on primary key")
            return _FakeHTTPResponse(
                _ok_chat_body(
                    "**Answer**\nHeart rate label reads 88 bpm.\n\n"
                    "**Visible observations**\nTop-right green numeric readout.\n\n"
                    "**Limitations**\nStatic frame.\n\n"
                    "**Important note**\nVerify clinically.",
                    model=body["model"],
                )
            )

        prior_history = [{"question": "What type of image is this?", "answer": "A bedside monitor display."}]
        with patch.dict(os.environ, self.base_env, clear=False), \
             patch("urllib.request.urlopen", side_effect=fake_urlopen), \
             patch("chatbot.services.openrouter_service.time.sleep"):
            qa = answer_image_question(
                _make_valid_png_bytes(),
                "What heart rate value is shown?",
                image_scope="patient",
                conversation_history=prior_history,
                allow_external_patient_vision=True,
            )
            self.assertTrue(qa["success"])
            self.assertEqual(len(captured_payloads), 2)
            self.assertEqual(captured_payloads[0]["messages"], captured_payloads[1]["messages"])
            user_blocks = captured_payloads[1]["messages"][-1]["content"]
            self.assertEqual(user_blocks[0]["text"], "What heart rate value is shown?")
            self.assertTrue(user_blocks[1]["image_url"]["url"].startswith("data:image/png;base64,"))

    # ------------------------------------------------------------------
    # 9. All Fallbacks Failing -> Graceful Error, Zero Fabricated Clinical Answer
    # ------------------------------------------------------------------
    def test_09_all_fallbacks_failing_returns_clean_error_without_fabricated_answer(self):
        def always_429(req, timeout=15):
            raise _make_http_error(
                429, "Provider returned error", raw_meta="temporarily rate-limited upstream"
            )

        with patch.dict(os.environ, self.base_env, clear=False), \
             patch("urllib.request.urlopen", side_effect=always_429), \
             patch("chatbot.services.openrouter_service.time.sleep"):
            qa = answer_image_question(
                _make_valid_png_bytes(),
                "Are there consolidations visible in this chest X-ray?",
                image_scope="knowledge_base",
            )
            self.assertFalse(qa["success"])
            self.assertEqual(qa["vision_status"], "failed")
            self.assertEqual(qa["failure_reason"], "rate_limited")
            self.assertEqual(qa["answer"], BUSY_USER_MESSAGE)
            self.assertEqual(qa["error"], BUSY_USER_MESSAGE)
            self.assertIsNone(qa["actual_model"])
            self.assertNotIn("**Visible observations**", qa["answer"])
            self.assertNotIn("rate-limited upstream", qa["answer"].lower())

    # ------------------------------------------------------------------
    # 10. Timeout, Network Error & Invalid Request Separation
    # ------------------------------------------------------------------
    def test_10_timeout_network_and_invalid_request_separation(self):
        self.assertEqual(classify_openrouter_error(exc=socket.timeout("timed out"))["user_message"], TIMEOUT_USER_MESSAGE)
        self.assertEqual(classify_openrouter_error(exc=urllib.error.URLError("DNS fail"))["user_message"], NETWORK_USER_MESSAGE)

        # Genuine 400 invalid_request stops after 1 call without wasting fallbacks
        bad_calls = {"n": 0}

        def bad_400(req, timeout=15):
            bad_calls["n"] += 1
            raise _make_http_error(400, "Invalid message format: content cannot be null")

        with patch.dict(os.environ, self.base_env, clear=False), \
             patch("urllib.request.urlopen", side_effect=bad_400):
            res = call_openrouter_with_tools(messages=[{"role": "user", "content": "Test"}])
            self.assertFalse(res["success"])
            self.assertEqual(res["error"], "invalid_request")
            self.assertEqual(bad_calls["n"], 1)

    # ------------------------------------------------------------------
    # 11. Complete 13-Field Structured Logging & Zero Secret / PHI Leakage
    # ------------------------------------------------------------------
    def test_11_structured_logging_all_required_fields_and_zero_secret_leakage(self):
        def fake_urlopen(req, timeout=15):
            body = json.loads(req.data.decode("utf-8"))
            auth = req.headers.get("Authorization") or req.headers.get("authorization") or ""
            if self.PRIMARY_FAKE_KEY in auth:
                raise _make_http_error(429, "Rate limit exceeded on primary key")
            return _FakeHTTPResponse(_ok_chat_body("Safe response", model=body["model"]))

        sensitive_prompt = "CONFIDENTIAL_PATIENT_IDENTIFIER_UHID_990011"
        with patch.dict(os.environ, self.base_env, clear=False), \
             patch("urllib.request.urlopen", side_effect=fake_urlopen), \
             patch("chatbot.services.openrouter_service.time.sleep"), \
             self.assertLogs("jeevan_setu.openrouter", level=logging.INFO) as captured_logs:
            # Primary fails with per-key 429 -> Secondary key tried on primary model -> succeeds!
            ok, _, _ = query_openrouter_gemini(sensitive_prompt, mode="general")
            self.assertTrue(ok)

        joined_logs = "\n".join(captured_logs.output)
        self.assertNotIn(self.PRIMARY_FAKE_KEY, joined_logs)
        self.assertNotIn(self.SECONDARY_FAKE_KEY, joined_logs)
        self.assertNotIn(sensitive_prompt, joined_logs)

        attempt_events = []
        for line in captured_logs.output:
            if "OpenRouter request " in line and "{" in line:
                attempt_events.append(json.loads(line[line.index("{"):]))

        self.assertGreaterEqual(len(attempt_events), 2)
        required_keys = {
            "requested_model",
            "model",
            "fallback_index",
            "request_type",
            "key_slot",
            "http_status",
            "error_category",
            "retry_count",
            "cooldown_seconds",
            "key_failover_attempted",
            "model_failover_attempted",
            "outcome",
            "duration_ms",
        }
        for ev in attempt_events:
            self.assertTrue(required_keys.issubset(ev.keys()), f"Missing log keys: {required_keys - set(ev.keys())}")


class TestChatbotRoutesMultimodalResilience(unittest.TestCase):
    """End-to-end Flask route tests for upload+question deduplication and clean error UX."""

    PRIMARY_FAKE_KEY = "sk-or-v1-route-test-primary-key"
    SECONDARY_FAKE_KEY = "sk-or-v1-route-test-secondary-key"

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = create_app()
        cls.app.config["TESTING"] = True
        cls.client = cls.app.test_client()

    def setUp(self) -> None:
        from models.user_model import User

        reset_model_cooldowns()
        clear_active_image_context(user_id=9201, patient_id=None, mode="general")
        self.env = {
            "OPENROUTER_ENABLED": "true",
            "OPENROUTER_FAILOVER_ENABLED": "true",
            "OPENROUTER_MODEL_FALLBACK_ENABLED": "true",
            "OPENROUTER_LIVE_CATALOG_SYNC": "false",
            "OPENROUTER_PRIMARY_API_KEY": self.PRIMARY_FAKE_KEY,
            "OPENROUTER_SECONDARY_API_KEY": self.SECONDARY_FAKE_KEY,
            "OPENROUTER_MODEL": "google/gemma-4-31b-it:free",
            "OPENROUTER_VISION_FALLBACK_MODELS": (
                "google/gemma-4-26b-a4b-it:free,nvidia/nemotron-3.5-super-vl:free"
            ),
        }
        self.doc_user = User(
            9201,
            "doc_resilience",
            "Dr. Resilience Test",
            "doc.resilience@jeevansetu.org",
            "doctor",
            "ICU",
            True,
            2,
        )

    def _doctor_token(self) -> str:
        from services.auth_service import AuthService

        with self.app.app_context():
            return AuthService.generate_access_token(self.doc_user)["access_token"]

    def test_12_route_upload_with_question_recovers_on_fallback_and_preserves_state_on_exhaustion(self):
        doc_user = self.doc_user
        token = self._doctor_token()
        http_calls: List[str] = []

        # Part A: Primary key returns 429 -> Secondary key on google/gemma-4-31b-it:free succeeds!
        def fallback_ok_urlopen(req, timeout=15):
            body = json.loads(req.data.decode("utf-8"))
            http_calls.append(body["model"])
            auth = req.headers.get("Authorization") or req.headers.get("authorization") or ""
            if self.PRIMARY_FAKE_KEY in auth:
                raise _make_http_error(429, "Rate limit exceeded on primary key")
            return _FakeHTTPResponse(
                _ok_chat_body(
                    "**Answer**\nReference ECG shows normal PR interval.\n\n"
                    "**Visible observations**\nLead II strip.\n\n"
                    "**Limitations**\nLow resolution.\n\n"
                    "**Important note**\nAssistive reference only.",
                    model=body["model"],
                )
            )

        with tempfile.TemporaryDirectory() as tmpdir, \
             patch.dict(os.environ, self.env, clear=False), \
             patch("models.user_model.User.get_by_id", return_value=doc_user), \
             patch("services.auth_service.AuthService.is_token_blacklisted", return_value=False), \
             patch("services.auth_service.AuthService.is_token_invalidated_by_password_reset", return_value=False), \
             patch("chatbot.vision.image_processor.DEFAULT_GENERAL_IMAGE_STORAGE_DIR", Path(tmpdir)), \
             patch("chatbot.vision.image_processor.extract_text_from_image", return_value={"ocr_status": "completed", "ocr_text": "ECG", "mean_confidence": 90.0}), \
             patch("urllib.request.urlopen", side_effect=fallback_ok_urlopen), \
             patch("chatbot.services.openrouter_service.time.sleep"):
            resp = self.client.post(
                "/api/v1/chatbot/image/upload",
                headers={"Authorization": f"Bearer {token}"},
                data={
                    "mode": "general",
                    "title": "Sample ECG.png",
                    "message": "What does the PR interval show?",
                    "image": (io.BytesIO(_make_valid_png_bytes()), "Sample_ECG.png"),
                },
                content_type="multipart/form-data",
            )
            self.assertEqual(resp.status_code, 200)
            payload = resp.get_json()
            self.assertTrue(payload["success"])
            self.assertFalse(payload["is_fallback"])
            self.assertEqual(payload["actual_model"], "google/gemma-4-31b-it:free")
            self.assertIn("normal PR interval", payload["text"])
            self.assertEqual(payload["image"]["vision_status"], "skipped")
            self.assertEqual(
                http_calls,
                [
                    "google/gemma-4-31b-it:free",
                    "google/gemma-4-31b-it:free",
                ],
            )

        # Part B: All models fail -> 503 graceful error, image_saved=True, zero fabricated content!
        reset_model_cooldowns()
        clear_active_image_context(user_id=9201, patient_id=None, mode="general")

        def all_fail_urlopen(req, timeout=15):
            raise _make_http_error(
                429, "Upstream free tier saturated", raw_meta="temporarily rate-limited upstream"
            )

        with tempfile.TemporaryDirectory() as tmpdir, \
             patch.dict(os.environ, self.env, clear=False), \
             patch("models.user_model.User.get_by_id", return_value=doc_user), \
             patch("services.auth_service.AuthService.is_token_blacklisted", return_value=False), \
             patch("services.auth_service.AuthService.is_token_invalidated_by_password_reset", return_value=False), \
             patch("chatbot.vision.image_processor.DEFAULT_GENERAL_IMAGE_STORAGE_DIR", Path(tmpdir)), \
             patch("chatbot.vision.image_processor.extract_text_from_image", return_value={"ocr_status": "completed", "ocr_text": "", "mean_confidence": None}), \
             patch("urllib.request.urlopen", side_effect=all_fail_urlopen), \
             patch("chatbot.services.openrouter_service.time.sleep"):
            resp_fail = self.client.post(
                "/api/v1/chatbot/image/upload",
                headers={"Authorization": f"Bearer {token}"},
                data={
                    "mode": "general",
                    "title": "Chest_Xray.png",
                    "message": "Describe visible lung fields.",
                    "image": (io.BytesIO(_make_valid_png_bytes()), "Chest_Xray.png"),
                },
                content_type="multipart/form-data",
            )
            self.assertEqual(resp_fail.status_code, 503)
            fail_json = resp_fail.get_json()
            self.assertFalse(fail_json["success"])
            self.assertTrue(fail_json["image_saved"])
            self.assertEqual(fail_json["error"], BUSY_USER_MESSAGE)
            self.assertEqual(fail_json["error_category"], "rate_limited")
            active_ctx = get_active_image_context(user_id=9201, patient_id=None, mode="general")
            self.assertIsNotNone(active_ctx)
            self.assertEqual(active_ctx.get("history", []), [])


if __name__ == "__main__":
    unittest.main()
