# Jeevan Setu (जीवन सेतु) — Master Technical & Architecture Documentation

> **Document Purpose:** Authoritative master reference for **Jeevan Setu — Intelligent Patient Transfer Decision Support System for ICU ↔ HDU Management**. Every technology, file path, route, database table, role permission, workflow, and limitation documented here is verified directly against the current codebase.

---

## 1. Project Overview

### Purpose & Problem Statement
In multi-tier critical care hospitals, Intensive Care Unit (ICU) beds are scarce and high-cost, while High Dependency Units (HDU) serve as step-down monitoring wards. Manual vitals charting, delayed Early Warning Score (EWS) calculation, and uncoordinated ward transfers cause two critical operational failures:
1. **Delayed Escalation:** Deteriorating HDU patients are not escalated to ICU fast enough.
2. **ICU Bed Blocking:** Stabilized ICU patients remain in ICU beds due to delayed step-down recommendations and manual bed allocation.

### Proposed Solution & Scope
**Jeevan Setu** provides an end-to-end, role-based Clinical Decision Support System (CDSS) and hospital operations platform consisting of:
- **Real-Time Telemetry & EWS Engine:** Continuous 4-parameter physiological monitoring (Heart Rate, Systolic BP, Respiratory Rate, Temperature) with automatic EWS computation and risk stratification.
- **Explainable Step-Down / Step-Up Decision Support:** Rule-based clinical triage recommendations with feature-contribution explanations (`explanations` table) and doctor-only atomic transfer approvals (`SELECT ... FOR UPDATE`).
- **Multi-Portal Clinical Interfaces:** Dedicated portals for **Administrators**, **Doctors**, **Nurses**, **Family Attendants (QR + manual login)**, and **Developers (Telemetry Simulator)**.
- **Dr. Setu AI Multimodal RAG Assistant:** Context-grounded clinical assistant combining MySQL patient facts, ChromaDB hospital knowledge retrieval, RapidOCR, and OpenRouter vision/LLM support.
- **Clinical Operations:** Medication Orders & MAR (Medication Administration Record), Nursing/Clinical Notes, ReportLab multi-patient PDF reports, Emergency/Prolonged-Transfer Alerting, and MySQL Backup & Restore.

---

## 2. Technology Stack

Only technologies directly verified in `JEEVAN_SETU/requirements.txt`, `telemetry_simulator/requirements.txt`, and `Jeevan_setu_frontend/` are listed:

### Frontend
- **Core:** HTML5, Vanilla ES6+ JavaScript, CSS3
- **Styling & Icons:** Tailwind CSS CDN (`cdn.tailwindcss.com?plugins=forms,container-queries`), Google Fonts (`Inter`, `Poppins`, `Plus Jakarta Sans`), Material Symbols Outlined, Lucide icons (`Nurse_dashboard.html`), custom CSS (`portal_header.css`, `responsive_unified.css`, `theme.css`, `clinical_vitals_ews.css`, `patient_summary_ai.css`, `Telemetry_Simulator.css`)
- **UI Utilities:** `html5-qrcode.min.js` (QR scanning in Attendant portal), `Chart.js` (where loaded for trend charts), custom `AutoRefreshManager` (5-second polling), custom `JeevanSetuTheme` (Dark/Light toggle), custom `i18n` (`en`, `kn`, `hi`, `ta`, `te`, `ml` for Attendant view)

### Backend
- **Framework:** Python 3.12, `Flask==3.1.0`, `Flask-Login==0.6.3`, `Flask-SocketIO==5.4.1`, `Werkzeug==3.1.3`, `gunicorn==23.0.0`
- **Authentication & Security:** `PyJWT==2.15.1` (`HS256`), `bcrypt==4.2.1`, `python-dotenv==1.0.1`
- **Scheduling:** `APScheduler==3.11.0`
- **PDF & Charts:** `reportlab==4.3.1`, `matplotlib==3.10.1`
- **HTTP & Async Clients:** `requests==2.32.3`, `aiohttp==3.14.5`, `aiohttp-retry==2.9.1`, `aiohappyeyeballs==2.7.1`

### Database & Vector Storage
- **Relational DB:** MySQL 8.0+ (`mysql-connector-python==9.1.0`), schema `jeevan_setu` (**37 tables**, **15 migrations** `001`–`014`)
- **SQLite Mirror:** `JEEVAN_SETU/database/schema.db` (maintained via `database/sync_schema.py`)
- **Vector Store:** `chromadb==1.5.9` (`JEEVAN_SETU/vector_storage/`)

### AI, RAG, OCR & Testing
- **LLM / Vision Provider:** OpenRouter API (`google/gemma-4-31b-it:free` default)
- **Embeddings & Document Parsing:** `sentence-transformers==6.2.0`, `pypdf==6.21.4`, `python-docx==1.2.0`
- **OCR & Imaging:** `rapidocr-onnxruntime==1.4.4`, `Pillow==13.0.0`, `qrcode==8.2`
- **ML / Data:** `scikit-learn==1.6.1`, `numpy==2.2.3`, `pandas==2.2.3`
- **Testing:** `pytest==8.3.4` (`pytest-flask==1.3.0`, `.venv-rag` runs `pytest 9.2.0`)

---

## 3. Frontend Architecture

