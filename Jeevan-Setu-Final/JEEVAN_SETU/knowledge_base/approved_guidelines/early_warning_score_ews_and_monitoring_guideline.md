---
document_title: Early Warning Score (EWS) Calculation & Bedside Monitoring Guideline
organization: Jeevan Setu Clinical Quality Board
publication_date: 2026-01-10
version: "2.0"
section: Physiological Scoring & Escalation Intervals
verification_status: institutional_guideline
---

# Early Warning Score (EWS) Calculation & Bedside Monitoring Guideline

## Section 1: Authoritative Parameter Scoring Matrix
Jeevan Setu computes physiological risk using standardized adult Early Warning Score (EWS) parameters persisted in the hospital EHR (`ews_scores` table):

| Physiological Parameter | Score 3 | Score 2 | Score 1 | Score 0 (Normal) | Score 1 | Score 2 | Score 3 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Respiratory Rate (breaths/min) | <= 8 | — | 9–11 | 12–20 | — | 21–24 | >= 25 |
| SpO2 (%) | <= 91 | 92–93 | 94–95 | >= 96 | — | — | — |
| Systolic BP (mmHg) | <= 90 | 91–100 | 101–110 | 111–219 | — | — | >= 220 |
| Heart Rate (bpm) | <= 40 | — | 41–50 | 51–90 | 91–110 | 111–130 | >= 131 |
| Temperature (°C) | <= 35.0 | — | 35.1–36.0 | 36.1–38.0 | 38.1–39.0 | >= 39.1 | — |
| Consciousness (AVPU) | — | — | — | Alert (A) | — | — | V, P, or U |

## Section 2: Aggregate Risk Stratification & Monitoring Frequency
- **Low Risk (EWS 0–2):** Continue routine ward/HDU monitoring every 4 hours; eligible for step-down evaluation if clinically stable and free of organ support.
- **Moderate Risk (EWS 3–4):** Increase bedside vital sign monitoring to at least every 1–2 hours; notify primary nurse and duty physician for targeted re-evaluation (`Re-evaluate`).
- **High Risk (EWS 5–6) or Single Parameter Score = 3:** Urgent bedside clinical review within 30 minutes; continuous telemetry monitoring; retain in ICU (`Keep in ICU`).
- **Critical Risk (EWS >= 7):** Immediate critical care physician assessment, continuous multimodal monitoring, airway/breathing/circulation stabilization, and ICU retention (`Keep in ICU`).

## Section 3: Alert Reconciliation & Timestamp Integrity
1. The persisted EWS associated with the **latest vital observation** is the sole authoritative current score.
2. Historical alerts (for example, an earlier alert triggered at EWS 3 or EWS 8) must always be cited with their original timestamp and explicitly distinguished from the current observation's EWS.
3. Missing vital parameters must be reported explicitly as `"Not recorded"` rather than assumed normal (`0`).
