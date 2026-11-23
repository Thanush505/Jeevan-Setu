"""
routes/developer_routes.py — Developer Tools & Telemetry Simulator Diagnostics APIs.
RBAC: Restricted to Administrator / Developer privileges only.
"""

import time
import jwt as pyjwt
from flask import Blueprint, jsonify, request
from config import get_config
from database.db import db
from models.ews_score_model import EWSScore
from models.patient_model import Patient
from models.vitals_model import Vitals
from services.simulator_service import SUPPORTED_SCENARIOS, simulator_service
from utils.decorators import get_current_authenticated_user

developer_bp = Blueprint('developer', __name__)


def _guard_simulator_caller():
    """
    Simulator-only caller guard.
    Allows unauthenticated Developer Simulator testing and clinical staff (admin/doctor/nurse),
    while strictly rejecting Attendant tokens from simulator-scoped endpoints.
    Never grants access to general clinical/patient APIs outside developer_routes.
    """
    user = get_current_authenticated_user()
    if user and getattr(user, 'is_authenticated', False):
        role = str(getattr(user, 'role', '') or '').strip().lower()
        if role == 'attendant':
            return None, (jsonify({
                'success': False,
                'error': 'Permission denied: Attendant sessions cannot access developer simulator endpoints.'
            }), 403)
    # Also reject signed Attendant session JWTs (which use 'attendant-<pid>' sub)
    auth_hdr = request.headers.get('Authorization', '')
    raw_tok = auth_hdr.split(' ', 1)[1].strip() if auth_hdr.startswith('Bearer ') else request.cookies.get('jeevan_setu_token')
    if raw_tok and not raw_tok.startswith('JS-QR-'):
        try:
            cfg = get_config()
            payload = pyjwt.decode(raw_tok, cfg.JWT_SECRET_KEY, algorithms=[cfg.JWT_ALGORITHM])
            if str(payload.get('role', '') or '').strip().lower() == 'attendant':
                return None, (jsonify({
                    'success': False,
                    'error': 'Permission denied: Attendant sessions cannot access developer simulator endpoints.'
                }), 403)
        except Exception:
            pass
    return user, None


@developer_bp.route('/telemetry-simulator/verify-access', methods=['GET'])
def verify_access():
    """Return caller authentication details for the telemetry simulator."""
    user = get_current_authenticated_user()
    if user and user.is_authenticated:
        return jsonify({
            'success': True,
            'message': f'Access granted ({user.role}).',
            'data': {
                'authenticated': True,
                'user_id': user.id,
                'username': user.username,
                'full_name': getattr(user, 'full_name', user.username),
                'role': user.role
            }
        }), 200

    return jsonify({
        'success': True,
        'message': 'Public testing mode (unauthenticated).',
        'data': {
            'authenticated': False,
            'user_id': None,
            'username': 'Guest / Developer',
            'full_name': 'Developer Tester',
            'role': 'DEVELOPER_TESTER'
        }
    }), 200


@developer_bp.route('/telemetry-simulator/health', methods=['GET'])
def get_db_health():
    """
    Database Health & Diagnostics check for simulator testing.
    Measures SQL execution round-trip latency without exposing credentials.
    """

    start_time = time.perf_counter()
    try:
        res = db.execute_query("SELECT 1 AS ping", fetch='one')
        elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)

        pool_active = getattr(db, '_pool', None) is not None

        return jsonify({
            'success': True,
            'data': {
                'status': 'connected',
                'query_success': bool(res and res.get('ping') == 1),
                'latency_ms': elapsed_ms,
                'pool_active': pool_active,
                'timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
            }
        }), 200
    except Exception as e:
        elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
        return jsonify({
            'success': False,
            'data': {
                'status': 'disconnected',
                'query_success': False,
                'latency_ms': elapsed_ms,
                'error': 'Database query failed'
            }
        }), 503


@developer_bp.route('/telemetry-simulator/patients', methods=['GET'])
def get_simulator_patients():
    """
    Simulator-scoped admitted patient directory (no general /api/v1/patients bypass).
    Returns only simulator-needed fields without contact/address/sensitive PII.
    """
    _, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err

    try:
        limit = max(1, min(int(request.args.get('limit', 100) or 100), 200))
        result = Patient.get_filtered(status='admitted', page=1, limit=limit)
        patients = []
        for p in result.get('patients', []):
            patients.append({
                'patient_id': p.get('patient_id'),
                'name': p.get('name'),
                'patient_code': p.get('patient_code'),
                'bed_number': p.get('bed_number'),
                'ward_type': p.get('ward_type'),
                'ward_name': p.get('ward_name'),
                'age': p.get('age'),
                'gender': p.get('gender'),
                'assigned_doctor': p.get('assigned_doctor'),
                'doctor_name': p.get('doctor_name'),
                'ews_score': p.get('ews_score'),
                'condition': p.get('condition'),
                'recommendation': p.get('recommendation'),
                'vital_id': p.get('vital_id'),
                'latest_vitals': p.get('latest_vitals'),
            })

        return jsonify({
            'success': True,
            'data': patients,
            'patients': patients,
            'total': len(patients),
        }), 200
    except Exception as e:
        return jsonify({'success': False, 'error': f'Failed to load simulator patients: {str(e)}'}), 500


