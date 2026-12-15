<a id="top"></a>

<div align="center">

<img src="docs/assets/readme/hero-banner.svg" alt="Jeevan Setu — Clinical Decision Support, ICU/HDU Monitoring & Multi-Role Hospital Workflow Platform" width="100%" />

<p>
  <img src="https://img.shields.io/badge/Python-3.10%2B%20(3.12%20verified)-0EA5E9?style=flat-square&amp;labelColor=0F1629&amp;logo=python&amp;logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Flask-3.1.0-3B82F6?style=flat-square&amp;labelColor=0F1629&amp;logo=flask&amp;logoColor=white" alt="Flask 3.1.0" />
  <img src="https://img.shields.io/badge/MySQL-8.0%2B-6366F1?style=flat-square&amp;labelColor=0F1629&amp;logo=mysql&amp;logoColor=white" alt="MySQL 8.0+" />
  <img src="https://img.shields.io/badge/ChromaDB-1.5.9-8B5CF6?style=flat-square&amp;labelColor=0F1629" alt="ChromaDB 1.5.9" />
  <img src="https://img.shields.io/badge/OpenRouter-gemma--4--31b--it%3Afree-10B981?style=flat-square&amp;labelColor=0F1629" alt="OpenRouter Single Model" />
  <img src="https://img.shields.io/badge/License-Not%20Specified-334155?style=flat-square&amp;labelColor=0F1629" alt="License Not Specified" />
</p>

<p>
  <a href="#project-overview">Overview</a> &bull;
  <a href="#key-features">Features</a> &bull;
  <a href="#technology-stack">Tech Stack</a> &bull;
  <a href="#system-architecture">Architecture</a> &bull;
  <a href="#portal-descriptions">Portals</a> &bull;
  <a href="#clinical-decision-support-system">Clinical CDS</a> &bull;
  <a href="#ews-engine">EWS Engine</a> &bull;
  <a href="#ai-assistant-architecture">AI &amp; RAG</a> &bull;
  <a href="#database-architecture">Database</a> &bull;
  <a href="#installation-instructions">Setup</a> &bull;
  <a href="#security-and-privacy">Security</a> &bull;
  <a href="#testing-and-development">Testing</a> &bull;
  <a href="#roadmap">Roadmap</a>
</p>

<br />

<img src="docs/assets/readme/core-flow-hero.svg" alt="Jeevan Setu Core Pipeline: Bedside Telemetry to Coordinated Multi-Role Care" width="100%" />

</div>

<details>
<summary><strong>Table of Contents &mdash; 21 Documentation Sections</strong></summary>

