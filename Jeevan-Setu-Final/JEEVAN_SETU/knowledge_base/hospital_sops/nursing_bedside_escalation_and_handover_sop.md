---
document_title: Nursing Bedside Escalation, SBAR Handover & RBAC Transfer SOP
organization: Jeevan Setu Nursing & Command Center Operations
publication_date: 2026-02-01
version: "1.4"
section: Clinical Roles, Escalation & Handover Workflow
verification_status: institutional_sop
---

# Nursing Bedside Escalation, SBAR Handover & RBAC Transfer SOP

## Section 1: Role-Based Clinical Responsibilities (RBAC)
1. **Registered Nurses (`nurse`):**
   - Authorized to view assigned patients, record bedside vital signs, administer documented medication orders (MAR), trigger nursing escalation alerts, and prepare SBAR transfer handovers.
   - **Transfer Restriction:** Nurses do **not** have authority to approve or sign off ICU-to-HDU transfer decisions in Jeevan Setu.
2. **Attending / Duty Physicians (`doctor`):**
   - Authorized to evaluate assigned patients, review XAI decision explanations, write medication orders, and formally approve, defer, or reject ICU-to-HDU transfer recommendations through the Doctor Portal workflow.
3. **Command Center (`command_center`) & Administrators (`admin`):**
   - Monitor hospital-wide ICU/HDU bed occupancy, transfer queues, and operational audit logs without overriding bedside clinical diagnoses.

## Section 2: Structured SBAR Handover Protocol for ICU-to-HDU Transfer
Before physical bed transfer of an approved step-down patient, nursing and medical teams must complete SBAR verification:
- **Situation:** Patient name, UHID, current ICU bed, target HDU bed, and primary diagnosis.
- **Background:** Admission indication, key ICU interventions completed, weaning from vasoactive/ventilatory support, and active comorbidities.
- **Assessment:** Latest complete vital signs with exact units and timestamps, persisted EWS score, neurological status (AVPU), active lines/catheters, fluid balance, and pending laboratory/imaging caveats.
- **Recommendation:** Target HDU monitoring frequency, escalation EWS threshold, pending clinician reviews, and physician transfer sign-off confirmation.

## Section 3: Documentation Integrity Rules
- Blood pressure must record both systolic and diastolic values in `mmHg`. If diastolic pressure could not be obtained (e.g., Doppler-only reading), document `"Systolic BP <value> mmHg (Diastolic BP: Not recorded)"`.
- Never infer imaging normality from `"No OCR text detected"`; medical radiographs require dedicated visual/radiological verification.
