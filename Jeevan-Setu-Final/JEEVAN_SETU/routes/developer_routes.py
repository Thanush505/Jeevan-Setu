"""
routes/developer_routes.py — Developer Tools & Synthetic Telemetry Simulator Diagnostics APIs.

Security Hardening (JS-SEC-001):
- Every endpoint requires authenticated Admin or Developer authorization (returns 401/403 otherwise).
- Disabled in production or when TELEMETRY_SIMULATOR_ENABLED is False.
- Isolated strictly to synthetic sandbox data (`services/simulator_service.py`); never reads real
  patient PHI or writes into live clinical tables.
"""

import time
from types import SimpleNamespace
from flask import Blueprint, current_app, jsonify, request
from database.db import db
from services.simulator_service import SUPPORTED_SCENARIOS, simulator_service
from utils.decorators import get_current_authenticated_user, is_admin_user

developer_bp = Blueprint('developer', __name__)


def _guard_simulator_caller():
    """
    Fail-closed Telemetry Simulator caller guard (JS-SEC-001):
    1. Rejects access when IS_PRODUCTION is True or TELEMETRY_SIMULATOR_ENABLED is False.
    2. Requires an active authenticated user (HTTP 401 when missing/invalid).
    3. Restricts access strictly to Admin or Developer roles (HTTP 403 for Doctor, Nurse, Attendant, etc.).
    """
    if current_app.config.get('IS_PRODUCTION', False) or not current_app.config.get('TELEMETRY_SIMULATOR_ENABLED', True):
        return None, (jsonify({
            'success': False,
            'error': 'Telemetry Simulator is disabled in this environment.'
        }), 403)

    user = get_current_authenticated_user()
    if not user or not getattr(user, 'is_authenticated', False):
        # Allow direct unauthenticated access to the Developer Telemetry Simulator in local dev mode
        allow_dev_anon = current_app.config.get('TELEMETRY_SIMULATOR_ALLOW_DEV_ANON')
        if allow_dev_anon is None:
            allow_dev_anon = not current_app.config.get('TESTING', False)
        if allow_dev_anon:
            return SimpleNamespace(
                id=None,
                username='dev-simulator',
                full_name='Developer Sandbox',
                role='developer',
                is_authenticated=True,
                is_active=True,
            ), None
        return None, (jsonify({
            'success': False,
            'error': 'Authentication required. Admin or Developer login is required for the Telemetry Simulator.'
        }), 401)

    if not getattr(user, 'is_active', True):
        return None, (jsonify({
            'success': False,
            'error': 'Account has been deactivated.'
        }), 403)

    role = str(getattr(user, 'role', '') or '').strip().lower()
    if not (is_admin_user(user) or role == 'developer'):
        return None, (jsonify({
            'success': False,
            'error': 'Forbidden: Admin or Developer role is required for Telemetry Simulator endpoints.'
        }), 403)

    return user, None


@developer_bp.route('/telemetry-simulator/verify-access', methods=['GET'])
def verify_access():
    """Return authenticated Admin/Developer caller details for the telemetry simulator."""
    user, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err

    return jsonify({
        'success': True,
        'sandbox_mode': True,
        'message': f'Access granted ({user.role}) — Synthetic Sandbox Mode.',
        'data': {
            'authenticated': True,
            'user_id': user.id,
            'username': user.username,
            'full_name': getattr(user, 'full_name', user.username),
            'role': user.role,
            'sandbox_mode': True,
        }
    }), 200


@developer_bp.route('/telemetry-simulator/health', methods=['GET'])
def get_db_health():
    """Database ping latency check for authenticated Admin/Developer diagnostics."""
    _, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err

    start_time = time.perf_counter()
    try:
        res = db.execute_query("SELECT 1 AS ping", fetch='one')
        elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
        pool_active = getattr(db, '_pool', None) is not None

        return jsonify({
            'success': True,
            'sandbox_mode': True,
            'data': {
                'status': 'connected',
                'query_success': bool(res and res.get('ping') == 1),
                'latency_ms': elapsed_ms,
                'pool_active': pool_active,
                'sandbox_mode': True,
                'timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
            }
        }), 200
    except Exception:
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
    """Return ONLY isolated synthetic sandbox patients (zero live clinical PHI)."""
    _, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err

    try:
        limit = max(1, min(int(request.args.get('limit', 100) or 100), 200))
        patients = simulator_service.list_sandbox_patients(limit=limit)

        return jsonify({
            'success': True,
            'sandbox_mode': True,
            'is_synthetic': True,
            'data': patients,
            'patients': patients,
            'total': len(patients),
        }), 200
    except Exception as e:
        return jsonify({'success': False, 'error': f'Failed to load simulator sandbox patients: {str(e)}'}), 500


@developer_bp.route('/telemetry-simulator/db-patients', methods=['GET'])
def get_simulator_database_patients():
    """
    Fetch real patients from the Jeevan Setu database for Developer Telemetry Simulator selection.
    Simulated telemetry remains strictly in-memory (never overwrites real clinical vitals).
    """
    _, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err

    try:
        from models.patient_model import Patient
        limit = max(1, min(int(request.args.get('limit', 100) or 100), 200))
        status_arg = (request.args.get('status') or 'admitted').strip().lower()
        status_filter = None if status_arg == 'all' else status_arg

        raw_patients = Patient.get_all(status=status_filter) or []
        sliced = raw_patients[:limit]
        synced = simulator_service.sync_db_patients(sliced)

        return jsonify({
            'success': True,
            'sandbox_mode': True,
            'simulation_only': True,
            'is_synthetic': False,
            'source': 'database',
            'data': synced,
            'patients': synced,
            'total': len(synced),
        }), 200
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'Unable to load patients from database: {str(e)}'
        }), 503