| # | Section | Focus |
| :---: | :--- | :--- |
| 01 | [Project Overview](#project-overview) | Platform scope, healthcare bottlenecks solved, objectives, user roles |
| 02 | [Key Features](#key-features) | 12 verified functional modules across clinical &amp; AI workflows |
| 03 | [Technology Stack](#technology-stack) | Pinned versions across Frontend, Flask 3.1.0, MySQL, ChromaDB, OCR &amp; Dev Tools |
| 04 | [System Architecture](#system-architecture) | Layered visual architecture, 4-step data flow, 21 blueprints (286 routes) |
| 05 | [Portal Descriptions](#portal-descriptions) | Admin, Doctor, Nurse, Attendant Mobile QR &amp; Web/CLI Simulators (43 views) |
| 06 | [Clinical Decision-Support System](#clinical-decision-support-system) | Monitoring pipeline, unit-aware ICU/HDU/General routing, explainability &amp; alerts |
| 07 | [EWS Engine](#ews-engine) | Deterministic 4-parameter scoring (`0–11`), 5-level scale &amp; 3-tier decision rules |
| 08 | [AI Assistant Architecture](#ai-assistant-architecture) | Dr. Setu AI, strict single-model routing, dual-key failover, 13 tools, RAG &amp; OCR |
| 09 | [Database Architecture](#database-architecture) | Pooled MySQL 8.0+, Migration 016 M:N guard, all 40 tables &amp; 16 migrations |
| 10 | [Database ER Diagram](#database-er-diagram) | Dark-themed Mermaid ER diagram of core clinical &amp; assignment relationships |
| 11 | [Project Directory Structure](#project-directory-structure) | Annotated repository layout &amp; runtime exclusions |
| 12 | [Installation Instructions](#installation-instructions) | 6-step setup pipeline, database initialization, Flask &amp; Gunicorn launch |
| 13 | [Environment Configuration](#environment-configuration) | Precedence rules, safe `.env.example` template &amp; variable reference |
| 14 | [Screenshots Gallery](#screenshots-gallery) | Honest screenshot status &amp; structured capture schedule |
| 15 | [Security and Privacy](#security-and-privacy) | Implemented controls vs. verified operational &amp; repository limitations |
| 16 | [Testing and Development](#testing-and-development) | 17 backend + 5 CLI simulator pytest suites, dev tools &amp; troubleshooting |
| 17 | [Roadmap](#roadmap) | Verified milestone split across Implemented, Partially Wired &amp; Future |
| 18 | [Contribution Guidelines](#contribution-guidelines) | Branching, layer boundaries, additive migrations &amp; verification workflow |
| 19 | [Medical Disclaimer](#medical-disclaimer) | Clinical boundary &amp; non-certified software notice |
| 20 | [Closing Summary](#closing-summary) | Project summary, repository link &amp; license status |

</details>

<br />

<img src="docs/assets/readme/divider.svg" alt="" width="100%" />

<img src="docs/assets/readme/eyebrows/01-overview.svg" alt="01 Project Overview" />

## Project Overview

<img src="docs/assets/readme/overview-pillars.svg" alt="Jeevan Setu Core Architectural Pillars" width="100%" />

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>What Is Jeevan Setu?</strong>
      <p><strong>Jeevan Setu</strong> (<em>"Bridge of Life"</em>) is a full-stack hospital inpatient workflow and clinical decision-support system (CDSS) built on <strong>Python (Flask 3.1.0)</strong> and <strong>MySQL 8.0+</strong>. It unifies role-scoped portals for <strong>Administrators</strong>, <strong>Doctors</strong>, <strong>Nurses</strong>, and <strong>Patient Attendants</strong> with an in-browser Telemetry Simulator and standalone CLI telemetry generator.</p>
    </td>
    <td width="50%" valign="top">
      <strong>Healthcare Problem Addressed</strong>
      <ul>
        <li><strong>Fragmented Bedside Awareness:</strong> Unifies vitals, alerts, nursing notes, and MAR logs into synchronized views.</li>
        <li><strong>Manual Step-Down Decisions:</strong> Replaces ad-hoc ICU/HDU transfer calls with auditable 4-parameter EWS rules.</li>
        <li><strong>Single-Nurse Bottlenecks:</strong> Enables many-to-many patient coverage and per-medication nurse allocation.</li>
        <li><strong>Family &amp; AI Gaps:</strong> Delivers 6-language QR updates for attendants and database-grounded AI for clinicians.</li>
      </ul>
    </td>
  </tr>
</table>

### Primary Objectives

1. **Deterministic, Explainable CDS:** Compute 4-parameter Early Warning Scores (EWS) and unit-aware ICU/HDU transfer recommendations via pure backend rules while reserving final approval for physicians.
2. **Role-Scoped Access &amp; Accountability:** Enforce RBAC, multi-nurse patient boundaries, and audit logging across every staff portal.
3. **Many-to-Many Clinical Care Coordination:** Track active multi-nurse assignments (`patient_nurse_assignments`) and per-order medication nurse allocations (`medication_nurse_assignments`) with full MAR history.
4. **Grounded Multimodal AI Assistance:** Power **Dr. Setu AI** via OpenRouter (`google/gemma-4-31b-it:free` under a strict single-model policy), 13 allowlisted MySQL/ChromaDB tools, local `RapidOCR`, and opt-in patient vision.
5. **Multilingual QR Attendant Access:** Deliver read-only patient status, current unit/EWS visibility, and assistance requests across six languages via time-bound QR tokens.

### Intended Users

| Role | Entry Portal | Primary Responsibilities |
| :--- | :--- | :--- |
| **Hospital Administrator** | Admin Portal (`11` views) | Staff/role management, patient admissions, ward &amp; bed allocation, multi-nurse assignments, QR lifecycle, analytics, audit logs, MySQL backups, thresholds |
| **Attending Doctor** | Doctor Portal (`12` views) | Patient surveillance, EWS trends, ICU/HDU transfer approvals, medication orders &amp; nurse allocation, Dr. Setu AI, PDF/CSV/JSON clinical reports |
| **Staff Nurse** | Nurse Portal (`10` active views) | Assigned patient monitoring, bedside vitals &amp; fluid I/O entry, Medication Administration Record (MAR), nursing notes, alerts/tasks, Dr. Setu AI |
| **Patient Attendant** | Mobile QR Portal (`2` views) | QR-verified patient status, current unit &amp; EWS visibility, 6-language UI switcher, bedside assistance requests |
| **Developer / QA** | Web &amp; CLI Simulators | In-memory sandbox scenario testing, EWS/DB readback verification, and end-to-end API telemetry generation |

<br />

<img src="docs/assets/readme/divider.svg" alt="" width="100%" />

<img src="docs/assets/readme/eyebrows/02-features.svg" alt="02 Key Features" />

## Key Features

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>01 &bull; Patient Management</strong>
      <ul>
        <li>UHID-tracked inpatient admissions, demographics, documented diagnosis, care-unit placement, and status filters.</li>
        <li>Many-to-many nurse coverage (<code>patient_nurse_assignments</code>) preserving assignment history without duplicates.</li>
        <li>Bulk actions, discharge workflows, admission lookups, and longitudinal histories.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <strong>02 &bull; Clinical Decision Support</strong>
      <ul>
        <li>Deterministic 4-parameter EWS engine (<code>scoring_engine.py</code>) backed by configurable thresholds in <code>system_settings</code>.</li>
        <li>Dual decision layers: 3-tier core evaluator (<code>decision_service.py</code>) and unit-aware routing (<code>decision_engine.py</code>).</li>
        <li>Parameter-level XAI explanations (<code>explanation_engine.py</code>) with explicit doctor <code>approve</code> / <code>reject</code> / <code>request-info</code> actions.</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>03 &bull; ICU / HDU Monitoring</strong>
      <ul>
        <li>Tab-aware <strong>5-second non-overlapping AJAX sync</strong> (<code>auto_refresh_manager.js</code>) that pauses on hidden tabs and protects active inputs.</li>
        <li>Bedside vitals capture (HR, RR, BP, Temp, SpO2, consciousness, blood sugar, urine output) plus fluid I/O logging (<code>/api/io/record</code>).</li>
        <li>Per-parameter threshold checks and duplicate-suppressed emergency <code>ews_total</code> alerts.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <strong>04 &bull; Doctor Portal</strong>
      <ul>
        <li><strong>My Patients</strong> &amp; <strong>All Patients</strong> directories, <strong>Pending Approvals</strong>, <strong>Transfer Recommendations</strong>, and longitudinal <strong>EWS Trends</strong>.</li>
        <li><strong>Medication Orders</strong> composer with schedules, PRN flags, per-order nurse allocation, pause/resume, and discontinue controls.</li>
        <li><strong>Dr. Setu AI</strong> workspace, ReportLab PDF/CSV/JSON exports, alerts, duty availability toggle, and unified Settings.</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>05 &bull; Nurse Portal</strong>
      <ul>
        <li>Assigned-patient monitoring scoped by multi-nurse access control, bedside <strong>Enter Vitals</strong>, <strong>EWS Calculator</strong>, and <strong>I/O Chart</strong>.</li>
        <li><strong>Medication Log (MAR)</strong> supporting <code>administered</code>, <code>held</code>, <code>refused</code>, <code>omitted</code>, and <code>delayed</code> states.</li>
        <li>Structured <strong>Nursing Notes</strong> (<code>012</code>), <strong>Patient Summary AI</strong>, unified Alerts/Tasks, availability toggle, and Settings.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <strong>06 &bull; Admin Portal</strong>
      <ul>
        <li>Operational oversight across <strong>Users &amp; Roles</strong> (with dedicated <code>admins</code> table in <code>015</code>), <strong>Patients</strong>, and <strong>Beds &amp; Wards</strong>.</li>
        <li><strong>Attendant Access</strong> QR control (generate, regenerate, revoke), <strong>Clinical Reports</strong>, <strong>EWS Analytics</strong>, and <strong>Resource Utilization</strong>.</li>
        <li><strong>Audit Logs</strong>, verified MySQL <strong>Backup &amp; Restore</strong> (<code>.sql</code> / <code>.sql.gz</code> + SHA-256), and <strong>System Settings</strong>.</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>07 &bull; Attendant Mobile Portal</strong>
      <ul>
        <li>QR-gated flow (<code>/qr/&lt;token_or_code&gt;</code> &rarr; <code>attendant_access.html</code> &rarr; mobile view) supporting LAN HTTPS and Dev Tunnels.</li>
        <li>Displays verified patient identity, unit/bed, EWS score &amp; severity, vitals, and an in-browser QR scanner (<code>html5-qrcode.min.js</code>).</li>
        <li><strong>6-language UI</strong> (<code>en</code>, <code>kn</code>, <code>hi</code>, <code>ta</code>, <code>te</code>, <code>ml</code>), assistance request queue, theme toggle, and bottom logout.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <strong>08 &bull; Dr. Setu AI Clinical Assistant</strong>
      <ul>
        <li>Strict separation between <strong>Patient Chat</strong> (verified MySQL context) and <strong>General Chat</strong> (guidelines only—zero PHI).</li>
        <li><strong>13 allowlisted tools</strong> (8 MySQL + 5 ChromaDB) plus <strong>New Chat</strong> thread isolation preserving historical conversations.</li>
        <li>Strict single-model routing to <code>google/gemma-4-31b-it:free</code> with dual-key failover and classified error reporting.</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>09 &bull; Medical Image Analysis</strong>
      <ul>
        <li><strong>100% local OCR</strong> via <code>rapidocr-onnxruntime==1.4.4</code> with reading-order box sorting and no forced external upload.</li>
        <li>Optional OpenRouter vision description gated behind <code>ALLOW_EXTERNAL_PATIENT_VISION</code> (<code>false</code> by default).</li>
        <li>Untrusted-text prompt-injection sanitization and neutralization of diagnostic/prescribing claims.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <strong>10 &bull; Medication Management</strong>
      <ul>
        <li>Persistent order lifecycle (<code>pending</code>, <code>active</code>, <code>paused</code>, <code>completed</code>, <code>discontinued</code>) with generic name, dosage unit, schedule, and PRN metadata (<code>014</code> + <code>016</code>).</li>
        <li>Independent many-to-many nurse allocation per order (<code>medication_nurse_assignments</code>) without duplicating active rows.</li>
        <li>Complete bedside MAR auditability linked to prescribing doctors and administering nurses.</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>11 &bull; Telemetry Simulators</strong>
      <ul>
        <li><strong>Web Developer Simulator:</strong> Fetches real DB patients into an isolated <strong>in-memory sandbox</strong> (never writes simulated vitals to clinical tables).</li>
        <li>Supports scenario transitions (<code>STABLE</code>, <code>MODERATE</code>, <code>CRITICAL</code>, <code>RECOVERY</code>, <code>MANUAL</code>), load presets, readback, and EWS verification.</li>
        <li><strong>CLI Simulator (<code>telemetry_simulator/</code>):</strong> Posts continuous streams to the live API for full DB pipeline validation.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <strong>12 &bull; Security, Auth &amp; Unified Theme</strong>
      <ul>
        <li>Salted Werkzeug/bcrypt password hashing, legacy SHA-256 upgrade, HS256 JWT + <code>jti</code> blacklist, and session revocation.</li>
        <li>HTTP security headers (<code>HSTS</code>, <code>CSP</code>, <code>X-Frame-Options</code>), cookie CSRF origin checks, strict CORS, and rate limiting.</li>
        <li>Centralized Dark/Light theme engine (<code>theme.css</code> + <code>theme_manager.js</code>) persisted via <code>jeevan_setu_theme</code>.</li>
      </ul>
    </td>
  </tr>
</table>

<br />

<img src="docs/assets/readme/divider.svg" alt="" width="100%" />

<img src="docs/assets/readme/eyebrows/03-tech-stack.svg" alt="03 Technology Stack" />

## Technology Stack

<img src="docs/assets/readme/tech-stack-showcase.svg" alt="Jeevan Setu Technology Stack Tiers" width="100%" />

| Layer | Technologies &amp; Verified Versions |
| :--- | :--- |
| **Frontend** | HTML5, CSS3, Vanilla ES6+ JavaScript, Tailwind CSS (Play CDN), Google Fonts (`Inter`, `Poppins`, `Plus Jakarta Sans`), Material Symbols Outlined, Lucide Icons (`unpkg.com/lucide@latest` on select Nurse pages), vendored `html5-qrcode.min.js`, centralized `theme.css` / `theme_manager.js`, `auto_refresh_manager.js`, custom 6-language `i18n` engine |
| **Backend** | Python `3.10+` (verified `3.12.10`), `Flask==3.1.0`, `Werkzeug==3.1.3`, `Flask-Login==0.6.3`, `gunicorn==23.0.0`, `PyJWT==2.15.1`, `bcrypt==4.2.1`, `requests==2.32.3`, `aiohttp==3.14.5`, `aiohttp-retry==2.9.1`, `python-dotenv==1.0.1`, `reportlab==4.3.1`, `matplotlib==3.10.1`, `Pillow==13.0.0`, `qrcode==8.2` |
| **Database** | MySQL `8.0+`, `mysql-connector-python==9.1.0` (raw parameterized SQL via `MySQLConnectionPool`, `pool_size=32`; no ORM), `mysqldump` / `mysql` CLI binaries for Admin backup &amp; restore |
| **AI / LLM &amp; Vision** | OpenRouter Chat Completions API (`/api/v1/chat/completions`), strict single model `google/gemma-4-31b-it:free`, `rapidocr-onnxruntime==1.4.4` (local OCR), `numpy==2.2.3`, `pandas==2.2.3`, `scikit-learn==1.6.1` |
| **Knowledge Retrieval (RAG)** | `chromadb==1.5.9` (`PersistentClient`, cosine HNSW space), `sentence-transformers==6.2.0` (`sentence-transformers/all-MiniLM-L6-v2`, 384-d vectors), `pypdf==6.21.4`, `python-docx==1.2.0` |
| **Infrastructure &amp; Protocols** | HTTP (`0.0.0.0:5000`), optional self-signed HTTPS gateway (`0.0.0.0:5443` via `run_https_gateway.py`), SMTP (`smtplib` STARTTLS/SSL), Dev Tunnel / external base URL routing (`ATTENDEE_PORTAL_BASE_URL`, `EXTERNAL_BASE_URL`, `APP_BASE_URL`) |
| **Testing &amp; Dev Tools** | `pytest==8.3.4` (verified compatible with `9.2.0`), `pytest-flask==1.3.0`, `dev_smtp_sink.py`, `inspect_chromadb.py`, `database/migrate.py`, `chatbot/evaluation/` scripts, standalone `telemetry_simulator/` CLI (`requests>=2.28.0`, `python-dotenv>=1.0.0`, `pytest>=7.0.0`) |

> [!NOTE]
> `Flask-SocketIO==5.4.1` and `APScheduler==3.11.0` appear in `requirements.txt` (and `services/scheduler.py` exists), but `app.py` does not initialize `SocketIO` or start `APScheduler`. `Flask-WTF==1.2.2` and `SQLAlchemy==2.0.36` are commented out and unused.

<br />

<img src="docs/assets/readme/divider.svg" alt="" width="100%" />

<img src="docs/assets/readme/eyebrows/04-architecture.svg" alt="04 System Architecture" />

## System Architecture

<img src="docs/assets/readme/system-architecture.svg" alt="Jeevan Setu Layered System Architecture" width="100%" />

### Core Clinical Data Flow

1. **Vitals Ingestion:** A nurse records bedside vitals (or the CLI simulator submits readings) via `POST /api/v1/vitals` or `/vitals/patient/<id>/submit`.
2. **EWS &amp; Decision Evaluation:** `scoring_engine.py` / `ews_service.py` scores Heart Rate, Systolic BP, Respiratory Rate, and Temperature (`0–3` each) against DB-backed thresholds, while `decision_service.py` / `decision_engine.py` evaluates risk and step-down/escalation guidance.
3. **Explainability &amp; Alerts:** `explanation_engine.py` persists the parameter-level breakdown and `alert_engine.py` evaluates per-vital thresholds plus duplicate-suppressed critical `ews_total` emergency alerts.
4. **Atomic Persistence &amp; 5s Sync:** Records commit atomically to MySQL (`vitals`, `ews_scores`, `recommendations` / `decisions`, `explanations`, `alerts`, `notifications`), and all active portals sync within **5 seconds** via non-overlapping AJAX polling (`auto_refresh_manager.js`).

> [!NOTE]
> Live UI synchronization relies on tab-aware 5-second AJAX polling rather than WebSockets (`Flask-SocketIO` is not active in [app.py](Jeevan-Setu-Final/JEEVAN_SETU/app.py)).

<details>
<summary><strong>API Blueprint Directory (21 Blueprints &bull; 286 Route Decorators + App-Level Endpoints)</strong></summary>

| Blueprint Module | Registered Prefix(es) | Representative Endpoints &amp; Capabilities |
| :--- | :--- | :--- |
| `auth_routes.py` | `/auth` | Login, logout, password reset views, user toggle/edit |
| `auth_api_routes.py` | `/api/v1/auth` | JWT login/logout, `/me`, `/profile`, `/change-password`, `/revoke-sessions`, `/preferences`, `/doctor/availability`, `/nurse/availability`, password reset APIs, SMTP diagnostics, `/demo-accounts` |
| `user_routes.py` | `/api/v1/users`, `/api/admin/users`, `/users` | User CRUD, role summary, status toggle, bulk status, password reset, global search, `/system-settings`, `/system-settings/clinical-thresholds`, `/system-settings/cleanup-tokens` |
| `patient_routes.py` | `/api/v1/patients`, `/patients` | Patient CRUD, admission metadata, search &amp; nurse search, discharge, bulk actions, `/<id>/nurses`, `/nurses/<id>/patients` |
| `ward_routes.py` | `/api/v1/wards`, `/wards` | Ward CRUD and unit capacity |
| `bed_routes.py` | `/api/v1/beds`, `/beds` | Bed CRUD, allocation, release, maintenance, bed history |
| `vitals_routes.py` | `/api/v1/vitals`, `/vitals` | Record/submit vitals, latest status, history, critical patients |
| `decision_routes.py` | `/api/v1/decision`, `/decision` | Evaluate EWS/transfer decisions, approve, reject, request-info, pending queue, history |
| `transfer_routes.py` | `/api/v1/transfers`, `/transfers` | Create, list, approve, reject, and request-info on transfers |
| `alert_routes.py` | `/alerts`, `/alert`, `/api/v1/alerts`, `/api/v1/alert` | Role feeds (`/api/nurse-feed`, `/api/global-feed`), acknowledge, dismiss, emergency alert actions, today tasks, `/api/io/record` |
| `explanation_routes.py` | `/api/v1/explanation`, `/explanation` | Explanation panels by patient/decision/recommendation, generate, recent |
| `medication_routes.py` | `/api/v1/medications` | Medication order CRUD, `/orders/<id>/nurses`, `/patients/<id>/eligible-nurses`, pause/resume/discontinue, `/nurse/orders`, `/nurse/schedule`, MAR actions |
| `clinical_note_routes.py` | `/api/v1/nursing-notes` | Nursing notes summary, list, create, update, delete |
| `chatbot_routes.py` | `/api/v1/chatbot`, `/chatbot` | `/status`, `/new-chat`, `/message` / `/query`, image upload &amp; secure view/clear, patient search &amp; context, history |
| `attendant_routes.py` | `/api/v1/attendant`, `/attendant` | QR generate/regenerate/revoke, `/qr/<token_or_code>`, `/verify`, `/submit-access`, `/validate-token`, `/view`, `/preferences`, `/assigned-nurse` |
| `assistance_request_routes.py` | Root (`/` + `/api/v1/...`) | Attendant assistance request submit/list/cancel and staff acknowledge/start/resolve/reject |
| `notification_routes.py` | `/api/v1/notifications`, `/notifications` | User notifications, unread count, mark read/dismiss/read-all, trigger |
| `report_routes.py` | `/api/v1/reports`, `/reports` | ReportLab PDFs (`/patients/pdf`, `/patient-report/pdf`), daily &amp; discharge reports, transfer/utilization/EWS reports, `/audit-logs` |
| `analytics_routes.py` | `/api/v1/analytics`, `/analytics` | Occupancy, transfer metrics, resource utilization, patient &amp; EWS statistics, CSV/JSON export, Doctor dashboard summary &amp; trends |
| `backup_routes.py` | `/api/v1/admin/backups` | List, create, SHA-256 verify, download, upload, delete, and restore MySQL backups |
| `developer_routes.py` | `/api/v1/developer`, `/api/v1` | Simulator health, `/telemetry-simulator/db-patients`, sandbox patients, scenarios, start/stop/step/interval/transition, readback, EWS verify |

*Additional app-level routes in [app.py](Jeevan-Setu-Final/JEEVAN_SETU/app.py) cover `/qr/<token_or_code>`, `/attendant-portal`, `/dev/mail-preview` (dev localhost admin only), availability/audit aliases, and universal template/asset resolution.*

</details>

<br />

<img src="docs/assets/readme/divider.svg" alt="" width="100%" />

<img src="docs/assets/readme/eyebrows/05-portals.svg" alt="05 Portal Descriptions" />

## Portal Descriptions

<img src="docs/assets/readme/portals-showcase.svg" alt="Jeevan Setu Role-Scoped Portals and Shared RBAC Guard" width="100%" />

The frontend (`Jeevan_setu_frontend/`) contains **43 HTML pages** spanning five operational workspaces plus shared authentication views:

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>Administrator Portal &bull; 11 Views</strong>
      <p>Full hospital configuration and operational governance: Dashboard, Patient Management (multi-nurse assignment), Beds &amp; Wards, Users &amp; Roles, Attendant QR Access control, Clinical Reports, EWS Analytics, Resource Utilization, Audit Logs, Backup &amp; Restore, and System Settings.</p>
    </td>
    <td width="50%" valign="top">
      <strong>Doctor Portal &bull; 12 Views</strong>
      <p>Clinical surveillance and order execution: Dashboard, My Patients, All Patients, Dr. Setu AI Clinical Assistant, EWS Calculator, EWS Trends, Medication Orders (with nurse allocation), Transfer Recommendations, Pending Approvals, Alerts &amp; Notifications, Patient Reports, and Unified Settings.</p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>Nurse Portal &bull; 10 Active Views (+3 Redirects)</strong>
      <p>Bedside care execution: Dashboard, Patient Monitoring (multi-nurse scoped), Enter Vitals, EWS Calculator, I/O Chart, Medication Log (MAR), Nursing Notes, Patient Summary AI, Alerts &amp; Tasks, and Unified Settings. Server routes redirect <code>Nurse_tasks</code> to <code>Nurse_alerts?tab=tasks</code>, and <code>Nurse_transfers</code> / <code>Nurse_reports</code> to <code>Nurse_dashboard</code>.</p>
    </td>
    <td width="50%" valign="top">
      <strong>Attendant Mobile Portal &bull; 2 Views</strong>
      <p>Mobile-first QR access: <code>attendant_access.html</code> (QR camera/manual entry + attendant name submission) redirects to <code>patient_update_mobile_view_replica.html</code> (current unit, EWS &amp; vitals, 6-language selector, assistance requests, theme toggle, bottom logout). Legacy <code>attendant_login_mobile_revised.html</code> has been removed.</p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>Developer Web Telemetry Simulator &bull; 1 View</strong>
      <p>Browser diagnostics UI (<code>Telemetry_Simulator.html</code>) loading real database patients via <code>/telemetry-simulator/db-patients</code> into an isolated <strong>in-memory sandbox</strong> (never overwrites live clinical vitals). Supports single/multi-select, presets, scenario transitions, readback, and EWS verification.</p>
    </td>
    <td width="50%" valign="top">
      <strong>Shared Auth (4 Views) &amp; Standalone CLI Simulator</strong>
      <p>Authentication pages include <code>Login.html</code>, <code>Forgot_password.html</code>, <code>Reset_password.html</code>, and <code>Dev_mail_preview.html</code> (dev localhost admin only). For database-persisted telemetry testing, use the standalone CLI client documented in <a href="Jeevan-Setu-Final/telemetry_simulator/README.md">telemetry_simulator/README.md</a>.</p>
    </td>
  </tr>
</table>

<br />

<img src="docs/assets/readme/divider.svg" alt="" width="100%" />

<img src="docs/assets/readme/eyebrows/06-clinical-cds.svg" alt="06 Clinical Decision-Support System" />

## Clinical Decision-Support System

> [!IMPORTANT]
> **Clinician-in-the-Loop Guarantee:** Automated EWS calculations, risk labels, and ICU/HDU transfer suggestions are **decision-support aids only**. They never diagnose illness, prescribe drugs, or execute autonomous bed transfers—clinician review and explicit doctor approval (`PENDING` &rarr; `approved` / `rejected`) are always required.

<img src="docs/assets/readme/clinical-monitoring-flow.svg" alt="Clinical Monitoring and Transfer Decision Pipeline" width="100%" />

### Unit-Aware Transfer Recommendation Rules (`modules/decision_engine.py`)

| Current Care Unit | Condition Criteria | Recommendation Constant | Target Ward |
| :--- | :--- | :--- | :--- |
| **ICU** | `EWS >= high_th`, any single vital score `>= 3`, or `HIGH` / `CRITICAL` risk | `CONTINUE_ICU` | ICU |
| **ICU** | `EWS <= med_th` and `NORMAL` / `LOW` risk | `TRANSFER_TO_HDU` | HDU |
| **ICU** | Borderline intermediate score (e.g., `EWS == 4`) | `RE_EVALUATE` | ICU |
| **HDU** | `EWS >= high_th`, any single vital score `>= 3`, or `HIGH` / `CRITICAL` risk | `ESCALATE_TO_ICU` | ICU |
| **HDU** | `1 <= EWS < high_th` and `LOW` / `MEDIUM` risk | `CONTINUE_HDU` | HDU |
| **HDU** | `EWS == 0` (`NORMAL`) | `RE_EVALUATE` | General |
| **General Ward** | `EWS >= crit_th` or any single vital score `>= 3` | `ESCALATE_TO_ICU` | ICU |
| **General Ward** | `3 <= EWS <= 6` | `TRANSFER_TO_HDU` | HDU |
| **General Ward** | Otherwise (`EWS < 3`) | `RE_EVALUATE` | General |

<table>
  <tr>
    <td width="33%" valign="top">
      <strong>Explainable Output (XAI)</strong>
      <p><code>explanation_engine.py</code> traces every recommendation strictly to stored vital readings and lists contributing parameters inside the <code>explanations</code> table—never inventing values.</p>
    </td>
    <td width="33%" valign="top">
      <strong>Duplicate-Suppressed Alerts</strong>
      <p><code>alert_engine.py</code> checks per-vital <code>VITAL_THRESHOLDS</code> and triggers <code>CRITICAL PATIENT ALERT</code> entries (<code>ews_total</code>) only when no unacknowledged critical alert is active.</p>
    </td>
    <td width="34%" valign="top">
      <strong>Handover &amp; PDF Reporting</strong>
      <p>Combines structured <code>clinical_notes</code> shift handovers with two-pass ReportLab PDFs (<code>report_engine.py</code>) bearing repeating hospital headers and <code>Page X of Y</code> footers.</p>
    </td>
  </tr>
</table>

<br />

<img src="docs/assets/readme/divider.svg" alt="" width="100%" />

<img src="docs/assets/readme/eyebrows/07-ews-engine.svg" alt="07 EWS Engine" />

## EWS Engine

<img src="docs/assets/readme/ews-engine-visual.svg" alt="4-Parameter Early Warning Score Aggregation and 5-Level Risk Scale" width="100%" />

### 4-Parameter Scoring Table (`modules/scoring_engine.py` &amp; `services/ews_service.py`)

Each core parameter is scored independently and summed into an integer total from **`0` to `11`**:

| Parameter | Unit | Score 3 | Score 2 | Score 1 | Score 0 (Normal) | Score 1 | Score 2 | Score 3 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Heart Rate** | bpm | `0 – 40` | — | `41 – 50` | `51 – 90` | `91 – 110` | `111 – 130` | `>= 131` |
| **Systolic BP** | mmHg | `0 – 70` | `71 – 80` | `81 – 100` | `101 – 199` | — | — | `>= 200` |
| **Respiratory Rate** | breaths/min | `0 – 8` | — | `9 – 11` | `12 – 20` | — | `21 – 24` | `>= 25` |
| **Temperature** | &deg;C | `0 – 35.0` | — | `35.1 – 36.0` | `36.1 – 38.0` | `38.1 – 39.0` | `>= 39.1` | — |

*Diastolic BP, SpO2, consciousness level, blood sugar, and urine output are captured and displayed in patient timelines and explanations, but are excluded from the numeric EWS sum.*

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>5-Level Risk Scale (<code>scoring_engine.get_risk_level</code>)</strong>
      <p>Thresholds are loaded dynamically from <code>system_settings</code> (defaults: <code>medium=3</code>, <code>high=5</code>, <code>critical=7</code>):</p>
      <ul>
        <li><code>0</code> &rarr; <strong>normal</strong></li>
        <li><code>1 – 2</code> &rarr; <strong>low</strong></li>
        <li><code>3 – 4</code> &rarr; <strong>medium</strong></li>
        <li><code>5 – 6</code> &rarr; <strong>high</strong></li>
        <li><code>&gt;= 7</code> &rarr; <strong>critical</strong></li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <strong>Core 3-Tier Decision Service (<code>services/decision_service.py</code>)</strong>
      <p>Pure evaluation rule used across real-time ingestion and isolated tests:</p>
      <ul>
        <li><code>0 – 2</code> &rarr; <strong>Stable</strong> (<em>Fit for HDU Transfer</em>)</li>
        <li><code>3 – 4</code> &rarr; <strong>Moderate Risk</strong> (<em>Re-evaluate</em>)</li>
        <li><code>&gt;= 5</code> &rarr; <strong>Critical</strong> (<em>Keep in ICU</em>)</li>
      </ul>
    </td>
  </tr>
</table>

<br />

<img src="docs/assets/readme/divider.svg" alt="" width="100%" />

<img src="docs/assets/readme/eyebrows/08-ai-architecture.svg" alt="08 AI Assistant Architecture" />

## AI Assistant Architecture

<img src="docs/assets/readme/ai-architecture.svg" alt="Dr. Setu AI Multimodal RAG and Strict Single-Model Pipeline" width="100%" />

**Dr. Setu AI** acts exclusively as a grounded explanation and synthesis layer over verified hospital data—MySQL and the deterministic clinical engines remain the sole source of truth.

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>1. Strict Single-Model Routing</strong>
      <ul>
        <li>Routes all text and vision requests exclusively to <code>google/gemma-4-31b-it:free</code> via OpenRouter (<code>/api/v1/chat/completions</code>).</li>
        <li>Cross-model fallback is hard-disabled in <code>config.py</code>, <code>openrouter_service.py</code> (<code>is_model_fallback_enabled() == False</code>), and <code>openrouter_models.json</code>.</li>
        <li>Upstream failures return classified errors (<code>busy</code>, <code>timeout</code>, <code>network</code>, <code>not_configured</code>, <code>auth_failed</code>) rather than silently switching models.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <strong>2. Dual-Key Failover &amp; Resilience</strong>
      <ul>
        <li>Retries the <strong>same configured model</strong> across <code>OPENROUTER_PRIMARY_API_KEY</code> and optional <code>OPENROUTER_SECONDARY_API_KEY</code> when <code>OPENROUTER_FAILOVER_ENABLED=true</code>.</li>
        <li>Applies bounded exponential backoff, honors upstream <code>Retry-After</code> headers, and tracks cooldowns (<code>45s</code>) and unavailable TTLs (<code>3600s</code>).</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>3. ChromaDB RAG &amp; PHI Firewall</strong>
      <ul>
        <li>Local <code>PersistentClient</code> at <code>JEEVAN_SETU/vector_storage/</code> (collection <code>jeevan_setu_knowledge</code>, cosine HNSW space) indexed with 384-d <code>sentence-transformers/all-MiniLM-L6-v2</code> embeddings.</li>
        <li>Default <code>top_k=5</code>, <code>min_relevance=0.25</code>, SHA-256 idempotent chunking, and optional MySQL metadata sync (Migration <code>009</code>).</li>
        <li>Blocks patient keys (<code>patient_id</code>, <code>patient_name</code>, <code>uhid</code>, vital metrics), <code>UHID-YYYY-NNNNN</code> strings, raw bytes, and base64 blobs from ChromaDB.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <strong>4. Multimodal OCR &amp; Vision Privacy Gate</strong>
      <ul>
        <li><strong>Local OCR:</strong> <code>ocr_service.py</code> runs locally via <code>rapidocr-onnxruntime==1.4.4</code>, preserving reading-order coordinates and reported numeric confidences.</li>
        <li><strong>Vision Gate:</strong> Patient-scoped images are blocked from leaving the server unless <code>ALLOW_EXTERNAL_PATIENT_VISION=true</code> (returns <code>skipped_privacy_policy</code> otherwise).</li>
        <li>Sanitizes extracted text against prompt injection (<code>sanitize_untrusted_text</code>), strips diagnostic/prescribing claims, and tags outputs <code>clinician_verification_required=True</code>.</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>5. Mode-Isolated Allowlisted Tools (13)</strong>
      <ul>
        <li><strong>Patient Chat:</strong> Enables all 8 MySQL patient tools and 5 ChromaDB knowledge tools for the authorized active patient.</li>
        <li><strong>General Chat:</strong> Strips all MySQL patient tools completely—zero patient telemetry leaks into general medical queries.</li>
        <li>Rejects unknown tools, unexpected arguments, type mismatches, and SQL/code-execution patterns (<code>_UNSAFE_ARG_PATTERN</code>).</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <strong>6. Conversation Threads (<code>New Chat</code>)</strong>
      <ul>
        <li>Persists multi-turn chats in <code>chatbot_conversations</code> using structured JSON responses (no SSE token streaming).</li>
        <li><code>POST /api/v1/chatbot/new-chat</code> starts an isolated thread without deleting saved history or clearing the selected patient/mode.</li>
      </ul>
    </td>
  </tr>
</table>

<details>
<summary><strong>Allowlisted AI Tools (13) &amp; Seeded Clinical Knowledge Base (4 Markdown Documents)</strong></summary>

- **MySQL Patient Tools (8 &mdash; Patient Chat Only):** `get_patient_summary`, `get_patient_vitals`, `get_patient_ews`, `get_patient_recommendations`, `get_patient_transfer_history`, `get_patient_alerts`, `get_patient_clinical_notes`, `get_patient_bed_and_ward_details`
- **ChromaDB Knowledge Tools (5 &mdash; Both Modes):** `search_knowledge_base`, `search_approved_guidelines`, `search_clinical_protocols`, `search_hospital_sops`, `get_document_source`
- **Seeded Knowledge Base (`JEEVAN_SETU/knowledge_base/`):**
  - `approved_guidelines/critical_care_hemodynamics_sepsis_and_endocrine_reference.md`
  - `approved_guidelines/early_warning_score_ews_and_monitoring_guideline.md`
  - `clinical_protocols/icu_to_hdu_stepdown_transfer_protocol.md`
  - `hospital_sops/nursing_bedside_escalation_and_handover_sop.md`

</details>

<br />

<img src="docs/assets/readme/divider.svg" alt="" width="100%" />

<img src="docs/assets/readme/eyebrows/09-database.svg" alt="09 Database Architecture" />

## Database Architecture

<img src="docs/assets/readme/database-architecture.svg" alt="MySQL 8.0+ 40-Table Schema and Migration 016 Overview" width="100%" />

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>Connection Pooling &amp; Schema Lifecycle</strong>
      <p>MySQL 8.0+ runs through <code>mysql-connector-python==9.1.0</code> using a thread-safe <code>MySQLConnectionPool</code> (<code>pool_size=32</code>, <code>autocommit=False</code>, automatic reconnect, and IPv4 <code>127.0.0.1</code> resolution to avoid Windows IPv6 DNS delays). Across <code>schema.sql</code> and <strong>16 migrations</strong>, the database defines <strong>40 tables</strong> tracked in <code>schema_migrations</code>.</p>
    </td>
    <td width="50%" valign="top">
      <strong>Multi-Nurse &amp; Medication Allocation (Migration 016)</strong>
      <p><code>patient_nurse_assignments</code> and <code>medication_nurse_assignments</code> implement many-to-many active care and medication accountability while keeping <code>inactive</code> historical rows. Uniqueness of active pairs is enforced via a stored generated column (<code>active_unique_guard</code>) inside a MySQL <code>UNIQUE KEY</code>, migrated idempotently from legacy single-nurse columns.</p>
    </td>
  </tr>
</table>

<details>
<summary><strong>Complete 40-Table Database Directory (Grouped Across 7 Domains)</strong></summary>

| Domain | Count | Tables |
| :--- | :---: | :--- |
| **Identity, Auth &amp; Access** | 9 | `roles`, `users`, `admins`, `doctors`, `nurses`, `user_preferences`, `token_blacklist`, `password_reset_tokens`, `attendants` |
| **Patients, Wards &amp; Assignments** | 6 | `patients`, `wards`, `beds`, `bed_management`, `patient_nurse_assignments`, `patient_qr_tokens` |
| **Clinical Monitoring &amp; CDS** | 7 | `vitals`, `ews_scores`, `recommendations`, `decisions`, `explanations`, `transfers`, `clinical_notes` |
| **Medications &amp; MAR** | 3 | `medication_orders`, `medication_nurse_assignments`, `medication_administrations` |
| **Alerts, Attendant &amp; Config** | 5 | `alerts`, `notifications`, `attendant_assistance_requests`, `reports`, `system_settings` |
| **AI, RAG &amp; Multimodal** | 5 | `chatbot_conversations`, `patient_medical_images`, `rag_documents`, `rag_document_images`, `rag_document_chunks` |
| **Audit, Migrations &amp; Simulator** | 5 | `audit_log` *(legacy)*, `audit_logs`, `schema_migrations`, `simulator_patient_states`, `simulator_scenario_transitions` |

</details>

<details>
<summary><strong>SQL Migration History (001 &ndash; 016)</strong></summary>

| Migration | Purpose |
| :--- | :--- |
| `001_initial_schema.sql` | Initial users, patients, vitals, decisions, explanations, alerts, audit_log, reports, chatbot, attendants |
| `002_core_phase2_tables.sql` | Roles, wards, beds, bed_management, ews_scores, recommendations, transfers, notifications, patient_qr_tokens, audit_logs |
| `003_seed_data.sql` | Baseline roles, wards, and seed entities |
| `004_auth_tokens.sql` | `token_blacklist` and `password_reset_tokens` for JWT revocation and resets |
| `005_remove_unused_ews_score_columns.sql` | Removes legacy unused EWS score columns |
| `006_add_patient_name_to_decisions.sql` | Adds patient name snapshot column to `decisions` |
| `007_create_attendant_assistance_requests.sql` | Adds `attendant_assistance_requests` bedside assistance queue |
| `008_create_simulator_scenario_transitions.sql` | Adds `simulator_patient_states` and `simulator_scenario_transitions` |
| `009_agentic_hybrid_multimodal_rag.sql` | Adds `rag_documents`, `rag_document_images`, `rag_document_chunks`, `patient_medical_images` |
| `010_add_nurse_phone_number.sql` | Extends `nurses` contact phone number column |
| `011_add_availability_to_doctors_and_nurses.sql` | Adds duty availability status columns for doctors and nurses |
| `012_extend_clinical_notes_for_nursing.sql` | Extends `clinical_notes` for structured nursing observations &amp; handovers |
| `013_create_system_settings_table.sql` | Adds persistent `system_settings` (EWS &amp; alert thresholds) |
| `014_create_medication_orders_and_mar.sql` | Adds `medication_orders` and `medication_administrations` (MAR) |
| `015_create_admins_table.sql` | Adds dedicated `admins` profile table linked to `users` |
| `016_multi_nurse_and_medication_assignments.sql` | Adds `patient_nurse_assignments`, `medication_nurse_assignments`, extends `medication_orders`, migrates legacy links |

</details>

<br />

<img src="docs/assets/readme/divider.svg" alt="" width="100%" />

<img src="docs/assets/readme/eyebrows/10-er-diagram.svg" alt="10 Database ER Diagram" />

## Database ER Diagram

```mermaid
%%{init: {
  'theme': 'base',
  'themeVariables': {
    'background': '#090D1A',
    'primaryColor': '#0F1629',
    'primaryTextColor': '#F8FAFC',
    'primaryBorderColor': '#38BDF8',
    'secondaryColor': '#141F38',
    'tertiaryColor': '#10182E',
    'lineColor': '#6366F1',
    'textColor': '#E2E8F0',
    'fontFamily': 'Inter, Segoe UI, sans-serif'
  }
}}%%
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

*Core relational clusters shown above include Staff Identity (`roles`, `users`, `admins`, `doctors`, `nurses`), Ward/Bed Capacity, M:N Care &amp; Medication Allocation, Telemetry/CDS/Transfers, QR Attendant Access, and RAG Document Indexing.*

<br />

<img src="docs/assets/readme/divider.svg" alt="" width="100%" />

<img src="docs/assets/readme/eyebrows/11-directory.svg" alt="11 Project Directory Structure" />

## Project Directory Structure

```text
JSF-Web_Broswer_simulator/
├── README.md                                      # Repository root documentation
├── docs/assets/readme/                            # SVG visual system & section eyebrow assets for README
└── Jeevan-Setu-Final/
    ├── .env.example                               # Root environment template (checked first by config.py)
    ├── JEEVAN_SETU/                               # Flask backend application & clinical engines
    │   ├── app.py                                 # Application factory, 21 blueprints, static resolver, HTTPS gateway spawn
    │   ├── config.py                              # Env loader, strict single-model AI config, production validation
    │   ├── requirements.txt                       # Pinned Python backend & ML/RAG dependencies
    │   ├── .env.example                           # Extended backend env template (includes SMTP vars)
    │   ├── run_https_gateway.py                   # Optional port 5443 SSL gateway for mobile QR camera testing
    │   ├── dev_smtp_sink.py                       # Local SMTP capture sink (port 1025 -> dev_mail_outbox/)
    │   ├── inspect_chromadb.py                    # Diagnostic CLI to inspect stored ChromaDB chunks
    │   ├── run.md                                 # Internal run & testing quick notes
    │   ├── run_all_tests.py                       # Legacy unittest runner (use pytest instead)
    │   ├── routes/                                # 21 Flask Blueprints (286 route decorators)
    │   ├── services/                              # Business logic (auth, email, EWS, decision, simulator, backup, config)
    │   ├── modules/                               # Pure clinical engines (scoring, decision, alert, explanation, report, analytics)
    │   ├── models/                                # MySQL data-access models (users, patients, meds, notes, RAG, audit)
    │   ├── utils/                                 # Security headers, CSRF, rate limiter, decorators, QR, validators
    │   ├── chatbot/                               # Dr. Setu AI package (config, prompts, rag, services, tools, vision, evaluation)
    │   ├── database/                              # schema.sql, db.py (Pool 32), init_db.py, migrate.py, migrations/ (001-016)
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
    │   ├── assets/                                # Brand logo (jeevan_setu_logo.png) & backdrop (login_healthcare_bg.jpg)
    │   └── static/                                # Shared theme.css, theme_manager.js, auto_refresh_manager.js, headers, settings, i18n
    └── telemetry_simulator/                       # Standalone CLI ICU Telemetry Simulator package (5 pytest suites)
```

*Runtime-generated directories such as `vector_storage/`, `secure_storage/`, `database/backups/`, `dev_mail_outbox/`, `logs/`, and local SSL certificates (`cert.pem`, `key.pem`) are excluded from version control via `.gitignore`.*

<br />

<img src="docs/assets/readme/divider.svg" alt="" width="100%" />

<img src="docs/assets/readme/eyebrows/12-installation.svg" alt="12 Installation Instructions" />

## Installation Instructions

<img src="docs/assets/readme/install-pipeline.svg" alt="Six-Step Jeevan Setu Installation Pipeline" width="100%" />

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>Step 01 &bull; Prerequisites</strong>
      <ul>
        <li><strong>Python 3.10+</strong> (verified on <strong>Python 3.12.10</strong>) &amp; <strong>Git</strong></li>
        <li><strong>MySQL Server 8.0+</strong> (<code>mysql</code> &amp; <code>mysqldump</code> on <code>PATH</code> for backups)</li>
        <li>Internet access on first run for Tailwind Play CDN, Google Fonts, <code>all-MiniLM-L6-v2</code>, and OpenRouter</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <strong>Step 02 &bull; Clone &amp; Create Virtual Environment</strong><br />
      <code>git clone https://github.com/Thanush505/Jeevan-Setu.git</code><br />
      <code>cd Jeevan-Setu\Jeevan-Setu-Final</code><br />
      <code>python -m venv .venv-rag</code><br />
      <code>.\.venv-rag\Scripts\Activate.ps1</code>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>Step 03 &bull; Install Backend Dependencies</strong><br />
      <code>cd JEEVAN_SETU</code><br />
      <code>pip install -r requirements.txt</code>
    </td>
    <td width="50%" valign="top">
      <strong>Step 04 &bull; Configure Environment Variables</strong><br />
      <code>copy .env.example ..\.env</code><br />
      <p>Set at minimum <code>DB_USER</code>, <code>DB_PASSWORD</code>, <code>SECRET_KEY</code>, and <code>JWT_SECRET_KEY</code> (plus <code>OPENROUTER_PRIMARY_API_KEY</code> for AI and optional <code>INITIAL_ADMIN_PASSWORD</code>).</p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>Step 05 &bull; Initialize Database &amp; Migrations</strong><br />
      <code>python database/init_db.py</code><br />
      <code>python database/migrate.py status</code><br />
      <code>python database/migrate.py up</code>
    </td>
    <td width="50%" valign="top">
      <strong>Step 06 &bull; Launch Flask Application</strong><br />
      <code>python app.py</code><br />
      <p>Binds HTTP on <code>0.0.0.0:5000</code> and auto-spawns <code>run_https_gateway.py</code> on <code>:5443</code> if <code>cert.pem</code> &amp; <code>key.pem</code> exist.</p>
    </td>
  </tr>
</table>

<details>
<summary><strong>macOS / Linux Activation &amp; Production WSGI Command</strong></summary>

```bash
# macOS / Linux virtual environment activation
python3 -m venv .venv-rag
source .venv-rag/bin/activate

# Production WSGI server (Linux; single worker recommended while rate limiter is in-memory)
FLASK_ENV=production gunicorn -w 1 -b 0.0.0.0:5000 "app:create_app()"
```

</details>

### Local Access URLs

| Interface | Local URL |
| :--- | :--- |
| **Login Portal** | `http://127.0.0.1:5000/` *(or `/Login/Login.html`)* |
| **Attendant QR Portal** | `http://127.0.0.1:5000/attendant-portal` *(or `/qr/<token_or_code>`)* |
| **Developer Telemetry Simulator** | `http://127.0.0.1:5000/Developer/Telemetry_Simulator/Telemetry_Simulator.html` |
| **Dev Mail Preview** *(dev localhost admin only)* | `http://127.0.0.1:5000/dev/mail-preview` |

<br />

<img src="docs/assets/readme/divider.svg" alt="" width="100%" />

<img src="docs/assets/readme/eyebrows/13-environment.svg" alt="13 Environment Configuration" />

## Environment Configuration

`config.py` resolves `Jeevan-Setu-Final/.env` first, falls back to `Jeevan-Setu-Final/JEEVAN_SETU/.env`, and reloads updated values automatically via `reload_env_if_modified()`.

<details>
<summary><strong>Safe <code>.env.example</code> Reference Template (Placeholders Only &mdash; Never Commit Real Secrets)</strong></summary>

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
PASSWORD_RESET_TIMEOUT=3600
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

</details>

### Variable Reference

| Category | Variable(s) | Required? | Default | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| **Database** | `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` | **Required** | `localhost`, `3306`, `root`, `""`, `jeevan_setu` | MySQL 8.0+ connection settings; production fails closed if `DB_PASSWORD` is empty or placeholder |
| **Security** | `SECRET_KEY`, `JWT_SECRET_KEY` *(or `JWT_SECRET`)* | **Required in Prod** | Ephemeral random hex in dev | Flask session &amp; HS256 JWT signing keys (`>= 32` bytes and unique in production) |
| **Auth / Seeds** | `JWT_ACCESS_TOKEN_EXPIRES`, `PASSWORD_RESET_TIMEOUT`, `DEMO_QUICK_FILL_ENABLED`, `INITIAL_ADMIN_*` | Optional | `86400`s, `3600`s, `true` in dev / `false` in prod | Token TTLs, login quick-fill buttons (blocked in prod), initial admin seeding |
| **Networking** | `HOST`, `PORT`, `LAN_IP`, `APP_BASE_URL`, `EXTERNAL_BASE_URL`, `ATTENDEE_PORTAL_BASE_URL`, `CORS_ALLOWED_ORIGINS`, `TRUSTED_PROXIES`, `SESSION_COOKIE_SECURE` | Optional | `0.0.0.0:5000`, local origins | Server binding, Dev Tunnel / external QR URL generation, CORS allowlist, proxy IP trust |
| **OpenRouter AI** | `OPENROUTER_ENABLED`, `OPENROUTER_MODEL`, `OPENROUTER_PRIMARY_API_KEY`, `OPENROUTER_SECONDARY_API_KEY`, `OPENROUTER_FAILOVER_ENABLED` | Optional *(live AI)* | `google/gemma-4-31b-it:free` | Enables Dr. Setu AI with primary/secondary API-key failover on the single configured model |
| **AI Guardrails** | `ALLOW_EXTERNAL_PATIENT_VISION`, `AI_DEMO_MODE_ENABLED`, `OPENROUTER_LIVE_CATALOG_SYNC` | Optional | `false` | Opt-in gate before patient images reach OpenRouter; demo flag; live `/models` sync |
| **SMTP / Mail** | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_SENDER_*`, `SMTP_USE_TLS`, `SMTP_USE_SSL`, `DEV_MAIL_FALLBACK_ENABLED` | Optional *(email reset)* | Port `587`, TLS `true`, dev fallback `false` | Password-reset email delivery (`DEV_MAIL_FALLBACK_ENABLED` blocked in production) |
| **Clinical / Dev** | `TRANSFER_WAITING_PERIOD_MINUTES`, `TELEMETRY_SIMULATOR_ENABLED`, `HOSPITAL_*` | Optional | `120` min, `true` in dev | Transfer cadence, simulator toggle (disabled in prod), report header metadata |

> [!NOTE]
> `config.py` reads `JWT_ACCESS_TOKEN_EXPIRES` (in seconds), whereas legacy `.env.example` lists `JWT_EXPIRATION_HOURS`. `OPENROUTER_MODEL_FALLBACK_ENABLED` in `.env.example` is also ignored because cross-model fallback is hard-disabled in code.

<br />

<img src="docs/assets/readme/divider.svg" alt="" width="100%" />

<img src="docs/assets/readme/eyebrows/14-screenshots.svg" alt="14 Screenshots Gallery" />

## Screenshots Gallery

> [!NOTE]
> No portal UI screenshots are currently committed (`Jeevan_setu_frontend/assets/` stores only `jeevan_setu_logo.png` and `login_healthcare_bg.jpg`). To avoid fabricated mockups or broken images, the structured slots below identify recommended real captures to commit under `docs/screenshots/`.

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="https://img.shields.io/badge/STATUS-AWAITING%20CAPTURE-334155?style=flat-square&amp;labelColor=0F1629" alt="Awaiting Capture" /><br />
      <strong>01 &bull; Login &amp; Password Recovery</strong><br />
      <code>docs/screenshots/01_login.png</code>
      <p>Role sign-in view and Forgot/Reset password workflow.</p>
    </td>
    <td width="50%" valign="top">
      <img src="https://img.shields.io/badge/STATUS-AWAITING%20CAPTURE-334155?style=flat-square&amp;labelColor=0F1629" alt="Awaiting Capture" /><br />
      <strong>02 &bull; Admin Operations Dashboard</strong><br />
      <code>docs/screenshots/02_admin_dashboard.png</code>
      <p>Dashboard, Multi-Nurse Assignment modal, Backup &amp; Restore, and System Settings.</p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="https://img.shields.io/badge/STATUS-AWAITING%20CAPTURE-334155?style=flat-square&amp;labelColor=0F1629" alt="Awaiting Capture" /><br />
      <strong>03 &bull; Doctor CDS &amp; Dr. Setu AI</strong><br />
      <code>docs/screenshots/03_doctor_cds.png</code>
      <p>Clinical Assistant (Patient &amp; General Chat + New Chat), EWS Trends, and Medication Orders.</p>
    </td>
    <td width="50%" valign="top">
      <img src="https://img.shields.io/badge/STATUS-AWAITING%20CAPTURE-334155?style=flat-square&amp;labelColor=0F1629" alt="Awaiting Capture" /><br />
      <strong>04 &bull; Nurse Monitoring &amp; MAR</strong><br />
      <code>docs/screenshots/04_nurse_monitoring.png</code>
      <p>Patient Monitoring dashboard, Enter Vitals, MAR administration log, and Nursing Notes.</p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="https://img.shields.io/badge/STATUS-AWAITING%20CAPTURE-334155?style=flat-square&amp;labelColor=0F1629" alt="Awaiting Capture" /><br />
      <strong>05 &bull; Unified Doctor &amp; Nurse Settings</strong><br />
      <code>docs/screenshots/05_unified_settings.png</code>
      <p>Matching Settings layout rendered in both Dark Mode and Light Mode.</p>
    </td>
    <td width="50%" valign="top">
      <img src="https://img.shields.io/badge/STATUS-AWAITING%20CAPTURE-334155?style=flat-square&amp;labelColor=0F1629" alt="Awaiting Capture" /><br />
      <strong>06 &bull; Attendant Mobile QR Portal</strong><br />
      <code>docs/screenshots/06_attendant_mobile.png</code>
      <p>QR Access screen, Mobile Patient Card, 6-language switcher, and Request Assistance.</p>
    </td>
  </tr>
  <tr>
    <td colspan="2" valign="top">
      <img src="https://img.shields.io/badge/STATUS-AWAITING%20CAPTURE-334155?style=flat-square&amp;labelColor=0F1629" alt="Awaiting Capture" /><br />
      <strong>07 &bull; Developer Telemetry Simulator</strong> &mdash; <code>docs/screenshots/07_telemetry_simulator.png</code>
      <p>Database patient selection cards, Monitoring Matrix, Readback &amp; EWS verification panels in Dark/Light themes.</p>
    </td>
  </tr>
</table>

<br />

<img src="docs/assets/readme/divider.svg" alt="" width="100%" />

<img src="docs/assets/readme/eyebrows/15-security.svg" alt="15 Security and Privacy" />

## Security and Privacy

<img src="docs/assets/readme/security-layers.svg" alt="Jeevan Setu Four-Layer Security Architecture" width="100%" />

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>Implemented Controls</strong>
      <ul>
        <li><strong>Passwords:</strong> Werkzeug <code>generate_password_hash</code> (scrypt/PBKDF2) + <code>bcrypt</code> fallback, legacy SHA-256 upgrade on login, dummy-hash timing equalization (<code>_DUMMY_PW_HASH</code>), and anti-enumeration messages.</li>
        <li><strong>Tokens &amp; Cookies:</strong> HS256 JWT with <code>jti</code> blacklist, <code>iat_ms</code> cutoff on password change/reset, <code>POST /api/v1/auth/revoke-sessions</code>, hashed reset tokens, and <code>HttpOnly</code> / <code>SameSite=Lax</code> / prod <code>Secure</code> cookies.</li>
        <li><strong>Web &amp; HTTP:</strong> <code>enforce_csrf_origin_check()</code>, strict CORS allowlist, <code>HSTS</code>, <code>CSP</code> (no <code>unsafe-eval</code>), <code>X-Frame-Options: SAMEORIGIN</code>, <code>nosniff</code>, <code>Permissions-Policy</code>, and <code>TRUSTED_PROXIES</code>-gated rate limiting.</li>
        <li><strong>Input &amp; Redaction:</strong> Parameterized MySQL queries, <code>is_safe_redirect_url()</code>, <code>validate_safe_path()</code>, <code>redact_url_tokens()</code>, and recursive <code>sanitize_dict()</code>.</li>
        <li><strong>Backup, AI &amp; Repo:</strong> Fail-closed prod config check, SHA-256 MySQL backups using <code>MYSQL_PWD</code>, PHI-free ChromaDB firewall, opt-in patient vision, and gitignored <code>.env</code> / <code>*.pem</code> / <code>secure_storage/</code>.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <strong>Verified Operational Limitations</strong>
      <ul>
        <li><strong>Per-Process Rate Limiter:</strong> <code>RateLimiter</code> stores sliding windows in process memory; multi-worker deployments do not share limits across workers.</li>
        <li><strong>CSP Trade-Offs:</strong> <code>CSP</code> permits <code>'unsafe-inline'</code> for inline scripts/Tailwind CDN, and 3 Nurse HTML pages reference <code>https://unpkg.com/lucide@latest</code> which is absent from <code>script-src</code>.</li>
        <li><strong>Camera Header:</strong> <code>Permissions-Policy</code> sets <code>camera=()</code>, restricting in-browser <code>html5-qrcode</code> camera access where strictly enforced (native camera QR scanning to <code>/qr/&lt;token&gt;</code> still works).</li>
        <li><strong>Dev Defaults:</strong> In <code>development</code>, <code>DEMO_QUICK_FILL_ENABLED</code> defaults to <code>true</code> and <code>init_db.py</code> seeds default dev <code>doctor</code>/<code>nurse</code> accounts—disable/rotate before external deployment.</li>
        <li><strong>Dev-Only Simulator &amp; Legacy:</strong> Local non-prod/non-test runs enable <code>TELEMETRY_SIMULATOR_ALLOW_DEV_ANON</code>; backend TOTP/2FA is unimplemented; legacy <code>audit_log</code> and <code>schema.db</code> remain; no <code>LICENSE</code> file is committed.</li>
      </ul>
    </td>
  </tr>
</table>

<br />

<img src="docs/assets/readme/divider.svg" alt="" width="100%" />

<img src="docs/assets/readme/eyebrows/16-testing.svg" alt="16 Testing and Development" />

## Testing and Development

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>Backend Pytest Suite &bull; 17 Suites</strong><br />
      <code>cd Jeevan-Setu-Final\JEEVAN_SETU</code><br />
      <code>pytest -v</code>
    </td>
    <td width="50%" valign="top">
      <strong>CLI Simulator Suite &bull; 5 Suites</strong><br />
      <code>cd Jeevan-Setu-Final\telemetry_simulator</code><br />
      <code>pytest -v</code>
    </td>
  </tr>
</table>

> [!NOTE]
> `JEEVAN_SETU/run_all_tests.py` is a legacy `unittest` runner referencing removed `test_phase*.py` files. Always run `pytest` directly.

<details>
<summary><strong>Test Inventory (17 Backend Suites + 5 CLI Simulator Suites)</strong></summary>

- **Security &amp; Auth (`4`):** `test_checkpoint2_gate1_security.py`, `test_checkpoint2_full_security.py`, `test_checkpoint3_repo_and_verification.py`, `test_password_reset_smtp_and_flow.py`
- **Multi-Nurse, Meds &amp; Admin (`2`):** `test_multi_nurse_and_med_allocation.py`, `test_admins_table_and_integration.py`
- **AI, RAG &amp; Single-Model Routing (`5`):** `test_single_model_routing.py`, `test_openrouter_resilience_and_fallback.py`, `test_dr_setu_clinical_upgrade.py`, `test_dr_setu_new_chat.py`, `test_dr_setu_qa_and_status.py`
- **Portals, Settings &amp; Simulator (`6`):** `test_attendant_devtunnel_qr.py`, `test_doctor_settings_save.py`, `test_doctor_settings_persistence.py`, `test_unified_doctor_nurse_settings.py`, `test_theme_consistency.py`, `test_telemetry_simulator_real_patients.py`
- **CLI Simulator (`5` in `telemetry_simulator/tests/`):** `test_client.py`, `test_config.py`, `test_scenarios.py`, `test_simulator.py`, `test_validation.py`

</details>

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>Browser &amp; CLI Telemetry Simulators</strong>
      <ul>
        <li><strong>Web Sandbox:</strong> Open <code>/Developer/Telemetry_Simulator/Telemetry_Simulator.html</code>, select DB patients, transition scenarios, and inspect <code>/readback</code> &amp; <code>/ews-verify</code> in memory.</li>
        <li><strong>CLI Streamer (writes to MySQL):</strong><br /><code>cd Jeevan-Setu-Final\telemetry_simulator</code><br /><code>pip install -r requirements.txt</code><br /><code>python simulator.py --patient-id 1 --scenario STABLE --interval 5</code></li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <strong>Developer Diagnostics</strong>
      <ul>
        <li><strong>Local SMTP Sink:</strong> <code>python dev_smtp_sink.py</code> inside <code>JEEVAN_SETU/</code> captures test mail on <code>127.0.0.1:1025</code> to <code>dev_mail_outbox/</code>.</li>
        <li><strong>ChromaDB Inspector:</strong> <code>python inspect_chromadb.py</code> prints stored vector chunk counts and metadata.</li>
        <li><strong>AI Evaluation:</strong> <code>chatbot/evaluation/clinical_eval_framework.py</code> &amp; <code>evaluate_live_chatbot.py</code>.</li>
      </ul>
    </td>
  </tr>
</table>

### Troubleshooting

| Symptom | Likely Cause | Resolution |
| :--- | :--- | :--- |
| MySQL error or slow local boot | Service stopped, wrong `DB_*`, or `localhost` IPv6 delay | Ensure MySQL 8.0+ is running and set `DB_HOST=127.0.0.1` in `.env` |
| Production boot blocked by `validate_production_config` | `DEBUG=true`, `DEMO_QUICK_FILL_ENABLED=true`, `DEV_MAIL_FALLBACK_ENABLED=true`, or weak secrets | Set unique `>= 32`-byte `SECRET_KEY` &amp; `JWT_SECRET_KEY`, set `DB_PASSWORD`, and disable debug/demo flags |
| Dr. Setu AI returns `not_configured` or `busy` | Missing key or upstream limit on `google/gemma-4-31b-it:free` | Set `OPENROUTER_PRIMARY_API_KEY` (and optional secondary key); retries stay on the same configured model |
| Patient image returns `skipped_privacy_policy` | `ALLOW_EXTERNAL_PATIENT_VISION` defaults to `false` | Keep `false` for PHI safety, or set `true` explicitly in approved non-PHI environments |
| Mobile QR opens `127.0.0.1` instead of reachable URL | Tunnel or LAN base URL not set | Set `ATTENDEE_PORTAL_BASE_URL` (e.g., Dev Tunnel HTTPS URL) in `.env` and regenerate QR |
| Lucide icons missing on 3 Nurse pages | `https://unpkg.com` is absent from `CSP` `script-src` | Expected under strict CSP; host icons locally or update `script-src` deliberately |
| Admin backup fails citing `mysqldump` | MySQL client utilities missing from `PATH` | Add `MySQL Server 8.0\bin` to system `PATH` |

<br />

<img src="docs/assets/readme/divider.svg" alt="" width="100%" />

<img src="docs/assets/readme/eyebrows/17-roadmap.svg" alt="17 Roadmap" />

## Roadmap

<img src="docs/assets/readme/roadmap-timeline.svg" alt="Jeevan Setu Development Roadmap Timeline" width="100%" />

| Status | Milestone / Capability |
| :--- | :--- |
| **Implemented** | Multi-role Admin / Doctor / Nurse / Attendant portals (43 HTML pages) + unified Dark/Light theme (`theme.css`, `theme_manager.js`) |
| **Implemented** | 4-parameter EWS scoring, unit-aware ICU/HDU/General transfer rules, parameter explanations, and duplicate-suppressed alerts |
| **Implemented** | 40-table MySQL schema (16 migrations) including multi-nurse patient coverage (`patient_nurse_assignments`) and per-medication nurse allocation + MAR |
| **Implemented** | Dr. Setu AI with ChromaDB (`all-MiniLM-L6-v2`), 13 allowlisted tools, `New Chat`, local `RapidOCR`, privacy-gated vision, and strict `google/gemma-4-31b-it:free` routing |
| **Implemented** | QR-gated Attendant mobile view (6 languages + assistance requests), MySQL Backup &amp; Restore, SMTP password reset + dev sink, browser &amp; CLI simulators, and 22 pytest suites |
| **Partially Wired / Hardening** | Shared/Redis rate-limit store across workers, wiring `APScheduler` (`services/scheduler.py`) or removing unused `Flask-SocketIO`, consolidating `audit_log` / `audit_logs`, bundling assets to remove `'unsafe-inline'` and resolve `unpkg.com` CSP, adding a `LICENSE` file, retiring `schema.db` &amp; `run_all_tests.py`, and committing UI screenshots |
| **Future Enhancements** | Backend TOTP/2FA authentication, SSE/WebSocket real-time alert &amp; AI streaming, HL7 FHIR / bedside monitor integrations, offline PWA assets, automated CI pipeline, and configurable NEWS2/SpO2 scoring profiles |

<br />

<img src="docs/assets/readme/divider.svg" alt="" width="100%" />

<img src="docs/assets/readme/eyebrows/18-contributing.svg" alt="18 Contribution Guidelines" />

## Contribution Guidelines

| Step | Practice | Details |
| :---: | :--- | :--- |
| **01** | **Fork &amp; Branch** | Fork the repository and create a focused feature branch from `main`. |
| **02** | **Respect Layer Boundaries** | Keep HTTP validation in `routes/`, orchestration in `services/`, pure clinical rules in `modules/`, and parameterized SQL in `models/`. |
| **03** | **Additive Schema Migrations** | Place new numbered SQL files under `Jeevan-Setu-Final/JEEVAN_SETU/database/migrations/`—never edit previously committed migrations. |
| **04** | **Protect Secrets &amp; PHI** | Never commit `.env`, `.pem` / `.key` certificates, credentials, or real patient data. |
| **05** | **Verify Before PR** | Run `pytest` in `Jeevan-Setu-Final/JEEVAN_SETU` (and `telemetry_simulator/` when touched), and verify UI changes in both Dark Mode and Light Mode. |

<br />

<img src="docs/assets/readme/divider.svg" alt="" width="100%" />

<img src="docs/assets/readme/eyebrows/19-disclaimer.svg" alt="19 Medical Disclaimer" />

## Medical Disclaimer

> [!CAUTION]
> **Jeevan Setu** is an academic and software engineering clinical decision-support project developed for workflow demonstration, research, and educational evaluation. It is **NOT** a certified medical device, **NOT** approved by any healthcare regulatory authority (such as CDSCO, FDA, or CE), and **MUST NOT** be relied upon as a substitute for qualified physicians, bedside clinical examination, institutional hospital protocols, or emergency response procedures.
>
> Vital signs generated by the **Developer Web Telemetry Simulator** and the **CLI Telemetry Simulator** are synthetic test values. All **Dr. Setu AI** outputs and visual image descriptions are AI-assisted summaries requiring independent verification by licensed healthcare professionals.

<br />

<img src="docs/assets/readme/divider.svg" alt="" width="100%" />

## Closing Summary

<div align="center">

<img src="docs/assets/readme/footer-banner.svg" alt="Jeevan Setu Footer Banner" width="100%" />

<p>
  <a href="https://github.com/Thanush505/Jeevan-Setu">Repository</a> &bull;
  <a href="#top">Back to Top</a> &bull;
  <a href="#project-overview">Overview</a> &bull;
  <a href="#installation-instructions">Setup</a> &bull;
  <a href="#security-and-privacy">Security</a>
</p>

<sub>No <code>LICENSE</code> file is currently committed in this repository; contact the repository maintainer regarding usage or distribution terms.</sub>

</div>