### Folder Layout (`Jeevan_setu_frontend/`)
- `Login/` — `Login.html`, `Forgot_password.html`, `Reset_password.html`, `Dev_mail_preview.html`
- `Admin/` — `admin_navigation.js` + 11 Admin portal pages
- `Doctor/` — `doctor_sidebar.js`, `global_alert_manager.js` + 12 Doctor portal pages
- `Nurse/` — `nurse_navigation.js`, `global_alert_manager.js` + 13 Nurse portal pages
- `Attendant/` — `attendant_access.html`, `patient_update_mobile_view_replica/`, `i18n/`, `html5-qrcode.min.js`, `auto_refresh_manager.js`
- `Developer/Telemetry_Simulator/` — `Telemetry_Simulator.html`, `Telemetry_Simulator.js`, `Telemetry_Simulator.css`, `simulator_engine.js`, `scenarios.js`
- `static/css/` — `theme.css`, `portal_header.css`, `responsive_unified.css`, `clinical_vitals_ews.css`, `patient_summary_ai.css`
- `static/js/` — `theme_manager.js`, `portal_header.js`, `auto_refresh_manager.js`, `clinical_vitals_ews.js`, `dropdown_enhancer.js`, `jeevan_setu_rag_chatbot.js`, `patient_context.js`, `patient_summary_ai.js`, `i18n/`
- Root shared helpers: `auto_refresh_manager.js`, `global_alert_manager.js`

### Complete Page Inventory (44 HTML Pages)

#### Authentication (`Login/`, 4 Pages)
1. `Login/Login.html` — Multi-role login (Clinical / Administrative tabs), Demo Quick Fill (dev-only), Remember Me, password visibility toggle, Forgot Password link.
2. `Login/Forgot_password.html` — Password reset request form.
3. `Login/Reset_password.html` — Token-verified password reset form.
4. `Login/Dev_mail_preview.html` — Localhost + Admin-only development email outbox viewer.

#### Administrator Portal (`Admin/`, 11 Pages)
1. `Admin/Administrator_dashboard_/Administrator_dashboard_.html` — Hospital census, occupancy, and critical load overview.
2. `Admin/Admin_patient_management/Admin_patient_management.html` — Patient roster, in-app admission modal, discharge/edit actions.
3. `Admin/Admin_beds_wards/Admin_beds_wards.html` — Ward & bed matrix management (`ICU-A`, `HDU-B`, maintenance/allocation).
4. `Admin/Admin_resource_utilization/Admin_resource_utilization.html` — Resource utilization view *(Note: standalone page; does not import `admin_navigation.js` or `auto_refresh_manager.js`)*.
5. `Admin/Admin_users_roles/Admin_users_roles.html` — Staff provisioning, role assignment, status toggle, password reset.
6. `Admin/Admin_attendant_access/Admin_attendant_access.html` — Permanent QR badge generation, revocation, printable passes.
7. `Admin/Admin_clinical_reports/Admin_clinical_reports.html` — Multi-patient & single-patient clinical PDF/CSV/JSON report builder.
8. `Admin/Admin_ews_analytics/Admin_ews_analytics.html` — Unit EWS risk distributions, escalations, and CSV export.
9. `Admin/Admin_audit_logs/Admin_audit_logs.html` — Filterable audit trail viewer with CSV export and secret redaction.
10. `Admin/Admin_system_settings/Admin_system_settings.html` — EWS/transfer clinical thresholds and expired-token cleanup.
11. `Admin/Admin_backup_restore/Admin_backup_restore.html` — MySQL backup creation, SHA-256 verification, upload, download, and confirmed restore.

#### Doctor Portal (`Doctor/`, 12 Pages)
1. `Doctor/Doctor_dashboard_/Doctor_dashboard_.html` — Assigned ICU/HDU roster, KPI cards, live alerts, pending transfer actions.
2. `Doctor/Doctor_my_patients/Doctor_my_patients.html` — Doctor-scoped assigned patient list.
3. `Doctor/Doctor_all_patients/Doctor_all_patients.html` — Patient directory with server-enforced access controls.
4. `Doctor/Doctor_pending_approvals/Doctor_pending_approvals.html` — Step-down/step-up approval queue.
5. `Doctor/Doctor_ews_calculator/Doctor_ews_calculator.html` — Interactive EWS calculator.
6. `Doctor/Doctor_ews_trends/Doctor_ews_trends.html` — Longitudinal vital signs and EWS trend charts.
7. `Doctor/Doctor_transfer_recommendations/Doctor_transfer_recommendations.html` — Explainable AI/rule triage recommendations.
8. `Doctor/Doctor_patient_reports/Doctor_patient_reports.html` — Clinical PDF/CSV reports (aligned with Admin report UI).
9. `Doctor/Doctor_patient_summary_ai/Doctor_patient_summary_ai.html` — Dr. Setu AI Multimodal RAG assistant & image Q&A.
10. `Doctor/Doctor_medication_orders/Doctor_medication_orders.html` — Prescribe, pause, resume, discontinue, and assign nurses to medication orders.
11. `Doctor/Doctor_alerts_notifications/Doctor_alerts_notifications.html` — Emergency alert & notification feed.
12. `Doctor/Doctor_settings_jeevan/Doctor_settings_jeevan.html` — Profile, duty availability, password change, preferences.

#### Nurse Portal (`Nurse/`, 13 Pages)
- **Active Unified-Header Pages (`9` pages using `portal_header.js` + `nurse_navigation.js` + `auto_refresh_manager.js`):**
  1. `Nurse/Nurse_dashboard/Nurse_dashboard.html`
  2. `Nurse/nurse_patient_monitoring/nurse_patient_monitoring.html`
  3. `Nurse/Nurse_enter_vitals/Nurse_enter_vitals.html`
  4. `Nurse/Nurse_medication_log/Nurse_medication_log.html` (MAR schedule & dose recording)
  5. `Nurse/Nurse_nursing_notes/Nurse_nursing_notes.html` (Draft/finalized nursing notes & handovers)
  6. `Nurse/Nurse_i_o_chart/Nurse_i_o_chart.html`
  7. `Nurse/Nurse_alerts/Nurse_alerts.html`
  8. `Nurse/Nurse_patient_summary_ai/Nurse_patient_summary_ai.html`
  9. `Nurse/Nurse_settings/Nurse_settings.html`
