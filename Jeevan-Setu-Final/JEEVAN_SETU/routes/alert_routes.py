"""
routes/alert_routes.py - Alert management and Clinical Action routes.
Protected by RBAC: Alert viewing, acknowledgment, persistent dismissal, and clinical tasks for Clinical staff (Doctors, Nurses, Admins).
"""

import time
from flask import Blueprint, request, render_template, jsonify
from models.alert_model import Alert
from models.patient_model import Patient
from models.audit_log_model import AuditLog
from database.db import db
from utils.decorators import permission_required, role_required, get_current_authenticated_user

alert_bp = Blueprint('alert', __name__)


@alert_bp.route('/')
@permission_required('view_alerts')
def alert_panel():
    """View all active alerts."""
    user = get_current_authenticated_user()
    alerts = Alert.get_active(user=user)
    return render_template('Doctor/Doctor_alerts_notifications/Doctor_alerts_notifications.html', alerts=alerts)


@alert_bp.route('/api/all')
@alert_bp.route('/api/feed')
@alert_bp.route('/api/nurse-feed')
@permission_required('view_alerts')
def get_all_alerts():
    """API: Get all alerts (both ACTIVE and DISMISSED) and authoritative SQL summary counts scoped to authenticated user."""
    user = get_current_authenticated_user()
    limit = request.args.get('limit', 500, type=int) or 500
    limit = max(1, min(limit, 1000))
    alerts = Alert.get_all_for_user(user=user, limit=limit)
    summary = Alert.get_summary_counts(user=user)
    return jsonify({
        'success': True,
        'data': alerts,
        'count': len(alerts),
        'total_count': summary['total_count'],
        'active_count': summary['active_count'],
        'dismissed_count': summary['dismissed_count'],
        'summary': summary
    })


@alert_bp.route('/api/active')
@permission_required('view_alerts')
def get_active_alerts():
    """API: Get active (unacknowledged & undismissed) alerts scoped to authenticated user."""
    user = get_current_authenticated_user()
    alerts = Alert.get_active(user=user)
    summary = Alert.get_summary_counts(user=user)
    return jsonify({
        'success': True,
        'data': alerts,
        'count': summary['active_count'],
        'returned_count': len(alerts),
        'summary': summary
    })


@alert_bp.route('/api/acknowledged')
@alert_bp.route('/api/dismissed')
@permission_required('view_alerts')
def get_acknowledged_alerts():
    """API: Get acknowledged/dismissed alerts scoped to authenticated user."""
    user = get_current_authenticated_user()
    limit = request.args.get('limit', 50, type=int)
    alerts = Alert.get_acknowledged(user=user, limit=limit)
    return jsonify({'success': True, 'data': alerts, 'count': len(alerts)})


@alert_bp.route('/api/patient/<int:patient_id>')
@permission_required('view_alerts')
def get_patient_alerts(patient_id):
    """API: Get alerts for a specific patient with IDOR verification."""
    user = get_current_authenticated_user()
    user_role = getattr(user, 'role', '').lower() if user else ''
    user_id = getattr(user, 'id', getattr(user, 'user_id', None)) if user else None

    patient = Patient.get_by_id(patient_id)
    if not patient:
        return jsonify({'success': False, 'error': f'Patient #{patient_id} not found'}), 404

    if user_role == 'doctor' and (not patient.get('assigned_doctor') or int(patient.get('assigned_doctor')) != int(user_id)):
        AuditLog.log(
            'UNAUTHORIZED_PATIENT_ALERT_ACCESS_ATTEMPT',
            user_id=user_id,
            entity_type='Patient',
            entity_id=patient_id,
            description=f"Security Alert: Dr. {getattr(user, 'full_name', 'Unknown')} attempted unauthorized access to alerts for Patient #{patient_id}"
        )
        return jsonify({'success': False, 'error': 'Permission denied: Access forbidden. You are not assigned to this patient.'}), 403

    if user_role == 'nurse':
        from models.patient_nurse_assignment_model import PatientNurseAssignment
        if not PatientNurseAssignment.is_nurse_assigned(patient_id, user_id):
            AuditLog.log(
            'UNAUTHORIZED_PATIENT_ALERT_ACCESS_ATTEMPT',
            user_id=user_id,
            entity_type='Patient',
            entity_id=patient_id,
            description=f"Security Alert: Nurse {getattr(user, 'full_name', 'Unknown')} attempted unauthorized access to alerts for Patient #{patient_id}"
            )
            return jsonify({'success': False, 'error': 'Permission denied: Access forbidden. You are not assigned to this patient.'}), 403

    alerts = Alert.get_by_patient(patient_id)
    return jsonify({'success': True, 'data': alerts})


