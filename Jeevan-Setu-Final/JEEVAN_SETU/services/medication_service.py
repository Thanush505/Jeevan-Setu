"""
services/medication_service.py — Clinical safety validation, RBAC authorization,
MAR scheduling, notifications, and audit logging for Medication Orders & MAR.
"""

import re
from datetime import datetime, timedelta
from database.db import db
from models.patient_model import Patient
from models.audit_log_model import AuditLog
from models.notification_model import Notification
from models.medication_model import MedicationOrderModel, MedicationAdministrationModel


ALLOWED_ORDER_STATUSES = {'pending', 'active', 'paused', 'completed', 'discontinued'}
TERMINAL_ORDER_STATUSES = {'completed', 'discontinued'}
VALID_ORDER_TRANSITIONS = {
    'pending': {'active', 'discontinued'},
    'active': {'paused', 'completed', 'discontinued'},
    'paused': {'active', 'discontinued'},
    'completed': set(),
    'discontinued': set(),
}

ALLOWED_MAR_STATUSES = {'administered', 'held', 'refused', 'omitted', 'delayed'}
EXCEPTION_MAR_STATUSES = {'held', 'refused', 'omitted', 'delayed'}

FREQUENCY_INTERVAL_HOURS = {
    'QD': 24,
    'ONCE DAILY': 24,
    'DAILY': 24,
    'OD': 24,
    'BID': 12,
    'TWICE DAILY': 12,
    'Q12H': 12,
    'EVERY 12 HOURS': 12,
    'TID': 8,
    'THREE TIMES DAILY': 8,
    'Q8H': 8,
    'EVERY 8 HOURS': 8,
    'QID': 6,
    'FOUR TIMES DAILY': 6,
    'Q6H': 6,
    'EVERY 6 HOURS': 6,
    'Q4H': 4,
    'EVERY 4 HOURS': 4,
    'Q2H': 2,
    'EVERY 2 HOURS': 2,
    'Q1H': 1,
    'HOURLY': 1,
}


def _user_id_and_role(user):
    uid = getattr(user, 'id', getattr(user, 'user_id', None))
    role = str(getattr(user, 'role', '') or '').lower()
    return uid, role