- **Legacy Standalone Nurse Pages (`4` pages without `portal_header.js`/`nurse_navigation.js`):**
  10. `Nurse/Nurse_ews_calculator/Nurse_ews_calculator.html`
  11. `Nurse/Nurse_reports/Nurse_reports.html`
  12. `Nurse/Nurse_tasks/Nurse_tasks.html`
  13. `Nurse/Nurse_transfers/Nurse_transfers.html`

#### Attendant & Family Portal (`Attendant/`, 2 Pages)
1. `Attendant/attendant_access.html` — Mobile QR scanner (`html5-qrcode`) and access-code verification.
2. `Attendant/patient_update_mobile_view_replica/patient_update_mobile_view_replica.html` — Read-only multilingual patient status card, vital summary, transfer timeline, and assistance request form.

#### Developer Tools (`Developer/`, 1 Page)
1. `Developer/Telemetry_Simulator/Telemetry_Simulator.html` — Web-based bedside telemetry simulator with scenario controls, DB health badge, and waveform/matrix charts.

### Navigation, Theme System & State Management
- **Unified Top Headers:** `portal_header.js` (Doctor/Nurse) and `admin_navigation.js` (Admin) inject standardized navbars with sidebar collapse, `CTRL + K` scoped search, duty availability toggle (Doctor/Nurse), notifications dropdown, **icon-only Dark/Light Theme toggle (`[data-theme-toggle]`)**, 5-second `Live` sync indicator, and authenticated profile menu.
- **Dark/Light Theme Architecture:**
  - `auto_refresh_manager.js` executes synchronously in `<head>` to apply `localStorage.getItem('jeevan_setu_theme')` (`'dark'` default for clinical/admin/dev portals; `'light'` default for Attendant mobile) before first paint, preventing flicker.
  - `static/js/theme_manager.js` + `static/css/theme.css` manage runtime toggling, smooth post-paint transitions (`html.theme-transitions-ready`), dynamic Sun/Moon SVG swaps, `Chart.js` axis/grid color sync, and cross-tab `storage` event sync.
- **Auth State:** Role-scoped tokens (`jeevan_setu_<role>_token` + shared `jeevan_setu_token`) stored in `localStorage`/`sessionStorage` and validated via `GET /api/v1/auth/me`.

---

## 4. Complete Feature Documentation

1. **Multi-Role Authentication & Dev Quick Fill:** JWT (`24h` default) + Flask-Login session login, password complexity validation, legacy SHA-256 upgrade-on-login, Remember Me, password reset via email/dev-preview, and development-only **Demo Quick Fill** dropdowns (`Doctor`, `Nurse`, `Admin`) on `Login.html`.
2. **Patient Census & Bed Management:** Atomic admission (`UHID-2026-XXXXX`), ward/bed assignment, bed maintenance/release, discharge, and edit workflows.
3. **4-Parameter Vitals & EWS Engine:** Validates `heart_rate` (`30–220`), `blood_pressure_sys` (`50–250`), `respiratory_rate` (`6–60`), `temperature` (`32.0–43.0` °C) and computes 4-parameter EWS (`0` Normal, `1–2` Low, `3–4` Medium, `5–6` High, `>=7` Critical).
4. **Explainable Clinical Decision & Atomic Transfer Pipeline:** Evaluates ICU→HDU step-down and HDU→ICU step-up readiness, logs feature contributions to `explanations`, and executes doctor-only transfer approvals inside an ACID transaction (`SELECT ... FOR UPDATE`).
5. **Global Emergency & Prolonged-Transfer Alerts:** `global_alert_manager.js` polls `/api/v1/alerts/global-feed` to display critical popups across Doctor & Nurse pages and monitors ready-to-transfer waiting duration (`TRANSFER_WAITING_PERIOD_MINUTES = 120`).
6. **Medication Orders & MAR:** Doctors create, edit, pause, resume, discontinue, and assign nurses to orders; assigned nurses view due/overdue/PRN/upcoming schedules and record `administered`, `held`, `refused`, `omitted`, or `delayed` entries with duplicate-slot (`409`) and mandatory-reason (`400`) validation.
7. **Clinical & Nursing Notes:** Drafts (private to author) and locked finalized notes (`General Nursing Note`, `Patient Assessment`, `Progress Note`, `Procedure / Intervention`, `Patient Care`, `Handover Note`) scoped by patient assignment.
8. **Dr. Setu AI Hybrid Multimodal RAG:**
   - **Patient Chat Mode:** Combines authorized MySQL patient context, ChromaDB clinical guideline retrieval, and patient clinical image Q&A (RapidOCR + Vision).
   - **General Chat Mode:** Strictly detaches `patient_id`, custom vitals, and agentic MySQL tools on the backend, and blocks patient clinical image access.
   - **Upload Security:** Magic-byte validation (PNG/JPEG/WebP), `10 MB` size cap, `25 MP` decompression-bomb cap, and `secure_storage/` path containment.
