"""
routes/notification_routes.py — Phase 14 Notifications & Alerts REST APIs.
Endpoints:
    GET  /notifications & /api/v1/notifications         (List user notifications, counts)
    PUT  /notifications/{id}/read & POST ...            (Mark single notification as read)
    PUT  /notifications/read-all & POST ...             (Mark all notifications as read)
    POST /notifications/trigger & /api/v1/...           (Trigger backend event notification)
"""

from flask import Blueprint, request, jsonify
from models.notification_model import Notification
from models.patient_model import Patient
from models.audit_log_model import AuditLog
from services.notification_service import NotificationService
from utils.decorators import (
    permission_required,
    get_current_authenticated_user,
    authorize_patient_access,
    is_admin_user,
)
from utils.security import get_client_ip

notification_bp = Blueprint('notification', __name__)


# ─────────────────────────────────────────────────────────────
# 1. GET /notifications & /api/v1/notifications
# ─────────────────────────────────────────────────────────────
@notification_bp.route('/', methods=['GET'])
@notification_bp.route('', methods=['GET'])
def list_user_notifications():
    """
    Fetch notifications for current authenticated user.
    Query params:
        - unread_only (bool): If true, filters only unread notifications.
        - type (str): Filter by type/event (CRITICAL_VITAL, TRANSFER_READY, ESCALATION, SYSTEM).
        - limit (int): Max records (default: 50).
    """
    user = get_current_authenticated_user()
    if not user or not user.is_authenticated:
        return jsonify({'success': False, 'error': 'Authentication required'}), 401

    unread_only_param = request.args.get('unread_only', '').lower() in ('true', '1', 'yes')
    notif_type = request.args.get('type')
    limit = request.args.get('limit', 50, type=int)

    user_role = getattr(user, 'role', '').lower()
    notifications = Notification.get_by_user(
        user_id=user.id,
        unread_only=unread_only_param,
        notif_type=notif_type,
        limit=limit,
        role=user_role
    )
    unread_count = Notification.get_unread_count(user.id, role=user_role)

    return jsonify({
        'success': True,
        'user_id': user.id,
        'unread_count': unread_count,
        'count': len(notifications),
        'data': notifications
    }), 200


@notification_bp.route('/unread-count', methods=['GET'])
def get_user_unread_count():
    """Fetch only unread notification count for current user."""
    user = get_current_authenticated_user()
    if not user or not user.is_authenticated:
        return jsonify({'success': True, 'unread_count': 0, 'count': 0}), 200

    user_role = getattr(user, 'role', '').lower()
    unread_count = Notification.get_unread_count(user.id, role=user_role)
    return jsonify({
        'success': True,
        'user_id': user.id,
        'unread_count': unread_count,
        'count': unread_count
    }), 200


# ─────────────────────────────────────────────────────────────
# 2. PUT /notifications/{id}/read & POST /notifications/{id}/read
# ─────────────────────────────────────────────────────────────
@notification_bp.route('/<int:notification_id>/read', methods=['PUT', 'POST'])
@notification_bp.route('/<int:notification_id>/dismiss', methods=['PUT', 'POST'])
def mark_notification_read(notification_id):
    """Mark a single notification as read for current user."""
    user = get_current_authenticated_user()
    if not user or not user.is_authenticated:
        return jsonify({'success': False, 'error': 'Authentication required'}), 401

    Notification.mark_as_read(notification_id=notification_id, user_id=user.id)
    unread_count = Notification.get_unread_count(user.id)

    return jsonify({
        'success': True,
        'message': f'Notification #{notification_id} marked as read',
        'notification_id': notification_id,
        'unread_count': unread_count
    }), 200


# ─────────────────────────────────────────────────────────────
# 3. PUT /notifications/read-all & POST /notifications/read-all
# ─────────────────────────────────────────────────────────────
@notification_bp.route('/read-all', methods=['PUT', 'POST'])
def mark_all_notifications_read():
    """Mark all unread notifications as read for current user."""
    user = get_current_authenticated_user()
    if not user or not user.is_authenticated:
        return jsonify({'success': False, 'error': 'Authentication required'}), 401

    Notification.mark_all_as_read(user_id=user.id)

    return jsonify({
        'success': True,
        'message': 'All notifications marked as read',
        'unread_count': 0
    }), 200