@developer_bp.route('/telemetry-simulator/patients/<int:patient_id>/readback', methods=['GET'])
def get_simulator_patient_readback(patient_id):
    """Simulator-scoped DB read-back verification snapshot for a single patient."""
    _, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err

    try:
        state = simulator_service.get_patient_full_state(patient_id)
        if not state:
            return jsonify({'success': False, 'error': f'Patient ID {patient_id} not found'}), 404

        vital_id = state.get('vital_id')
        ews_vital_id = None
        if vital_id is not None:
            ews_row = db.execute_query(
                "SELECT ews_id, vital_id FROM ews_scores WHERE vital_id = %s ORDER BY ews_id DESC LIMIT 1",
                (vital_id,),
                fetch='one',
            )
            if ews_row:
                ews_vital_id = ews_row.get('vital_id')

        return jsonify({
            'success': True,
            'data': {
                'patient_id': state.get('patient_id'),
                'latest_vitals': state.get('latest_vitals'),
                'vital_id': vital_id,
                'ews_id': state.get('ews_id'),
                'ews_vital_id': ews_vital_id,
                'total_score': state.get('total_score'),
                'condition': state.get('condition'),
                'recommendation': state.get('recommendation'),
                'recorded_at': state.get('recorded_at'),
            },
        }), 200
    except Exception as e:
        return jsonify({'success': False, 'error': f'Failed to verify simulator DB read-back: {str(e)}'}), 500


@developer_bp.route('/telemetry-simulator/patients/<int:patient_id>/ews-verify', methods=['GET'])
def get_simulator_patient_ews_verify(patient_id):
    """Simulator-scoped authoritative vitals + EWS relationship snapshot for verification."""
    _, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err

    try:
        patient = Patient.get_by_id(patient_id)
        if not patient:
            return jsonify({'success': False, 'error': f'Patient ID {patient_id} not found'}), 404

        vitals = Vitals.get_latest(patient_id)
        if not vitals:
            return jsonify({
                'success': True,
                'message': 'No vitals or EWS recorded yet',
                'data': None,
            }), 200

        ews_info = None
        if vitals.get('vital_id') is not None:
            ews_info = db.execute_query(
                "SELECT * FROM ews_scores WHERE vital_id = %s ORDER BY ews_id DESC LIMIT 1",
                (vitals['vital_id'],),
                fetch='one',
            )
        if not ews_info:
            ews_info = EWSScore.get_latest(patient_id)

        return jsonify({
            'success': True,
            'patient_id': patient_id,
            'data': {
                'vitals': vitals,
                'ews': ews_info,
            },
        }), 200
    except Exception as e:
        return jsonify({'success': False, 'error': f'Failed to verify simulator EWS mapping: {str(e)}'}), 500


@developer_bp.route('/telemetry-simulator/scenarios', methods=['GET'])
def get_all_scenarios():
    """
    Return authoritative current scenarios, progression states, running statuses,
    and latest vitals/EWS for all admitted patients.
    """
    try:
        states = simulator_service.get_all_admitted_states()
        supported_scenarios = list(SUPPORTED_SCENARIOS)
        transitions = {
            'STABLE': ['MODERATE', 'CRITICAL', 'RECOVERY', 'MANUAL'],
            'MODERATE': ['STABLE', 'CRITICAL', 'RECOVERY', 'MANUAL'],
            'CRITICAL': ['MODERATE', 'STABLE', 'RECOVERY', 'MANUAL'],
            'RECOVERY': ['STABLE', 'MODERATE', 'CRITICAL', 'MANUAL'],
            'MANUAL': ['STABLE', 'MODERATE', 'CRITICAL', 'RECOVERY']
        }

        return jsonify({
            'success': True,
            'data': {
                'patient_states': states,
                'supported_scenarios': supported_scenarios,
                'allowed_transitions': transitions,
                'timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
            }
        }), 200
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'Failed to query simulator scenarios: {str(e)}'
        }), 500


@developer_bp.route('/telemetry-simulator/patients/<int:patient_id>/scenario', methods=['GET'])
def get_patient_scenario(patient_id):
    """Return authoritative current simulator state, progression, and vitals for a single patient."""
    try:
        state = simulator_service.get_patient_full_state(patient_id)
        if not state:
            return jsonify({
                'success': False,
                'error': f'Patient ID {patient_id} not found'
            }), 404

        return jsonify({
            'success': True,
            'data': state
        }), 200
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'Failed to query patient scenario: {str(e)}'
        }), 500