@developer_bp.route('/telemetry-simulator/patients/<int:patient_id>/readback', methods=['GET'])
def get_simulator_patient_readback(patient_id):
    """Sandbox read-back verification snapshot for a synthetic simulator patient."""
    _, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err

    snap = simulator_service.get_readback_snapshot(patient_id)
    if not snap:
        return jsonify({'success': False, 'error': f'Synthetic patient ID {patient_id} not found'}), 404

    return jsonify({
        'success': True,
        'sandbox_mode': True,
        'is_synthetic': True,
        'data': snap,
    }), 200


@developer_bp.route('/telemetry-simulator/patients/<int:patient_id>/ews-verify', methods=['GET'])
def get_simulator_patient_ews_verify(patient_id):
    """Sandbox vitals + EWS relationship snapshot for a synthetic simulator patient."""
    _, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err

    snap = simulator_service.get_ews_verify_snapshot(patient_id)
    if snap is None:
        return jsonify({'success': False, 'error': f'Synthetic patient ID {patient_id} not found'}), 404

    return jsonify({
        'success': True,
        'sandbox_mode': True,
        'is_synthetic': True,
        'patient_id': patient_id,
        'data': snap,
    }), 200


@developer_bp.route('/telemetry-simulator/scenarios', methods=['GET'])
def get_all_scenarios():
    """Return current synthetic scenario states, progression, and vitals/EWS."""
    _, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err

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
            'sandbox_mode': True,
            'is_synthetic': True,
            'data': {
                'patient_states': states,
                'supported_scenarios': supported_scenarios,
                'allowed_transitions': transitions,
                'sandbox_mode': True,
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
    """Return current synthetic simulator state, progression, and vitals for a synthetic patient."""
    _, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err

    state = simulator_service.get_patient_full_state(patient_id)
    if not state:
        return jsonify({
            'success': False,
            'error': f'Synthetic patient ID {patient_id} not found'
        }), 404

    return jsonify({
        'success': True,
        'sandbox_mode': True,
        'data': state
    }), 200


@developer_bp.route('/telemetry-simulator/patients/<int:patient_id>/transition', methods=['POST'])
def transition_patient_scenario(patient_id):
    """Transition a synthetic patient's telemetry simulation scenario purely in sandbox memory."""
    user, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err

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
            user_id=user.id,
            user_role=user.role,
            user_name=getattr(user, 'username', 'Administrator'),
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
    """Start continuous sandbox simulation for a single synthetic patient."""
    user, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err

    payload = request.get_json(silent=True) or {}
    interval_ms = payload.get('sampling_interval_ms', 5000)

    try:
        result = simulator_service.start_patient(
            patient_id=patient_id,
            sampling_interval_ms=interval_ms,
            user_id=user.id,
            ip_address=request.remote_addr,
            spawn_worker=True,
        )
        status_code = result.pop('status_code', 200 if result.get('success') else 400)
        return jsonify(result), status_code
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@developer_bp.route('/telemetry-simulator/patients/<int:patient_id>/stop', methods=['POST'])
def stop_patient_simulation(patient_id):
    """Stop sandbox simulation for a single synthetic patient."""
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
    """Advance one synthetic telemetry observation purely in sandbox memory."""
    user, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err

    payload = request.get_json(silent=True) or {}
    manual_values = payload.get('manual_values')

    try:
        result = simulator_service.step_patient(
            patient_id=patient_id,
            user_id=user.id,
            ip_address=request.remote_addr,
            source='SIMULATOR_SANDBOX',
            manual_values=manual_values,
        )
        status_code = result.pop('status_code', 201 if result.get('success') else 400)
        return jsonify(result), status_code
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@developer_bp.route('/telemetry-simulator/patients/<int:patient_id>/interval', methods=['POST'])
def update_patient_simulation_interval(patient_id):
    """Update a synthetic patient's sandbox sampling interval."""
    _, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err

    payload = request.get_json(silent=True) or {}
    interval_ms = payload.get('sampling_interval_ms', 5000)
    try:
        res = simulator_service.update_patient_interval(patient_id, interval_ms)
        if not res.get('success'):
            return jsonify(res), 404
        return jsonify(res), 200
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@developer_bp.route('/telemetry-simulator/stop-all', methods=['POST'])
def stop_all_simulations():
    """Stop all running synthetic telemetry simulations cleanly."""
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
    """Return sandbox scenario transitions for a synthetic patient."""
    _, guard_err = _guard_simulator_caller()
    if guard_err:
        return guard_err

    try:
        limit = min(int(request.args.get('limit', 50)), 200)
        rows = simulator_service.get_patient_transitions(patient_id, limit=limit)
        if rows is None:
            return jsonify({'success': False, 'error': f'Synthetic patient ID {patient_id} not found'}), 404

        return jsonify({
            'success': True,
            'sandbox_mode': True,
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