@alert_bp.route('/acknowledge/<int:alert_id>', methods=['POST', 'PUT'])
@alert_bp.route('/dismiss/<int:alert_id>', methods=['POST', 'PUT'])
@alert_bp.route('/<int:alert_id>/dismiss', methods=['POST', 'PUT'])
@permission_required('acknowledge_alerts')
def acknowledge_alert(alert_id):
    """Acknowledge/Dismiss an alert without deleting it (Doctors, Nurses, and Admins) with IDOR verification."""
    user = get_current_authenticated_user()
    user_id = user.id if user else 1
    user_role = getattr(user, 'role', '').lower() if user else ''

    alert_rows = db.execute_query(
        "SELECT a.*, p.assigned_doctor, p.assigned_nurse, p.name as patient_name, p.patient_code FROM alerts a JOIN patients p ON a.patient_id = p.patient_id WHERE a.alert_id = %s",
        (alert_id,), fetch=True
    )
    if not alert_rows:
        return jsonify({'success': False, 'error': f'Alert #{alert_id} not found'}), 404

    alert = alert_rows[0]
    patient_id = alert.get('patient_id')
    patient_name = alert.get('patient_name', f'Patient #{patient_id}')

    # RBAC / IDOR Authorization Check
    if user_role == 'doctor' and alert.get('assigned_doctor') and int(alert.get('assigned_doctor')) != int(user_id):
        AuditLog.log(
            'UNAUTHORIZED_ALERT_DISMISS_ATTEMPT',
            user_id=user_id,
            entity_type='Alert',
            entity_id=alert_id,
            description=f"Security Alert: Dr. {getattr(user, 'full_name', 'Unknown')} attempted unauthorized dismissal of Alert #{alert_id}"
        )
        return jsonify({'success': False, 'error': 'Permission denied: Access forbidden. You are not assigned to this patient.'}), 403

    if user_role == 'nurse':
        from models.patient_nurse_assignment_model import PatientNurseAssignment
        if not PatientNurseAssignment.is_nurse_assigned(alert.get('patient_id'), user_id):
            AuditLog.log(
            'UNAUTHORIZED_ALERT_DISMISS_ATTEMPT',
            user_id=user_id,
            entity_type='Alert',
            entity_id=alert_id,
            description=f"Security Alert: Nurse {getattr(user, 'full_name', 'Unknown')} attempted unauthorized dismissal of Alert #{alert_id}"
            )
            return jsonify({'success': False, 'error': 'Permission denied: Access forbidden. You are not assigned to this patient.'}), 403

    already_dismissed = (
        str(alert.get('status') or '').upper() == 'DISMISSED'
        and bool(alert.get('is_dismissed'))
        and bool(alert.get('is_acknowledged'))
    )
    user_name = getattr(user, 'full_name', f'User #{user_id}')
    if not already_dismissed:
        # Update database record: status = DISMISSED, is_dismissed = 1, dismissed_by, dismissed_at
        Alert.dismiss(alert_id, user_id)
        AuditLog.log(
            'DISMISS_ALERT',
            user_id=user_id,
            entity_type='Alert',
            entity_id=alert_id,
            description=f'Alert #{alert_id} for {patient_name} dismissed and moved to history by {user_name} ({user_role.title()})'
        )

    summary = Alert.get_summary_counts(user=user)
    return jsonify({
        'success': True,
        'already_dismissed': already_dismissed,
        'message': f'Alert #{alert_id} dismissed successfully and preserved in history.',
        'alert_id': alert_id,
        'status': 'DISMISSED',
        'dismissed_by': user_id,
        'dismissed_by_name': user_name,
        'summary': summary
    })