9. **Attendant QR Portal & Assistance Requests:** Permanent QR/access-code verification (`patient_qr_tokens` SHA-256 hashed), manual login fallback, multilingual mobile status view, and attendant-to-nurse assistance request lifecycle (`submitted` → `acknowledged` → `in_progress` → `resolved` / `rejected` / `cancelled`).
10. **Clinical Reports & Audit Logs:** ReportLab multi-patient and single-patient PDFs, JSON/CSV exports with CSV formula neutralization, and Admin audit log viewer with sensitive-key redaction.
11. **MySQL Backup & Restore (Admin-Only):** `mysqldump` compressed `.sql.gz` backups in `database/backups/mysql/`, SHA-256 + SQL structural verification, upload/download, and confirmed restore (`confirm_text == 'RESTORE'`).
12. **Telemetry Simulator (Web GUI + Python CLI):** 5 scenarios (`stable`, `deterioration`, `recovery`, `critical`, `manual`) with DB health check, per-patient interval/scenario tracking (`simulator_patient_states`, `simulator_scenario_transitions`), and production disablement (`TELEMETRY_SIMULATOR_ENABLED=False` in production).

---

## 5. Backend Architecture

```mermaid
flowchart LR
    Client["Frontend Portals / Telemetry CLI"] -->|"HTTP / Bearer JWT or Cookie"| Middleware["before_request: enforce_csrf_origin_check"]
    Middleware --> Routes["Flask Blueprints (routes/*.py)"]
    Routes --> Decorators["@auth_required / @role_required / @permission_required / @rate_limit"]
    Decorators --> Services["Services & Engines (services/*.py, modules/*.py, chatbot/*)"]
    Services --> Models["Models (models/*.py)"]
    Models --> DB["MySQL Connection Pool (database/db.py)"]
    Routes --> After["after_request: apply_security_headers (CSP, HSTS, CORS, X-Frame-Options)"]
```

- **App Factory (`JEEVAN_SETU/app.py`):** Registers **21+ blueprints** (many mounted on both `/api/v1/...` and legacy root prefixes like `/patients`, `/vitals`, `/alerts`), initializes `Flask-Login`, warms up the MySQL pool, sets `before_request(enforce_csrf_origin_check)` and `after_request(apply_security_headers)`, and serves frontend assets.
- **Configuration (`JEEVAN_SETU/config.py`):** Loads `Jeevan-Setu-Final/.env`, provides `DevelopmentConfig`, `ProductionConfig`, `TestingConfig`, and `validate_production_config()` which blocks production startup if `DEBUG=True`, `DEMO_QUICK_FILL_ENABLED=True`, `DEV_MAIL_FALLBACK_ENABLED=True`, `DB_PASSWORD` is insecure, or `SECRET_KEY`/`JWT_SECRET_KEY` is `< 32` bytes.
- **Core Modules & Services:**
  - `modules/`: `scoring_engine.py`, `decision_engine.py`, `explanation_engine.py`, `alert_engine.py`, `analytics_engine.py`, `report_engine.py`
  - `services/`: `auth_service.py`, `email_service.py`, `ews_service.py`, `decision_service.py`, `realtime_service.py`, `scheduler.py`, `simulator_service.py`, `clinical_note_service.py`, `medication_service.py`, `backup_service.py`
  - `utils/`: `auth_middleware.py`, `decorators.py`, `security.py`, `validators.py`, `constants.py`

---

## 6. API Documentation (Verified Route Groups)

All API endpoints are registered in `app.py` (614 total URL rules including legacy aliases and frontend file routes). Primary `/api/v1/...` groups:

