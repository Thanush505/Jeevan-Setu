"""
services/vitals_ingestion_service.py — Shared Transactional Vitals & EWS Pipeline.

Single authoritative clinical ingestion pipeline used by both:
- HTTP REST endpoint POST /api/v1/vitals/patient/<id>/submit
- Authoritative backend TelemetrySimulatorService

Preserves exact EWS calculation (services/ews_service.py),
clinical decision evaluation (services/decision_service.py),
alert management (modules/alert_engine.py), and transactional persistence.
"""

import json
import logging

from database.db import db
from modules.alert_engine import auto_resolve_patient_critical_alerts, create_emergency_critical_alert
from services.decision_service import (
    evaluate,
    get_alert_type_from_condition,
    get_risk_level_from_condition,
)
from services.ews_service import calculate_ews

logger = logging.getLogger(__name__)


def ingest_patient_vitals(patient, respiratory_rate, heart_rate, systolic_bp, temperature,
                          user_id=None, ip_address=None, source='CLINICAL'):
    """
    Validate ranges, calculate EWS via ews_service, evaluate condition/recommendation
    via decision_service, persist transactionally across vitals, ews_scores,
    recommendations, alerts, and audit_logs, and return the complete result dict.
    """
    parsed = {
        'respiratory_rate': round(float(respiratory_rate), 1),
        'heart_rate': round(float(heart_rate), 1),
        'systolic_bp': round(float(systolic_bp), 1),
        'temperature': round(float(temperature), 1),
    }

    ews_result = calculate_ews(
        respiratory_rate=parsed['respiratory_rate'],
        heart_rate=parsed['heart_rate'],
        systolic_bp=parsed['systolic_bp'],
        temperature=parsed['temperature'],
    )

    total_score = ews_result['total_score']
    decision = evaluate(total_score)
    condition = decision['condition']
    recommendation = decision['recommendation']
    risk_level = get_risk_level_from_condition(condition)

    patient_id = int(patient['patient_id'])
    patient_name = patient.get('name') if isinstance(patient, dict) else None

    with db.transaction() as cursor:
        cursor.execute(
            """INSERT INTO vitals (patient_id, heart_rate, blood_pressure_sys,
               respiratory_rate, temperature, ews_score, recorded_by)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (
                patient_id,
                parsed['heart_rate'],
                parsed['systolic_bp'],
                parsed['respiratory_rate'],
                parsed['temperature'],
                total_score,
                user_id,
            ),
        )
        vital_id = cursor.lastrowid

        cursor.execute(
            """INSERT INTO ews_scores (patient_id, patient_name, vital_id, total_score, risk_level,
               hr_score, bp_score, rr_score, temp_score)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                patient_id,
                patient_name,
                vital_id,
                total_score,
                risk_level,
                ews_result['heart_rate_score'],
                ews_result['systolic_bp_score'],
                ews_result['respiratory_rate_score'],
                ews_result['temperature_score'],
            ),
        )
        ews_id = cursor.lastrowid

        from_ward = patient.get('ward_type', 'ICU') if isinstance(patient, dict) else 'ICU'
        to_ward = 'HDU' if (condition == 'Stable' and from_ward == 'ICU') else from_ward
        rec_text = recommendation if (condition != 'Stable' or from_ward == 'ICU') else f"Continue {from_ward} Care"
        cursor.execute(
            """INSERT INTO recommendations (patient_id, vital_id, ews_id,
               from_ward, to_ward, score, recommendation_text, reason, status)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                patient_id,
                vital_id,
                ews_id,
                from_ward,
                to_ward,
                total_score,
                rec_text,
                f'EWS Total: {total_score} — Condition: {condition}',
                'auto',
            ),
        )

        if condition == 'Critical' or total_score >= 5:
            create_emergency_critical_alert(
                patient_id=patient_id,
                total_score=total_score,
                condition=condition,
                recommendation=recommendation,
                patient_name=patient_name or f'Patient #{patient_id}',
                abnormal_parameters=ews_result.get('abnormal_parameters'),
                cursor=cursor,
            )
        else:
            auto_resolve_patient_critical_alerts(patient_id, cursor=cursor)

            alert_type = get_alert_type_from_condition(condition)
            if alert_type:
                abnormal_names = ', '.join(
                    p['name'] for p in ews_result['abnormal_parameters']
                ) or 'Multiple parameters'
                cursor.execute(
                    """INSERT INTO alerts (patient_id, alert_type, title, message,
                       parameter, value, threshold)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                    (
                        patient_id,
                        alert_type,
                        f'{alert_type.upper()}: EWS Alert — {patient_name or patient_id}',
                        f'EWS Score: {total_score} ({condition}). '
                        f'Abnormal: {abnormal_names}. '
                        f'Recommendation: {recommendation}.',
                        'ews_total',
                        total_score,
                        3,
                    ),
                )

        audit_payload = json.dumps({
            'patient_id': patient_id,
            'ews_score': total_score,
            'condition': condition,
            'recommendation': recommendation,
            'source': source,
        })
        cursor.execute(
            """INSERT INTO audit_logs (user_id, action, entity_type, entity_id,
               new_value, ip_address, description)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (
                user_id,
                'submit_vitals',
                'vitals',
                vital_id,
                audit_payload,
                ip_address,
                f'Vitals submitted for {patient_name or patient_id} '
                f'(EWS: {total_score} — {condition})',
            ),
        )

        cursor.execute("SELECT recorded_at FROM vitals WHERE vital_id = %s", (vital_id,))
        ts_row = cursor.fetchone()
        recorded_at_str = str(ts_row['recorded_at']) if ts_row and ts_row.get('recorded_at') else None

    return {
        'patient_id': patient_id,
        'vital_id': vital_id,
        'ews_id': ews_id,
        'risk_level': risk_level,
        'vitals': {
            'respiratory_rate': parsed['respiratory_rate'],
            'heart_rate': parsed['heart_rate'],
            'systolic_bp': parsed['systolic_bp'],
            'temperature': parsed['temperature'],
        },
        'scores': {
            'respiratory_rate': ews_result['respiratory_rate_score'],
            'heart_rate': ews_result['heart_rate_score'],
            'systolic_bp': ews_result['systolic_bp_score'],
            'temperature': ews_result['temperature_score'],
        },
        'total_score': total_score,
        'condition': condition,
        'recommendation': recommendation,
        'abnormal_parameters': ews_result['abnormal_parameters'],
        'recorded_at': recorded_at_str,
    }
