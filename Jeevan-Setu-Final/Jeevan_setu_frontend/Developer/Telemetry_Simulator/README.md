# 🏥 ICU Telemetry Simulator — Jeevan Setu (जीवन सेतु)

> **Simulated Multi-Parameter Patient Monitoring & System Load Testing Engine**

---

## 📌 1. Purpose & Overview

The **ICU Telemetry Simulator** is an integrated developer and demonstration tool built natively into the Jeevan Setu platform. It acts as a simulated medical bedside monitor transmitting 4-parameter physiological telemetry to the existing backend for real-time Early Warning Score (EWS) computation, clinical recommendation generation, and emergency alerting.

> **DISCLAIMER:**  
> *"This module simulates ICU telemetry for development and demonstration purposes. It is not connected to a real medical device and must not be used for clinical care."*

---

## 🌐 2. Direct Application URL

The simulator is accessible directly in any browser without requiring clinician login:
```
http://127.0.0.1:5000/Developer/Telemetry_Simulator/Telemetry_Simulator.html
```
Or across local network / Wi-Fi via your host IP:
```
http://<YOUR_LOCAL_IP>:5000/Developer/Telemetry_Simulator/Telemetry_Simulator.html
```

---

## 🔒 3. Authorization & Simulator Sandbox Scoping

- **Direct Developer Testing Mode**: `/Developer/Telemetry_Simulator/Telemetry_Simulator.html` and its dedicated `/api/v1/developer/telemetry-simulator/*` endpoints allow unauthenticated local developer testing as well as authenticated staff (`admin`, `doctor`, `nurse`).
- **Attendant Isolation**: Attendant QR/session tokens are explicitly blocked (`HTTP 403 Forbidden`) from all simulator endpoints (`_guard_simulator_caller` in `routes/developer_routes.py`).
- **Strict Separation from Clinical APIs**: No-login access is strictly scoped to simulator diagnostics and state endpoints; general patient, alert, transfer, and report APIs continue to require valid authentication and RBAC.

---

## 🩺 4. Simulated Vital Parameters

The simulator generates **ONLY** the 4 core clinical parameters of Jeevan Setu:
1. **Heart Rate (HR)** — *bpm* (Clinical range: 20–300)
2. **Respiratory Rate (RR)** — */min* (Clinical range: 4–80)
3. **Systolic Blood Pressure (SBP)** — *mmHg* (Clinical range: 40–300)
4. **Body Temperature (Temp)** — *°C* (Clinical range: 25.0–45.0)

---

## ⚖️ 5. Architectural Separation: What the Simulator DOES NOT Calculate

| Responsibility | Handled By |
|---|---|
| Vital Generation & Scenario Progression | **Telemetry Simulator + `services/simulator_service.py`** |
| Parameter Sanitization & Range Validation | **Existing Backend API** (`routes/vitals_routes.py` / `services/vitals_ingestion_service.py`) |
| Early Warning Score (EWS) Scoring | **Existing EWS Scoring Engine** (`modules/scoring_engine.py`) |
| Transfer Recommendations (ICU ↔ HDU) | **Existing Decision Engine** (`modules/decision_engine.py`) |
| Emergency Critical Alerts | **Existing Alert Engine** (`modules/alert_engine.py`) |
| Transactional Persistence | **Existing MySQL Database** (`vitals`, `ews_scores`, `recommendations`, `simulator_patient_states`) |
| Clinical Transfer Approval | **Attending Doctor Only** (Never approved by simulator) |

The simulator **NEVER** computes EWS locally, never determines clinical risk levels client-side, and never approves patient transfers.

---

## 🔄 6. Simulation Scenarios & Dual `From → To` Transitions

1. **`STABLE`**: Normal adult resting vitals with subtle physiological drift (HR: 70–80 bpm, RR: 14–18 /min, SBP: 116–124 mmHg, Temp: 36.6–37.0 °C).
2. **`MODERATE`**: Elevated physiological stress pushing EWS into moderate risk (`3–4`, *Re-evaluate*).
3. **`CRITICAL`**: Rapid/progressive escalation into critical decompensation (`EWS >= 5`/`>= 7`), triggering Critical Universal Alerts.
4. **`RECOVERY`**: Gradual stabilization from abnormal vitals back toward normal resting targets.
5. **`MANUAL`**: Allows entering exact custom measurements with client and server-side clinical range validation.

Every row in the **11-column Patient Monitoring Matrix** includes independent selectable **`From:`** and **`To:`** scenario dropdowns plus **`Apply`**, smoothly interpolating patient vitals step-by-step on the backend (`simulator_service.py`) with DB persistence across page reloads.

---

## 🚀 7. Operating Instructions

### A. Patient Selection & Assigned Doctor Visibility
1. Open `http://127.0.0.1:5000/Developer/Telemetry_Simulator/Telemetry_Simulator.html`.
2. Switch between **Single** and **Multiple** selection modes, search by name/UHID/bed, or use **`Select All`** / **`Clear`**.
3. Each patient card displays the patient's UHID, ward/bed, live EWS badge, and **assigned doctor** (`Unassigned` if none).

### B. Matrix Controls (`Start`, `Stop`, `Send`, `Start All`, `Stop All`)
1. In the **Patient Monitoring Matrix**, configure any row's **`From` → `To`** dropdowns and click **`Apply`** to set its transition trajectory.
2. Click **`Start`** on an individual row, or **`Start All`** to launch continuous backend-driven telemetry ticks across selected patients concurrently.
3. Click **`Send`** on any row for an immediate single tick, **`Stop`** to pause a row, or **`Stop All`** to halt all active loops cleanly.

---

## 🔍 8. System Verification & Diagnostics

- **`Verify Selected DB Data` (Read-Back Verification)**:
  Queries `GET /api/v1/developer/telemetry-simulator/patients/<id>/readback` and confirms the persisted database record matches transmitted telemetry.
- **`Verify Selected EWS` (Relationship Integrity)**:
  Queries `GET /api/v1/developer/telemetry-simulator/patients/<id>/ews-verify` and confirms `vitals.vital_id == ews.vital_id` and `ews.patient_id == patient_id`.
- **`Database Health Diagnostic`**:
  Measures round-trip MySQL query ping latency in milliseconds via `GET /api/v1/developer/telemetry-simulator/health` without exposing database credentials.
- **`Export Test Results`**:
  Downloads a complete session audit report in JSON containing latency statistics, success rates, and verification outcomes.

---

## 🛡️ 9. Concurrency & Safety Protections

- **Non-Overlapping Scheduling**: Each patient loop triggers its next request strictly *after* the preceding HTTP response resolves, preventing connection storms.
- **Zero Cross-Contamination**: Each patient maintains isolated scenario state, last readings, and metrics.
- **Auto-Backoff & Pause**: Repeated network errors (3 consecutive failures) pause simulation automatically with a notification.
- **Patient Change Safeguard**: Changing patient stops active transmission to prevent accidental data contamination.
- **Page Unload Cleanup**: All timers are cleanly terminated on `beforeunload` or logout.