@alert_bp.route('/acknowledge-all-non-urgent', methods=['POST'])
@alert_bp.route('/dismiss-all-non-urgent', methods=['POST'])
@permission_required('acknowledge_alerts')
def acknowledge_all_non_urgent_alerts():
    """Acknowledge/Dismiss all active non-urgent alerts scoped to authenticated user."""
    user = get_current_authenticated_user()
    user_id = user.id if user else 1
    user_role = getattr(user, 'role', '').lower() if user else ''

    Alert.acknowledge_all_non_urgent(user_id, role=user_role)
    AuditLog.log('BATCH_DISMISS_NON_URGENT_ALERTS', user_id=user_id, entity_type='Alert', description='Assigned non-urgent alerts dismissed to history')
    summary = Alert.get_summary_counts(user=user)
    return jsonify({
        'success': True,
        'message': 'All non-urgent alerts for your assigned patients have been acknowledged.',
        'summary': summary
    })


@alert_bp.route('/api/count')
@permission_required('view_alerts')
def alert_count():
    """API: Get count of active (undismissed) alerts by type scoped to authenticated user."""
    user = get_current_authenticated_user()
    counts = Alert.get_count_by_type(user=user)
    summary = Alert.get_summary_counts(user=user)
    total_active = summary['active_count']
    return jsonify({
        'success': True,
        'data': counts,
        'total_active': total_active,
        'count': total_active,
        'summary': summary
    })


# =============================================================
# Global Alert & Transfer Feed for Doctor and Nurse Portals
# =============================================================
@alert_bp.route('/global-feed', methods=['GET'])
@alert_bp.route('/api/global-feed', methods=['GET'])
def get_global_alert_feed():
    """
    Universal real-time / polling feed for Doctor & Nurse global alert layers.
    Returns:
        1. Active CRITICAL Emergency Alerts (Doctor & Nurse scoped, undismissed only)
        2. Prolonged Ready-to-Transfer Alerts (Doctor actionable, Nurse view-only)
        3. Overall unread notification metrics
    """
    from modules.alert_engine import (
        check_and_generate_prolonged_transfer_alerts,
        get_active_transfer_alerts_for_user
    )
    from models.notification_model import Notification
    from datetime import datetime

    user = get_current_authenticated_user()
    if not user or not getattr(user, 'is_active', True):
        return jsonify({'success': False, 'error': 'Authentication required'}), 401

    role = getattr(user, 'role', '').lower()
    user_id = getattr(user, 'id', getattr(user, 'user_id', None))

    # Attendants are strictly excluded from hospital-wide emergency & transfer alerts
    if role == 'attendant':
        return jsonify({
            'success': True,
            'role': 'attendant',
            'user_id': user_id,
            'emergency_alerts': [],
            'transfer_alerts': [],
            'unread_count': 0,
            'server_time': datetime.now().isoformat()
        }), 200

    # 1. Trigger detection of prolonged ready-to-transfer states (throttled to avoid redundant queries during rapid 5s polling)
    now_ts = time.time()
    if not hasattr(get_global_alert_feed, '_last_check') or (now_ts - getattr(get_global_alert_feed, '_last_check', 0) > 30):
        try:
            check_and_generate_prolonged_transfer_alerts()
            get_global_alert_feed._last_check = now_ts
        except Exception as e:
            print(f"[GLOBAL FEED] Warning checking prolonged transfer: {e}")

    # 2. Get active CRITICAL emergency alerts scoped to user/patients (strictly undismissed)
    emergency_alerts = Alert.get_active_emergency_for_user(user, limit=20)

    # 3. Get active Ready-to-Transfer alerts & recommendations
    transfer_alerts = get_active_transfer_alerts_for_user(user, limit=20)

    # 4. Get unread notifications count and unread approved transfer notifications
    unread_notifs = Notification.get_unread_count(user_id, role=role) if user_id else len(emergency_alerts)
    
    approved_transfers = []
    if user_id and role == 'nurse':
        try:
            approved_transfers = db.execute_query(
                """SELECT n.notification_id, n.patient_id, n.title, n.message, n.created_at,
                          p.name AS patient_name, p.patient_code, p.bed_number, p.ward_type, p.diagnosis
                   FROM notifications n
                   JOIN patients p ON n.patient_id = p.patient_id
                   WHERE n.user_id = %s 
                     AND (n.patient_id IS NULL OR p.assigned_nurse = %s)
                     AND n.type = 'transfer' 
                     AND n.is_read = 0
                   ORDER BY n.created_at DESC
                   LIMIT 5""",
                (user_id, user_id), fetch=True
            ) or []
        except Exception as e:
            print(f"[GLOBAL FEED] Warning fetching approved transfers: {e}")

    return jsonify({
        'success': True,
        'user_id': user_id,
        'username': getattr(user, 'username', ''),
        'full_name': getattr(user, 'full_name', ''),
        'role': role,
        'can_approve_transfers': role in ('doctor', 'admin'),
        'unread_count': unread_notifs,
        'emergency_alerts_count': len(emergency_alerts),
        'transfer_alerts_count': len(transfer_alerts),
        'approved_transfers_count': len(approved_transfers),
        'emergency_alerts': emergency_alerts,
        'transfer_alerts': transfer_alerts,
        'approved_transfers': approved_transfers,
        'server_time': datetime.now().isoformat()
    }), 200