| Group | Base Prefix | Key Endpoints | Auth / Role |
| :--- | :--- | :--- | :--- |
| **Auth API** | `/api/v1/auth` | `POST /login`, `POST /logout`, `GET /me`, `PUT/POST /profile`, `POST /change-password`, `POST /forgot-password`, `GET/POST /reset-password/verify`, `POST /reset-password`, `GET/POST/PUT /preferences`, `GET/POST/PATCH/PUT /doctor/availability`, `/nurse/availability`, `GET /demo-accounts`, `POST /demo-credential`, `GET /dev-mail-preview` | Public (`/login`, `/forgot-password`, `/reset-password*`), Bearer/Session (`me`, `profile`, `change-password`), Dev-only (`demo-*`), Localhost+Admin+Dev (`dev-mail-preview`) |
| **Users & Settings** | `/api/v1/users` & `/api/v1/admin` | `GET/POST /`, `GET/PUT/DELETE /<id>`, `PATCH /<id>/status`, `POST /<id>/reset-password`, `POST /bulk-status`, `GET /roles-summary`, `GET /global-search`, `GET /admin/global-search`, `GET /api/v1/admin/system-settings`, `PUT .../clinical-thresholds`, `POST .../cleanup-tokens` | Admin (`role_required('admin')`), Global search scoped by role |
| **Patients** | `/api/v1/patients` | `GET/POST /`, `GET/PUT/DELETE /<id>`, `POST /admit`, `GET /admission-options`, `GET /admission-meta`, `POST /<id>/discharge`, `GET /<id>/history`, `GET /<id>/transfers`, `GET /search`, `GET /nurse-search`, `GET /dashboard`, `GET /table`, `POST /bulk-action` | Auth + RBAC + Doctor/Nurse assignment scoping |
| **Wards & Beds** | `/api/v1/wards`, `/api/v1/beds` | Wards `GET/POST /`, `GET/PUT/DELETE /<id>`; Beds `GET/POST /`, `GET/PUT/DELETE /<id>`, `POST /<id>/allocate`, `POST /<id>/release`, `POST /<id>/maintenance`, `GET /<id>/history` | Auth + Admin for mutations |
| **Vitals & EWS** | `/api/v1/vitals` | `POST /`, `GET /<pid>`, `GET /<pid>/latest`, `GET /<pid>/history`, `POST /patient/<pid>/submit`, `GET /patient/<pid>/latest-status`, `GET /critical`, `GET/POST /enter/<pid>` | Auth + `record_vitals`/`view_vitals` + assignment scoping |
| **Decisions & Explanations** | `/api/v1/decision`, `/api/v1/explanation` | `POST /evaluate`, `GET /evaluate/<pid>`, `GET /pending`, `GET /history/<pid>`, `POST /approve/<rec_id>`, `POST /reject/<rec_id>`, `POST /request-info/<rec_id>`; Explanation `GET /patient/<pid>`, `/decision/<did>`, `/recommendation/<rid>`, `/panel/<pid>`, `/recent`, `POST /generate` | Doctor / Admin / Command Center (read) |
| **Transfers** | `/api/v1/transfers` | `GET/POST /`, `GET /<id>`, `POST/PUT /<id>/approve`, `POST/PUT /<id>/reject`, `POST/PUT /<id>/request-info` | Doctor / Admin for approvals; Nurse read-only |
| **Alerts & Notifications** | `/api/v1/alerts`, `/api/v1/notifications` | Alerts: `GET /api/all`, `/api/active`, `/api/acknowledged`, `/api/patient/<pid>`, `/global-feed`, `POST/PUT /acknowledge/<id>`, `/dismiss/<id>`, `POST /acknowledge-all-non-urgent`; Notifications: `GET /`, `GET /unread-count`, `POST/PUT /<id>/read`, `/<id>/dismiss`, `/read-all`, `POST /trigger` | Auth + patient/user scoping (`trigger` Admin/authorized) |
| **Medications & MAR** | `/api/v1/medications` | Doctor: `GET/POST /orders`, `GET/PUT/PATCH /orders/<id>`, `POST /orders/<id>/{assign-nurse,pause,resume,discontinue}`; Shared: `GET /orders/<id>/mar`, `GET /patients/<pid>/mar`; Nurse: `GET /nurse/{orders,schedule,mar}`, `POST /mar`, `POST /orders/<id>/{administer,hold,refuse,omit,delay}` | Doctor (orders), Nurse (MAR), Admin (read) |
| **Nursing Notes** | `/api/v1/nursing-notes` | `GET /summary`, `GET/POST /`, `PUT/PATCH /<note_id>`, `DELETE /<note_id>` | Nurse / Doctor / Admin (assignment-scoped; drafts author-only) |
| **Reports & Audit** | `/api/v1/reports` | `GET/POST /patients/pdf`, `POST /generate/patient-report`, `POST /generate/{daily,discharge}/<pid>`, `GET /patient/<pid>`, `GET /ews/<pid>`, `GET /transfers`, `GET /resource-utilization`, `GET /{history,list,view/<id>}`, `GET /audit-logs` | `view_reports`/`generate_reports`; `/audit-logs` Admin-only |
| **Chatbot & Vision** | `/api/v1/chatbot` | `GET /patients`, `GET /patients/search`, `POST /message`, `POST /query`, `POST /image/upload`, `POST /image/active/clear`, `GET /image/<id>/view`, `GET /patient/<pid>/{images,image/<id>/view,summary,vitals,trends,decisions}`, `GET /context/<pid>`, `GET /history`, `GET /history/<pid>` | `use_chatbot` + patient/mode isolation |
| **Attendant & Assistance** | `/api/v1/attendant`, `/api/v1/assistance-requests` | QR: `POST /qr/generate`, `POST /qr/regenerate`, `POST /qr/revoke`, `GET /qr/patient/<pid>`, `POST /qr-access/verify`, `POST /manual-login`, `GET /view`, `GET /patient`, `GET /assigned-nurse`, `GET/POST/PUT /preferences`; Assistance: `GET/POST /api/v1/attendant/assistance-requests`, `POST .../cancel`, Staff `GET /api/v1/assistance-requests`, `POST .../{acknowledge,start,resolve,reject}` | Attendant JWT (`patient_id`-scoped) / Staff RBAC |
| **Backup & Restore** | `/api/v1/admin/backups` | `GET/POST /`, `POST /<id>/verify`, `GET /<id>/download`, `DELETE /<id>`, `POST /upload`, `POST /<id>/restore` | Admin-only (`role_required('admin')`) |
| **Developer Simulator** | `/api/v1/developer/telemetry-simulator` | `GET /health`, `GET /patients`, `GET /patients/<pid>/scenario`, `GET /patients/<pid>/readback`, `GET /patients/<pid>/ews-verify`, `POST /patients/<pid>/interval`, `POST /patients/<pid>/start` | Auth gated (`admin`/`developer`) + `TELEMETRY_SIMULATOR_ENABLED` |

---

## 7. Database Architecture (37 Tables)

Database engine: **MySQL (`jeevan_setu`)** managed by 15 SQL migrations (`001_initial_schema.sql` through `014_create_medication_orders_and_mar.sql` in `JEEVAN_SETU/database/migrations/`), with a SQLite snapshot (`database/schema.db`) synced via `database/sync_schema.py`.

### Core Tables by Domain
- **Identity & RBAC (`5`):** `roles`, `users`, `doctors`, `nurses`, `attendants`
- **Hospital Capacity (`3`):** `wards`, `beds`, `bed_management`
- **Patients & Clinical Monitoring (`5`):** `patients`, `vitals`, `ews_scores`, `decisions`, `recommendations`, `explanations`, `transfers` *(7 tables total across clinical monitoring & transfers)*
- **Medications & Documentation (`3`):** `medication_orders`, `medication_administrations`, `clinical_notes`
- **Alerts, Requests & Reporting (`4`):** `alerts`, `notifications`, `attendant_assistance_requests`, `reports`
- **QR & Security (`4`):** `patient_qr_tokens`, `password_reset_tokens`, `token_blacklist`, `user_preferences`
- **AI, RAG & Multimodal (`4`):** `chatbot_conversations`, `rag_documents`, `rag_document_chunks`, `rag_document_images`, `patient_medical_images` *(5 tables)*
- **Simulator, Audit & System (`5`):** `simulator_patient_states`, `simulator_scenario_transitions`, `audit_logs`, `audit_log`, `system_settings`, `schema_migrations` *(6 tables)*

