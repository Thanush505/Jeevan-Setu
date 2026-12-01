"""
routes/medication_routes.py — Authorized REST APIs for Doctor Medication Orders & Nurse MAR.
"""

from flask import Blueprint, jsonify, request
from services.medication_service import MedicationService
from utils.decorators import role_required, get_current_authenticated_user

medication_bp = Blueprint('medication', __name__)


def _parse_optional_int(val):
    if val is None or str(val).strip() == '':
        return None, None
    try:
        return int(val), None
    except (TypeError, ValueError):
        return None, ({'success': False, 'error': 'Invalid integer parameter.'}, 400)


# =============================================================
# DOCTOR MEDICATION ORDER ENDPOINTS
# =============================================================

@medication_bp.route('/orders', methods=['POST'])
@role_required('doctor')
def create_medication_order():
    """Doctor: Create a new medication order for an authorized admitted patient."""
    user = get_current_authenticated_user()
    payload = request.get_json(silent=True) or {}
    order, err = MedicationService.create_order(payload, user)
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': order, 'message': 'Medication order created successfully.'}), 201


@medication_bp.route('/orders', methods=['GET'])
@role_required('doctor')
def list_doctor_medication_orders():
    """Doctor: List medication orders for authorized patients (optionally filtered by patient_id/status)."""
    user = get_current_authenticated_user()
    pid, pid_err = _parse_optional_int(request.args.get('patient_id'))
    if pid_err:
        return jsonify(pid_err[0]), pid_err[1]
    status = (request.args.get('status') or 'all').strip().lower()
    orders, err = MedicationService.list_doctor_orders(user, patient_id=pid, status=status)
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': orders, 'count': len(orders)}), 200


@medication_bp.route('/orders/<int:order_id>', methods=['GET'])
@role_required('doctor', 'nurse', 'admin')
def get_medication_order(order_id):
    """Retrieve a single medication order and its MAR history (RBAC & assignment scoped)."""
    user = get_current_authenticated_user()
    detail, err = MedicationService.get_order_detail(order_id, user)
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': detail}), 200


@medication_bp.route('/orders/<int:order_id>', methods=['PUT', 'PATCH'])
@role_required('doctor')
def update_medication_order(order_id):
    """Doctor: Modify permitted fields on an active/paused/pending medication order."""
    user = get_current_authenticated_user()
    payload = request.get_json(silent=True) or {}
    order, err = MedicationService.modify_order(order_id, payload, user)
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': order, 'message': 'Medication order updated.'}), 200


@medication_bp.route('/orders/<int:order_id>/assign-nurse', methods=['POST'])
@role_required('doctor')
def assign_nurse_to_order(order_id):
    """Doctor: Assign or reassign one or more authorized nurses to a medication order."""
    user = get_current_authenticated_user()
    payload = request.get_json(silent=True) or {}
    nurse_ids = payload.get('assigned_nurse_ids')
    if nurse_ids is None and payload.get('assigned_nurse_id') is not None:
        nurse_ids = [payload.get('assigned_nurse_id')]
    if isinstance(nurse_ids, list):
        order, err = MedicationService.assign_nurses(order_id, nurse_ids, user, replace=bool(payload.get('replace', True)))
    else:
        order, err = MedicationService.assign_nurse(order_id, payload.get('assigned_nurse_id'), user)
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': order, 'message': 'Nurse assignment updated.'}), 200


@medication_bp.route('/orders/<int:order_id>/nurses', methods=['POST', 'PUT'])
@role_required('doctor')
def assign_nurses_to_order(order_id):
    """Doctor: Assign multiple nurses to a medication order (POST adds or replaces, PUT replaces)."""
    user = get_current_authenticated_user()
    payload = request.get_json(silent=True) or {}
    nurse_ids = payload.get('nurse_ids') if 'nurse_ids' in payload else payload.get('assigned_nurse_ids')
    if nurse_ids is None and payload.get('assigned_nurse_id') is not None:
        nurse_ids = [payload.get('assigned_nurse_id')]
    if not isinstance(nurse_ids, list):
        return jsonify({'success': False, 'error': 'nurse_ids must be a list of nurse IDs.'}), 400
    replace = bool(payload.get('replace', request.method == 'PUT'))
    order, err = MedicationService.assign_nurses(order_id, nurse_ids, user, replace=replace)
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': order, 'message': 'Medication nurse assignments updated.'}), 200


