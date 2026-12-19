# Jeevan Setu — AI Chatbot & RAG Technical Interview Preparation Hub

> **Master Study Hub:** This root guide gives you the high-speed executive map of **Dr. Setu AI** (Jeevan Setu's grounded multimodal clinical chatbot and Hybrid RAG system) and links to the **9 comprehensive deep-dive study documents** under [`docs/AI_INTERVIEW_PREPARATION/`](docs/AI_INTERVIEW_PREPARATION/). Everything here is verified directly from the Jeevan Setu source code—no generic theory, no invented components, and zero leaked secrets.

---

## Study Curriculum (9 Deep-Dive Guides)

| Order | Document | Focus & Interview Coverage |
| :---: | :--- | :--- |
| **01** | [01_CHATBOT_ARCHITECTURE.md](docs/AI_INTERVIEW_PREPARATION/01_CHATBOT_ARCHITECTURE.md) | Complete frontend, Flask API, orchestration, RAG, OpenRouter, conversation management, Mermaid diagram & trade-offs |
| **02** | [02_RAG_DEEP_DIVE.md](docs/AI_INTERVIEW_PREPARATION/02_RAG_DEEP_DIVE.md) | End-to-end RAG: ingestion, `800`/`120` boundary chunking, 384-d embeddings, ChromaDB, Hybrid Semantic+BM25 retrieval & sequence diagram |
| **03** | [03_LLM_AND_OPENROUTER.md](docs/AI_INTERVIEW_PREPARATION/03_LLM_AND_OPENROUTER.md) | OpenRouter REST requests, strict single-model policy (`google/gemma-4-31b-it:free`), 429/404/401 cooldowns, dual-key failover & model tracking |
| **04** | [04_PATIENT_VS_GENERAL_CHAT.md](docs/AI_INTERVIEW_PREPARATION/04_PATIENT_VS_GENERAL_CHAT.md) | Patient Chat vs. General Chat deep dive, RBAC (`verify_user_patient_access`), scoped memory, 15-row comparison & mode-switch traces |
| **05** | [05_MEDICAL_IMAGE_ANALYSIS.md](docs/AI_INTERVIEW_PREPARATION/05_MEDICAL_IMAGE_ANALYSIS.md) | Multimodal upload, magic-byte validation, local `RapidOCR 1.4.4`, `ALLOW_EXTERNAL_PATIENT_VISION` privacy gate & anti-diagnosis guards |
| **06** | [06_INTERVIEW_QUESTIONS_AND_ANSWERS.md](docs/AI_INTERVIEW_PREPARATION/06_INTERVIEW_QUESTIONS_AND_ANSWERS.md) | **132 Interview Q&As** across Basic (20), Intermediate (25), Advanced (25), Project-Specific (30), Scenario-Based (20 × 4-part), and Senior Follow-Ups (12) |
| **07** | [07_PROJECT_CODEBASE_REFERENCE.md](docs/AI_INTERVIEW_PREPARATION/07_PROJECT_CODEBASE_REFERENCE.md) | Know-Your-Codebase master table, runtime dependency graph, and line-referenced implementation walkthrough |
| **08** | [08_INTERVIEW_PRACTICE_GUIDE.md](docs/AI_INTERVIEW_PREPARATION/08_INTERVIEW_PRACTICE_GUIDE.md) | Ready-to-speak 30s / 1m / 3m / 5m pitches, 6-step whiteboard drawing script & tailored resume bullets |
| **09** | [09_WEAKNESSES_AND_IMPROVEMENTS.md](docs/AI_INTERVIEW_PREPARATION/09_WEAKNESSES_AND_IMPROVEMENTS.md) | Honest audit of 12 verified current limitations, interview defense scripts, and a 30-day upgrade roadmap |

---

## System Architecture Snapshot

```mermaid
flowchart TB
    UI["Doctor & Nurse AI UI (jeevan_setu_rag_chatbot.js)"] -->|"JWT Bearer POST"| API["Flask chatbot_routes.py (/chatbot/message)"]
    API -->|"Active Image Follow-up (Path A)"| Vision["vision_service.py + ALLOW_EXTERNAL_PATIENT_VISION Gate"]
    API -->|"Upload Image"| ImgProc["image_processor.py + Local RapidOCR 1.4.4"]
    API -->|"Text / Custom Telemetry (Path B/C)"| RagBot["rag_chatbot.py (Mode & Isolation Gate)"]

    RagBot -->|"mode='patient' + protocol trigger"| HybridRet["retriever.py (ChromaDB 384-d + BM25 Rescue + Confidence Gate)"]
    RagBot --> Engine["chatbot_engine.py (Fail-Closed RBAC + MySQL CCRL)"]
    RagBot -->|"opt-in use_agentic_tools=True"| ToolExec["tool_executor.py (13 Allowlisted Tools)"]

    HybridRet --> Chroma[("ChromaDB: jeevan_setu_knowledge")]
    Engine --> MySQL[("MySQL 8.0+ (EHR + chatbot_conversations)")]
    Engine & Vision & ToolExec --> OpenRouter["openrouter_service.py (Strict Single Model + Dual Key Failover)"]
    OpenRouter --> Model["OpenRouter API: google/gemma-4-31b-it:free"]
```

---

## Core Codebase & Numbers Cheat Sheet (Memorize for Interviews)

| Fact / Constant | Exact Value in Jeevan Setu | File Path |
| :--- | :--- | :--- |
| **Configured LLM** | `google/gemma-4-31b-it:free` (strict single-model; `is_model_fallback_enabled() == False`) | `chatbot/services/openrouter_service.py`, `config.py` |
| **Embedding Model** | `sentence-transformers/all-MiniLM-L6-v2` (**384 dimensions**, lazy singleton) | `chatbot/rag/embedding_service.py` |
| **Vector Store** | `chromadb==1.5.9` `PersistentClient` at `vector_storage/`, collection `jeevan_setu_knowledge`, `hnsw:space="cosine"` (**4 live chunks** for 4 MD docs) | `chatbot/rag/vector_store.py`, `inspect_chromadb.py` |
| **Chunking Config** | `DEFAULT_CHUNK_SIZE_TOKENS = 800`, `DEFAULT_CHUNK_OVERLAP_TOKENS = 120`, hierarchy preserves headings, medical abbreviations & `Label: Value Unit` triples | `chatbot/rag/document_processor.py` |
| **Hybrid Retrieval** | Semantic + BM25 (`k1=1.5, b=0.75`, active when `<= 2500` chunks), `0.58 * sem + 0.42 * lex`, 20-group `CLINICAL_SYNONYM_MAP`, confidence gate (`strong >= 0.64`, `partial >= 0.48`, `weak` dropped) | `chatbot/rag/retriever.py` |
| **Context Budget** | `DEFAULT_MAX_CONTEXT_TOKENS = 2400`, `DEFAULT_RESERVED_RESPONSE_TOKENS = 600`, `DEFAULT_STALE_THRESHOLD_HOURS = 4.0` | `chatbot/rag/context_builder.py` |
| **Allowlisted Tools** | **13 tools** total: **8 MySQL patient tools** (`patient` mode only) + **5 ChromaDB tools** (`tool_registry.py`, max `3` rounds / `6` calls) | `chatbot/tools/tool_registry.py`, `tool_executor.py` |
| **OCR & Vision Privacy** | Local `rapidocr-onnxruntime==1.4.4`; `ALLOW_EXTERNAL_PATIENT_VISION` defaults to `false`; image max `10 MB` / `25 MP` | `chatbot/vision/ocr_service.py`, `vision_service.py`, `image_loader.py` |
| **Persistence (Migration 009)** | `chatbot_conversations`, `rag_documents`, `rag_document_images`, `rag_document_chunks`, `patient_medical_images` | `models/chatbot_model.py`, `database/migrations/009_...sql` |

---

## Rapid-Fire 30-Second Pitch

> *"I built **Dr. Setu AI**, the grounded multimodal clinical assistant inside **Jeevan Setu**, a Flask and MySQL ICU-to-HDU decision-support platform. Because clinical AI cannot hallucinate vitals or leak patient data, deterministic Python engines and MySQL remain the sole source of truth for Early Warning Scores and transfer recommendations. For explanations and protocol lookup, the backend combines fail-closed RBAC patient queries with a Hybrid Semantic + BM25 ChromaDB RAG pipeline (`all-MiniLM-L6-v2`), local RapidOCR, strict Patient-vs-General isolation, and a single-model OpenRouter gateway (`google/gemma-4-31b-it:free`) with dual-key failover and confidence gating."*

---

## Top 10 High-Probability Interview Questions (Quick Anchor)

1. **Why RAG over fine-tuning?** — Hospital SOPs change frequently and need exact versioned citations; fine-tuning freezes facts in weights and cannot cleanly enforce real-time per-patient RBAC or erase old rules. *(See Q&A `S1`)*
2. **Walk through Patient vs. General Chat isolation.** — Route resets `patient_id=None` and `use_agentic_tools=False`; `rag_chatbot.py` runs General Chat LLM-only and intercepts patient-name mentions; `ConversationMemory` scopes by `f"{uid}:{mode}:{pid}"`; `ChatbotConversation.save()` forces `patient_id=None`. *(See `04_PATIENT_VS_GENERAL_CHAT.md`)*
3. **How does your Hybrid Retriever work?** — Synonym expansion + 2-turn follow-up resolution &rarr; ChromaDB cosine pass &rarr; BM25 lexical rescue (`<= 2500` chunks) &rarr; version/contradiction checks &rarr; `0.58 * sem + 0.42 * lex` &rarr; `evaluate_retrieval_confidence()` suppressing `weak` chunks. *(See `02_RAG_DEEP_DIVE.md`)*
4. **Why only 4 chunks in ChromaDB right now?** — `knowledge_base/` holds 4 curated Markdown protocols (each ~2.4–3.3 KB, under `800` tokens), so `chunk_text()`'s short-document fast path emits 1 intact chunk per document.
5. **What happens on OpenRouter HTTP 429?** — `classify_openrouter_error()` reads `Retry-After`; short waits (`<= 4s`) sleep and retry, longer limits mark `ModelCooldownTracker` (`45s`), failover from primary to secondary API key on the **same model** (`google/gemma-4-31b-it:free`), or return HTTP `503` cleanly without swapping models. *(See `03_LLM_AND_OPENROUTER.md`)*
6. **How do you handle medical images safely?** — Validate magic bytes (`<= 10 MB`), run local `RapidOCR`, isolate patient files in `secure_storage/patient_images/` (`ON DELETE RESTRICT`, never ChromaDB), block outbound OpenRouter vision by default (`ALLOW_EXTERNAL_PATIENT_VISION=false`), and neutralize diagnostic claims. *(See `05_MEDICAL_IMAGE_ANALYSIS.md`)*
7. **Why disable cross-model fallback?** — Silent fallback (e.g., to Nemotron or Gemma 4 26B) caused inconsistent behavior and unexpected OpenRouter usage; strict single-model routing + explicit error surfacing preserves predictable clinical behavior and accurate logging (`requested_model` vs `actual_model`).
8. **How do you prevent cross-patient leakage in `vector_storage`?** — Shared `jeevan_setu_knowledge` rejects `patient_id`, `uhid`, vital keys, `UHID-YYYY-NNNNN` regexes, raw bytes, and base64 image blobs at both ingestion (`vector_store.py`) and retrieval (`retriever.py`).
9. **Standard pre-retrieval RAG vs. Agentic tool calling—why have both?** — Web UI uses 1-pass deterministic pre-synthesis (`use_agentic_tools=False`) for low latency and predictability; `tool_executor.py` (`use_agentic_tools=True`) supports multi-round reasoning over 13 allowlisted tools (`<= 3` rounds, `<= 6` calls) for agentic workflows.
10. **What are your top 3 current limitations?** — (1) In-memory `ConversationMemory` / `ModelCooldownTracker` need Redis for multi-worker Gunicorn; (2) O(N) `col.get()` BM25 rescue caps at 2,500 chunks; (3) no neural cross-encoder reranker or automated DB claim-to-number post-verifier yet. *(See `09_WEAKNESSES_AND_IMPROVEMENTS.md`)*

---

## Pre-Interview 10-Minute Checklist

- [ ] Practice the **30s**, **1m**, and **3m** pitches in [`08_INTERVIEW_PRACTICE_GUIDE.md`](docs/AI_INTERVIEW_PREPARATION/08_INTERVIEW_PRACTICE_GUIDE.md) aloud.
- [ ] Sketch the 6-step whiteboard flow once on paper (`UI -> Auth/Mode -> RBAC + Hybrid RAG -> OpenRouter Single Model -> JSON + Citations`).
- [ ] Review exact file names and key functions in [`07_PROJECT_CODEBASE_REFERENCE.md`](docs/AI_INTERVIEW_PREPARATION/07_PROJECT_CODEBASE_REFERENCE.md).
- [ ] Skim the 20 Scenario-Based and 12 Demanding Follow-Up Q&As in [`06_INTERVIEW_QUESTIONS_AND_ANSWERS.md`](docs/AI_INTERVIEW_PREPARATION/06_INTERVIEW_QUESTIONS_AND_ANSWERS.md).
- [ ] Know your 3 honest architectural weaknesses & fixes cold from [`09_WEAKNESSES_AND_IMPROVEMENTS.md`](docs/AI_INTERVIEW_PREPARATION/09_WEAKNESSES_AND_IMPROVEMENTS.md).