```mermaid
erDiagram
    roles ||--o{ users : assigns
    users ||--o| doctors : profile
    users ||--o| nurses : profile
    users ||--o{ attendants : links
    wards ||--o{ beds : contains
    wards ||--o{ patients : houses
    beds ||--o| patients : occupies
    users ||--o{ patients : "assigned_doctor / assigned_nurse"
    patients ||--o{ vitals : records
    vitals ||--o{ ews_scores : computes
    vitals ||--o{ decisions : evaluates
    decisions ||--o{ explanations : explains
    patients ||--o{ transfers : undergoes
    patients ||--o{ alerts : triggers
    patients ||--o{ medication_orders : prescribed
    medication_orders ||--o{ medication_administrations : MAR
    patients ||--o{ clinical_notes : documents
    patients ||--o{ patient_qr_tokens : grants_access
    patients ||--o{ attendant_assistance_requests : requests
    patients ||--o{ patient_medical_images : attaches
    rag_documents ||--o{ rag_document_chunks : indexes
    rag_documents ||--o{ rag_document_images : extracts
```

### Current Canonical Database Baseline
- **Patients:** **10** admitted patients (`patient_id 1–10`, `UHID-2026-00001` to `UHID-2026-00010`)
- **Doctors:** **3** (`dr_mehta`, `dr_patel`, `dr_gupta`)
- **Nurses:** **3** (`nurse_priya`, `nurse_arun`, `nurse_meera`)
- **Users:** **17** (`1` admin `admin_js`, `3` doctors, `3` nurses, `10` attendants)
- **Wards & Beds:** **2** active wards (`ICU-A`, `HDU-B`), **58** beds (`10` occupied, `48` available)

---

## 8. Authentication & Authorization

- **Login & Tokens:** `POST /api/v1/auth/login` verifies bcrypt/Werkzeug hashes (upgrading legacy SHA-256 on successful login), issues `HS256` JWTs (`JWT_ACCESS_TOKEN_EXPIRES = 86400`), and returns uniform `401` on bad/inactive credentials to prevent account enumeration.
- **Session & Revocation:** `auth_middleware.py` and `decorators.py` reject query-string JWTs (`?token=`), verify `token_blacklist` (`jti`), check `PW_RESET_BEFORE:` timestamps so password resets/changes revoke older tokens, and verify `db_user.is_active` and DB role against the token claim.
- **CSRF & Cookies:** `SESSION_COOKIE_HTTPONLY = True`, `SESSION_COOKIE_SAMESITE = 'Lax'`, `SESSION_COOKIE_SECURE = True` in production. `enforce_csrf_origin_check` validates `Origin`/`Referer`/`Sec-Fetch-Site` on cookie-authenticated mutations.
- **Demo Quick Fill (Dev-Only):** Enabled in `development` (`DEMO_QUICK_FILL_ENABLED=True`), hard-blocked (`403`) in `production` and `testing`.

---

## 9. User Roles & Permissions (`utils/constants.py`)

| Role | `ROLES` Matrix Permissions | Key Restrictions |
| :--- | :--- | :--- |
| **`admin`** | `all` | Full access to user provisioning, wards/beds, audit logs, system settings, and MySQL backup/restore. |
| **`doctor`** | `view_patients`, `edit_patients`, `view_vitals`, `record_vitals`, `view_decisions`, `approve_decisions`, `reject_decisions`, `transfer_patients`, `view_reports`, `generate_reports`, `view_alerts`, `acknowledge_alerts`, `use_chatbot`, `view_explanations`, `view_analytics` | Scoped to `assigned_doctor == user.id` for clinical actions; cannot manage backups/users/settings. |
| **`nurse`** | `view_patients`, `view_vitals`, `record_vitals`, `view_decisions`, `view_alerts`, `acknowledge_alerts`, `use_chatbot`, `view_reports` | Scoped to `assigned_nurse == user.id` for vitals/MAR/notes/alerts; cannot approve transfers or prescribe medications (`403`). *(See Section 16 for Phase 5 report IDOR note.)* |
| **`command_center`** | `view_patients`, `view_vitals`, `view_alerts`, `view_analytics`, `view_decisions`, `view_explanations` | Strictly read-only (`PUT`/`DELETE` patient mutations return `403`). |
| **`developer`** | `use_telemetry_simulator` | Restricted to simulator endpoints when `TELEMETRY_SIMULATOR_ENABLED=True` (disabled in production). |
| **`attendant`** | `view_patient_status`, `view_patient_vitals_summary` | Strictly scoped to the single `patient_id` bound to their QR/attendant JWT; excluded from staff portals & global feeds. |

---

## 10. Application Workflows

1. **Vitals → EWS → Decision → Alert Pipeline:**
   - Nurse (`Nurse_enter_vitals.html`) or Simulator submits `HR`, `SBP`, `RR`, `Temp` → `vitals_routes` validates & inserts `vitals` → `ews_service` computes EWS & writes `ews_scores` → `decision_engine` evaluates ICU/HDU step-down/up & logs `explanations` → `alert_engine` raises or auto-resolves `alerts` + `notifications`.
2. **Doctor Step-Down Transfer Approval:**
   - Doctor reviews pending recommendation (`Doctor_pending_approvals.html`) → `POST /api/v1/transfers/<id>/approve` acquires `SELECT ... FOR UPDATE` row locks → locates free destination bed → marks old bed `available`, new bed `occupied` → updates `patients.ward_id`/`bed_id` → notifies ward nurses.