@medication_bp.route('/orders/<int:order_id>/nurses/<int:nurse_id>', methods=['DELETE'])
@role_required('doctor')
def remove_nurse_from_order(order_id, nurse_id):
    """Doctor: Remove a specific nurse from a medication order."""
    user = get_current_authenticated_user()
    order, err = MedicationService.remove_nurse_from_order(order_id, nurse_id, user)
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': order, 'message': 'Nurse removed from medication order.'}), 200


@medication_bp.route('/patients/<int:patient_id>/eligible-nurses', methods=['GET'])
@role_required('doctor', 'admin')
def get_eligible_nurses_for_patient_meds(patient_id):
    """Return active nurses currently assigned to this patient who are eligible for medication orders."""
    user = get_current_authenticated_user()
    nurses, err = MedicationService.get_eligible_nurses_for_patient(patient_id, user)
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'patient_id': patient_id, 'count': len(nurses), 'data': nurses}), 200


@medication_bp.route('/orders/<int:order_id>/pause', methods=['POST'])
@role_required('doctor')
def pause_medication_order(order_id):
    """Doctor: Pause an active medication order."""
    user = get_current_authenticated_user()
    order, err = MedicationService.transition_order_status(order_id, 'paused', user)
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': order, 'message': 'Medication order paused.'}), 200


@medication_bp.route('/orders/<int:order_id>/resume', methods=['POST'])
@role_required('doctor')
def resume_medication_order(order_id):
    """Doctor: Resume a paused (or activate a pending) medication order."""
    user = get_current_authenticated_user()
    order, err = MedicationService.transition_order_status(order_id, 'active', user)
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': order, 'message': 'Medication order resumed.'}), 200


@medication_bp.route('/orders/<int:order_id>/discontinue', methods=['POST'])
@role_required('doctor')
def discontinue_medication_order(order_id):
    """Doctor: Discontinue a medication order with a required reason."""
    user = get_current_authenticated_user()
    payload = request.get_json(silent=True) or {}
    reason = payload.get('reason') or payload.get('discontinue_reason')
    order, err = MedicationService.discontinue_order(order_id, reason, user)
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': order, 'message': 'Medication order discontinued.'}), 200


@medication_bp.route('/orders/<int:order_id>/mar', methods=['GET'])
@role_required('doctor', 'nurse', 'admin')
def get_order_mar_history(order_id):
    """Retrieve MAR administration history for a specific authorized order."""
    user = get_current_authenticated_user()
    history, err = MedicationService.get_mar_history_for_order(order_id, user)
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': history, 'count': len(history)}), 200


@medication_bp.route('/patients/<int:patient_id>/mar', methods=['GET'])
@role_required('doctor', 'nurse', 'admin')
def get_patient_mar_history(patient_id):
    """Retrieve MAR administration history for an authorized patient."""
    user = get_current_authenticated_user()
    limit, lim_err = _parse_optional_int(request.args.get('limit'))
    if lim_err:
        return jsonify(lim_err[0]), lim_err[1]
    history, err = MedicationService.get_mar_history_for_patient(patient_id, user, limit=limit or 100)
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': history, 'count': len(history)}), 200


# =============================================================
# NURSE MAR ENDPOINTS
# =============================================================

@medication_bp.route('/nurse/orders', methods=['GET'])
@role_required('nurse')
def list_nurse_medication_orders():
    """Nurse: Retrieve medication orders for patients assigned to the authenticated nurse."""
    user = get_current_authenticated_user()
    pid, pid_err = _parse_optional_int(request.args.get('patient_id'))
    if pid_err:
        return jsonify(pid_err[0]), pid_err[1]
    active_only = str(request.args.get('active_only', 'true')).lower() != 'false'
    status_param = request.args.get('status')
    orders, err = MedicationService.list_nurse_orders(user, patient_id=pid, active_only=active_only, status=status_param)
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': orders, 'count': len(orders)}), 200