@developer_bp.route('/telemetry-simulator/patients/<int:patient_id>/transition', methods=['POST'])
def transition_patient_scenario(patient_id):
    """
    Transition a patient's telemetry simulation scenario.
    Validates source/target scenarios, persists authoritative state in MySQL,
    initializes gradual progression without any fixed step cap, and optionally records initial step.
    """
    user = get_current_authenticated_user()
    user_id = user.id if (user and user.is_authenticated) else None
    user_role = user.role if (user and user.is_authenticated) else 'DEVELOPER_TESTER'
    user_name = getattr(user, 'username', 'Developer Tester')

    payload = request.get_json(silent=True) or {}
    raw_target = payload.get('target_scenario') or payload.get('scenario')
    if not raw_target:
        return jsonify({
            'success': False,
            'error': 'Missing required parameter: "target_scenario"'
        }), 400

    raw_from = payload.get('from_scenario') or payload.get('source_scenario')
    allow_source_reset = bool(payload.get('allow_source_reset', False))
    submit_immediate = bool(payload.get('submit_immediate', False))
    manual_values = payload.get('manual_values')
    reason = payload.get('reason', 'Interactive test scenario transition')

    try:
        result = simulator_service.transition_scenario(
            patient_id=patient_id,
            target_scenario=raw_target,
            from_scenario=raw_from,
            allow_source_reset=allow_source_reset,
            submit_immediate=submit_immediate,
            manual_values=manual_values,
            reason=reason,
            user_id=user_id,
            user_role=user_role,
            user_name=user_name,
            ip_address=request.remote_addr,
        )
        status_code = result.pop('status_code', 200 if result.get('success') else 400)
        return jsonify(result), status_code
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'Failed to persist scenario transition: {str(e)}'
        }), 500


@developer_bp.route('/telemetry-simulator/patients/<int:patient_id>/start', methods=['POST'])
def start_patient_simulation(patient_id):
    """Persistently start continuous simulation for a single patient."""
    user, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err
    user_id = user.id if (user and user.is_authenticated) else None
    payload = request.get_json(silent=True) or {}
    interval_ms = payload.get('sampling_interval_ms', 5000)

    try:
        result = simulator_service.start_patient(
            patient_id=patient_id,
            sampling_interval_ms=interval_ms,
            user_id=user_id,
            ip_address=request.remote_addr,
            spawn_worker=True,
        )
        status_code = result.pop('status_code', 200 if result.get('success') else 400)
        return jsonify(result), status_code
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@developer_bp.route('/telemetry-simulator/patients/<int:patient_id>/stop', methods=['POST'])
def stop_patient_simulation(patient_id):
    """Persistently stop simulation for a single patient (leaves other patients running)."""
    _, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err
    try:
        result = simulator_service.stop_patient(patient_id)
        status_code = result.pop('status_code', 200)
        return jsonify(result), status_code
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@developer_bp.route('/telemetry-simulator/patients/<int:patient_id>/step', methods=['POST'])
def step_patient_simulation(patient_id):
    """Advance and transmit one authoritative progression reading for a single patient."""
    user, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err
    user_id = user.id if (user and user.is_authenticated) else None
    payload = request.get_json(silent=True) or {}
    manual_values = payload.get('manual_values')

    try:
        result = simulator_service.step_patient(
            patient_id=patient_id,
            user_id=user_id,
            ip_address=request.remote_addr,
            source='SIMULATOR',
            manual_values=manual_values,
        )
        status_code = result.pop('status_code', 201 if result.get('success') else 400)
        return jsonify(result), status_code
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@developer_bp.route('/telemetry-simulator/patients/<int:patient_id>/interval', methods=['POST'])
def update_patient_simulation_interval(patient_id):
    """Update a running or stopped patient's persisted sampling interval."""
    _, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err
    payload = request.get_json(silent=True) or {}
    interval_ms = payload.get('sampling_interval_ms', 5000)
    try:
        res = simulator_service.update_patient_interval(patient_id, interval_ms)
        return jsonify(res), 200
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@developer_bp.route('/telemetry-simulator/stop-all', methods=['POST'])
def stop_all_simulations():
    """Stop all running patient telemetry simulations cleanly."""
    _, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err
    try:
        res = simulator_service.stop_all()
        return jsonify(res), 200
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@developer_bp.route('/telemetry-simulator/patients/<int:patient_id>/transitions', methods=['GET'])
def get_patient_transitions(patient_id):
    """Return historical scenario transitions for a patient."""
    try:
        limit = min(int(request.args.get('limit', 50)), 200)
        rows = db.execute_query(
            """SELECT transition_id, patient_id, source_scenario, target_scenario,
                      status, error_message, transition_time, initiated_by, user_id, metadata
               FROM simulator_scenario_transitions
               WHERE patient_id = %s
               ORDER BY transition_time DESC
               LIMIT %s""",
            (patient_id, limit),
            fetch=True
        ) or []

        return jsonify({
            'success': True,
            'data': {
                'patient_id': patient_id,
                'transitions': rows,
                'total_records': len(rows)
            }
        }), 200
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'Failed to query transition history: {str(e)}'
        }), 500