3. **Medication Order & Nurse MAR:**
   - Doctor creates order (`POST /api/v1/medications/orders`) → Nurse views due/overdue slots (`GET /api/v1/medications/nurse/schedule`) → Nurse posts MAR (`POST /api/v1/medications/mar`) with duplicate-slot protection (`409`).
4. **QR Attendant Flow:**
   - Admin generates permanent QR (`POST /api/v1/attendant/qr/generate`) → Attendant scans & verifies → receives patient-scoped JWT → views live read-only status & submits assistance requests (`POST /api/v1/attendant/assistance-requests`).

---

## 11. Folder Structure

```text
Jeevan-Setu-Final/
├── .env / .env.example                 # Canonical environment configuration & clean template
├── .gitignore                          # Excludes .env, *.pem, *.key, backups, secure_storage, vector_storage, logs
├── full.md                             # This master documentation
├── JEEVAN_SETU/
│   ├── app.py                          # Flask app factory, blueprint registration, security middleware
│   ├── config.py                       # Config classes (Dev/Prod/Test) & validate_production_config()
│   ├── requirements.txt                # 28 pinned backend Python dependencies
│   ├── chatbot/                        # Agentic RAG, OpenRouter client, RapidOCR, Vision, Image Loader/Processor
│   ├── database/
│   │   ├── db.py                       # Pooled MySQL connector wrapper
│   │   ├── schema.sql & schema.db      # Canonical DDL + SQLite mirror
│   │   ├── migrations/001..014_*.sql   # 15 incremental MySQL migrations
│   │   ├── cleanup_patients.py         # Baseline restoration utility
│   │   └── sync_schema.py              # MySQL ↔ SQLite sync utility
│   ├── knowledge_base/                 # Clinical reference documents for ChromaDB RAG
│   ├── models/                         # 21 MySQL data models
│   ├── modules/                        # 6 clinical & reporting engines (scoring, decision, alert, analytics, explanation, report)
│   ├── routes/                         # 21 Flask route blueprints
│   ├── services/                       # 10 domain services (auth, email, ews, decision, realtime, scheduler, simulator, notes, medication, backup)
│   ├── utils/                          # auth_middleware, decorators, security, validators, constants
│   └── tests/                          # Automated security & regression suite (35 tests)
├── Jeevan_setu_frontend/               # 44 HTML pages + shared JS/CSS modules across 6 portal areas
└── telemetry_simulator/                # Standalone Python CLI simulator + 54 unit tests
```

---

## 12. Environment & Configuration

Defined in `Jeevan-Setu-Final/.env.example` and `JEEVAN_SETU/.env.example` (never store or print real secret values in docs or Git):

| Variable | Purpose | Default / Safe Guidance |
| :--- | :--- | :--- |
| `FLASK_ENV` / `DEBUG` / `PORT` | Runtime mode & server port | `development` / `false` / `5000` |
| `DEMO_QUICK_FILL_ENABLED` | Dev-only login dropdowns | `true` in local `development`; forced `false` in `production`/`testing` |
| `DEV_MAIL_FALLBACK_ENABLED` | Local outbox fallback when SMTP unset | `false` by default |
| `TELEMETRY_SIMULATOR_ENABLED` | Enables developer simulator APIs | `true` in dev; forced `false` in `production` |
| `TRUSTED_PROXIES` | Reverse proxy IPs allowed for `X-Forwarded-For` | Empty (ignores `X-Forwarded-For` by default) |
| `CORS_ALLOWED_ORIGINS` | Explicit CORS origin allowlist | Localhost origins in dev; explicit origins in prod |
| `SESSION_COOKIE_SECURE` | Secure cookie flag | `false` on HTTP localhost; `true` in `production` |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | MySQL connection settings | `localhost:3306`, `jeevan_setu` |
| `SECRET_KEY`, `JWT_SECRET_KEY`, `JWT_EXPIRATION_HOURS` | Flask & HS256 JWT signing keys | Must be >= 32 bytes in `production` |
| `OPENROUTER_ENABLED`, `OPENROUTER_MODEL`, `OPENROUTER_PRIMARY_API_KEY`, `OPENROUTER_SECONDARY_API_KEY`, `OPENROUTER_FAILOVER_ENABLED` | Dr. Setu AI LLM/Vision integration | Default model `google/gemma-4-31b-it:free` |
| `ALLOW_EXTERNAL_PATIENT_VISION` | Controls sending patient images to external vision APIs | `false` default in `config.py` |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_USE_TLS` | Outbound password-reset email | Configured via `.env` |

---

## 13. Installation & Execution

### Prerequisites
- Python 3.12 (`Jeevan-Setu-Final/.venv-rag` virtual environment)
- MySQL Server 8.0+ with database `jeevan_setu`

### Setup & Running
1. **Configure Environment:** Copy `.env.example` to `Jeevan-Setu-Final/.env` and set `DB_PASSWORD`, `SECRET_KEY`, `JWT_SECRET_KEY` (and optional `OPENROUTER_*` / `SMTP_*`).
2. **Install Dependencies:**
   ```powershell
   C:\Major_Project\JSF-Web_Broswer_simulator\Jeevan-Setu-Final\.venv-rag\Scripts\pip.exe install -r JEEVAN_SETU\requirements.txt
   ```
3. **Database Initialization / Migrations:**
   ```powershell
   cd C:\Major_Project\JSF-Web_Broswer_simulator\Jeevan-Setu-Final\JEEVAN_SETU
   ..\.venv-rag\Scripts\python.exe database\migrate.py
   ```
4. **Start Backend + Frontend Server:**
   ```powershell
   cd C:\Major_Project\JSF-Web_Broswer_simulator\Jeevan-Setu-Final\JEEVAN_SETU
   ..\.venv-rag\Scripts\python.exe app.py
   ```
   Open `http://127.0.0.1:5000/Login/Login.html`.
