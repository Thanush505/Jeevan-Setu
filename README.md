<div align="center">

<img src="Jeevan-Setu-Final/Jeevan_setu_frontend/assets/jeevan_setu_logo.png" alt="Jeevan Setu Logo" width="110" />

# Jeevan Setu

**Clinical Decision Support, ICU/HDU Monitoring & Multi-Role Hospital Workflow Platform**

*Connecting bedside telemetry, deterministic Early Warning Score (EWS) assessment, ICU-to-HDU transfer workflows, multi-nurse & medication allocation, QR-based multilingual attendant updates, and grounded multimodal AI assistance (**Dr. Setu AI**) in a unified clinical web platform.*

<p>
  <img src="https://img.shields.io/badge/Python-3.10%2B%20(3.12%20verified)-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Flask-3.1.0-000000?style=flat-square&logo=flask&logoColor=white" alt="Flask 3.1.0" />
  <img src="https://img.shields.io/badge/MySQL-8.0%2B-4479A1?style=flat-square&logo=mysql&logoColor=white" alt="MySQL 8.0+" />
  <img src="https://img.shields.io/badge/ChromaDB-1.5.9-FF6F00?style=flat-square" alt="ChromaDB 1.5.9" />
  <img src="https://img.shields.io/badge/OpenRouter-gemma--4--31b--it%3Afree-6366F1?style=flat-square" alt="OpenRouter Single Model" />
  <img src="https://img.shields.io/badge/License-Not%20Specified-64748B?style=flat-square" alt="License Not Specified" />
</p>

<p>
  <a href="#project-overview">Overview</a> &bull;
  <a href="#key-features">Features</a> &bull;
  <a href="#system-architecture">Architecture</a> &bull;
  <a href="#clinical-decision-support">Clinical CDS</a> &bull;
  <a href="#ai-architecture">AI &amp; RAG</a> &bull;
  <a href="#database-architecture">Database</a> &bull;
  <a href="#installation-and-setup">Setup</a> &bull;
  <a href="#security-and-privacy">Security</a> &bull;
  <a href="#testing-and-development">Testing</a> &bull;
  <a href="#roadmap">Roadmap</a>
</p>

</div>

---

<details>
<summary><strong>Table of Contents</strong></summary>