@alert_bp.route('/emergency/acknowledge/<int:alert_id>', methods=['POST', 'PUT'])
@alert_bp.route('/emergency/dismiss/<int:alert_id>', methods=['POST', 'PUT'])
@permission_required('acknowledge_alerts')
def acknowledge_emergency_alert(alert_id):
    """Acknowledge/Dismiss a critical emergency alert with IDOR verification."""
    user = get_current_authenticated_user()
    user_id = user.id if user else 1
    user_role = getattr(user, 'role', '').lower() if user else ''

    alert_rows = db.execute_query(
        "SELECT a.*, p.assigned_doctor, p.assigned_nurse, p.name as patient_name FROM alerts a JOIN patients p ON a.patient_id = p.patient_id WHERE a.alert_id = %s",
        (alert_id,), fetch=True
    )
    if not alert_rows:
        return jsonify({'success': False, 'error': f'Alert #{alert_id} not found'}), 404

    alert = alert_rows[0]
    patient_name = alert.get('patient_name', f"Patient #{alert.get('patient_id')}")

    if user_role == 'doctor' and alert.get('assigned_doctor') and int(alert.get('assigned_doctor')) != int(user_id):
        AuditLog.log(
            'UNAUTHORIZED_EMERGENCY_ALERT_ACK_ATTEMPT',
            user_id=user_id,
            entity_type='Alert',
            entity_id=alert_id,
            description=f"Security Alert: Dr. {getattr(user, 'full_name', 'Unknown')} attempted unauthorized acknowledgment of Emergency Alert #{alert_id}"
        )
        return jsonify({'success': False, 'error': 'Permission denied: Access forbidden. You are not assigned to this patient.'}), 403

    if user_role == 'nurse':
        from models.patient_nurse_assignment_model import PatientNurseAssignment
        if not PatientNurseAssignment.is_nurse_assigned(alert.get('patient_id'), user_id):
            AuditLog.log(
            'UNAUTHORIZED_EMERGENCY_ALERT_ACK_ATTEMPT',
            user_id=user_id,
            entity_type='Alert',
            entity_id=alert_id,
            description=f"Security Alert: Nurse {getattr(user, 'full_name', 'Unknown')} attempted unauthorized acknowledgment of Emergency Alert #{alert_id}"
            )
            return jsonify({'success': False, 'error': 'Permission denied: Access forbidden. You are not assigned to this patient.'}), 403

    Alert.dismiss(alert_id, user_id)
    user_name = getattr(user, 'full_name', f'User #{user_id}')
    AuditLog.log(
        'ACKNOWLEDGE_EMERGENCY_ALERT',
        user_id=user_id,
        entity_type='Alert',
        entity_id=alert_id,
        description=f"CRITICAL Emergency Alert #{alert_id} for {patient_name} dismissed and archived by {user_name} ({user_role.title()})"
    )
    summary = Alert.get_summary_counts(user=user)
    return jsonify({
        'success': True,
        'message': f'Emergency alert #{alert_id} dismissed successfully.',
        'alert_id': alert_id,
        'status': 'DISMISSED',
        'dismissed_by': user_id,
        'dismissed_by_name': user_name,
        'summary': summary
    }), 200


