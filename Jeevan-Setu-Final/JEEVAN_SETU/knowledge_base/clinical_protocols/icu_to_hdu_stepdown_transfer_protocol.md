---
document_title: Jeevan Setu ICU-to-HDU Step-Down & Re-Escalation Protocol
organization: Jeevan Setu Critical Care Governance Committee
publication_date: 2026-01-15
version: "2.1"
section: Transfer Eligibility & Authorization
verification_status: institutional_protocol
---

# Jeevan Setu ICU-to-HDU Step-Down & Re-Escalation Protocol

## Section 1: Purpose and Clinical Governance
This institutional protocol defines physiological stability criteria, Early Warning Score (EWS) risk thresholds, and mandatory clinician sign-off rules for step-down transfer from the Intensive Care Unit (ICU) to the High Dependency Unit (HDU) within Jeevan Setu.

All algorithmic and AI-generated outputs in Jeevan Setu act strictly as clinical decision support. Final transfer authorization requires direct bedside evaluation and formal sign-off by an attending ICU physician.

## Section 2: Quantitative Step-Down Eligibility Criteria
A patient in the ICU may be considered **Fit for HDU Transfer** only when ALL of the following physiological and operational criteria are satisfied:

| Parameter | Step-Down Eligible Range | Re-Evaluate / Borderline | Contraindicated (Keep in ICU) |
| :--- | :--- | :--- | :--- |
| Persisted Total EWS | 0 to 2 (Low Risk) | 3 to 4 (Moderate Risk) | >= 5 or any single parameter score of 3 |
| Respiratory Rate | 12 to 20 breaths/min | 9 to 11 or 21 to 24 breaths/min | <= 8 or >= 25 breaths/min, or invasive mechanical ventilation |
| SpO2 (Oxygen Saturation) | >= 95% on stable low-flow O2 | 92% to 94% on stable O2 | <= 91% or rapidly escalating FiO2 requirement |
| Heart Rate | 51 to 90 bpm | 41 to 50 or 91 to 110 bpm | <= 40 or >= 131 bpm, or unstable arrhythmia |
| Systolic Blood Pressure | 111 to 219 mmHg without vasopressors | 101 to 110 mmHg | <= 90 mmHg, >= 220 mmHg, or active vasopressor infusion |
| Core Temperature | 36.1 to 38.0 °C | 35.1 to 36.0 or 38.1 to 39.0 °C | <= 35.0 °C or >= 39.1 °C |
| Neurological (AVPU) | Alert (A) | Newly mild confusion requiring observation | Voice (V), Pain (P), or Unresponsive (U) |

## Section 3: Mandatory Trend and Data Completeness Checks
1. **Serial Stability Requirement:** At least two consecutive vital sign observations should confirm non-deteriorating trajectory before step-down sign-off. A single isolated low EWS reading following recent instability requires clinical re-evaluation.
2. **Incomplete or Stale Observations:** If latest vital signs are older than 4.0 hours or critical parameters (such as diastolic blood pressure, SpO2, or respiratory rate) are unrecorded, repeat bedside telemetry must be captured prior to transfer authorization.
3. **Authoritative Decision Engine Rule:** Dr. Setu AI must never calculate a competing EWS score or independently approve an ICU-to-HDU transfer.

## Section 4: HDU-to-ICU Re-Escalation Triggers
Immediate ICU re-escalation evaluation is required if an HDU patient develops:
- Persisted EWS >= 7 (Critical Risk) or sustained EWS 5–6 unresponsive to initial bedside intervention.
- Acute hypoxemia (SpO2 <= 91%) requiring high-flow nasal cannula escalation, non-invasive ventilation failure, or endotracheal intubation.
- Hemodynamic instability (Systolic BP <= 90 mmHg, Shock Index > 0.9 with hypoperfusion, or vasopressor initiation).
- Declining consciousness (AVPU transition from Alert to Voice/Pain/Unresponsive).
