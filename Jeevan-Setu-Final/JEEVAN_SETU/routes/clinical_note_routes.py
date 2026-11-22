"""
routes/clinical_note_routes.py — Authorized Nursing & Clinical Notes REST APIs.
"""

from flask import Blueprint, jsonify, request
from services import clinical_note_service
from utils.decorators import role_required, get_current_authenticated_user

clinical_note_bp = Blueprint('clinical_note', __name__)


@clinical_note_bp.route('/summary', methods=['GET'])
@role_required('nurse', 'doctor', 'admin')
def notes_summary():
    """Return real database summary metrics scoped to the authenticated user."""
    user = get_current_authenticated_user()
    data = clinical_note_service.get_summary_metrics(user)
    return jsonify({'success': True, 'data': data}), 200


@clinical_note_bp.route('', methods=['GET'])
@clinical_note_bp.route('/', methods=['GET'])
@role_required('nurse', 'doctor', 'admin')
def list_notes():
    """List authorized notes for a specific patient, newest first."""
    user = get_current_authenticated_user()
    patient_id = request.args.get('patient_id')
    if not patient_id:
        return jsonify({'success': False, 'error': 'patient_id query parameter is required.'}), 400
    try:
        patient_id = int(patient_id)
    except (TypeError, ValueError):
        return jsonify({'success': False, 'error': 'Invalid patient_id.'}), 400

    note_type = request.args.get('note_type', 'all')
    search = request.args.get('search', '')
    status = request.args.get('status', 'all')

    notes, err = clinical_note_service.list_patient_notes(
        patient_id=patient_id,
        user=user,
        note_type=note_type,
        search=search,
        status=status,
    )
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': notes}), 200


@clinical_note_bp.route('', methods=['POST'])
@clinical_note_bp.route('/', methods=['POST'])
@role_required('nurse', 'doctor', 'admin')
def create_or_submit_note():
    """Create a draft or submit a finalized nursing note for an authorized patient."""
    user = get_current_authenticated_user()
    payload = request.get_json(silent=True) or {}
    note, err = clinical_note_service.save_nursing_note(payload, user)
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': note}), 201


@clinical_note_bp.route('/<int:note_id>', methods=['PUT', 'PATCH'])
@role_required('nurse', 'doctor', 'admin')
def update_draft_note(note_id):
    """Update an existing draft note (or finalize it). Finalized notes are locked."""
    user = get_current_authenticated_user()
    payload = request.get_json(silent=True) or {}
    payload['note_id'] = note_id
    note, err = clinical_note_service.save_nursing_note(payload, user)
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'data': note}), 200


@clinical_note_bp.route('/<int:note_id>', methods=['DELETE'])
@role_required('nurse', 'doctor', 'admin')
def delete_draft_note_route(note_id):
    """Delete an unpublished draft authored by the current user."""
    user = get_current_authenticated_user()
    ok, err = clinical_note_service.delete_draft_note(note_id, user)
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({'success': True, 'message': 'Draft deleted.'}), 200