@alert_bp.route('/transfer/dismiss', methods=['POST', 'PUT'])
@permission_required('view_alerts')
def dismiss_transfer_alert():
    """
    Persistently dismiss a Ready-to-Transfer popup for the current user WITHOUT approving or altering
    the underlying transfer request or recommendation status.
    """
    user = get_current_authenticated_user()
    if not user or not getattr(user, 'is_active', True):
        return jsonify({'success': False, 'error': 'Authentication required'}), 401

    user_id = getattr(user, 'id', getattr(user, 'user_id', None))
    user_role = (getattr(user, 'role', '') or '').lower()
    if user_role == 'attendant':
        return jsonify({'success': False, 'error': 'Access forbidden'}), 403

    data = request.get_json(silent=True) or {}
    patient_id = data.get('patient_id')
    rec_id = data.get('recommendation_id')
    transfer_id = data.get('transfer_id')
    event_key = (data.get('event_key') or '').strip()

    if not patient_id and rec_id:
        rec_row = db.execute_query("SELECT patient_id FROM recommendations WHERE recommendation_id = %s", (rec_id,), fetch='one')
        if rec_row:
            patient_id = rec_row.get('patient_id')
    if not patient_id and transfer_id:
        tf_row = db.execute_query("SELECT patient_id FROM transfers WHERE transfer_id = %s", (transfer_id,), fetch='one')
        if tf_row:
            patient_id = tf_row.get('patient_id')

    if not patient_id:
        return jsonify({'success': False, 'error': 'patient_id, recommendation_id, or transfer_id is required'}), 400

    try:
        patient_id = int(patient_id)
    except (TypeError, ValueError):
        return jsonify({'success': False, 'error': 'Invalid patient_id'}), 400

    patient = Patient.get_by_id(patient_id)
    if not patient:
        return jsonify({'success': False, 'error': f'Patient #{patient_id} not found'}), 404

    if user_role == 'doctor' and patient.get('assigned_doctor') and int(patient.get('assigned_doctor')) != int(user_id):
        return jsonify({'success': False, 'error': 'Permission denied: You are not assigned to this patient.'}), 403
    if user_role == 'nurse':
        from models.patient_nurse_assignment_model import PatientNurseAssignment
        if not PatientNurseAssignment.is_nurse_assigned(patient.get('patient_id'), user_id):
            return jsonify({'success': False, 'error': 'Permission denied: You are not assigned to this patient.'}), 403

    marker_parts = [f"patient:{patient_id}"]
    if transfer_id:
        marker_parts.append(f"transfer:{transfer_id}")
    if rec_id:
        marker_parts.append(f"rec:{rec_id}")
    if event_key:
        marker_parts.append(f"event:{event_key}")
    marker_msg = "|".join(marker_parts)

    # Mark matching unread transfer-ready notifications for this user read (preserving transfer/rec pending status)
    if user_id:
        db.execute_query(
            """UPDATE notifications
               SET is_read = 1, read_at = NOW()
               WHERE user_id = %s AND patient_id = %s AND type = 'transfer'
                 AND title NOT LIKE '%%TRANSFER APPROVED%%' AND is_read = 0""",
            (user_id, patient_id)
        )
        db.execute_query(
            """INSERT INTO notifications (user_id, patient_id, type, title, message, is_read, read_at, created_at)
               VALUES (%s, %s, 'transfer', '[TRANSFER DISMISSED]', %s, 1, NOW(), NOW())""",
            (user_id, patient_id, marker_msg)
        )

    AuditLog.log(
        'DISMISS_TRANSFER_POPUP',
        user_id=user_id,
        entity_type='patient',
        entity_id=patient_id,
        new_value={'recommendation_id': rec_id, 'transfer_id': transfer_id, 'event_key': event_key},
        description=f"Ready-to-Transfer notification dismissed by {getattr(user, 'full_name', user_id)} ({user_role}) for patient #{patient_id} without altering transfer status."
    )

    return jsonify({
        'success': True,
        'message': 'Ready-to-Transfer notification dismissed.',
        'patient_id': patient_id,
        'event_key': event_key or marker_msg
    }), 200