1. [Project Overview](#project-overview)
2. [Key Features](#key-features)
3. [System Architecture](#system-architecture)
4. [Technology Stack](#technology-stack)
5. [Portal Breakdown](#portal-breakdown)
6. [Clinical Decision Support](#clinical-decision-support)
7. [AI Architecture](#ai-architecture)
8. [Database Architecture](#database-architecture)
9. [Project Directory Structure](#project-directory-structure)
10. [Installation and Setup](#installation-and-setup)
11. [Environment Configuration](#environment-configuration)
12. [Application Screenshots](#application-screenshots)
13. [Security and Privacy](#security-and-privacy)
14. [Testing and Development](#testing-and-development)
15. [Roadmap](#roadmap)
16. [Contribution Guidelines](#contribution-guidelines)
17. [Disclaimer](#disclaimer)
18. [Closing Summary](#closing-summary)

</details>

---

## Project Overview

### What Is Jeevan Setu?

**Jeevan Setu** (*"Bridge of Life"*) is a full-stack hospital inpatient workflow and clinical decision-support system (CDSS) built with **Python (Flask 3.1.0)** and **MySQL 8.0+**. It provides dedicated, role-scoped web portals for **Administrators**, **Doctors**, **Nurses**, and **Patient Attendants**, paired with an in-browser **Developer Telemetry Simulator** and a standalone CLI telemetry generator for end-to-end validation.

### Healthcare Problem Addressed

Critical-care units face recurring operational bottlenecks:

- **Fragmented Bedside Awareness:** Vital signs, clinical alerts, nursing notes, and medication administration records often live across disconnected views.
- **Manual Step-Down / Escalation Decisions:** Determining when an ICU patient is stable enough for High Dependency Unit (HDU) step-down—or when an HDU/General Ward patient requires urgent ICU escalation—needs transparent, repeatable scoring.
- **Single-Nurse Assignment Bottlenecks:** Real inpatient care requires assigning multiple nurses per patient and routing individual medication orders to specific nurses without losing auditability.
- **Family Communication Gaps:** Patient attendants need safe, clear, mobile-accessible updates in their native language without exposing full clinical records or staff workflows.
- **Ungrounded Clinical AI:** General-purpose LLMs cannot safely answer patient-specific questions unless grounded strictly in authoritative hospital databases and approved institutional guidelines.

### Primary Objectives

1. **Deterministic, Explainable CDS:** Compute 4-parameter Early Warning Scores (EWS) and unit-aware ICU/HDU transfer recommendations strictly via auditable backend rules, leaving final clinical sign-off to physicians.
2. **Role-Scoped Access & Accountability:** Enforce RBAC, patient-to-nurse assignment boundaries, and immutable action auditing across all staff portals.
3. **Many-to-Many Clinical Care Coordination:** Support multi-nurse patient coverage (`patient_nurse_assignments`) and per-order medication nurse allocation (`medication_nurse_assignments`) alongside MAR tracking.
4. **Grounded Multimodal AI Assistance:** Power **Dr. Setu AI** using OpenRouter (`google/gemma-4-31b-it:free` under a strict single-model policy), allowlisted MySQL clinical tools, a PHI-free ChromaDB protocol knowledge base, and privacy-gated image analysis.
5. **Multilingual QR Attendant Access:** Deliver read-only status, EWS visibility, and bedside assistance requests to family members across six languages via time-bound QR tokens.

### Intended Users

| User Role | Portal / Entry Point | Primary Focus |
| :--- | :--- | :--- |
| **Hospital Administrator** | Admin Portal | Staff/role lifecycle, patient admissions, ward & bed capacity, multi-nurse assignments, QR token control, analytics, audit logs, backups, thresholds |
| **Attending Doctor** | Doctor Portal | Patient surveillance, EWS trends, ICU/HDU transfer approvals, medication ordering & nurse allocation, Dr. Setu AI, PDF/CSV/JSON clinical reports |
| **Staff Nurse** | Nurse Portal | Assigned patient monitoring, bedside vitals & fluid I/O entry, Medication Administration Record (MAR), nursing notes, alerts & tasks, Dr. Setu AI |
| **Patient Attendant** | Mobile QR Portal | QR-verified patient status & current unit view, EWS awareness, 6-language UI, assistance requests to nursing staff |
| **Developer / QA Engineer** | Web & CLI Simulators | Isolated in-memory telemetry scenarios, EWS/DB verification, and standalone HTTP API stress testing |

---

## Key Features

### Patient Management
- Inpatient registration with UHID tracking, demographic profiles, documented diagnosis, care-unit placement, and status filtering (`admitted` / discharged).
- Multi-nurse assignment management (`patient_nurse_assignments`) allowing Admins to assign multiple active nurses to a patient while preserving historical assignments.
- Bulk status updates, discharge processing, admission metadata lookups, and longitudinal patient histories.

### Clinical Decision Support
- Pure-Python 4-parameter EWS engine (`modules/scoring_engine.py`) with dynamic risk thresholds persisted in `system_settings`.
- Dual decision layers: a core 3-tier total-score evaluator (`services/decision_service.py`) and a unit-aware ICU/HDU/General transfer engine (`modules/decision_engine.py`) with single-parameter red-flag escalation.
- Transparent parameter-level reasoning (`modules/explanation_engine.py`) and explicit clinician `approve`, `reject`, and `request-info` workflows.

### ICU / HDU Monitoring
- Centralized, tab-aware **5-second non-overlapping AJAX refresh** (`auto_refresh_manager.js`) that pauses when tabs are hidden and avoids overwriting active form inputs.
- Bedside vitals capture (HR, RR, systolic/diastolic BP, temperature, SpO2, consciousness, blood sugar, urine output) plus fluid Intake/Output recording (`/api/v1/alerts/api/io/record` and `/alerts/api/io/record`).
- Per-parameter warning/critical alerts and emergency `ews_total` critical alerts with duplicate suppression.

### Doctor Portal
- **My Patients** and **All Patients** directories, **Pending Approvals**, **Transfer Recommendations**, **EWS Calculator**, and longitudinal **EWS Trends**.
- **Medication Orders** workspace for prescribing orders, setting schedules/PRN flags, assigning eligible nurses per order, pausing/resuming, or discontinuing.
- **Dr. Setu AI** Clinical Assistant, **Patient Reports** (ReportLab PDF, CSV, JSON), **Alerts & Notifications**, duty availability toggle, and unified **Settings**.

### Nurse Portal
- Assigned-patient monitoring dashboard enforcing multi-nurse assignment access, bedside **Enter Vitals**, **EWS Calculator**, and **I/O Chart**.
- **Medication Log (MAR)** for recording `administered`, `held`, `refused`, `omitted`, and `delayed` administrations across assigned orders.
- Structured **Nursing Notes** (`clinical_notes`), **Patient Summary AI**, **Alerts / Tasks**, duty availability toggle, and unified **Settings**.

### Admin Portal
- Full operational overview across **Users & Roles** (backed by `users`, `roles`, `admins`, `doctors`, `nurses`), **Patient Management**, and **Beds & Wards**.
- **Attendant Access** token lifecycle (generate, regenerate, revoke QR tokens), **Clinical Reports**, **EWS Analytics**, and **Resource Utilization**.
- **Audit Logs**, real **MySQL Backup & Restore** (`.sql` / `.sql.gz` with SHA-256 verification), and **System Settings** (dynamic EWS thresholds & expired token cleanup).

### Attendant Portal
- Mobile-first QR workflow (`/qr/<token_or_code>` &rarr; `attendant_access.html` &rarr; `patient_update_mobile_view_replica.html`) supporting local hosts and HTTPS Dev Tunnels (`ATTENDEE_PORTAL_BASE_URL`).
- Displays verified patient demographics, current unit/bed, EWS score & severity, latest vitals, and an in-browser QR scanner (`html5-qrcode.min.js`).
- **6-language localization** (`en`, `kn`, `hi`, `ta`, `te`, `ml`), bedside assistance request creation/cancellation (`attendant_assistance_requests`), Dark/Light theme toggle, and bottom logout.

### AI Clinical Assistant (Dr. Setu AI)
- Dual-mode architecture separating **Patient Chat** (verified MySQL patient context) from **General Chat** (medical guidelines only—zero patient data injected).
- **13 allowlisted function-calling tools** (8 MySQL patient tools + 5 ChromaDB knowledge tools), multi-turn conversation history, and a **New Chat** action creating clean threads without deleting saved conversations.
- Enforces a strict single-model OpenRouter policy (`google/gemma-4-31b-it:free`) with dual API-key failover and classified error reporting.

### Medical Image Analysis
- Local OCR text extraction powered by `rapidocr-onnxruntime==1.4.4` with reading-order bounding-box sorting and confidence reporting when supplied by the engine.
- Optional OpenRouter vision description (`google/gemma-4-31b-it:free`) gated for patient images behind `ALLOW_EXTERNAL_PATIENT_VISION` (defaults to `false`).
- Anti-injection text sanitization and neutralization of prohibited diagnostic, prescribing, or transfer-approval phrases.

### Medication Management
- Complete inpatient medication lifecycle (`pending`, `active`, `paused`, `completed`, `discontinued`) with optional generic name, dosage unit, administration schedule, and PRN indication (`014` + `016`).
- Independent many-to-many nurse allocation per medication order (`medication_nurse_assignments`) with duplicate active-assignment prevention and full MAR traceability (`medication_administrations`).

### Telemetry Simulators
- **Web Developer Telemetry Simulator:** Dynamically fetches real database patients (`/api/v1/developer/telemetry-simulator/db-patients`) into an isolated **in-memory sandbox** (never writes simulated vitals to live MySQL clinical tables), supporting scenario transitions, load presets, readback, and EWS verification.
- **Standalone CLI Simulator (`telemetry_simulator/`):** Separate Python client sending continuous scenario-driven vital streams to the Flask API for full database-persisted integration testing.

### Security, Authentication & Theming
- Salted password hashing (`Werkzeug` scrypt/PBKDF2 with `bcrypt` fallback and transparent legacy SHA-256 upgrade), HS256 JWT + `jti` blacklist + session revocation on password reset or change.
- HTTP security headers (`HSTS`, `CSP`, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`), cookie CSRF origin verification, strict CORS allowlists, and sliding-window rate limiting.
- Centralized Dark/Light theme engine (`theme.css` + `theme_manager.js`) synchronized across portals via `localStorage` (`jeevan_setu_theme`).

---

## System Architecture

```mermaid
flowchart TB
    subgraph Clients["Client Interfaces"]
        AdminUI["Admin Portal - 11 Views"]
        DoctorUI["Doctor Portal - 12 Views"]
        NurseUI["Nurse Portal - 10 Active Views"]
        AttendantUI["Attendant Mobile Portal - 6 Languages"]
        WebSimUI["Developer Web Telemetry Simulator"]
        CLISim["Standalone CLI Telemetry Simulator"]
    end

    subgraph Backend["Flask 3.1.0 Backend - app.py"]
        Middleware["Security Middleware - Headers, CORS, CSRF, Rate Limit, RBAC"]
        StaticServe["Universal Static & Template Resolver - 5s AJAX Sync"]
        HTTPSGw["Optional HTTPS Gateway - Port 5443"]
        APIRouter["REST API Layer - 21 Blueprints, 286 Routes"]
    end

    subgraph Clinical["Deterministic Clinical & Sandbox Engines"]
        Scoring["EWS Scoring Engine - 4 Parameters"]
        Decision["Decision Engine - 3-Tier & Unit Rules"]
        Explain["Explanation Engine - Parameter Breakdown"]
        Alerts["Alert & Notification Engine - Duplicate Suppression"]
        Reports["Report Engine - ReportLab PDF, CSV, JSON"]
        Sandbox["In-Memory Telemetry Sandbox - No Clinical DB Writes"]
    end

    subgraph AI["AI & Hybrid Multimodal RAG Layer"]
        ChatEngine["Dr. Setu Chatbot Engine - Patient vs General Modes"]
        ToolReg["Allowlisted Tool Registry - 8 MySQL + 5 Chroma"]
        RAG["ChromaDB Retriever & all-MiniLM-L6-v2 Embeddings"]
        VisionOCR["Local RapidOCR & Privacy-Gated Vision Service"]
        OpenRouter["OpenRouter Client - Single Model + Dual-Key Failover"]
    end

    subgraph Storage["Persistence & External Services"]
        MySQL["MySQL 8.0+ - 40 Tables, Pooled Connections"]
        Chroma["ChromaDB Vector Store - jeevan_setu_knowledge"]
        DiskStore["Local Storage - Images, MySQL Backups, Outbox"]
        LLM["OpenRouter API - google/gemma-4-31b-it:free"]
        SMTP["SMTP Server or Local Dev SMTP Sink"]
    end

    AdminUI & DoctorUI & NurseUI & AttendantUI --> Middleware
    AttendantUI -.->|"Mobile Camera HTTPS"| HTTPSGw
    HTTPSGw --> Middleware
    WebSimUI --> Middleware
    CLISim -->|"POST vitals submission"| Middleware

    Middleware --> StaticServe
    Middleware --> APIRouter

    APIRouter --> Scoring & Decision & Alerts & Reports
    Scoring & Decision --> Explain
    APIRouter -->|"Web Simulator"| Sandbox
    Sandbox -.->|"Read-only patient list"| MySQL

    APIRouter --> ChatEngine & VisionOCR
    ChatEngine --> ToolReg
    ToolReg --> MySQL & RAG
    RAG --> Chroma
    ChatEngine & VisionOCR --> OpenRouter
    OpenRouter --> LLM

    Scoring & Decision & Alerts & Reports & APIRouter --> MySQL
    APIRouter & VisionOCR --> DiskStore
    APIRouter --> SMTP
```

### Core Clinical Data Flow

1. **Vitals Ingestion:** A nurse submits bedside vitals (or the CLI simulator posts telemetry) via `POST /api/v1/vitals` or `/vitals/patient/<id>/submit`.
2. **EWS & Decision Evaluation:** `scoring_engine.py` / `ews_service.py` scores Respiratory Rate, Heart Rate, Systolic BP, and Temperature (`0–3` each) against configured thresholds, while `decision_service.py` / `decision_engine.py` evaluates risk and step-down/escalation guidance.
3. **Explainability & Alerts:** `explanation_engine.py` records the parameter-level breakdown and `alert_engine.py` checks per-vital thresholds plus duplicate-suppressed critical `ews_total` emergency alerts.
4. **Persistence & Synchronization:** Results are committed atomically to MySQL (`vitals`, `ews_scores`, `recommendations`/`decisions`, `explanations`, `alerts`, `notifications`), and portals reflect updates on the next **5-second** non-overlapping AJAX sync (`auto_refresh_manager.js`).

> [!NOTE]
> `Flask-SocketIO==5.4.1` and `APScheduler==3.11.0` are present in `requirements.txt` (and `services/scheduler.py` is implemented), but `app.py` does not initialize `SocketIO` or invoke `start_scheduler()`. Live portal synchronization is handled via HTTP AJAX polling (`auto_refresh_manager.js`).

<details>
<summary><strong>API Blueprint Directory (21 Blueprints, 286 Route Decorators + App-Level Endpoints)</strong></summary>

| Blueprint Module | Registered Prefix(es) | Representative Capabilities |
| :--- | :--- | :--- |
| `auth_routes.py` | `/auth` | Login, logout, password reset pages, user toggle/edit |
| `auth_api_routes.py` | `/api/v1/auth` | JWT login/logout, `/me`, `/profile`, `/change-password`, `/revoke-sessions`, `/preferences`, `/doctor/availability`, `/nurse/availability`, password reset APIs, SMTP diagnostics, `/demo-accounts` |
| `user_routes.py` | `/api/v1/users`, `/api/admin/users`, `/users` | User CRUD, role summary, status toggle, bulk status, password reset, global search, `/system-settings`, `/system-settings/clinical-thresholds`, `/system-settings/cleanup-tokens` |
| `patient_routes.py` | `/api/v1/patients`, `/patients` | Patient CRUD, admission metadata, search & nurse search, discharge, bulk actions, `/<id>/nurses` (GET/POST/PUT/DELETE), `/nurses/<id>/patients` |
| `ward_routes.py` | `/api/v1/wards`, `/wards` | Ward CRUD and configuration |
| `bed_routes.py` | `/api/v1/beds`, `/beds` | Bed CRUD, allocation, release, maintenance, history |
| `vitals_routes.py` | `/api/v1/vitals`, `/vitals` | Record/submit vitals, latest status, history, critical patients |
| `decision_routes.py` | `/api/v1/decision`, `/decision` | Evaluate EWS/transfer decisions, approve, reject, request-info, pending list, history |
| `transfer_routes.py` | `/api/v1/transfers`, `/transfers` | Create, list, approve, reject, and request-info on ward transfers |
| `alert_routes.py` | `/alerts`, `/alert`, `/api/v1/alerts`, `/api/v1/alert` | Role feeds (`/api/nurse-feed`, `/api/global-feed`), acknowledge, dismiss, emergency alert actions, today tasks, `/api/io/record` |
| `explanation_routes.py` | `/api/v1/explanation`, `/explanation` | Explanation panels by patient/decision/recommendation, generate, recent |
| `medication_routes.py` | `/api/v1/medications` | Medication order CRUD, `/orders/<id>/nurses`, `/patients/<id>/eligible-nurses`, pause/resume/discontinue, `/nurse/orders`, `/nurse/schedule`, MAR actions (`administer`, `hold`, `refuse`, `omit`, `delay`) |
| `clinical_note_routes.py` | `/api/v1/nursing-notes` | Structured nursing notes summary, list, create, update, delete |
| `chatbot_routes.py` | `/api/v1/chatbot`, `/chatbot` | `/status`, `/new-chat`, `/message` / `/query`, image upload & secure view/clear, patient search & summary context, history |
| `attendant_routes.py` | `/api/v1/attendant`, `/attendant` | QR generate/regenerate/revoke, `/qr/<token_or_code>`, `/verify`, `/submit-access`, `/validate-token`, `/view`, `/preferences`, `/assigned-nurse` |
| `assistance_request_routes.py` | Root (`/` + `/api/v1/...`) | Attendant assistance request submit/list/cancel and staff acknowledge/start/resolve/reject |
| `notification_routes.py` | `/api/v1/notifications`, `/notifications` | User notifications, unread count, mark read/dismiss/read-all, trigger |
| `report_routes.py` | `/api/v1/reports`, `/reports` | ReportLab PDFs (`/patients/pdf`, `/patient-report/pdf`), daily & discharge reports, transfer/utilization/EWS reports, `/audit-logs` |
| `analytics_routes.py` | `/api/v1/analytics`, `/analytics` | Occupancy, transfer metrics, resource utilization, patient & EWS statistics, CSV/JSON export, Doctor dashboard summary & trends |
| `backup_routes.py` | `/api/v1/admin/backups` | List, create, SHA-256 verify, download, upload, delete, and restore MySQL backups |
| `developer_routes.py` | `/api/v1/developer`, `/api/v1` | Simulator health, `/telemetry-simulator/db-patients`, sandbox patients, scenarios, start/stop/step/interval/transition, readback, EWS verification |

*Additional app-level routes in `app.py` include `/qr/<token_or_code>`, `/attendant-portal`, `/dev/mail-preview` (dev + localhost + admin), availability & audit aliases, and universal template/asset resolution.*

</details>

---

## Technology Stack

| Layer | Technologies & Verified Versions |
| :--- | :--- |
| **Frontend** | HTML5, CSS3, Vanilla ES6+ JavaScript, Tailwind CSS (Play CDN), Google Fonts (`Inter`, `Poppins`, `Plus Jakarta Sans`), Material Symbols Outlined, Lucide Icons (`unpkg.com/lucide@latest` on select Nurse views), vendored `html5-qrcode.min.js`, centralized `theme.css` / `theme_manager.js`, `auto_refresh_manager.js`, custom 6-language `i18n` engine |
| **Backend** | Python `3.10+` (verified `3.12.10`), `Flask==3.1.0`, `Werkzeug==3.1.3`, `Flask-Login==0.6.3`, `gunicorn==23.0.0`, `PyJWT==2.15.1`, `bcrypt==4.2.1`, `requests==2.32.3`, `aiohttp==3.14.5`, `aiohttp-retry==2.9.1`, `python-dotenv==1.0.1`, `reportlab==4.3.1`, `matplotlib==3.10.1`, `Pillow==13.0.0`, `qrcode==8.2` |
| **Database** | MySQL `8.0+`, `mysql-connector-python==9.1.0` (raw parameterized SQL via `MySQLConnectionPool`, `pool_size=32`; no ORM), `mysqldump` / `mysql` CLI utilities for backup/restore |
| **AI / LLM & Vision** | OpenRouter Chat Completions API (`/api/v1/chat/completions`), strict single model `google/gemma-4-31b-it:free`, `rapidocr-onnxruntime==1.4.4` (local OCR), `numpy==2.2.3`, `pandas==2.2.3`, `scikit-learn==1.6.1` |
| **Knowledge Retrieval (RAG)** | `chromadb==1.5.9` (`PersistentClient`, cosine HNSW space), `sentence-transformers==6.2.0` (`sentence-transformers/all-MiniLM-L6-v2`, 384-d embeddings), `pypdf==6.21.4`, `python-docx==1.2.0` |
| **Infrastructure & Protocols** | HTTP (`0.0.0.0:5000`), optional self-signed HTTPS gateway (`0.0.0.0:5443` via `run_https_gateway.py`), SMTP (`smtplib` STARTTLS/SSL), Dev Tunnel / external proxy URL routing (`ATTENDEE_PORTAL_BASE_URL`, `EXTERNAL_BASE_URL`, `APP_BASE_URL`) |
| **Testing & Dev Tools** | `pytest==8.3.4` (tested with `9.2.0`), `pytest-flask==1.3.0`, `dev_smtp_sink.py`, `inspect_chromadb.py`, `database/migrate.py`, `chatbot/evaluation/` scripts, standalone `telemetry_simulator/` CLI (`requests>=2.28.0`, `python-dotenv>=1.0.0`, `pytest>=7.0.0`) |

> [!NOTE]
> `Flask-SocketIO==5.4.1` and `APScheduler==3.11.0` are declared in `requirements.txt` but are not active in `app.py`; `Flask-WTF==1.2.2` and `SQLAlchemy==2.0.36` are commented out in `requirements.txt` and unused.

---

## Portal Breakdown

The frontend (`Jeevan_setu_frontend/`) comprises **43 HTML pages** organized across shared auth views and five operational workspaces:

| Workspace | Active Views | Scope & Access Control |
| :--- | :--- | :--- |
| **Shared Authentication** | 4 pages (`Login`, `Forgot_password`, `Reset_password`, `Dev_mail_preview`) | Credential/JWT sign-in, optional dev quick-fill, SMTP reset token request & verification, localhost admin dev mail preview |
| **Administrator Portal** | 11 pages | System-wide oversight: Dashboard, Patient Management (incl. multi-nurse allocation), Beds & Wards, Users & Roles, Attendant Access (QR control), Clinical Reports, EWS Analytics, Resource Utilization, Audit Logs, Backup & Restore, System Settings |
| **Doctor Portal** | 12 pages | Clinical command: Dashboard, My Patients, All Patients, Dr. Setu AI Clinical Assistant, EWS Calculator, EWS Trends, Medication Orders (with nurse assignment), Transfer Recommendations, Pending Approvals, Alerts & Notifications, Patient Reports, Unified Settings |
| **Nurse Portal** | 10 active views (+ 3 redirects) | Bedside execution: Dashboard, Patient Monitoring (assigned patients), Enter Vitals, EWS Calculator, I/O Chart, Medication Log (MAR), Nursing Notes, Patient Summary AI, Alerts & Tasks, Unified Settings (`Nurse_tasks` redirects to `Nurse_alerts?tab=tasks`; `Nurse_transfers` & `Nurse_reports` redirect to `Nurse_dashboard`) |
| **Attendant Portal** | 2 pages | Mobile QR access: `attendant_access.html` (QR verification / camera scanner + attendant identification) &rarr; `patient_update_mobile_view_replica.html` (patient unit, EWS, vitals, 6-language i18n, assistance requests, bottom logout; legacy `attendant_login_mobile_revised.html` removed) |
| **Developer Simulator** | 1 web page (+ CLI package) | Browser `Telemetry_Simulator.html` runs in-memory scenarios on real DB patients (`db-patients`) or synthetic profiles; CLI `telemetry_simulator/` posts live test readings to `/vitals/patient/{id}/submit` |

---

## Clinical Decision Support

> [!IMPORTANT]
> **Clinical Boundaries:** Automated EWS calculations, risk classifications, and ICU/HDU transfer suggestions are **decision-support aids only**. They do not diagnose conditions, prescribe treatment, or execute patient transfers autonomously—clinician judgment and explicit doctor approval (`PENDING` &rarr; `approved` / `rejected`) are always required.

### 1. Early Warning Score (EWS) Calculation Engine

`modules/scoring_engine.py` and `services/ews_service.py` compute an integer score (`0–11` max across 4 parameters) exclusively from **4 core vital signs**:

| Parameter | Unit | Score 3 (Low) | Score 2 (Low) | Score 1 (Low) | Score 0 (Normal) | Score 1 (High) | Score 2 (High) | Score 3 (High) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Heart Rate** | bpm | `0 – 40` | — | `41 – 50` | `51 – 90` | `91 – 110` | `111 – 130` | `>= 131` |
| **Systolic BP** | mmHg | `0 – 70` | `71 – 80` | `81 – 100` | `101 – 199` | — | — | `>= 200` |
| **Respiratory Rate** | breaths/min | `0 – 8` | — | `9 – 11` | `12 – 20` | — | `21 – 24` | `>= 25` |
| **Temperature** | &deg;C | `0 – 35.0` | — | `35.1 – 36.0` | `36.1 – 38.0` | `38.1 – 39.0` | `>= 39.1` | — |

*Note: Diastolic BP, SpO2, consciousness level, blood sugar, and urine output are recorded in `vitals` and surfaced in clinical UIs and explanations, but are not summed into the numeric EWS score.*

### 2. Risk Classification & Transfer Recommendation Engines

Risk thresholds default to `medium = 3`, `high = 5`, `critical = 7` and can be tuned by Administrators in `system_settings` (`clinical_config_service.py`):

- **5-Level Risk Scale (`scoring_engine.get_risk_level`):** `0` = `normal`, `1–2` = `low`, `3–4` = `medium`, `5–6` = `high`, `>= 7` = `critical`.
- **Core 3-Tier Decision Service (`services/decision_service.py`):**
  - `0 – 2`: **Stable** &rarr; *"Fit for HDU Transfer"*
  - `3 – 4`: **Moderate Risk** &rarr; *"Re-evaluate"*
  - `>= 5`: **Critical** &rarr; *"Keep in ICU"*
- **Unit-Aware Decision Engine (`modules/decision_engine.py`):**

| Current Care Unit | Condition Criteria | Recommendation Constant | Target Ward |
| :--- | :--- | :--- | :--- |
| **ICU** | `EWS >= high_th`, any single vital score `>= 3`, or `HIGH`/`CRITICAL` | `CONTINUE_ICU` | ICU |
| **ICU** | `EWS <= med_th` and `NORMAL`/`LOW` risk | `TRANSFER_TO_HDU` | HDU |
| **ICU** | Borderline intermediate score (e.g., `EWS == 4`) | `RE_EVALUATE` | ICU |
| **HDU** | `EWS >= high_th`, any single vital score `>= 3`, or `HIGH`/`CRITICAL` | `ESCALATE_TO_ICU` | ICU |
| **HDU** | `1 <= EWS < high_th` and `LOW`/`MEDIUM` risk | `CONTINUE_HDU` | HDU |
| **HDU** | `EWS == 0` (`NORMAL`) | `RE_EVALUATE` | General |
| **General Ward** | `EWS >= crit_th` or any single vital score `>= 3` | `ESCALATE_TO_ICU` | ICU |
| **General Ward** | `3 <= EWS <= 6` | `TRANSFER_TO_HDU` | HDU |
| **General Ward** | Otherwise (`EWS < 3`) | `RE_EVALUATE` | General |

### 3. Explainability, Alerts & Handover

- **Explainable Output (`explanation_engine.py`):** Links every recommendation directly to recorded vital values and lists `contributing_parameters` in the `explanations` table.
- **Clinical Alerts (`alert_engine.py`):** Evaluates individual vitals (`VITAL_THRESHOLDS`) and triggers `CRITICAL PATIENT ALERT` rows (`parameter = 'ews_total'`) with active-alert deduplication to prevent notification storms.
- **Handover & Reporting (`report_engine.py`):** Structured Nursing Notes (`clinical_notes`) and multi-pass ReportLab PDF patient, daily, and discharge reports with permanent hospital headers and `Page X of Y` footers.

---

## AI Architecture

**Dr. Setu AI** operates strictly as a **grounded explanation and synthesis layer**—the MySQL database and deterministic clinical engines remain the sole source of clinical truth.

```mermaid
flowchart LR
    Query["Clinician Prompt & Optional Image"] --> ModeCheck{"Chat Mode"}
    ModeCheck -->|"Patient Chat"| PatientTools["8 Allowlisted MySQL Tools + Active Patient Context"]
    ModeCheck -->|"General Chat"| Isolation["Strict Patient Data Isolation - General Prompt Only"]

    PatientTools & Isolation --> KBTools["5 Allowlisted ChromaDB Tools"]
    KBTools --> Retriever["Retriever - all-MiniLM-L6-v2, Top-K=5, Cosine"]
    Retriever --> ChromaDB["ChromaDB - jeevan_setu_knowledge"]

    Query -->|"Image Attached"| OCR["Local RapidOCR - rapidocr-onnxruntime"]
    Query -->|"Image Attached"| PrivGate{"ALLOW_EXTERNAL_PATIENT_VISION"}
    PrivGate -->|"true or non-patient"| OpenRouterCtrl["OpenRouter Service - Strict Single Model"]
    PrivGate -->|"false on patient image"| SkipVision["Skipped via Privacy Policy - OCR & Local Context Only"]

    PatientTools & KBTools & OCR --> OpenRouterCtrl
    OpenRouterCtrl -->|"Primary Key -> Secondary Key"| Gemma["OpenRouter: google/gemma-4-31b-it:free"]
    Gemma --> Response["Sanitized JSON Response + Clinician Verification Notice"]
```

### Key Architectural Guarantees

1. **Strict Single-Model Policy:**
   - All generative AI text and multimodal vision calls route exclusively to **`google/gemma-4-31b-it:free`** (`OPENROUTER_MODEL` in `.env` / `config.py`).
   - Cross-model substitution is **disabled in code**: `config.py` enforces `OPENROUTER_MODEL_FALLBACK_ENABLED = False` (and empty fallback chains), `is_model_fallback_enabled()` returns `False`, and `openrouter_models.json` keeps empty fallback arrays.
   - If the configured model fails, hits rate limits, or times out, the system returns a classified, non-fabricated error (`busy`, `timeout`, `network`, `not_configured`, `auth_failed`) rather than switching to another model.
2. **Dual-Key Failover & Resilience:**
   - Supports `OPENROUTER_PRIMARY_API_KEY` and optional `OPENROUTER_SECONDARY_API_KEY` (`OPENROUTER_FAILOVER_ENABLED`) to retry the **same configured model** across key slots with exponential backoff, `Retry-After` respect, cooldown windows (`45s`), and unavailable-model caching (`3600s`).
3. **Allowlisted Tool Registry & Mode Isolation (`chatbot/tools/tool_registry.py`):**
   - **8 MySQL Patient Tools (Patient Chat only):** `get_patient_summary`, `get_patient_vitals`, `get_patient_ews`, `get_patient_recommendations`, `get_patient_transfer_history`, `get_patient_alerts`, `get_patient_clinical_notes`, `get_patient_bed_and_ward_details`.
   - **5 ChromaDB Knowledge Tools (Both Modes):** `search_knowledge_base`, `search_approved_guidelines`, `search_clinical_protocols`, `search_hospital_sops`, `get_document_source`.
   - Rejects unknown tools, unexpected arguments, type mismatches, and embedded SQL/code-execution patterns (`_UNSAFE_ARG_PATTERN`); **General Chat** strips MySQL tools completely.
4. **ChromaDB RAG & PHI Firewall (`chatbot/rag/`):**
   - Persistent vector store at `JEEVAN_SETU/vector_storage/` (collection `jeevan_setu_knowledge`, `hnsw:space = "cosine"`), indexed with 384-dimensional **`sentence-transformers/all-MiniLM-L6-v2`** embeddings and SHA-256 deduplication.
   - Pre-seeded institutional Markdown knowledge base (`JEEVAN_SETU/knowledge_base/`): critical care hemodynamics/sepsis reference, EWS monitoring guideline, ICU-to-HDU transfer protocol, and nursing escalation/handover SOP.
   - **PHI Guardrail:** Rejects prohibited patient metadata keys (`patient_id`, `patient_name`, `uhid`, vital fields), `UHID-YYYY-NNNNN` identifiers, raw bytes, and base64 image blobs from entering the shared vector collection.
5. **Multimodal OCR & Vision Safety (`chatbot/vision/`):**
   - `ocr_service.py` runs **100% locally** via `rapidocr-onnxruntime==1.4.4`, preserving bounding-box reading order without inventing numeric confidence scores or uploading patient images.
   - `vision_service.py` sends base64 `image_url` payloads to `google/gemma-4-31b-it:free` **only** when permitted (`ALLOW_EXTERNAL_PATIENT_VISION=true` for patient-scoped images), sanitizes extracted image text against prompt injection (`sanitize_untrusted_text`), neutralizes diagnostic/prescription claims, and marks all visual descriptions with `ai_generated=True` and `clinician_verification_required=True`.
6. **Conversation Threads (`New Chat`):**
   - Multi-turn messages persist in `chatbot_conversations`. Calling `POST /api/v1/chatbot/new-chat` starts a fresh thread (`conversation_id` / session reset) while preserving saved history, active chat mode, and selected patient context. Conversations exchange structured JSON responses (SSE token streaming is not used).

---

## Database Architecture

Jeevan Setu uses **MySQL 8.0+** accessed via `mysql-connector-python==9.1.0` with a thread-safe `MySQLConnectionPool` (`pool_size=32`, `autocommit=False`, automatic reconnect, and IPv4 `127.0.0.1` binding to avoid Windows IPv6 DNS delays). Across `database/schema.sql` and **16 SQL migrations**, the schema defines **40 tables**.

### Entity-Relationship Diagram (Core Clinical & Assignment Model)

```mermaid
erDiagram
    roles ||--o{ users : assigns
    users ||--o| admins : profile
    users ||--o| doctors : profile
    users ||--o| nurses : profile
    users ||--o{ patients : assigned_doctor
    wards ||--o{ beds : contains
    patients ||--o{ bed_management : occupies
    beds ||--o{ bed_management : assigned_to
    wards ||--o{ bed_management : located_in

    patients ||--o{ patient_nurse_assignments : cared_for_by
    users ||--o{ patient_nurse_assignments : nurse_assigned

    patients ||--o{ vitals : records
    vitals ||--o{ ews_scores : computes
    patients ||--o{ ews_scores : tracks
    vitals ||--o{ recommendations : triggers
    ews_scores ||--o{ recommendations : informs
    patients ||--o{ decisions : evaluated_for
    decisions ||--o{ explanations : explained_by
    patients ||--o{ transfers : undergoes
    recommendations ||--o{ transfers : supports
    patients ||--o{ alerts : raises

    patients ||--o{ medication_orders : prescribed_for
    users ||--o{ medication_orders : prescribed_by
    medication_orders ||--o{ medication_nurse_assignments : delegated_to
    users ||--o{ medication_nurse_assignments : nurse_allocated
    medication_orders ||--o{ medication_administrations : logged_in
    patients ||--o{ medication_administrations : administered_to

    patients ||--o{ patient_qr_tokens : grants_access
    patients ||--o{ attendants : linked_to
    patients ||--o{ attendant_assistance_requests : requests_help
    rag_documents ||--o{ rag_document_chunks : splits_into
```

### Multi-Nurse & Medication Allocation Design (Migration 016)

- **`patient_nurse_assignments`** and **`medication_nurse_assignments`** implement many-to-many active care and medication accountability without losing historical records (`assignment_status ENUM('active', 'inactive')`).
- Both tables enforce a single active assignment per `(patient_id, nurse_id)` or `(order_id, nurse_id)` via a stored generated column (`active_unique_guard`) inside a MySQL `UNIQUE KEY`, while preserving legacy single-nurse assignments via idempotent data migration.

<details>
<summary><strong>Complete 40-Table Database Directory (Grouped by Domain)</strong></summary>

| Domain | Tables |
| :--- | :--- |
| **Identity, Auth & Access (9)** | `roles`, `users`, `admins`, `doctors`, `nurses`, `user_preferences`, `token_blacklist`, `password_reset_tokens`, `attendants` |
| **Patients, Wards & Assignments (6)** | `patients`, `wards`, `beds`, `bed_management`, `patient_nurse_assignments`, `patient_qr_tokens` |
| **Clinical Monitoring & CDS (7)** | `vitals`, `ews_scores`, `recommendations`, `decisions`, `explanations`, `transfers`, `clinical_notes` |
| **Medications & MAR (3)** | `medication_orders`, `medication_nurse_assignments`, `medication_administrations` |
| **Alerts, Attendant & Config (5)** | `alerts`, `notifications`, `attendant_assistance_requests`, `reports`, `system_settings` |
| **AI, RAG & Multimodal (5)** | `chatbot_conversations`, `patient_medical_images`, `rag_documents`, `rag_document_images`, `rag_document_chunks` |
| **Audit, Migrations & Simulator (5)** | `audit_log` *(legacy)*, `audit_logs`, `schema_migrations`, `simulator_patient_states`, `simulator_scenario_transitions` |

</details>

<details>
<summary><strong>SQL Migration History (001 &ndash; 016)</strong></summary>

| Migration | Description |
| :--- | :--- |
| `001_initial_schema.sql` | Initial users, patients, vitals, decisions, explanations, alerts, audit_log, reports, chatbot, attendants |
| `002_core_phase2_tables.sql` | Roles, wards, beds, bed_management, ews_scores, recommendations, transfers, notifications, patient_qr_tokens, audit_logs |
| `003_seed_data.sql` | Baseline roles, wards, and seed entities |
| `004_auth_tokens.sql` | `token_blacklist` and `password_reset_tokens` for JWT revocation and resets |
| `005_remove_unused_ews_score_columns.sql` | Cleans up legacy unused EWS score columns |
| `006_add_patient_name_to_decisions.sql` | Adds patient name snapshot column to `decisions` |
| `007_create_attendant_assistance_requests.sql` | Adds `attendant_assistance_requests` bedside assistance queue |
| `008_create_simulator_scenario_transitions.sql` | Adds `simulator_patient_states` and `simulator_scenario_transitions` |
| `009_agentic_hybrid_multimodal_rag.sql` | Adds `rag_documents`, `rag_document_images`, `rag_document_chunks`, `patient_medical_images` |
| `010_add_nurse_phone_number.sql` | Extends `nurses` profile contact details |
| `011_add_availability_to_doctors_and_nurses.sql` | Adds duty availability status for doctors and nurses |
| `012_extend_clinical_notes_for_nursing.sql` | Extends `clinical_notes` for structured nursing observations & shift handovers |
| `013_create_system_settings_table.sql` | Adds persistent `system_settings` (EWS & alert thresholds) |
| `014_create_medication_orders_and_mar.sql` | Adds `medication_orders` and `medication_administrations` (MAR) |
| `015_create_admins_table.sql` | Adds dedicated `admins` profile table linked to `users` |
| `016_multi_nurse_and_medication_assignments.sql` | Adds `patient_nurse_assignments`, `medication_nurse_assignments`, extends `medication_orders`, and migrates legacy assignments |

</details>

---

## Project Directory Structure

```text
JSF-Web_Broswer_simulator/
├── README.md                                      # Repository root documentation
└── Jeevan-Setu-Final/
    ├── .env.example                               # Root environment template (checked first by config.py)
    ├── JEEVAN_SETU/                               # Flask backend application & clinical engines
    │   ├── app.py                                 # Application factory, 21 blueprints, static/template resolver, HTTPS spawn
    │   ├── config.py                              # Env loader, strict single-model AI config, production validation
    │   ├── requirements.txt                       # Pinned Python backend & ML/RAG dependencies
    │   ├── .env.example                           # Extended backend env template (includes SMTP vars)
    │   ├── run_https_gateway.py                   # Optional port 5443 SSL gateway for mobile QR camera testing
    │   ├── dev_smtp_sink.py                       # Local SMTP capture sink (port 1025 -> dev_mail_outbox/)
    │   ├── inspect_chromadb.py                    # Diagnostic CLI to inspect stored ChromaDB chunks
    │   ├── run.md                                 # Internal run & testing quick notes
    │   ├── run_all_tests.py                       # Legacy unittest runner (use pytest instead)
    │   ├── routes/                                # 21 Flask Blueprints (286 API/web endpoints)
    │   ├── services/                              # Business logic (auth, email, EWS, decision, simulator, backup, config)
    │   ├── modules/                               # Pure clinical engines (scoring, decision, alert, explanation, report, analytics)
    │   ├── models/                                # MySQL data-access models (users, patients, meds, notes, RAG, audit, etc.)
    │   ├── utils/                                 # Security headers, CSRF, rate limiter, decorators, QR, validators
    │   ├── chatbot/                               # Dr. Setu AI package
    │   │   ├── config/openrouter_models.json      # Verified OpenRouter model modality & single-model defaults
    │   │   ├── prompts/                           # System prompts for Patient Chat & General Chat
    │   │   ├── rag/                               # Embeddings (all-MiniLM-L6-v2), ChromaDB store, retriever, chunking
    │   │   ├── services/                          # chatbot_engine, chatbot_service, openrouter_service
    │   │   ├── tools/                             # 13 allowlisted MySQL & ChromaDB tools + validator/executor
    │   │   ├── vision/                            # Local RapidOCR, image loader/processor, privacy-gated vision service
    │   │   └── evaluation/                        # Clinical AI evaluation scripts & baseline report
    │   ├── database/
    │   │   ├── schema.sql                         # Consolidated MySQL schema
    │   │   ├── db.py                              # MySQLConnectionPool (size=32) & transactional context helpers
    │   │   ├── init_db.py                         # DB creation, schema load, migrations, initial seeding
    │   │   ├── migrate.py & migration_manager.py  # Migration CLI (`up`, `status`, `init`)
    │   │   └── migrations/                        # Ordered SQL migrations 001 through 016
    │   ├── knowledge_base/                        # 4 curated clinical Markdown protocols & SOPs for RAG
    │   ├── static/                                # Backend-hosted JS/CSS & avatars
    │   └── tests/                                 # 17 active pytest test suites
    ├── Jeevan_setu_frontend/                      # Static multi-portal web UI (43 HTML pages)
    │   ├── Admin/                                 # 11 Admin Portal HTML pages
    │   ├── Doctor/                                # 12 Doctor Portal HTML pages
    │   ├── Nurse/                                 # 13 Nurse Portal HTML files (10 active views + 3 redirects)
    │   ├── Attendant/                             # QR access + mobile patient view + html5-qrcode.min.js + i18n
    │   ├── Developer/Telemetry_Simulator/         # In-browser Telemetry Simulator UI
    │   ├── Login/                                 # Login, Forgot Password, Reset Password, Dev Mail Preview
    │   ├── assets/                                # Logo (`jeevan_setu_logo.png`) & backdrop (`login_healthcare_bg.jpg`)
    │   └── static/                                # Shared `theme.css`, `theme_manager.js`, `auto_refresh_manager.js`, headers, settings, i18n
    └── telemetry_simulator/                       # Standalone CLI ICU Telemetry Simulator package
        ├── simulator.py, client.py, scenarios.py  # Continuous vitals generator & HTTP submitter
        ├── config.py, models.py, logger.py        # CLI config & physiology bounds
        ├── requirements.txt & .env.example        # Minimal client dependencies & env template
        ├── README.md & TELEMETRY_API.md           # CLI usage & endpoint contract docs
        └── tests/                                 # 5 pytest test suites
```

*Runtime-generated directories such as `vector_storage/`, `secure_storage/`, `database/backups/`, `dev_mail_outbox/`, `logs/`, and local SSL certificates (`cert.pem`, `key.pem`) are excluded from version control via `.gitignore`.*

---

## Installation and Setup

### 1. Prerequisites

- **Python 3.10+** (verified on **Python 3.12.10**)
- **MySQL Server 8.0+** (with `mysql` and `mysqldump` binaries available on `PATH` for Admin backup/restore)
- **Git**
- **Internet connectivity** on first run (to download Tailwind Play CDN, Google Fonts, `sentence-transformers/all-MiniLM-L6-v2`, and reach OpenRouter if AI features are enabled)

### 2. Clone the Repository & Create Virtual Environment

```powershell
git clone https://github.com/Thanush505/Jeevan-Setu.git
cd Jeevan-Setu\Jeevan-Setu-Final

python -m venv .venv-rag
.\.venv-rag\Scripts\Activate.ps1
```

<details>
<summary>macOS / Linux shell activation equivalent</summary>

```bash
git clone https://github.com/Thanush505/Jeevan-Setu.git
cd Jeevan-Setu/Jeevan-Setu-Final

python3 -m venv .venv-rag
source .venv-rag/bin/activate
```

</details>

### 3. Install Backend Dependencies

```powershell
cd JEEVAN_SETU
pip install -r requirements.txt
```

### 4. Configure Environment Variables

Copy `Jeevan-Setu-Final\JEEVAN_SETU\.env.example` (which includes SMTP settings) to `Jeevan-Setu-Final\.env`:

```powershell
# From Jeevan-Setu-Final\JEEVAN_SETU:
copy .env.example ..\.env
```

Update at minimum `DB_USER`, `DB_PASSWORD`, `SECRET_KEY`, and `JWT_SECRET_KEY` (plus `OPENROUTER_PRIMARY_API_KEY` for Dr. Setu AI and `INITIAL_ADMIN_PASSWORD` if you want a known initial admin password instead of a randomly generated one-time password).

### 5. Initialize the Database & Run Migrations

Ensure your MySQL service is running, then run:

```powershell
python database/init_db.py
```

`init_db.py` creates the `jeevan_setu` database, loads `schema.sql`, executes pending migrations, and seeds base roles, initial accounts, and default wards. You can inspect or run future migrations at any time with:

```powershell
python database/migrate.py status
python database/migrate.py up
```

### 6. Start the Flask Application

```powershell
python app.py
```

- **HTTP server:** Starts on `http://127.0.0.1:5000` (bound to `HOST:PORT`, default `0.0.0.0:5000`).
- **Optional HTTPS Mobile Gateway:** If `cert.pem` and `key.pem` exist inside `JEEVAN_SETU/` and port `5443` is available, `app.py` automatically launches `run_https_gateway.py` on `https://0.0.0.0:5443` so mobile browsers have a secure context for camera QR scanning.
- **Production WSGI example (Linux):**

```bash
FLASK_ENV=production gunicorn -w 1 -b 0.0.0.0:5000 "app:create_app()"
```

*(Note: Use a single worker or external shared storage for rate-limiting consistency—see [Security and Privacy](#security-and-privacy).)*

### 7. Access Local Portals

| Interface | Local URL |
| :--- | :--- |
| **Login Portal** | `http://127.0.0.1:5000/` *(or `/Login/Login.html`)* |
| **Attendant QR Portal** | `http://127.0.0.1:5000/attendant-portal` *(or `/qr/<token_or_code>`)* |
| **Developer Telemetry Simulator** | `http://127.0.0.1:5000/Developer/Telemetry_Simulator/Telemetry_Simulator.html` |
| **Dev Mail Preview** *(dev localhost admin only)* | `http://127.0.0.1:5000/dev/mail-preview` |

---

## Environment Configuration

`config.py` loads `Jeevan-Setu-Final/.env` first and falls back to `Jeevan-Setu-Final/JEEVAN_SETU/.env`, dynamically reloading values when `.env` is modified on disk (`reload_env_if_modified()`).

### Safe `.env.example` Template

```env
# --- Server & Network ---
FLASK_ENV=development
DEBUG=false
HOST=0.0.0.0
PORT=5000
LAN_IP=127.0.0.1
APP_BASE_URL=http://127.0.0.1:5000
EXTERNAL_BASE_URL=
ATTENDEE_PORTAL_BASE_URL=
CORS_ALLOWED_ORIGINS=http://127.0.0.1:5000,http://localhost:5000
TRUSTED_PROXIES=
SESSION_COOKIE_SECURE=false

# --- Security & Authentication ---
SECRET_KEY=replace-with-a-random-64-char-hex-secret-key
JWT_SECRET_KEY=replace-with-a-different-random-64-char-jwt-secret
JWT_ACCESS_TOKEN_EXPIRES=86400
PASSWORD_RESET_TIMEOUT=900
DEMO_QUICK_FILL_ENABLED=false
INITIAL_ADMIN_USERNAME=admin_js
INITIAL_ADMIN_EMAIL=admin@example.org
INITIAL_ADMIN_NAME=System Administrator
INITIAL_ADMIN_PASSWORD=

# --- MySQL Database ---
DB_HOST=127.0.0.1
DB_PORT=3306
DB_USER=root
DB_PASSWORD=replace-with-your-mysql-password
DB_NAME=jeevan_setu

# --- AI & OpenRouter (Strict Single Model) ---
OPENROUTER_ENABLED=true
OPENROUTER_MODEL=google/gemma-4-31b-it:free
OPENROUTER_PRIMARY_API_KEY=replace-with-your-openrouter-api-key
OPENROUTER_SECONDARY_API_KEY=
OPENROUTER_FAILOVER_ENABLED=true
OPENROUTER_TIMEOUT_SECONDS=15
OPENROUTER_MAX_RETRIES_PER_MODEL=1
OPENROUTER_MODEL_COOLDOWN_SECONDS=45
OPENROUTER_UNAVAILABLE_MODEL_TTL_SECONDS=3600
OPENROUTER_LIVE_CATALOG_SYNC=false
ALLOW_EXTERNAL_PATIENT_VISION=false
AI_DEMO_MODE_ENABLED=false

# --- SMTP & Password Reset Email ---
SMTP_HOST=
SMTP_PORT=587
SMTP_USERNAME=
SMTP_PASSWORD=
SMTP_SENDER_EMAIL=noreply@jeevansetu.local
SMTP_SENDER_NAME=Jeevan Setu Clinical Portal
SMTP_USE_TLS=true
SMTP_USE_SSL=false
SMTP_TIMEOUT=15
DEV_MAIL_FALLBACK_ENABLED=false

# --- Clinical, Hospital & Simulator Settings ---
HOSPITAL_NAME=Jeevan Setu Critical Care Hospital
HOSPITAL_TAGLINE=ICU to HDU Transfer Clinical Decision Support System
HOSPITAL_ADDRESS=
HOSPITAL_LOCATION=
HOSPITAL_PHONE=
HOSPITAL_EMAIL=
HOSPITAL_WEBSITE=
TRANSFER_WAITING_PERIOD_MINUTES=120
TELEMETRY_SIMULATOR_ENABLED=true
```

### Variable Reference

| Category | Variable(s) | Required? | Default | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| **Database** | `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` | **Required** | `localhost`, `3306`, `root`, `""`, `jeevan_setu` | MySQL 8.0+ connection settings; production fails closed if `DB_PASSWORD` is empty/placeholder |
| **Security** | `SECRET_KEY`, `JWT_SECRET_KEY` *(or `JWT_SECRET`)* | **Required in Prod** | Random ephemeral hex in dev | Flask session & HS256 JWT signing keys (must be `>= 32` chars and unique in production) |
| **Auth / Seeds** | `JWT_ACCESS_TOKEN_EXPIRES`, `PASSWORD_RESET_TIMEOUT`, `DEMO_QUICK_FILL_ENABLED`, `INITIAL_ADMIN_*` | Optional | `86400`s, `900`s, `true` in dev / `false` in prod | Token TTLs, login quick-fill buttons (blocked in prod), initial admin seeding |
| **Networking** | `HOST`, `PORT`, `LAN_IP`, `APP_BASE_URL`, `EXTERNAL_BASE_URL`, `ATTENDEE_PORTAL_BASE_URL`, `CORS_ALLOWED_ORIGINS`, `TRUSTED_PROXIES`, `SESSION_COOKIE_SECURE` | Optional | `0.0.0.0:5000`, local origins | Server binding, Dev Tunnel / external QR URL construction, CORS allowlist, proxy IP trust |
| **OpenRouter AI** | `OPENROUTER_ENABLED`, `OPENROUTER_MODEL`, `OPENROUTER_PRIMARY_API_KEY`, `OPENROUTER_SECONDARY_API_KEY`, `OPENROUTER_FAILOVER_ENABLED` | Optional *(needed for live AI)* | `google/gemma-4-31b-it:free` | Enables Dr. Setu AI with primary/secondary API-key failover on the single configured model |
| **AI Guardrails** | `ALLOW_EXTERNAL_PATIENT_VISION`, `AI_DEMO_MODE_ENABLED`, `OPENROUTER_LIVE_CATALOG_SYNC` | Optional | `false` | Opt-in gate before patient images are sent to OpenRouter; demo mode flag; live `/models` sync |
| **SMTP / Mail** | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_SENDER_*`, `SMTP_USE_TLS`, `SMTP_USE_SSL`, `DEV_MAIL_FALLBACK_ENABLED` | Optional *(needed for email reset)* | Port `587`, TLS `true`, dev fallback `false` | Password-reset email delivery (`DEV_MAIL_FALLBACK_ENABLED` blocked in production) |
| **Clinical / Dev** | `TRANSFER_WAITING_PERIOD_MINUTES`, `TELEMETRY_SIMULATOR_ENABLED`, `HOSPITAL_*` | Optional | `120` min, `true` in dev | Transfer cadence, simulator toggle (disabled in prod), report/branding header metadata |

> [!NOTE]
> `config.py` reads `JWT_ACCESS_TOKEN_EXPIRES` (seconds), whereas legacy `.env.example` lists `JWT_EXPIRATION_HOURS`. Additionally, `OPENROUTER_MODEL_FALLBACK_ENABLED` in `.env.example` is ignored in code because cross-model fallback is hard-disabled.

---

## Application Screenshots

> [!NOTE]
> No portal UI screenshots are currently committed in the repository (`Jeevan_setu_frontend/assets/` contains only `jeevan_setu_logo.png` and `login_healthcare_bg.jpg`). Rather than inventing mockups or adding broken image links, the gallery schedule below lists recommended real captures to add under `docs/screenshots/`.

| Portal / Screen | Suggested File Path | Recommended Views to Capture |
| :--- | :--- | :--- |
| **Login & Recovery** | `docs/screenshots/01_login.png` | Role sign-in screen and Forgot/Reset password workflow |
| **Admin Portal** | `docs/screenshots/02_admin_dashboard.png` | Admin Dashboard, Multi-Nurse Assignment modal, Backup & Restore, System Settings |
| **Doctor Portal** | `docs/screenshots/03_doctor_cds.png` | Clinical Assistant (`Dr. Setu AI` Patient & General Chat + `New Chat`), EWS Trends, Medication Orders |
| **Nurse Portal** | `docs/screenshots/04_nurse_monitoring.png` | Patient Monitoring Dashboard, Enter Vitals, Medication Administration Record (MAR), Nursing Notes |
| **Unified Settings** | `docs/screenshots/05_unified_settings.png` | Doctor and Nurse Settings in both Dark Mode and Light Mode |
| **Attendant Mobile Portal** | `docs/screenshots/06_attendant_mobile.png` | QR Access page, Mobile Patient Card, 6-language switcher, Request Assistance, Light/Dark modes |
| **Telemetry Simulator** | `docs/screenshots/07_telemetry_simulator.png` | Real DB patient selection cards, Monitoring Matrix, Readback & EWS verification panels |

---

## Security and Privacy

### Implemented Controls

- **Password Security (`models/user_model.py`, `services/auth_service.py`):** Uses Werkzeug `generate_password_hash` (scrypt/PBKDF2) with `bcrypt` fallback, transparently upgrades legacy 64-char SHA-256 hashes on login, uses a precomputed dummy hash (`_DUMMY_PW_HASH`) to equalize login timing, and enforces constant anti-enumeration login errors.
- **Session & Token Lifecycle:** HS256 JWT tokens include unique `jti` claims checked against `token_blacklist`, enforce `iat_ms` cutoff invalidation after password changes or resets, support explicit revocation via `POST /api/v1/auth/revoke-sessions`, and set `HttpOnly`, `SameSite=Lax`, and production-enforced `Secure` cookie attributes. Reset tokens are hashed before DB storage.
- **HTTP, CSRF & Input Defenses (`utils/security.py`):**
  - Cookie-authenticated mutating requests (`POST`/`PUT`/`PATCH`/`DELETE`) pass `enforce_csrf_origin_check()` (`Sec-Fetch-Site`, `Origin`, `Referer`).
  - Applies `HSTS`, `X-Frame-Options: SAMEORIGIN`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, and `CSP` (without `'unsafe-eval'`).
  - Bounded thread-safe sliding-window rate limiter (`ip:` and `acct:` buckets) with `X-Forwarded-For` ignored unless `remote_addr` matches `TRUSTED_PROXIES`.
  - Safe redirect checking (`is_safe_redirect_url`), path traversal confinement (`validate_safe_path`), URL token redaction (`redact_url_tokens`), and recursive response redaction (`sanitize_dict`).
- **Database, Backup & AI Privacy:** Parameterized MySQL queries across models; production fail-closed validator (`validate_production_config`); backup/restore confined to `database/backups/mysql/` with SHA-256 verification and `MYSQL_PWD` env-passing (no CLI password args); PHI-free ChromaDB metadata firewall; `ALLOW_EXTERNAL_PATIENT_VISION` privacy gate (`false` by default); and strict General Chat isolation from patient tables.
- **Repository Hygiene:** `.env`, `*.pem`, `*.key`, `secure_storage/`, and `database/backups/` are gitignored and confirmed untracked.

### Verified Security & Operational Limitations

1. **Per-Process Rate Limiter:** `RateLimiter` in `utils/security.py` stores sliding windows in process memory; multi-worker deployments do not share rate-limit counters without an external store.
2. **CSP Policy Trade-Offs:** `Content-Security-Policy` allows `'unsafe-inline'` for `script-src`/`style-src` (Tailwind Play CDN and inline page scripts), and 3 Nurse HTML pages load `https://unpkg.com/lucide@latest`, which is not currently allowlisted in `script-src`.
3. **Camera Permissions Header:** `Permissions-Policy` sets `camera=()`, which can restrict browser camera access for `html5-qrcode` in browsers that enforce the header strictly (native phone camera QR scanning to `/qr/<token>` is unaffected).
4. **Development Defaults:** When `FLASK_ENV=development`, `DEMO_QUICK_FILL_ENABLED` defaults to `true` and `init_db.py` creates default development `doctor`/`nurse` accounts; set `DEMO_QUICK_FILL_ENABLED=false` and rotate/remove dev accounts before any non-local deployment.
5. **Dev-Only Anonymous Simulator Access:** In local non-production, non-testing runs, `TELEMETRY_SIMULATOR_ALLOW_DEV_ANON` permits unauthenticated access to `/api/v1/developer/telemetry-simulator/*` and reads patient metadata via `/db-patients` into the in-memory sandbox (strictly disabled when `FLASK_ENV=production`).
6. **Authentication Scope & Schema Legacy Artifacts:** Backend TOTP/2FA is not implemented; legacy `audit_log` coexists with `audit_logs`; a legacy `database/schema.db` file remains tracked in git; and no `LICENSE` file is committed.

---

## Testing and Development

### Running the Pytest Suites

Run the **17 backend test suites** from `Jeevan-Setu-Final\JEEVAN_SETU`:

```powershell
cd Jeevan-Setu-Final\JEEVAN_SETU
pytest -v
```

Run the **5 CLI telemetry simulator tests** from `Jeevan-Setu-Final\telemetry_simulator`:

```powershell
cd Jeevan-Setu-Final\telemetry_simulator
pytest -v
```

> [!NOTE]
> `JEEVAN_SETU/run_all_tests.py` is a legacy `unittest` runner referencing earlier phase test filenames that are no longer in `tests/`. Use `pytest` directly.

<details>
<summary><strong>Test Inventory (17 Backend Suites + 5 CLI Simulator Suites)</strong></summary>

#### Backend (`Jeevan-Setu-Final/JEEVAN_SETU/tests/`)
- **Security & Auth:** `test_checkpoint2_gate1_security.py`, `test_checkpoint2_full_security.py`, `test_checkpoint3_repo_and_verification.py`, `test_password_reset_smtp_and_flow.py`
- **Multi-Nurse, Meds & Admin:** `test_multi_nurse_and_med_allocation.py`, `test_admins_table_and_integration.py`
- **AI, RAG & Single-Model Routing:** `test_single_model_routing.py`, `test_openrouter_resilience_and_fallback.py`, `test_dr_setu_clinical_upgrade.py`, `test_dr_setu_new_chat.py`, `test_dr_setu_qa_and_status.py`
- **Portals, Settings & Simulator:** `test_attendant_devtunnel_qr.py`, `test_doctor_settings_save.py`, `test_doctor_settings_persistence.py`, `test_unified_doctor_nurse_settings.py`, `test_theme_consistency.py`, `test_telemetry_simulator_real_patients.py`

#### Standalone Telemetry Simulator (`Jeevan-Setu-Final/telemetry_simulator/tests/`)
- `test_client.py`, `test_config.py`, `test_scenarios.py`, `test_simulator.py`, `test_validation.py`

</details>

### Simulator Verification & Developer Tools

- **Browser Simulator (Non-Destructive):** Navigate to `/Developer/Telemetry_Simulator/Telemetry_Simulator.html`, select real DB patients (`Single` or `Multiple`), trigger scenario transitions (`STABLE`, `MODERATE`, `CRITICAL`, `RECOVERY`, `MANUAL`), and inspect **Verify Selected DB Data** (`/readback`) and **Verify Selected EWS** (`/ews-verify`). Vitals remain in memory.
- **CLI Simulator (Writes to Backend Pipeline):**

```powershell
cd Jeevan-Setu-Final\telemetry_simulator
pip install -r requirements.txt
python simulator.py --patient-id 1 --scenario STABLE --interval 5
```

- **Local SMTP Sink:** Run `python dev_smtp_sink.py` inside `JEEVAN_SETU/` (captures emails on `127.0.0.1:1025` into `dev_mail_outbox/` without sending external mail).
- **ChromaDB Inspection:** Run `python inspect_chromadb.py` inside `JEEVAN_SETU/` to print stored collection counts, documents, and metadata.
- **AI Evaluation:** Inspect `chatbot/evaluation/clinical_eval_framework.py` and `chatbot/evaluation/evaluate_live_chatbot.py`.

### Troubleshooting

| Symptom | Likely Cause | Resolution |
| :--- | :--- | :--- |
| MySQL connection error or slow startup | Service stopped, wrong `DB_*` values, or `localhost` IPv6 delay | Ensure MySQL 8.0+ is running and set `DB_HOST=127.0.0.1` in `.env` |
| Production boot refused by `validate_production_config` | `DEBUG=true`, `DEMO_QUICK_FILL_ENABLED=true`, `DEV_MAIL_FALLBACK_ENABLED=true`, or weak/missing secrets | Set unique `>= 32`-byte `SECRET_KEY` & `JWT_SECRET_KEY`, set `DB_PASSWORD`, and disable debug/demo/dev-mail flags |
| Dr. Setu AI returns `not_configured` or `busy` | Missing OpenRouter key or upstream rate limit on `google/gemma-4-31b-it:free` | Set `OPENROUTER_PRIMARY_API_KEY` (and optional secondary key); retries target the same configured model without substituting others |
| Patient image analysis returns `skipped_privacy_policy` | `ALLOW_EXTERNAL_PATIENT_VISION` is `false` (default privacy gate) | Keep `false` for PHI protection, or explicitly set `ALLOW_EXTERNAL_PATIENT_VISION=true` in non-PHI environments |
| Mobile QR opens `127.0.0.1` instead of reachable URL | Tunnel/LAN base URL not configured | Set `ATTENDEE_PORTAL_BASE_URL` (e.g., your Dev Tunnel HTTPS URL) in `.env` and regenerate QR |
| Lucide icons missing on Nurse Dashboard / I/O / Settings | `https://unpkg.com` is absent from `CSP` `script-src` in `utils/security.py` | Monitor browser console; avoid unapproved external CDNs or update `script-src` intentionally |
| Admin backup fails citing `mysqldump` | MySQL client binaries not on `PATH` or standard Windows install path | Install MySQL CLI utilities and add `MySQL Server 8.0\bin` to system `PATH` |

---

## Roadmap

| Status | Milestone / Capability |
| :--- | :--- |
| **Implemented** | Multi-role Admin / Doctor / Nurse / Attendant portals (43 HTML pages) + unified Dark/Light theme (`theme.css`, `theme_manager.js`) |
| **Implemented** | 4-parameter EWS scoring, unit-aware ICU/HDU/General transfer rules, parameter explanations, and duplicate-suppressed alerts |
| **Implemented** | 40-table MySQL schema (16 migrations) including multi-nurse patient coverage (`patient_nurse_assignments`) and per-medication nurse allocation + MAR |
| **Implemented** | Dr. Setu AI with ChromaDB (`all-MiniLM-L6-v2`), 13 allowlisted tools, `New Chat`, local `RapidOCR`, privacy-gated vision, and strict `google/gemma-4-31b-it:free` routing |
| **Implemented** | QR-gated Attendant mobile view (6 languages + assistance requests), MySQL Backup & Restore, SMTP password reset + dev sink, browser & CLI telemetry simulators, and 22 pytest suites |
| **Partially Wired / Hardening** | Multi-worker rate-limit store, activating `APScheduler` (`services/scheduler.py`) or removing unused `Flask-SocketIO` dependency, unifying `audit_log`/`audit_logs`, bundling CSS/icons to remove `'unsafe-inline'` and fix `unpkg.com` CSP, adding a `LICENSE` file, retiring `schema.db` & `run_all_tests.py`, and adding genuine UI screenshots |
| **Future Enhancements** | Backend TOTP/2FA authentication, SSE/WebSocket real-time alert & AI response streaming, HL7 FHIR / bedside monitor integrations, bundled offline PWA assets, CI test pipeline, and configurable NEWS2/SpO2 scoring profiles |

---

## Contribution Guidelines

1. **Fork & Branch:** Fork the repository and create a feature branch from `main`.
2. **Respect Layer Boundaries:** Keep HTTP validation in `routes/`, orchestration in `services/`, pure clinical logic in `modules/`, and parameterized SQL in `models/`.
3. **Additive Schema Changes:** Add new numbered SQL files under `Jeevan-Setu-Final/JEEVAN_SETU/database/migrations/`—never edit previously committed migrations.
4. **Protect Privacy & Secrets:** Never commit `.env`, `.pem`/`.key` files, real patient data, or credentials.
5. **Verify Changes:** Run `pytest` inside `Jeevan-Setu-Final/JEEVAN_SETU` (and `Jeevan-Setu-Final/telemetry_simulator` when simulator files change), and verify UI updates in both Dark Mode and Light Mode.

---

## Disclaimer

> [!CAUTION]
> **Medical & Clinical Decision-Support Disclaimer**
>
> **Jeevan Setu** is an academic and software engineering clinical decision-support project developed for workflow demonstration, research, and educational evaluation. It is **NOT** a certified medical device, **NOT** approved by any healthcare regulatory authority (such as CDSCO, FDA, or CE), and **MUST NOT** be relied upon as a substitute for qualified physicians, bedside clinical examination, institutional hospital protocols, or emergency response procedures.
>
> All vital signs generated by the **Developer Web Telemetry Simulator** and the **CLI Telemetry Simulator** are synthetic test values. All **Dr. Setu AI** responses and visual image descriptions are AI-assisted summaries requiring independent verification by licensed healthcare professionals.

---

## Closing Summary

<div align="center">

**Jeevan Setu** brings deterministic clinical scoring, accountable care coordination, grounded AI knowledge retrieval, and compassionate family communication together on a transparent open codebase.

Repository: [github.com/Thanush505/Jeevan-Setu](https://github.com/Thanush505/Jeevan-Setu) &bull; [Back to Top](#jeevan-setu)

*No `LICENSE` file is currently committed in this repository; please contact the repository maintainer regarding usage or distribution terms.*

</div>