def _parse_dt(val):
    """Parse ISO or SQL datetime string into naive UTC/local datetime."""
    if isinstance(val, datetime):
        return val.replace(tzinfo=None)
    if not val or not isinstance(val, str):
        return None
    s = val.strip().replace('T', ' ')
    if s.endswith('Z'):
        s = s[:-1]
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d'):
        try:
            return datetime.strptime(s[:19], fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(val.strip().replace('Z', '+00:00')).replace(tzinfo=None)
    except Exception:
        return None


def _clean_text(val, max_len=500):
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    return s[:max_len]


def _serialize_record(row):
    """Convert datetime/date fields in dict rows to ISO strings for JSON responses."""
    if not isinstance(row, dict):
        return row
    out = {}
    for k, v in row.items():
        if isinstance(v, datetime):
            out[k] = v.strftime('%Y-%m-%d %H:%M:%S')
        else:
            out[k] = v
    return out


def _notify_dedup(user_id, title, message, notif_type='system', patient_id=None, severity=None):
    """Send a patient-linked notification while preventing duplicate unread spam."""
    if not user_id:
        return None
    try:
        existing = db.execute_query(
            """SELECT notification_id FROM notifications
               WHERE user_id = %s AND patient_id <=> %s AND title = %s AND message = %s AND is_read = 0
                 AND created_at >= (NOW() - INTERVAL 5 MINUTE)
               LIMIT 1""",
            (user_id, patient_id, title, message),
            fetch=True,
        )
        if existing:
            return existing[0]['notification_id']
        return Notification.create(
            user_id=user_id,
            title=title,
            message=message,
            notif_type=notif_type,
            patient_id=patient_id,
            severity=severity,
        )
    except Exception:
        return None


def _authorize_prescriber_for_patient(patient_id, user, require_admitted=True):
    """Verify authenticated doctor is authorized for the patient."""
    uid, role = _user_id_and_role(user)
    if role != 'doctor' or not uid:
        AuditLog.log(
            'UNAUTHORIZED_MEDICATION_ACCESS',
            user_id=uid,
            entity_type='Patient',
            entity_id=patient_id,
            description=f"Non-prescriber role '{role}' attempted doctor medication action on Patient #{patient_id}",
        )
        return None, ({'success': False, 'error': 'Only authorized prescribing doctors can perform this action.'}, 403)

    patient = Patient.get_by_id(patient_id)
    if not patient:
        return None, ({'success': False, 'error': f'Patient #{patient_id} not found.'}, 404)

    assigned_doc = patient.get('assigned_doctor')
    if not assigned_doc or int(assigned_doc) != int(uid):
        AuditLog.log(
            'UNAUTHORIZED_MEDICATION_ACCESS',
            user_id=uid,
            entity_type='Patient',
            entity_id=patient_id,
            description=f"Doctor #{uid} attempted medication action on unassigned Patient #{patient_id}",
        )
        return None, ({'success': False, 'error': 'Access denied: patient is not assigned to you.'}, 403)

    if require_admitted and patient.get('status') != 'admitted':
        return None, ({'success': False, 'error': 'Medication orders can only be created or modified for admitted patients.'}, 400)

    return patient, None


def _authorize_nurse_for_patient(patient_id, user, require_admitted=True):
    """Verify authenticated nurse is assigned to the patient."""
    uid, role = _user_id_and_role(user)
    if role != 'nurse' or not uid:
        AuditLog.log(
            'UNAUTHORIZED_MEDICATION_ACCESS',
            user_id=uid,
            entity_type='Patient',
            entity_id=patient_id,
            description=f"Non-nurse role '{role}' attempted nurse MAR action on Patient #{patient_id}",
        )
        return None, ({'success': False, 'error': 'Only assigned nurses can perform MAR administration actions.'}, 403)

    patient = Patient.get_by_id(patient_id)
    if not patient:
        return None, ({'success': False, 'error': f'Patient #{patient_id} not found.'}, 404)

    from models.patient_nurse_assignment_model import PatientNurseAssignment
    if not PatientNurseAssignment.is_nurse_assigned(patient_id, uid):
        AuditLog.log(
            'UNAUTHORIZED_MEDICATION_ACCESS',
            user_id=uid,
            entity_type='Patient',
            entity_id=patient_id,
            description=f"Nurse #{uid} attempted unauthorized medication access on Patient #{patient_id}",
        )
        return None, ({'success': False, 'error': 'Access denied: patient is not assigned to you.'}, 403)

    if require_admitted and patient.get('status') != 'admitted':
        return None, ({'success': False, 'error': 'MAR actions are restricted to admitted patients.'}, 400)

    return patient, None


def _validate_assigned_nurses(patient, requested_nurse_ids):
    """Resolve and validate one or more active nurses assigned to this patient."""
    from models.patient_nurse_assignment_model import PatientNurseAssignment

    if requested_nurse_ids is None:
        return [], None
    if not isinstance(requested_nurse_ids, (list, tuple, set)):
        requested_nurse_ids = [requested_nurse_ids] if str(requested_nurse_ids).strip() != '' else []

    cleaned = []
    seen = set()
    for raw_id in requested_nurse_ids:
        if raw_id is None or str(raw_id).strip() == '':
            continue
        try:
            nid = int(raw_id)
        except (TypeError, ValueError):
            return None, ({'success': False, 'error': 'All assigned nurse IDs must be valid integers.'}, 400)
        if nid not in seen:
            seen.add(nid)
            cleaned.append(nid)

    if not cleaned:
        return [], None

    placeholders = ", ".join(["%s"] * len(cleaned))
    rows = db.execute_query(
        f"""SELECT u.user_id, u.full_name, u.role, u.is_active,
                   n.nurse_id AS nurse_record_id, n.availability, n.is_active AS nurse_active
            FROM users u
            LEFT JOIN nurses n ON (n.user_id = u.user_id OR (n.user_id IS NULL AND n.username = u.username))
            WHERE u.user_id IN ({placeholders})""",
        tuple(cleaned),
        fetch=True,
    ) or []
    by_id = {int(r['user_id']): r for r in rows}

    pid = patient.get('patient_id') or patient.get('id')
    for nid in cleaned:
        rec = by_id.get(nid)
        if not rec or str(rec.get('role', '')).lower() != 'nurse' or not rec.get('is_active'):
            return None, ({'success': False, 'error': f'Assigned nurse #{nid} must be an active nurse user.'}, 400)
        if rec.get('nurse_record_id') is not None and (
            not rec.get('nurse_active', 1) or str(rec.get('availability') or 'active').lower() != 'active'
        ):
            return None, ({'success': False, 'error': f"Nurse {rec.get('full_name') or nid} is currently inactive."}, 400)
        if not PatientNurseAssignment.is_nurse_assigned(pid, nid):
            return None, (
                {
                    'success': False,
                    'error': f"Nurse {rec.get('full_name') or nid} is not assigned to this patient. Assign them to the patient first.",
                },
                400,
            )

    return cleaned, None


def _validate_assigned_nurse(patient, requested_nurse_id):
    """Backward-compatible single-nurse validator."""
    if requested_nurse_id is None or str(requested_nurse_id).strip() == '':
        p_nurse = patient.get('assigned_nurse')
        if not p_nurse:
            return None, None
        requested_nurse_id = p_nurse
    nurses, err = _validate_assigned_nurses(patient, [requested_nurse_id])
    if err:
        return None, err
    return (nurses[0] if nurses else None), None


class MedicationService:
    """Business logic and clinical safety validation for Medication Orders & MAR."""

    @staticmethod
    def create_order(payload, user):
        uid, _ = _user_id_and_role(user)
        patient_id = payload.get('patient_id')
        try:
            patient_id = int(patient_id)
        except (TypeError, ValueError):
            return None, ({'success': False, 'error': 'Valid patient_id is required.'}, 400)

        patient, err = _authorize_prescriber_for_patient(patient_id, user, require_admitted=True)
        if err:
            return None, err

        med_name = _clean_text(payload.get('medication_name'), 200)
        generic_name = _clean_text(payload.get('generic_name'), 200)
        dose = _clean_text(payload.get('dose'), 100)
        dosage_unit = _clean_text(payload.get('dosage_unit'), 50)
        route = _clean_text(payload.get('route'), 50)
        frequency = _clean_text(payload.get('frequency'), 100)
        admin_schedule = _clean_text(payload.get('administration_schedule'), 120)
        is_prn = 1 if payload.get('is_prn') in (True, 1, '1', 'true', 'yes') else 0
        prn_indication = _clean_text(payload.get('prn_indication'), 255)
        instructions = _clean_text(payload.get('instructions'), 1000)

        if not med_name or not dose or not route or not frequency:
            return None, (
                {'success': False, 'error': 'medication_name, dose, route, and frequency are all required.'},
                400,
            )

        start_dt = _parse_dt(payload.get('start_datetime')) if payload.get('start_datetime') else datetime.now().replace(microsecond=0)
        if not start_dt:
            return None, ({'success': False, 'error': 'Invalid start_datetime format.'}, 400)

        end_dt = None
        if payload.get('end_datetime') not in (None, ''):
            end_dt = _parse_dt(payload.get('end_datetime'))
            if not end_dt:
                return None, ({'success': False, 'error': 'Invalid end_datetime format.'}, 400)
            if end_dt <= start_dt:
                return None, ({'success': False, 'error': 'end_datetime must be later than start_datetime.'}, 400)

        status = str(payload.get('status') or 'active').strip().lower()
        if status not in ('active', 'pending'):
            return None, ({'success': False, 'error': 'New medication order status must be active or pending.'}, 400)

        raw_nurse_ids = payload.get('assigned_nurse_ids')
        if raw_nurse_ids is None and payload.get('assigned_nurse_id') not in (None, ''):
            raw_nurse_ids = [payload.get('assigned_nurse_id')]
        nurse_ids, nurse_err = _validate_assigned_nurses(patient, raw_nurse_ids)
        if nurse_err:
            return None, nurse_err

        primary_nurse_id = nurse_ids[0] if nurse_ids else None
        order = MedicationOrderModel.create(
            patient_id=patient_id,
            prescribed_by=uid,
            assigned_nurse_id=primary_nurse_id,
            medication_name=med_name,
            generic_name=generic_name,
            dose=dose,
            dosage_unit=dosage_unit,
            route=route,
            frequency=frequency,
            administration_schedule=admin_schedule,
            start_datetime=start_dt.strftime('%Y-%m-%d %H:%M:%S'),
            end_datetime=end_dt.strftime('%Y-%m-%d %H:%M:%S') if end_dt else None,
            is_prn=is_prn,
            prn_indication=prn_indication,
            instructions=instructions,
            status=status,
        )
        if nurse_ids:
            MedicationOrderModel.set_order_nurses(order['order_id'], nurse_ids, doctor_user_id=uid, replace=True)
            order = MedicationOrderModel.get_by_id(order['order_id'])

        AuditLog.log(
            'CREATE_MEDICATION_ORDER',
            user_id=uid,
            entity_type='MedicationOrder',
            entity_id=order['order_id'],
            new_value=_serialize_record(order),
            description=f"Prescribed {med_name} ({dose}, {route}, {frequency}) for Patient #{patient_id} ({patient['name']})",
        )

        if status == 'active':
            notify_targets = nurse_ids or ([patient.get('assigned_nurse')] if patient.get('assigned_nurse') else [])
            for nid in notify_targets:
                _notify_dedup(
                    user_id=nid,
                    title='New Medication Order Assigned',
                    message=f"New active order for {patient['name']} ({patient.get('patient_code', '')}): {med_name} {dose} {route} ({frequency}).",
                    notif_type='system',
                    patient_id=patient_id,
                )

        return _serialize_record(order), None

    @staticmethod
    def list_doctor_orders(user, patient_id=None, status=None):
        uid, role = _user_id_and_role(user)
        if role != 'doctor' or not uid:
            return None, ({'success': False, 'error': 'Doctor access required.'}, 403)

        if patient_id is not None:
            _, err = _authorize_prescriber_for_patient(patient_id, user, require_admitted=False)
            if err:
                return None, err
            orders = MedicationOrderModel.get_by_patient(patient_id, status=status)
        else:
            orders = MedicationOrderModel.get_by_prescriber(uid, status=status)

        return [_serialize_record(o) for o in orders], None

    @staticmethod
    def get_order_detail(order_id, user):
        uid, role = _user_id_and_role(user)
        order = MedicationOrderModel.get_by_id(order_id)
        if not order:
            return None, ({'success': False, 'error': f'Medication order #{order_id} not found.'}, 404)

        if role == 'doctor':
            if int(order.get('patient_assigned_doctor') or 0) != int(uid) and int(order.get('prescribed_by') or 0) != int(uid):
                AuditLog.log('UNAUTHORIZED_MEDICATION_ACCESS', user_id=uid, entity_type='MedicationOrder', entity_id=order_id,
                             description=f"Doctor #{uid} attempted to view unauthorized order #{order_id}")
                return None, ({'success': False, 'error': 'Access denied to this medication order.'}, 403)
        elif role == 'nurse':
            from models.patient_nurse_assignment_model import PatientNurseAssignment
            has_patient = PatientNurseAssignment.is_nurse_assigned(order.get('patient_id'), uid)
            has_spec = MedicationOrderModel.has_specific_nurses(order_id)
            assigned_to_order = MedicationOrderModel.is_nurse_assigned_to_order(order_id, uid) if has_spec else True
            if not has_patient or not assigned_to_order:
                AuditLog.log('UNAUTHORIZED_MEDICATION_ACCESS', user_id=uid, entity_type='MedicationOrder', entity_id=order_id,
                             description=f"Nurse #{uid} attempted to view unauthorized order #{order_id}")
                return None, ({'success': False, 'error': 'Access denied to this medication order.'}, 403)
        elif role != 'admin':
            return None, ({'success': False, 'error': 'Unauthorized role.'}, 403)

        mar_raw = MedicationAdministrationModel.get_by_order(order_id)
        mar_history = [_serialize_record(m) for m in mar_raw]
        res = _serialize_record(order)
        res['mar_history'] = mar_history
        res['schedule'] = MedicationService.compute_order_schedule(order, mar_raw)
        return res, None

    @staticmethod
    def modify_order(order_id, payload, user):
        uid, _ = _user_id_and_role(user)
        order = MedicationOrderModel.get_by_id(order_id)
        if not order:
            return None, ({'success': False, 'error': f'Medication order #{order_id} not found.'}, 404)

        patient, err = _authorize_prescriber_for_patient(order['patient_id'], user, require_admitted=True)
        if err:
            return None, err

        if order['status'] in TERMINAL_ORDER_STATUSES:
            return None, ({'success': False, 'error': f"Cannot modify a {order['status']} medication order."}, 400)

        updates = {}
        for field, max_len in (('dose', 100), ('route', 50), ('frequency', 100)):
            if field in payload:
                val = _clean_text(payload.get(field), max_len)
                if not val:
                    return None, ({'success': False, 'error': f'{field} cannot be blank.'}, 400)
                updates[field] = val

        for opt_field, max_len in (('generic_name', 200), ('dosage_unit', 50), ('administration_schedule', 120), ('prn_indication', 255)):
            if opt_field in payload:
                updates[opt_field] = _clean_text(payload.get(opt_field), max_len)
        if 'is_prn' in payload:
            updates['is_prn'] = 1 if payload.get('is_prn') in (True, 1, '1', 'true', 'yes') else 0

        if 'instructions' in payload:
            updates['instructions'] = _clean_text(payload.get('instructions'), 1000)

        start_dt = _parse_dt(payload['start_datetime']) if payload.get('start_datetime') else _parse_dt(order['start_datetime'])
        if not start_dt:
            return None, ({'success': False, 'error': 'Invalid start_datetime.'}, 400)
        if 'start_datetime' in payload:
            updates['start_datetime'] = start_dt.strftime('%Y-%m-%d %H:%M:%S')

        if 'end_datetime' in payload:
            if payload['end_datetime'] in (None, ''):
                updates['end_datetime'] = None
            else:
                end_dt = _parse_dt(payload['end_datetime'])
                if not end_dt or end_dt <= start_dt:
                    return None, ({'success': False, 'error': 'end_datetime must be later than start_datetime.'}, 400)
                updates['end_datetime'] = end_dt.strftime('%Y-%m-%d %H:%M:%S')

        multi_nurse_ids = None
        if 'assigned_nurse_ids' in payload:
            multi_nurse_ids, nurse_err = _validate_assigned_nurses(patient, payload.get('assigned_nurse_ids'))
            if nurse_err:
                return None, nurse_err
            updates['assigned_nurse_id'] = multi_nurse_ids[0] if multi_nurse_ids else None
        elif 'assigned_nurse_id' in payload:
            nurse_id, nurse_err = _validate_assigned_nurse(patient, payload.get('assigned_nurse_id'))
            if nurse_err:
                return None, nurse_err
            updates['assigned_nurse_id'] = nurse_id
            multi_nurse_ids = [nurse_id] if nurse_id else []

        if 'status' in payload:
            new_status = str(payload['status']).strip().lower()
            if new_status != order['status']:
                if new_status not in VALID_ORDER_TRANSITIONS.get(order['status'], set()):
                    return None, ({'success': False, 'error': f"Invalid status transition from {order['status']} to {new_status}."}, 400)
                if new_status == 'discontinued':
                    return MedicationService.discontinue_order(order_id, payload.get('discontinue_reason') or 'Discontinued by prescriber', user)
                updates['status'] = new_status

        updated = MedicationOrderModel.update_fields(order_id, updates)
        if multi_nurse_ids is not None:
            MedicationOrderModel.set_order_nurses(order_id, multi_nurse_ids, doctor_user_id=uid, replace=True)
            updated = MedicationOrderModel.get_by_id(order_id)
        AuditLog.log(
            'MODIFY_MEDICATION_ORDER',
            user_id=uid,
            entity_type='MedicationOrder',
            entity_id=order_id,
            old_value=_serialize_record(order),
            new_value=_serialize_record(updated),
            description=f"Modified medication order #{order_id} ({order['medication_name']}) for Patient #{order['patient_id']}",
        )

        target_nurse = updated.get('assigned_nurse_id') or patient.get('assigned_nurse')
        if target_nurse and updated.get('status') == 'active':
            _notify_dedup(
                user_id=target_nurse,
                title='Medication Order Updated',
                message=f"Order updated for {patient['name']}: {updated['medication_name']} {updated['dose']} {updated['route']} ({updated['frequency']}).",
                notif_type='system',
                patient_id=order['patient_id'],
            )

        return _serialize_record(updated), None

    @staticmethod
    def transition_order_status(order_id, target_status, user, reason=None):
        uid, _ = _user_id_and_role(user)
        order = MedicationOrderModel.get_by_id(order_id)
        if not order:
            return None, ({'success': False, 'error': f'Medication order #{order_id} not found.'}, 404)

        patient, err = _authorize_prescriber_for_patient(order['patient_id'], user, require_admitted=False)
        if err:
            return None, err

        cur_status = order['status']
        if target_status not in VALID_ORDER_TRANSITIONS.get(cur_status, set()):
            return None, ({'success': False, 'error': f"Cannot transition order from '{cur_status}' to '{target_status}'."}, 400)

        if target_status == 'discontinued':
            clean_reason = _clean_text(reason, 500)
            if not clean_reason:
                return None, ({'success': False, 'error': 'A discontinuation reason is required.'}, 400)
            updated = MedicationOrderModel.discontinue(
                order_id,
                discontinued_by=uid,
                discontinued_at=datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                reason=clean_reason,
            )
            AuditLog.log(
                'DISCONTINUE_MEDICATION_ORDER',
                user_id=uid,
                entity_type='MedicationOrder',
                entity_id=order_id,
                old_value={'status': cur_status},
                new_value={'status': 'discontinued', 'discontinue_reason': clean_reason},
                description=f"Discontinued order #{order_id} ({order['medication_name']}) for Patient #{order['patient_id']}. Reason: {clean_reason}",
            )
            target_nurse = order.get('assigned_nurse_id') or patient.get('assigned_nurse')
            if target_nurse:
                _notify_dedup(
                    user_id=target_nurse,
                    title='Medication Order Discontinued',
                    message=f"Discontinued for {patient['name']}: {order['medication_name']}. Do not administer future doses. Reason: {clean_reason}",
                    notif_type='alert',
                    patient_id=order['patient_id'],
                    severity='warning',
                )
            return _serialize_record(updated), None

        updated = MedicationOrderModel.update_fields(order_id, {'status': target_status})
        action_name = {
            'paused': 'PAUSE_MEDICATION_ORDER',
            'active': 'RESUME_MEDICATION_ORDER' if cur_status == 'paused' else 'ACTIVATE_MEDICATION_ORDER',
            'completed': 'COMPLETE_MEDICATION_ORDER',
        }.get(target_status, 'UPDATE_MEDICATION_ORDER_STATUS')

        AuditLog.log(
            action_name,
            user_id=uid,
            entity_type='MedicationOrder',
            entity_id=order_id,
            old_value={'status': cur_status},
            new_value={'status': target_status},
            description=f"Order #{order_id} ({order['medication_name']}) transitioned from {cur_status} to {target_status}",
        )

        target_nurse = updated.get('assigned_nurse_id') or patient.get('assigned_nurse')
        if target_nurse and target_status in ('active', 'paused'):
            _notify_dedup(
                user_id=target_nurse,
                title=f"Medication Order {target_status.title()}",
                message=f"Order for {patient['name']} ({order['medication_name']}) is now {target_status}.",
                notif_type='system',
                patient_id=order['patient_id'],
            )
        return _serialize_record(updated), None

    @staticmethod
    def discontinue_order(order_id, reason, user):
        return MedicationService.transition_order_status(order_id, 'discontinued', user, reason=reason)

    @staticmethod
    def assign_nurses(order_id, nurse_ids, user, replace=True):
        uid, _ = _user_id_and_role(user)
        order = MedicationOrderModel.get_by_id(order_id)
        if not order:
            return None, ({'success': False, 'error': f'Medication order #{order_id} not found.'}, 404)

        patient, err = _authorize_prescriber_for_patient(order['patient_id'], user, require_admitted=True)
        if err:
            return None, err

        if order['status'] in TERMINAL_ORDER_STATUSES:
            return None, ({'success': False, 'error': f"Cannot reassign a {order['status']} order."}, 400)

        cleaned_ids, nurse_err = _validate_assigned_nurses(patient, nurse_ids)
        if nurse_err:
            return None, nurse_err

        prev_ids = order.get('assigned_nurse_ids') or []
        _, added_ids, removed_ids = MedicationOrderModel.set_order_nurses(
            order_id, cleaned_ids, doctor_user_id=uid, replace=replace
        )
        updated = MedicationOrderModel.get_by_id(order_id)

        AuditLog.log(
            'ASSIGN_MEDICATION_NURSE',
            user_id=uid,
            entity_type='MedicationOrder',
            entity_id=order_id,
            old_value={'assigned_nurse_ids': prev_ids},
            new_value={'assigned_nurse_ids': updated.get('assigned_nurse_ids', [])},
            description=f"Updated medication order #{order_id} nurses: {updated.get('assigned_nurse_names')}",
        )
        for nid in added_ids:
            _notify_dedup(
                user_id=nid,
                title='Medication Order Assigned',
                message=f"You are assigned to administer {order['medication_name']} ({order['dose']}) for {patient['name']}.",
                notif_type='system',
                patient_id=order['patient_id'],
            )
        for nid in removed_ids:
            _notify_dedup(
                user_id=nid,
                title='Medication Order Unassigned',
                message=f"You were unassigned from {order['medication_name']} for {patient['name']}.",
                notif_type='system',
                patient_id=order['patient_id'],
            )
        return _serialize_record(updated), None

    @staticmethod
    def remove_nurse_from_order(order_id, nurse_id, user):
        uid, _ = _user_id_and_role(user)
        order = MedicationOrderModel.get_by_id(order_id)
        if not order:
            return None, ({'success': False, 'error': f'Medication order #{order_id} not found.'}, 404)

        patient, err = _authorize_prescriber_for_patient(order['patient_id'], user, require_admitted=True)
        if err:
            return None, err

        MedicationOrderModel.remove_order_nurse(order_id, nurse_id, actor_user_id=uid)
        updated = MedicationOrderModel.get_by_id(order_id)
        AuditLog.log(
            'UNASSIGN_MEDICATION_NURSE',
            user_id=uid,
            entity_type='MedicationOrder',
            entity_id=order_id,
            description=f"Removed nurse #{nurse_id} from medication order #{order_id} ({order['medication_name']})",
        )
        _notify_dedup(
            user_id=int(nurse_id),
            title='Medication Order Unassigned',
            message=f"You were unassigned from {order['medication_name']} for {patient['name']}.",
            notif_type='system',
            patient_id=order['patient_id'],
        )
        return _serialize_record(updated), None

    @staticmethod
    def get_eligible_nurses_for_patient(patient_id, user):
        uid, role = _user_id_and_role(user)
        if role == 'doctor':
            _, err = _authorize_prescriber_for_patient(patient_id, user, require_admitted=False)
            if err:
                return None, err
        elif role != 'admin':
            return None, ({'success': False, 'error': 'Unauthorized role.'}, 403)
        from models.patient_nurse_assignment_model import PatientNurseAssignment
        nurses = PatientNurseAssignment.get_assigned_nurses(patient_id, include_inactive=False)
        return [_serialize_record(n) for n in nurses], None

    @staticmethod
    def assign_nurse(order_id, nurse_user_id, user):
        if nurse_user_id is None or str(nurse_user_id).strip() == '':
            return MedicationService.assign_nurses(order_id, [], user, replace=True)
        return MedicationService.assign_nurses(order_id, [nurse_user_id], user, replace=True)

    @staticmethod
    def list_nurse_orders(user, patient_id=None, active_only=True, status=None):
        uid, role = _user_id_and_role(user)
        if role != 'nurse' or not uid:
            return None, ({'success': False, 'error': 'Nurse access required.'}, 403)

        if patient_id is not None:
            _, err = _authorize_nurse_for_patient(patient_id, user, require_admitted=False)
            if err:
                return None, err

        if status and str(status).strip().lower() in ALLOWED_ORDER_STATUSES | {'all'}:
            status_filter = str(status).strip().lower()
        else:
            status_filter = 'active' if active_only else 'all'
        orders = MedicationOrderModel.get_by_nurse(uid, patient_id=patient_id, status=status_filter)
        return [_serialize_record(o) for o in orders], None

    @staticmethod
    def compute_order_schedule(order, mar_entries, now=None):
        """Compute due/upcoming/overdue scheduled slots for an active medication order."""
        if order.get('status') != 'active':
            return []

        now = now or datetime.now()
        start_dt = _parse_dt(order.get('start_datetime')) or now
        end_dt = _parse_dt(order.get('end_datetime'))
        freq_raw = str(order.get('frequency') or '').strip().upper()

        recorded_slots = {
            _parse_dt(m.get('scheduled_time')).strftime('%Y-%m-%d %H:%M:%S'): m
            for m in mar_entries
            if m.get('scheduled_time')
        }

        if 'PRN' in freq_raw or 'AS NEEDED' in freq_raw:
            return [
                {
                    'order_id': order['order_id'],
                    'patient_id': order['patient_id'],
                    'patient_name': order.get('patient_name'),
                    'patient_code': order.get('patient_code'),
                    'ward_type': order.get('ward_type'),
                    'bed_number': order.get('bed_number'),
                    'medication_name': order['medication_name'],
                    'dose': order['dose'],
                    'route': order['route'],
                    'frequency': order['frequency'],
                    'scheduled_time': None,
                    'due_state': 'prn_available',
                    'last_mar': _serialize_record(mar_entries[0]) if mar_entries else None,
                }
            ]

        interval_hours = FREQUENCY_INTERVAL_HOURS.get(freq_raw)
        if not interval_hours:
            m_hours = re.search(r'Q(\d+)H|EVERY\s+(\d+)\s+HOUR', freq_raw)
            if m_hours:
                interval_hours = int(m_hours.group(1) or m_hours.group(2))

        slots = []
        if 'STAT' in freq_raw or 'ONCE' == freq_raw:
            candidate_times = [start_dt]
        elif interval_hours and interval_hours > 0:
            candidate_times = []
            horizon = now + timedelta(hours=24)
            if end_dt and end_dt < horizon:
                horizon = end_dt
            cur = start_dt
            # Limit generated schedule items to reasonable window (max 24 entries)
            while cur <= horizon and len(candidate_times) < 24:
                candidate_times.append(cur)
                cur = cur + timedelta(hours=interval_hours)
        else:
            candidate_times = [start_dt]

        for slot_dt in candidate_times:
            slot_str = slot_dt.strftime('%Y-%m-%d %H:%M:%S')
            existing_mar = recorded_slots.get(slot_str)
            if existing_mar:
                due_state = existing_mar.get('status', 'administered')
            elif slot_dt < now - timedelta(minutes=30):
                due_state = 'overdue'
            elif slot_dt <= now + timedelta(minutes=30):
                due_state = 'due'
            else:
                due_state = 'upcoming'

            slots.append({
                'order_id': order['order_id'],
                'patient_id': order['patient_id'],
                'patient_name': order.get('patient_name'),
                'patient_code': order.get('patient_code'),
                'ward_type': order.get('ward_type'),
                'bed_number': order.get('bed_number'),
                'medication_name': order['medication_name'],
                'dose': order['dose'],
                'route': order['route'],
                'frequency': order['frequency'],
                'scheduled_time': slot_str,
                'due_state': due_state,
                'mar_record': _serialize_record(existing_mar) if existing_mar else None,
            })
        return slots

    @staticmethod
    def get_nurse_schedule(user, patient_id=None):
        orders, err = MedicationService.list_nurse_orders(user, patient_id=patient_id, active_only=True)
        if err:
            return None, err

        schedule = []
        now = datetime.now()
        for order in orders:
            mar_entries = MedicationAdministrationModel.get_by_order(order['order_id'])
            schedule.extend(MedicationService.compute_order_schedule(order, mar_entries, now=now))

        order_rank = {'overdue': 0, 'due': 1, 'prn_available': 2, 'upcoming': 3}
        schedule.sort(key=lambda s: (order_rank.get(s['due_state'], 9), s['scheduled_time'] or '9999'))
        return schedule, None

    @staticmethod
    def record_mar(payload, user, forced_status=None):
        uid, _ = _user_id_and_role(user)

        order_id = payload.get('order_id')
        try:
            order_id = int(order_id)
        except (TypeError, ValueError):
            return None, ({'success': False, 'error': 'Valid order_id is required.'}, 400)

        order = MedicationOrderModel.get_by_id(order_id)
        if not order:
            return None, ({'success': False, 'error': f'Medication order #{order_id} not found.'}, 404)

        if payload.get('patient_id') not in (None, ''):
            try:
                req_pid = int(payload.get('patient_id'))
            except (TypeError, ValueError):
                return None, ({'success': False, 'error': 'Invalid patient_id parameter.'}, 400)
            if req_pid != int(order['patient_id']):
                AuditLog.log(
                    'UNAUTHORIZED_MEDICATION_ACCESS',
                    user_id=uid,
                    entity_type='MedicationOrder',
                    entity_id=order_id,
                    description=f"Nurse #{uid} submitted mismatched patient_id #{req_pid} for order #{order_id} (belongs to Patient #{order['patient_id']})",
                )
                return None, ({'success': False, 'error': 'Medication order does not belong to the specified patient.'}, 400)

        patient, err = _authorize_nurse_for_patient(order['patient_id'], user, require_admitted=True)
        if err:
            return None, err

        has_spec = MedicationOrderModel.has_specific_nurses(order_id)
        if has_spec:
            if not MedicationOrderModel.is_nurse_assigned_to_order(order_id, uid):
                AuditLog.log(
                    'UNAUTHORIZED_MEDICATION_ACCESS',
                    user_id=uid,
                    entity_type='MedicationOrder',
                    entity_id=order_id,
                    description=f"Nurse #{uid} not assigned to order #{order_id}",
                )
                return None, ({'success': False, 'error': 'Access denied: order is assigned to another nurse.'}, 403)
        elif order.get('assigned_nurse_id') and int(order['assigned_nurse_id']) != int(uid):
            AuditLog.log(
                'UNAUTHORIZED_MEDICATION_ACCESS',
                user_id=uid,
                entity_type='MedicationOrder',
                entity_id=order_id,
                description=f"Nurse #{uid} not assigned to order #{order_id}",
            )
            return None, ({'success': False, 'error': 'Access denied: order is assigned to another nurse.'}, 403)

        if order['status'] != 'active':
            return None, (
                {'success': False, 'error': f"Order #{order_id} is '{order['status']}' and is not eligible for MAR administration."},
                400,
            )

        status = str(forced_status or payload.get('status') or 'administered').strip().lower()
        if status not in ALLOWED_MAR_STATUSES:
            return None, ({'success': False, 'error': f"Invalid MAR status '{status}'."}, 400)

        actual_dt = _parse_dt(payload.get('actual_time')) if payload.get('actual_time') else datetime.now().replace(microsecond=0)
        if not actual_dt:
            return None, ({'success': False, 'error': 'Invalid actual_time format.'}, 400)
        if actual_dt > datetime.now() + timedelta(minutes=15):
            return None, ({'success': False, 'error': 'actual_time cannot be more than 15 minutes in the future.'}, 400)

        sched_dt = None
        if payload.get('scheduled_time') not in (None, ''):
            sched_dt = _parse_dt(payload.get('scheduled_time'))
            if not sched_dt:
                return None, ({'success': False, 'error': 'Invalid scheduled_time format.'}, 400)

        reason_or_notes = _clean_text(payload.get('reason_or_notes') or payload.get('notes'), 1000)
        if status in EXCEPTION_MAR_STATUSES and not reason_or_notes:
            return None, ({'success': False, 'error': f"A reason or clinical note is required when status is '{status}'."}, 400)

        actual_dose = _clean_text(payload.get('actual_dose'), 100)
        if status == 'administered':
            if not actual_dose:
                actual_dose = order['dose']
            if not actual_dose:
                return None, ({'success': False, 'error': 'actual_dose is required for administered doses.'}, 400)

        sched_str = sched_dt.strftime('%Y-%m-%d %H:%M:%S') if sched_dt else None
        actual_str = actual_dt.strftime('%Y-%m-%d %H:%M:%S')

        # Duplicate safeguards
        if sched_str:
            dup = MedicationAdministrationModel.find_duplicate_slot(order_id, sched_str)
            if dup:
                AuditLog.log(
                    'MEDICATION_DUPLICATE_MAR_ATTEMPT',
                    user_id=uid,
                    entity_type='MedicationOrder',
                    entity_id=order_id,
                    description=f"Duplicate MAR blocked for order #{order_id} slot {sched_str}",
                )
                return None, ({'success': False, 'error': 'A MAR record already exists for this scheduled dose slot.'}, 409)
        else:
            recent_dup = MedicationAdministrationModel.find_recent_duplicate(order_id, actual_str, window_minutes=15)
            if recent_dup:
                AuditLog.log(
                    'MEDICATION_DUPLICATE_MAR_ATTEMPT',
                    user_id=uid,
                    entity_type='MedicationOrder',
                    entity_id=order_id,
                    description=f"Recent duplicate unscheduled MAR blocked for order #{order_id}",
                )
                return None, ({'success': False, 'error': 'Duplicate MAR submission detected within 15 minutes for this order.'}, 409)

        try:
            mar = MedicationAdministrationModel.create(
                order_id=order_id,
                patient_id=order['patient_id'],
                administered_by=uid,
                scheduled_time=sched_str,
                actual_time=actual_str,
                actual_dose=actual_dose,
                status=status,
                reason_or_notes=reason_or_notes,
            )
        except Exception as exc:
            if 'Duplicate entry' in str(exc) or '1062' in str(exc):
                AuditLog.log(
                    'MEDICATION_DUPLICATE_MAR_ATTEMPT',
                    user_id=uid,
                    entity_type='MedicationOrder',
                    entity_id=order_id,
                    description=f"Concurrent duplicate MAR blocked by DB constraint for order #{order_id}",
                )
                return None, ({'success': False, 'error': 'A MAR record already exists for this scheduled dose slot.'}, 409)
            raise

        audit_action = {
            'administered': 'MAR_ADMINISTERED',
            'held': 'MAR_HELD',
            'refused': 'MAR_REFUSED',
            'omitted': 'MAR_OMITTED',
            'delayed': 'MAR_DELAYED',
        }[status]

        AuditLog.log(
            audit_action,
            user_id=uid,
            entity_type='MedicationAdministration',
            entity_id=mar['mar_id'],
            new_value=_serialize_record(mar),
            description=(
                f"MAR {status} for Order #{order_id} ({order['medication_name']}) on Patient #{order['patient_id']} "
                f"at {actual_str}. Dose: {actual_dose or 'N/A'}. Notes: {reason_or_notes or 'None'}"
            ),
        )

        # Notify prescribing / assigned doctor
        doc_id = order.get('prescribed_by') or patient.get('assigned_doctor')
        if doc_id:
            is_exc = status in EXCEPTION_MAR_STATUSES
            _notify_dedup(
                user_id=doc_id,
                title=f"MAR {status.title()}: {order['medication_name']}",
                message=(
                    f"{patient['name']} ({patient.get('patient_code', '')}): {order['medication_name']} "
                    f"marked '{status}' at {actual_str} by {mar.get('administered_by_name', 'Assigned Nurse')}."
                    + (f" Note: {reason_or_notes}" if reason_or_notes else "")
                ),
                notif_type='alert' if is_exc else 'system',
                patient_id=order['patient_id'],
                severity='warning' if is_exc else None,
            )

        return _serialize_record(mar), None

    @staticmethod
    def get_mar_history_for_patient(patient_id, user, limit=100):
        uid, role = _user_id_and_role(user)
        if role == 'doctor':
            _, err = _authorize_prescriber_for_patient(patient_id, user, require_admitted=False)
        elif role == 'nurse':
            _, err = _authorize_nurse_for_patient(patient_id, user, require_admitted=False)
        elif role == 'admin':
            err = None
        else:
            err = ({'success': False, 'error': 'Unauthorized role.'}, 403)
        if err:
            return None, err

        rows = MedicationAdministrationModel.get_by_patient(patient_id, limit=limit)
        return [_serialize_record(r) for r in rows], None

    @staticmethod
    def get_mar_history_for_order(order_id, user):
        detail, err = MedicationService.get_order_detail(order_id, user)
        if err:
            return None, err
        return detail.get('mar_history', []), None

    @staticmethod
    def get_nurse_mar_history(user, patient_id=None, limit=100):
        uid, role = _user_id_and_role(user)
        if role != 'nurse' or not uid:
            return None, ({'success': False, 'error': 'Nurse access required.'}, 403)
        if patient_id is not None:
            _, err = _authorize_nurse_for_patient(patient_id, user, require_admitted=False)
            if err:
                return None, err
        rows = MedicationAdministrationModel.get_by_nurse(uid, patient_id=patient_id, limit=limit)
        return [_serialize_record(r) for r in rows], None