@medication_bp.route('/nurse/schedule', methods=['GET'])
@role_required('nurse')
def get_nurse_medication_schedule():
    """Nurse: Retrieve eligible scheduled MAR slots (due/overdue/upcoming) for assigned patients."""
    user = get_current_authenticated_user()
    pid, pid_err = _parse_optional_int(request.args.get('patient_id'))
    if pid_err:
        return jsonify(pid_err[0]), pid_err[1]
    schedule, err = MedicationService.get_nurse_schedule(user, patient_id=pid)
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': schedule, 'count': len(schedule)}), 200


@medication_bp.route('/nurse/mar', methods=['GET'])
@role_required('nurse')
def get_nurse_mar_history():
    """Nurse: Retrieve MAR administration history for assigned patients."""
    user = get_current_authenticated_user()
    pid, pid_err = _parse_optional_int(request.args.get('patient_id'))
    if pid_err:
        return jsonify(pid_err[0]), pid_err[1]
    limit, lim_err = _parse_optional_int(request.args.get('limit'))
    if lim_err:
        return jsonify(lim_err[0]), lim_err[1]
    history, err = MedicationService.get_nurse_mar_history(user, patient_id=pid, limit=limit or 100)
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': history, 'count': len(history)}), 200


@medication_bp.route('/mar', methods=['POST'])
@role_required('nurse')
def record_mar_entry():
    """Nurse: Record a MAR entry (administered, held, refused, omitted, or delayed)."""
    user = get_current_authenticated_user()
    payload = request.get_json(silent=True) or {}
    mar, err = MedicationService.record_mar(payload, user)
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': mar, 'message': f"MAR status '{mar['status']}' recorded."}), 201


@medication_bp.route('/orders/<int:order_id>/administer', methods=['POST'])
@role_required('nurse')
def administer_order_dose(order_id):
    user = get_current_authenticated_user()
    payload = dict(request.get_json(silent=True) or {})
    payload['order_id'] = order_id
    mar, err = MedicationService.record_mar(payload, user, forced_status='administered')
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': mar, 'message': 'Medication administered.'}), 201


@medication_bp.route('/orders/<int:order_id>/hold', methods=['POST'])
@role_required('nurse')
def hold_order_dose(order_id):
    user = get_current_authenticated_user()
    payload = dict(request.get_json(silent=True) or {})
    payload['order_id'] = order_id
    mar, err = MedicationService.record_mar(payload, user, forced_status='held')
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': mar, 'message': 'Medication marked as held.'}), 201


@medication_bp.route('/orders/<int:order_id>/refuse', methods=['POST'])
@role_required('nurse')
def refuse_order_dose(order_id):
    user = get_current_authenticated_user()
    payload = dict(request.get_json(silent=True) or {})
    payload['order_id'] = order_id
    mar, err = MedicationService.record_mar(payload, user, forced_status='refused')
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': mar, 'message': 'Medication marked as refused.'}), 201


@medication_bp.route('/orders/<int:order_id>/omit', methods=['POST'])
@role_required('nurse')
def omit_order_dose(order_id):
    user = get_current_authenticated_user()
    payload = dict(request.get_json(silent=True) or {})
    payload['order_id'] = order_id
    mar, err = MedicationService.record_mar(payload, user, forced_status='omitted')
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': mar, 'message': 'Medication marked as omitted.'}), 201


@medication_bp.route('/orders/<int:order_id>/delay', methods=['POST'])
@role_required('nurse')
def delay_order_dose(order_id):
    user = get_current_authenticated_user()
    payload = dict(request.get_json(silent=True) or {})
    payload['order_id'] = order_id
    mar, err = MedicationService.record_mar(payload, user, forced_status='delayed')
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': mar, 'message': 'Medication marked as delayed.'}), 201