@alert_bp.route('/api/today-tasks')
@permission_required('view_alerts')
def get_today_tasks():
    """API: Get active clinical tasks for admitted patients scoped to authenticated user."""
    try:
        user = get_current_authenticated_user()
        user_role = getattr(user, 'role', '').lower() if user else ''
        user_id = getattr(user, 'id', getattr(user, 'user_id', None)) if user else None

        patients = Patient.get_all(status='admitted')
        if user_role == 'nurse' and user_id:
            from models.patient_nurse_assignment_model import PatientNurseAssignment
            assigned_pids = PatientNurseAssignment.get_assigned_patient_ids(user_id)
            patients = [p for p in patients if p.get('assigned_nurse') == user_id or int(p.get('patient_id')) in assigned_pids]
        elif user_role == 'doctor' and user_id:
            patients = [p for p in patients if p.get('assigned_doctor') == user_id]

        tasks = []
        task_id = 1

        for p in patients:
            p_id = p['patient_id']
            p_name = p['name']
            p_bed = (p.get('ward_type') or 'ICU') + '-' + (p.get('bed_number') or '01')
            p_code = p.get('patient_code') or f'P{p_id:03d}'
            ews = p.get('ews_score', 0)

            # 1. Routine / Priority Vitals Task
            v_priority = 'high' if ews >= 5 else 'medium' if ews >= 3 else 'low'
            tasks.append({
                'task_id': task_id,
                'patient_id': p_id,
                'patient_name': p_name,
                'bed_number': p_bed,
                'patient_code': p_code,
                'title': f'Vitals Check (EWS: {ews})',
                'category': 'Vitals Monitoring',
                'priority': v_priority,
                'due_time': 'Hourly' if ews >= 5 else 'Every 4 Hours',
                'action_type': 'vitals',
                'status': 'pending'
            })
            task_id += 1

            # 2. Fluid Balance / I/O Task
            tasks.append({
                'task_id': task_id,
                'patient_id': p_id,
                'patient_name': p_name,
                'bed_number': p_bed,
                'patient_code': p_code,
                'title': 'Record Fluid Intake & Output (I/O)',
                'category': 'Fluid Balance',
                'priority': 'high' if ews >= 5 else 'medium',
                'due_time': 'Every 2 Hours',
                'action_type': 'io',
                'status': 'pending'
            })
            task_id += 1

        # 3. Real Medication Orders Schedule (never fabricated templates)
        if user_role == 'nurse' and user:
            try:
                from services.medication_service import MedicationService
                schedule, sched_err = MedicationService.get_nurse_schedule(user)
                if not sched_err and schedule:
                    for item in schedule:
                        if item.get('due_state') in ('overdue', 'due', 'prn_available'):
                            tasks.append({
                                'task_id': task_id,
                                'order_id': item['order_id'],
                                'patient_id': item['patient_id'],
                                'patient_name': item.get('patient_name'),
                                'bed_number': f"{item.get('ward_type') or 'ICU'}-{item.get('bed_number') or '01'}",
                                'patient_code': item.get('patient_code') or f"P{item['patient_id']:03d}",
                                'title': f"Administer {item['medication_name']} ({item['dose']})",
                                'category': 'Medication Administration',
                                'priority': 'high' if item.get('due_state') == 'overdue' else 'medium',
                                'due_time': item.get('scheduled_time') or 'PRN',
                                'action_type': 'medication',
                                'medication_name': item['medication_name'],
                                'route': item['route'],
                                'status': item.get('due_state', 'due')
                            })
                            task_id += 1
            except Exception:
                pass

        return jsonify({'success': True, 'data': tasks, 'count': len(tasks)})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@alert_bp.route('/api/medication/administer', methods=['POST'])