5. **Run Automated Tests:**
   ```powershell
   # Backend Security & Regression Tests (35 tests)
   cd C:\Major_Project\JSF-Web_Broswer_simulator\Jeevan-Setu-Final\JEEVAN_SETU
   ..\.venv-rag\Scripts\python.exe -m pytest tests/ -v

   # Telemetry Simulator Tests (54 tests — run in separate process)
   cd C:\Major_Project\JSF-Web_Broswer_simulator\Jeevan-Setu-Final\telemetry_simulator
   ..\.venv-rag\Scripts\python.exe -m pytest tests/ -v
   ```

---

## 14. Integrations & Dependencies

- **OpenRouter API:** Provides LLM and multimodal vision inference (`chatbot/services/openrouter_service.py`) with primary/secondary key failover.
- **ChromaDB + SentenceTransformers (`all-MiniLM-L6-v2` / local embeddings):** Powers semantic retrieval over `knowledge_base/` clinical documents (`rag_documents`, `rag_document_chunks`).
- **RapidOCR (`rapidocr-onnxruntime`) + Pillow:** Extracts text from uploaded clinical/knowledge images locally.
- **MySQL CLI (`mysqldump` / `mysql`):** Invoked by `backup_service.py` using `MYSQL_PWD` environment variable (never CLI password flags).
- **ReportLab & Matplotlib:** Server-side multi-patient PDF report generation.

---

## 15. Security, Error Handling & Data Management

- **HTTP Security Headers (`utils/security.py`):** Sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `X-XSS-Protection: 1; mode=block`, `Strict-Transport-Security`, `Referrer-Policy`, `Permissions-Policy`, strict CORS origin allowlist (never `*` with credentials), and CSP (blocks `unsafe-eval`, enforces `connect-src 'self'`, `object-src 'none'`, `base-uri 'self'`, `frame-ancestors 'self'`).
- **Rate Limiting:** Thread-safe sliding-window `RateLimiter(max_keys=10000)` honoring `TRUSTED_PROXIES` for `X-Forwarded-For`, with per-IP and per-`(IP, identifier)` login/reset buckets (`429` + `Retry-After`).
- **Path & Input Safety:** `validate_safe_path`, `backup_service._safe_backup_path`, `image_loader.validate_safe_image_path`, `sanitize_dict`, `sanitize_input_string`, and `sanitize_untrusted_text` (RAG prompt-injection neutralization).
- **Repository Hygiene:** `.gitignore` excludes `.env`, `*.pem`, `*.key`, `database/backups/`, `secure_storage/`, `vector_storage/`, and `logs/` while preserving `schema.sql`, `migrations/*.sql`, `schema.db`, and `.env.example`.

---

## 16. Current Project State & Known Limitations

### Implemented & Verified
- Core clinical monitoring, 4-parameter EWS, explainable step-down/step-up decisions, atomic bed transfers, emergency/prolonged-transfer alerts, medication orders & MAR, nursing notes, ReportLab PDFs, QR attendant access & assistance requests, Dr. Setu AI RAG + multimodal image Q&A, MySQL backup/restore, Telemetry Simulator (CLI + Web GUI), Dev Quick Fill (dev-only), and Dark/Light Theme toggle (`89/89` automated tests passing across `JEEVAN_SETU/tests/` + `telemetry_simulator/tests/`).

### Known Bugs, Gaps & Limitations (Discovered in Phase 5 Audit)
1. **High — Nurse Report IDOR (`routes/report_routes.py`):** `@permission_required('view_reports')` permits nurses, but patient-assignment checks in `report_routes.py` only enforce `assigned_doctor` for `role == 'doctor'` and omit `assigned_nurse` for `role == 'nurse'`.
2. **High — Null-Assignment Alert Dismissal Bypass (`routes/alert_routes.py:133,143`):** `acknowledge_alert` / `dismiss` short-circuits when `assigned_doctor` or `assigned_nurse` is `NULL`, allowing dismissal of unassigned-patient alerts.
3. **Medium — CSP `'unsafe-inline'` & `.innerHTML` Surface:** `Content-Security-Policy` retains `'unsafe-inline'` (`42/44` HTML files have inline `<script>`, `39/44` have inline `on*` handlers, `49` HTML/JS files use `.innerHTML`).
4. **Medium — Single-Process Rate Limiting:** `RateLimiter` is in-memory per process; requires Redis before multi-worker Gunicorn production deployment.
5. **Medium — Local Config & Git History:** Local `.env` sets `ALLOW_EXTERNAL_PATIENT_VISION=true`, and historical `.git` commits prior to Checkpoint 3 still contain old backups/certs/PNGs/`run.md` until rotated/scrubbed by the owner.
6. **Legacy / Incomplete Frontend & Test Artifacts:**
   - `Admin/Admin_resource_utilization/Admin_resource_utilization.html` and 4 legacy Nurse pages (`Nurse_ews_calculator`, `Nurse_reports`, `Nurse_tasks`, `Nurse_transfers`) do not load the unified `admin_navigation.js` / `portal_header.js` / `auto_refresh_manager.js` wrappers.
   - `JEEVAN_SETU/run_all_tests.py` references legacy `test_phase2_database.py`–`test_phase19_security.py` files that are not present in `JEEVAN_SETU/tests/`.
