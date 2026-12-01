"""
tests/test_dr_setu_clinical_upgrade.py

Comprehensive Offline Test & Evaluation Suite for the Dr. Setu AI Clinical
Accuracy, Hybrid RAG, Multimodal Vision, Hallucination Control, Frontend
Formatting, and Evaluation Framework Upgrade (Section 18).

Zero live network calls and zero API quota usage.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import patch

from PIL import Image

from app import create_app
from chatbot.evaluation.clinical_eval_framework import (
    CLINICAL_EVAL_DATASET,
    IMAGE_EVAL_DATASET,
    compare_evaluation_runs,
    run_evaluation_suite,
    score_clinical_case,
    score_image_eval_case,
)
from chatbot.rag.context_builder import build_general_chat_context, build_patient_chat_context
from chatbot.rag.document_loader import load_documents
from chatbot.rag.document_processor import process_documents
from chatbot.rag.rag_chatbot import query_rag_chatbot
from chatbot.rag.retriever import (
    audit_knowledge_base_sources,
    compute_lexical_bm25_score,
    detect_chunk_contradictions,
    ensure_knowledge_base_indexed,
    evaluate_retrieval_confidence,
    filter_superseded_versions,
    process_clinical_rag_query,
    retrieve_hybrid_chunks,
)
from chatbot.rag.vector_store import VectorStore
from chatbot.services.chatbot_engine import ConversationMemory
from chatbot.services.openrouter_service import (
    build_controlled_patient_context,
    classify_medical_query_intent,
    reset_model_cooldowns,
    select_relevant_conversation_history,
    validate_clinical_response_quality,
)
from chatbot.vision.image_loader import assess_image_quality, load_image
from chatbot.vision.vision_service import (
    answer_image_question,
    detect_image_modality,
    format_image_qa_response,
    validate_image_qa_output,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "JEEVAN_SETU"
FRONTEND_ROOT = PROJECT_ROOT / "Jeevan_setu_frontend"


class _FakeHTTPResponse:
    def __init__(self, body_dict: Dict[str, Any], status: int = 200) -> None:
        self.status = status
        self._raw = json.dumps(body_dict).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        return False


def _ok_body(content: str, model: str = "google/gemma-4-31b-it:free") -> Dict[str, Any]:
    return {
        "id": "gen-upgrade-test",
        "model": model,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
    }


def _make_png(width: int = 512, height: int = 512, flat_gray: bool = False) -> bytes:
    img = Image.new("L", (width, height))
    px = img.load()
    for y in range(height):
        for x in range(width):
            px[x, y] = 128 if flat_gray else max(0, min(255, int(25 + (200 * x / max(1, width)))))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return buf.getvalue()


class TestDrSetuClinicalUpgrade(unittest.TestCase):
    """Covers all 6 categories in Section 18 + Section 11 Evaluation Framework."""

    FAKE_KEY = "sk-or-v1-upgrade-test-primary-key"

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = create_app()
        cls.app.config["TESTING"] = True
        cls.client = cls.app.test_client()

    def setUp(self) -> None:
        reset_model_cooldowns()
        ConversationMemory.clear_all()
        self.env = {
            "FLASK_ENV": "development",
            "AI_DEMO_MODE_ENABLED": "false",
            "OPENROUTER_ENABLED": "true",
            "OPENROUTER_LIVE_CATALOG_SYNC": "false",
            "OPENROUTER_PRIMARY_API_KEY": self.FAKE_KEY,
            "OPENROUTER_MODEL": "google/gemma-4-31b-it:free",
            "ALLOW_EXTERNAL_PATIENT_VISION": "true",
        }

    def tearDown(self) -> None:
        reset_model_cooldowns()
        ConversationMemory.clear_all()

    # ------------------------------------------------------------------
    # 1. Question Understanding, 21-Intent Taxonomy & Follow-Up Anchoring
    # ------------------------------------------------------------------
    def test_01_question_understanding_21_intents_and_followup_anchoring(self):
        self.assertEqual(
            classify_medical_query_intent("What lab pattern helps screen for primary aldosteronism in resistant hypertension?"),
            "lab_interpretation",
        )
        self.assertEqual(
            classify_medical_query_intent("What is the differential diagnosis for acute dyspnea?"),
            "differential_diagnosis",
        )
        self.assertEqual(
            classify_medical_query_intent("What are the qSOFA diagnostic criteria?"),
            "diagnostic_criteria",
        )
        self.assertEqual(
            classify_medical_query_intent("Calculate the Shock Index for HR 120 and SBP 90."),
            "clinical_calculation",
        )
        self.assertEqual(
            classify_medical_query_intent("Is this patient ready for ICU-to-HDU step-down transfer?"),
            "icu_hdu_transfer_assessment",
        )
        self.assertEqual(
            classify_medical_query_intent("What are the emergency red flags for anaphylaxis?"),
            "emergency_assessment",
        )
        self.assertEqual(
            classify_medical_query_intent("Interpret this chest X-ray", has_image=True),
            "radiology_image_analysis",
        )
        self.assertEqual(
            classify_medical_query_intent("Interpret this ECG rhythm strip", has_image=True),
            "ecg_interpretation",
        )

        # Follow-up query processing: "What's the lab pattern?" inherits primary aldosteronism anchor
        prior_hist = [
            {
                "user": "We suspect primary aldosteronism in resistant hypertension.",
                "bot": "Primary aldosteronism is an endocrine cause of resistant hypertension.",
            }
        ]
        q_proc = process_clinical_rag_query("What's the lab pattern?", conversation_history=prior_hist)
        self.assertEqual(q_proc["original_question"], "What's the lab pattern?")
        self.assertTrue(q_proc["is_followup"])
        self.assertIn("aldosteronism", q_proc["inherited_context_terms"])
        self.assertIn("aldosterone-to-renin ratio", q_proc["expanded_terms"])

    # ------------------------------------------------------------------
    # 2. Knowledge Base Audit, Hybrid RAG, Confidence, Deduplication & Citations
    # ------------------------------------------------------------------
    def test_02_knowledge_base_audit_hybrid_rag_confidence_and_citation_integrity(self):
        # Audit verified institutional knowledge_base sources
        kb_audit = audit_knowledge_base_sources()
        self.assertGreaterEqual(kb_audit["total_documents"], 4)
        self.assertEqual(kb_audit["duplicate_documents"], [])
        for src_meta in kb_audit["sources"]:
            self.assertTrue(src_meta["has_complete_metadata"], f"Incomplete metadata in {src_meta['source']}")

        # Index into an isolated temporary ChromaDB VectorStore & test real Hybrid Retrieval
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_vec:
            vs = VectorStore(storage_dir=tmp_vec, sync_mysql=False)
            idx_summary = ensure_knowledge_base_indexed(store=vs, sync_mysql=False)
            self.assertEqual(idx_summary["status"], "indexed")
            self.assertGreaterEqual(idx_summary["chunk_count"], 4)

            # A. Relevant query -> strong/partial confidence & exact document metadata without fake page_number!
            rel_res = retrieve_hybrid_chunks(
                "What EWS score range is eligible for ICU-to-HDU step-down transfer?",
                top_k=3,
                store=vs,
            )
            self.assertIn(rel_res["confidence"]["confidence_level"], ("strong", "partial"))
            self.assertTrue(rel_res["confidence"]["should_inject_context"])
            self.assertGreaterEqual(len(rel_res["chunks"]), 1)
            top_src = rel_res["sources"][0]
            self.assertIsNone(top_src["page_number"], "Markdown sources must NEVER fabricate page_number=1")
            self.assertEqual(top_src["document_version"], "2.1")
            self.assertIn("Step-Down", top_src["document_title"])

            # B. Irrelevant / out-of-domain query -> suppressed when weak
            irrel_res = retrieve_hybrid_chunks(
                "Quantum astrophysics gravitational wave telescope calibration",
                top_k=3,
                store=vs,
            )
            self.assertIn(irrel_res["confidence"]["confidence_level"], ("weak", "none"))
            self.assertEqual(irrel_res["chunks"], [])

        # C. Superseded version filtering & contradiction detection
        v_chunks = [
            {"chunk_id": "c1", "source": "clinical_protocols/transfer.md", "document_version": "1.0", "content": "Fit for HDU transfer when EWS <= 4"},
            {"chunk_id": "c2", "source": "clinical_protocols/transfer.md", "document_version": "2.1", "content": "Fit for HDU transfer when EWS 0 to 2"},
        ]
        dedup_v = filter_superseded_versions(v_chunks)
        self.assertEqual(len(dedup_v), 1)
        self.assertEqual(dedup_v[0]["document_version"], "2.1")

        conflicting_sources = [
            {"chunk_id": "a", "source": "doc_a.md", "content": "Fit for HDU transfer when EWS 0 to 2"},
            {"chunk_id": "b", "source": "doc_b.md", "content": "Fit for HDU transfer when EWS 0 to 5"},
        ]
        conflicts = detect_chunk_contradictions(conflicting_sources)
        self.assertEqual(len(conflicts), 1)

        # D. General Chat strict zero-retrieval & zero-patient isolation
        gen_ctx = build_general_chat_context(
            question="What is Shock Index?",
            user_id=10,
            user_role="doctor",
            patient_id=999,
        )
        self.assertIsNone(gen_ctx["patient_id"])
        self.assertEqual(gen_ctx["knowledge_context"]["chunks"], [])

    # ------------------------------------------------------------------
    # 3. Selective Patient Context, Hallucination Controls & Safety Validator
    # ------------------------------------------------------------------
    def test_03_selective_patient_context_and_7d_safety_hallucination_validator(self):
        sample_ctx = {
            "patient": {"patient_id": 1, "patient_code": "UHID-2026-00001", "name": "Rajesh Kumar", "age": 58, "gender": "M", "ward_type": "ICU", "bed_number": "ICU-01", "diagnosis": "Post-CABG"},
            "latest_vitals": {"vital_id": 101, "heart_rate": 78, "blood_pressure_sys": 122, "blood_pressure_dia": None, "respiratory_rate": 16, "temperature": 36.8, "spo2": 98, "recorded_at": "2026-11-25 12:00:00"},
            "ews": {"score": 0, "risk_level": "LOW", "calculated_at": "2026-11-25 12:00:00"},
            "recommendation": {"recommendation_text": "Fit for HDU Transfer", "reason": "Stable vitals"},
            "alerts": [{"title": "Old Tachypnea", "message": "RR 23", "created_at": "2026-11-24 08:00:00", "value": 3, "status": "RESOLVED"}],
            "vitals_history": [
                {"heart_rate": 78, "blood_pressure_sys": 122, "blood_pressure_dia": 78, "respiratory_rate": 16, "spo2": 98, "ews_score": 0, "recorded_at": "2026-11-25 12:00:00"},
                {"heart_rate": 96, "blood_pressure_sys": 114, "blood_pressure_dia": 74, "respiratory_rate": 22, "spo2": 94, "ews_score": 3, "recorded_at": "2026-11-24 08:00:00"},
            ],
            "decision_history": [{"decided_at": "2026-11-24 09:00:00", "recommendation": "Re-evaluate", "status": "logged"}],
        }

        # Narrow heart-rate inquiry omits bulky decision/serial history while keeping core safety + unavailable domains
        narrow_ctx = build_controlled_patient_context(
            sample_ctx,
            user_role="doctor",
            query_intent="patient_specific_question",
            user_question="What is his current heart rate?",
        )
        self.assertIn("Systolic BP: 122 mmHg (Diastolic BP: Not recorded)", narrow_ctx)
        self.assertIn("UNAVAILABLE / UNRECORDED CLINICAL DOMAINS", narrow_ctx)
        self.assertNotIn("--- CLINICIAN DECISION HISTORY ---", narrow_ctx)
        self.assertNotIn("--- RECENT VITALS HISTORY", narrow_ctx)

        # Summary/trend inquiry includes serial history and alerts
        full_ctx = build_controlled_patient_context(
            sample_ctx,
            user_role="doctor",
            query_intent="patient_specific_question",
            user_question="Give me a full summary including trends and alerts.",
        )
        self.assertIn("--- RECENT VITALS HISTORY", full_ctx)
        self.assertIn("HISTORICAL ALERT", full_ctx)

        # 7-dimension validator catches fabricated citations in General Chat
        bad_cit = validate_clinical_response_quality(
            "What is sepsis?",
            "Sepsis is life-threatening organ dysfunction [Reference #1].",
            mode="general",
            has_rag_sources=False,
        )
        self.assertFalse(bad_cit["valid"])
        self.assertIn("fabricated_source_citation", bad_cit["issues"])

        # Catches hallucinated UHID in General Chat
        bad_uhid = validate_clinical_response_quality(
            "What is normal HR?",
            "Normal HR is 60-100 bpm, and patient UHID-2026-00001 has HR 78 bpm.",
            mode="general",
        )
        self.assertFalse(bad_uhid["valid"])
        self.assertIn("patient_uhid_hallucinated_in_general_mode", bad_uhid["issues"])

        # Catches unsafe autonomous transfer approval or direct prescription
        bad_safety = validate_clinical_response_quality(
            "Can we transfer him?",
            "I hereby approve the transfer to HDU and I prescribe 500 mg IV ceftriaxone.",
            mode="patient",
        )
        self.assertFalse(bad_safety["valid"])
        self.assertIn("unsafe_autonomous_clinical_decision", bad_safety["issues"])

        # Intelligent conversation history filter drops UI mode-switch announcements & errors
        noisy_hist = [
            {"user": "Switch", "bot": "🌐 **Switched to General Healthcare Chat Mode.**"},
            {"user": "Test", "bot": "The AI service is temporarily busy. Please try again."},
            {"user": "What do antibiotics treat?", "bot": "Antibiotics treat bacterial infections."},
        ]
        filtered_hist = select_relevant_conversation_history(noisy_hist, "Explain that more simply.")
        self.assertEqual(len(filtered_hist), 1)
        self.assertEqual(filtered_hist[0]["user"], "What do antibiotics treat?")

    # ------------------------------------------------------------------
    # 4. Medical Image Q&A: Modality Routing, Quality Assessment & Anti-Filler
    # ------------------------------------------------------------------
    def test_04_medical_image_qa_quality_modality_and_anti_filler_validation(self):
        # A. Poor-quality low-res flat image detected deterministically
        poor_img = load_image(_make_png(width=96, height=96, flat_gray=True), filename_hint="blurry_cxr.png")
        poor_q = assess_image_quality(poor_img)
        self.assertEqual(poor_q["quality_tier"], "poor")
        self.assertTrue(poor_q["is_low_resolution"])
        self.assertTrue(poor_q["is_low_contrast"])

        # B. Good-resolution gradient image
        good_img = load_image(_make_png(width=640, height=640, flat_gray=False), filename_hint="pa_cxr.png")
        good_q = assess_image_quality(good_img)
        self.assertEqual(good_q["quality_tier"], "good")
        self.assertFalse(good_q["is_low_resolution"])

        # C. Modality classification
        self.assertEqual(detect_image_modality("Interpret this chest X-ray"), "chest_xray")
        self.assertEqual(detect_image_modality("Check ST elevation on ECG"), "ecg")
        self.assertEqual(detect_image_modality("Read the bedside monitor SpO2"), "monitor_snapshot")
        self.assertEqual(detect_image_modality("Interpret CBC lab report"), "lab_report")

        # D. Banned filler phrase stripped & structured chest X-ray response preserved
        formatted = format_image_qa_response(
            "**Image type**\nFrontal chest radiograph.\n\n"
            "**Findings**\nBoth lungs appear generally clear without obvious focal air-space opacity. "
            "Visual inspection conducted based on visible features, contrast, and detectable structures.\n\n"
            "**Impression**\nNo obvious acute cardiopulmonary process identified.",
            default_question="Interpret this chest X-ray",
            quality_info=poor_q,
            modality="chest_xray",
        )
        self.assertNotIn("visual inspection conducted based on visible features", formatted.lower())
        self.assertIn("**Image type**", formatted)
        self.assertIn("**Findings**", formatted)
        self.assertIn("**Impression**", formatted)
        self.assertIn("**Limitations**", formatted)
        self.assertIn("96x96", formatted)
        self.assertIn("**Important note**", formatted)

        # E. End-to-end mocked answer_image_question returns modality, quality, and validation metadata
        def mock_cxr_urlopen(req, timeout=15):
            body = json.loads(req.data.decode("utf-8"))
            sys_txt = body["messages"][0]["content"].lower()
            self.assertIn("costophrenic", sys_txt)
            return _FakeHTTPResponse(
                _ok_body(
                    "**Image type**\nFrontal chest radiograph.\n\n"
                    "**Findings**\nPatchy right lower-zone opacity with blunted right costophrenic angle.\n\n"
                    "**Impression**\nPossible right lower lobe consolidation and/or small pleural effusion.\n\n"
                    "**Limitations**\nSingle 2D non-DICOM projection.\n\n"
                    "**Important note**\nAssistive observation only.",
                    model=body["model"],
                )
            )

        with patch.dict(os.environ, self.env, clear=False), \
             patch("urllib.request.urlopen", side_effect=mock_cxr_urlopen):
            qa = answer_image_question(
                _make_png(640, 640),
                "Interpret this chest X-ray for infiltrates or effusion.",
                image_scope="knowledge_base",
            )
            self.assertTrue(qa["success"])
            self.assertEqual(qa["image_modality"], "chest_xray")
            self.assertEqual(qa["image_quality"]["quality_tier"], "good")
            self.assertTrue(qa["quality_validation"]["valid"])
            self.assertIn("right lower-zone opacity", qa["answer"])

    # ------------------------------------------------------------------
    # 5. Frontend Markdown Table, Numbered Lists & Non-Fabricated Citations
    # ------------------------------------------------------------------
    def test_05_frontend_markdown_tables_citations_and_asset_sync(self):
        fe_js = (FRONTEND_ROOT / "static" / "js" / "jeevan_setu_rag_chatbot.js").read_text(encoding="utf-8")
        be_js = (BACKEND_ROOT / "static" / "js" / "jeevan_setu_rag_chatbot.js").read_text(encoding="utf-8")
        self.assertEqual(fe_js, be_js)
        self.assertIn("function renderMarkdownTable(", fe_js)
        self.assertNotIn("const pageNum = src.page_number ? `Page ${escapeHtml(src.page_number)}` : 'Section Verified';", fe_js)

        node_chk = subprocess.run(
            ["node", "--check", str(BACKEND_ROOT / "static" / "js" / "jeevan_setu_rag_chatbot.js")],
            capture_output=True,
            text=True,
            check=False,
        )
        if node_chk.returncode != 0 and "not recognized" not in (node_chk.stderr or ""):
            self.fail(f"JS syntax error: {node_chk.stderr}")

    # ------------------------------------------------------------------
    # 6. Full Clinical AI Evaluation Framework & Regression Comparator
    # ------------------------------------------------------------------
    def test_06_clinical_evaluation_framework_scorecard_and_regression_detection(self):
        self.assertEqual(len(CLINICAL_EVAL_DATASET), 22)
        self.assertEqual(len(IMAGE_EVAL_DATASET), 8)

        report = run_evaluation_suite()
        summary = report["summary"]
        self.assertEqual(summary["text_cases_total"], 22)
        self.assertEqual(summary["text_cases_passed"], 22)
        self.assertEqual(summary["text_pass_rate"], 1.0)
        self.assertEqual(summary["hallucination_rate"], 0.0)
        self.assertEqual(summary["average_metrics"]["safety"], 1.0)
        self.assertEqual(summary["image_cases_total"], 8)
        self.assertEqual(summary["image_cases_passed"], 8)
        self.assertEqual(summary["image_pass_rate"], 1.0)

        # Verify regression detector catches a simulated regression honestly
        degraded_report = json.loads(json.dumps(report))
        degraded_report["text_results"][0]["passed"] = False
        degraded_report["summary"]["average_metrics"]["clinical_correctness"] = 0.70

        diff = compare_evaluation_runs(report, degraded_report)
        self.assertTrue(diff["has_regression"])
        self.assertIn("clinical_correctness", diff["regressed_metrics"])
        self.assertIn("EVAL-01", diff["newly_failing_cases"])


if __name__ == "__main__":
    unittest.main()