@role_required('nurse')
def record_medication_admin():
    """Legacy endpoint hardened: requires valid authorized order_id and routes through MedicationService MAR."""
    user = get_current_authenticated_user()
    data = request.get_json(silent=True) or {}
    if not data.get('order_id'):
        return jsonify({
            'success': False,
            'error': 'An authorized medication order_id is required to record MAR administration.'
        }), 400

    from services.medication_service import MedicationService
    payload = dict(data)
    if 'actual_dose' not in payload and payload.get('dosage'):
        payload['actual_dose'] = payload.get('dosage')
    mar, err = MedicationService.record_mar(payload, user, forced_status='administered')
    if err:
        return jsonify(err[0]), err[1]

    return jsonify({
        'success': True,
        'message': f"Medication {mar.get('medication_name')} recorded as administered successfully.",
        'data': mar
    }), 201


@alert_bp.route('/api/io/record', methods=['POST'])
@permission_required('record_vitals')
def record_fluid_io():
    """Record fluid intake and output for a patient."""
    user = get_current_authenticated_user()
    user_id = user.id if user else 1
    data = request.get_json() or {}

    patient_id = data.get('patient_id')
    oral_intake = float(data.get('oral_intake', 0) or 0)
    iv_intake = float(data.get('iv_intake', 0) or 0)
    tube_intake = float(data.get('tube_intake', 0) or 0)
    
    urine_output = float(data.get('urine_output', 0) or 0)
    drain_output = float(data.get('drain_output', 0) or 0)
    vomitus_output = float(data.get('vomitus_output', 0) or 0)

    notes = data.get('notes', '')

    if not patient_id:
        return jsonify({'success': False, 'error': 'Patient ID is required.'}), 400

    patient = Patient.get_by_id(patient_id)
    if not patient:
        return jsonify({'success': False, 'error': f'Patient #{patient_id} not found.'}), 404

    total_intake = oral_intake + iv_intake + tube_intake
    total_output = urine_output + drain_output + vomitus_output
    net_balance = total_intake - total_output

    # Update patient vitals urine output if recorded
    if urine_output > 0:
        try:
            db.execute_query(
                "UPDATE vitals SET urine_output = %s WHERE patient_id = %s ORDER BY recorded_at DESC, vital_id DESC LIMIT 1",
                (urine_output, patient_id)
            )
        except Exception:
            pass

    net_balance_int = int(round(net_balance))
    net_str = f"+{net_balance_int}" if net_balance_int > 0 else str(net_balance_int)

    AuditLog.log(
        'RECORD_FLUID_IO', user_id=user_id, entity_type='Patient', entity_id=patient_id,
        description=f'Fluid I/O logged for {patient["name"]}: Total Intake {total_intake} mL, Total Output {total_output} mL, Net Balance {net_str} mL.'
    )

    return jsonify({
        'success': True,
        'message': f'Fluid I/O record saved. Net balance: {net_str} mL.',
        'data': {
            'patient_id': patient_id,
            'patient_name': patient['name'],
            'total_intake': total_intake,
            'total_output': total_output,
            'net_balance': net_balance_int,
            'recorded_by': getattr(user, 'full_name', 'Sr. Nurse Priya') if user else 'Sr. Nurse Priya'
        }
    })