# ─────────────────────────────────────────────────────────────
# 4. POST /notifications/trigger — Event-driven trigger
# ─────────────────────────────────────────────────────────────
@notification_bp.route('/trigger', methods=['POST'])
def trigger_notification_event():
    """
    Trigger notification event dispatch with strict role & patient authorization (JS-SEC-020):
    - SYSTEM broadcasts: Admin only.
    - Patient-linked alerts (CRITICAL_VITAL, TRANSFER_READY, ESCALATION):
      requires explicit integer patient_id + authorize_patient_access(patient, user);
      TRANSFER_READY and ESCALATION require Admin or assigned Doctor.
    - All triggers are audit-logged with actor ID and client IP.
    """
    user = get_current_authenticated_user()
    if not user or not getattr(user, 'is_authenticated', False):
        return jsonify({'success': False, 'error': 'Authentication required'}), 401
    if not getattr(user, 'is_active', True):
        return jsonify({'success': False, 'error': 'Account has been deactivated'}), 403

    data = request.get_json(silent=True) or {}
    event_type = str(data.get('event_type') or data.get('type') or '').strip().upper()
    if event_type not in ('CRITICAL_VITAL', 'TRANSFER_READY', 'ESCALATION', 'SYSTEM'):
        return jsonify({
            'success': False,
            'error': 'Invalid event_type. Allowed: CRITICAL_VITAL, TRANSFER_READY, ESCALATION, SYSTEM.'
        }), 400

    severity = str(data.get('severity') or 'INFO').strip().upper()
    if severity not in ('CRITICAL', 'WARNING', 'INFO', 'TRANSFER', 'HIGH'):
        return jsonify({
            'success': False,
            'error': 'Invalid severity. Allowed: CRITICAL, WARNING, INFO, TRANSFER, HIGH.'
        }), 400

    user_role = str(getattr(user, 'role', '') or '').strip().lower()

    if event_type == 'SYSTEM':
        if not is_admin_user(user):
            return jsonify({
                'success': False,
                'error': 'Forbidden: Administrator role is required to trigger SYSTEM broadcasts.'
            }), 403
        res = NotificationService.trigger_system_event(
            title=str(data.get('title') or 'System Notification')[:150],
            message=str(data.get('message') or 'System operational event triggered')[:500],
            severity=severity,
            target_role=data.get('target_role')
        )
        AuditLog.log(
            action='NOTIFICATION_TRIGGERED',
            user_id=user.id,
            entity_type='notification',
            new_value={'event_type': 'SYSTEM', 'severity': severity, 'target_role': data.get('target_role')},
            ip_address=get_client_ip(request),
            description=f"Admin {user.username} triggered SYSTEM notification broadcast"
        )
        return jsonify({
            'success': True,
            'message': f"Notification event '{event_type}' dispatched successfully",
            'data': res
        }), 201

    raw_pid = data.get('patient_id')
    if raw_pid is None or str(raw_pid).strip() == '':
        return jsonify({'success': False, 'error': 'patient_id is required for patient notification events.'}), 400
    try:
        patient_id = int(raw_pid)
    except (ValueError, TypeError):
        return jsonify({'success': False, 'error': 'patient_id must be a valid integer.'}), 400

    patient = Patient.get_by_id(patient_id)
    if not patient:
        return jsonify({'success': False, 'error': f'Patient #{patient_id} not found.'}), 404

    is_auth, err_msg = authorize_patient_access(patient, user)
    if not is_auth:
        return jsonify({'success': False, 'error': err_msg}), 403

    if event_type in ('TRANSFER_READY', 'ESCALATION') and not (is_admin_user(user) or user_role == 'doctor'):
        return jsonify({
            'success': False,
            'error': f'Forbidden: Admin or assigned Doctor role required to trigger {event_type} notifications.'
        }), 403

    if event_type == 'CRITICAL_VITAL':
        res = NotificationService.trigger_critical_vital(
            patient_id=patient_id,
            parameter=data.get('parameter', 'heart_rate'),
            value=data.get('value', 140),
            threshold=data.get('threshold', 130),
            ews_score=data.get('ews_score', 8)
        )
    elif event_type == 'TRANSFER_READY':
        res = NotificationService.trigger_transfer_ready(
            patient_id=patient_id,
            from_ward=data.get('from_ward', 'ICU'),
            to_ward=data.get('to_ward', 'HDU'),
            score=data.get('score', 2)
        )
    else:  # ESCALATION
        res = NotificationService.trigger_escalation(
            patient_id=patient_id,
            from_ward=data.get('from_ward', 'HDU'),
            to_ward=data.get('to_ward', 'ICU'),
            reason=str(data.get('reason') or 'Acute deterioration')[:300],
            score=data.get('score', 7)
        )

    AuditLog.log(
        action='NOTIFICATION_TRIGGERED',
        user_id=user.id,
        entity_type='patient',
        entity_id=patient_id,
        new_value={'event_type': event_type, 'severity': severity},
        ip_address=get_client_ip(request),
        description=f"Staff {user.username} ({user_role}) triggered {event_type} notification for patient #{patient_id}"
    )

    return jsonify({
        'success': True,
        'message': f"Notification event '{event_type}' dispatched successfully",
        'data': res
    }), 201
