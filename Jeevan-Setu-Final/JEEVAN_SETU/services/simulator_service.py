"""
services/simulator_service.py — Authoritative Backend Telemetry Simulator Service.

Provides:
- Per-patient persistent scenario & progression state stored in MySQL
  (`simulator_patient_states`, `simulator_scenario_transitions`, `system_settings`)
- Thread-safe per-patient locking (`RLock`) to prevent concurrent race conditions
  or duplicate transmissions
- Continuous gradual vital sign progression without any fixed step cap
- Single-worker-per-patient background simulation loop (Start / Stop / Step)
- Direct delegation to the authoritative vitals/EWS/decision pipeline
  (`services/vitals_ingestion_service.py`)
"""

import json
import logging
import random
import threading
import time
import uuid

from database.db import db
from models.audit_log_model import AuditLog
from models.patient_model import Patient
from models.vitals_model import Vitals
from services.decision_service import evaluate
from services.vitals_ingestion_service import ingest_patient_vitals

logger = logging.getLogger(__name__)

SUPPORTED_SCENARIOS = ('STABLE', 'MODERATE', 'CRITICAL', 'RECOVERY', 'MANUAL')

SCENARIO_PROFILES = {
    'STABLE': {
        'target': {'hr': 74.0, 'rr': 16.0, 'sbp': 120.0, 'temp': 36.8},
        'step': {'hr': 5.5, 'rr': 1.3, 'sbp': 4.5, 'temp': 0.28},
        'steady_bounds': {'hr': (64.0, 84.0), 'rr': (13.0, 19.0), 'sbp': (108.0, 132.0), 'temp': (36.4, 37.2)},
        'noise': {'hr': 1.1, 'rr': 0.4, 'sbp': 1.5, 'temp': 0.05},
    },
    'MODERATE': {
        'target': {'hr': 100.0, 'rr': 22.4, 'sbp': 110.0, 'temp': 38.2},
        'step': {'hr': 4.5, 'rr': 1.1, 'sbp': 2.0, 'temp': 0.25},
        'steady_bounds': {'hr': (93.0, 107.0), 'rr': (21.2, 23.6), 'sbp': (104.0, 116.0), 'temp': (37.6, 38.5)},
        'noise': {'hr': 1.2, 'rr': 0.35, 'sbp': 1.2, 'temp': 0.05},
    },
    'CRITICAL': {
        'target': {'hr': 146.0, 'rr': 33.0, 'sbp': 60.0, 'temp': 39.8},
        'step': {'hr': 8.5, 'rr': 2.0, 'sbp': 7.0, 'temp': 0.35},
        'steady_bounds': {'hr': (136.0, 158.0), 'rr': (29.0, 37.0), 'sbp': (52.0, 67.0), 'temp': (39.3, 40.3)},
        'noise': {'hr': 2.0, 'rr': 0.8, 'sbp': 1.8, 'temp': 0.08},
    },
    'RECOVERY': {
        'target': {'hr': 76.0, 'rr': 16.0, 'sbp': 118.0, 'temp': 36.8},
        'step': {'hr': 6.5, 'rr': 1.5, 'sbp': 5.5, 'temp': 0.25},
        'steady_bounds': {'hr': (66.0, 84.0), 'rr': (13.0, 19.0), 'sbp': (110.0, 128.0), 'temp': (36.5, 37.1)},
        'noise': {'hr': 1.0, 'rr': 0.35, 'sbp': 1.3, 'temp': 0.04},
    },
    'MANUAL': {
        'target': {'hr': 75.0, 'rr': 16.0, 'sbp': 120.0, 'temp': 36.8},
        'step': {'hr': 6.0, 'rr': 1.5, 'sbp': 5.0, 'temp': 0.25},
        'steady_bounds': {'hr': (35.0, 200.0), 'rr': (6.0, 55.0), 'sbp': (40.0, 220.0), 'temp': (34.0, 42.0)},
        'noise': {'hr': 0.0, 'rr': 0.0, 'sbp': 0.0, 'temp': 0.0},
    },
}

PHYS_SAFETY_BOUNDS = {
    'hr': (35.0, 200.0),
    'rr': (6.0, 55.0),
    'sbp': (40.0, 220.0),
    'temp': (34.0, 42.0),
}


def normalize_scenario(name):
    if not name:
        return 'STABLE'
    s = str(name).strip().upper()
    if s in ('GRADUAL_DETERIORATION', 'DETERIORATION'):
        return 'MODERATE'
    return s


def _clamp(val, low, high):
    return max(low, min(high, val))


def _setting_key(patient_id):
    return f'sim_p_{int(patient_id)}'


class TelemetrySimulatorService:
    """Thread-safe singleton simulator managing per-patient states and workers."""

    def __init__(self):
        self._global_lock = threading.Lock()
        self._patient_locks = {}
        self._workers = {}
        self._active_tokens = {}
        self._runtime_cache = {}
        self._manual_targets = {}

    def _get_lock(self, patient_id):
        pid = int(patient_id)
        with self._global_lock:
            if pid not in self._patient_locks:
                self._patient_locks[pid] = threading.RLock()
            return self._patient_locks[pid]

    def _load_persisted_runtime(self, patient_id):
        pid = int(patient_id)
        row = db.execute_query(
            "SELECT setting_value FROM system_settings WHERE setting_key = %s",
            (_setting_key(pid),),
            fetch='one',
        )
        if row and row.get('setting_value'):
            try:
                data = json.loads(row['setting_value'])
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
        return None

    def _save_persisted_runtime(self, patient_id, state):
        pid = int(patient_id)
        payload = {
            'run': 1 if state.get('run') else 0,
            'ms': max(500, int(state.get('ms') or 5000)),
            'prog': 1 if state.get('prog') else 0,
            'from': normalize_scenario(state.get('from') or 'STABLE'),
            'hr': round(float(state.get('hr', 74.0)), 1),
            'rr': round(float(state.get('rr', 16.0)), 1),
            'sbp': round(float(state.get('sbp', 120.0)), 1),
            't': round(float(state.get('t', 36.8)), 1),
            'k': int(state.get('k', 0)),
        }
        val_str = json.dumps(payload, separators=(',', ':'))
        if len(val_str) > 250:
            # Keep compact inside VARCHAR(255)
            val_str = json.dumps({
                'run': payload['run'],
                'ms': payload['ms'],
                'prog': payload['prog'],
                'from': payload['from'][:12],
                'hr': payload['hr'],
                'rr': payload['rr'],
                'sbp': payload['sbp'],
                't': payload['t'],
                'k': payload['k'],
            }, separators=(',', ':'))

        db.execute_query(
            """INSERT INTO system_settings (setting_key, setting_value, updated_by_name)
               VALUES (%s, %s, 'Telemetry Simulator')
               ON DUPLICATE KEY UPDATE
               setting_value = VALUES(setting_value),
               updated_by_name = 'Telemetry Simulator'""",
            (_setting_key(pid), val_str),
        )
        self._runtime_cache[pid] = dict(payload)
        return payload

    def _get_or_init_runtime(self, patient_id, db_scenario=None):
        pid = int(patient_id)
        with self._get_lock(pid):
            if db_scenario is None:
                st_row = db.execute_query(
                    "SELECT current_scenario, previous_scenario FROM simulator_patient_states WHERE patient_id = %s",
                    (pid,),
                    fetch='one',
                )
                db_scenario = normalize_scenario(st_row['current_scenario']) if st_row else 'STABLE'
            else:
                db_scenario = normalize_scenario(db_scenario)

            rt = self._load_persisted_runtime(pid)
            if rt is None:
                latest = Vitals.get_latest(pid)
                if latest and latest.get('heart_rate') is not None:
                    hr = float(latest['heart_rate'])
                    rr = float(latest.get('respiratory_rate') or 16.0)
                    sbp = float(latest.get('blood_pressure_sys') or 120.0)
                    temp = float(latest.get('temperature') or 36.8)
                else:
                    tgt = SCENARIO_PROFILES.get(db_scenario, SCENARIO_PROFILES['STABLE'])['target']
                    hr, rr, sbp, temp = tgt['hr'], tgt['rr'], tgt['sbp'], tgt['temp']
                rt = {
                    'run': 0,
                    'ms': 5000,
                    'prog': 0,
                    'from': db_scenario,
                    'hr': round(hr, 1),
                    'rr': round(rr, 1),
                    'sbp': round(sbp, 1),
                    't': round(temp, 1),
                    'k': 0,
                }
                self._save_persisted_runtime(pid, rt)
            else:
                self._runtime_cache[pid] = dict(rt)
            return dict(rt), db_scenario

    def _get_target_for(self, patient_id, scenario):
        scen = normalize_scenario(scenario)
        if scen == 'MANUAL' and int(patient_id) in self._manual_targets:
            return dict(self._manual_targets[int(patient_id)])
        return dict(SCENARIO_PROFILES.get(scen, SCENARIO_PROFILES['STABLE'])['target'])

    def _compute_next_vitals(self, patient_id, rt, scenario):
        scen = normalize_scenario(scenario)
        prof = SCENARIO_PROFILES.get(scen, SCENARIO_PROFILES['STABLE'])
        target = self._get_target_for(patient_id, scen)
        steps = prof['step']
        noise = prof['noise']
        steady_bounds = prof['steady_bounds']

        cur = {
            'hr': float(rt.get('hr', target['hr'])),
            'rr': float(rt.get('rr', target['rr'])),
            'sbp': float(rt.get('sbp', target['sbp'])),
            'temp': float(rt.get('t', target['temp'])),
        }

        is_progressing = bool(rt.get('prog'))
        # Check if still meaningfully away from target scenario profile
        diffs = {
            'hr': target['hr'] - cur['hr'],
            'rr': target['rr'] - cur['rr'],
            'sbp': target['sbp'] - cur['sbp'],
            'temp': target['temp'] - cur['temp'],
        }

        tolerances = {'hr': 2.5, 'rr': 0.8, 'sbp': 3.0, 'temp': 0.15}
        far_from_target = any(abs(diffs[k]) > tolerances[k] for k in diffs)

        new_vals = {}
        if is_progressing or far_from_target:
            # Smooth continuous step-rate progression toward target without premature target-range clamping
            for k in ('hr', 'rr', 'sbp', 'temp'):
                d = diffs[k]
                max_delta = steps[k]
                if abs(d) <= max_delta:
                    moved = target[k]
                else:
                    direction = 1.0 if d > 0 else -1.0
                    jitter = random.uniform(-noise[k] * 0.3, noise[k] * 0.3) if noise[k] > 0 else 0.0
                    moved = cur[k] + direction * max_delta + jitter
                lo, hi = PHYS_SAFETY_BOUNDS[k]
                new_vals[k] = round(_clamp(moved, lo, hi), 1)

            still_progressing = any(abs(target[k] - new_vals[k]) > tolerances[k] for k in ('hr', 'rr', 'sbp', 'temp'))
        else:
            # Steady realistic fluctuation inside target scenario profile indefinitely
            for k in ('hr', 'rr', 'sbp', 'temp'):
                d = target[k] - cur[k]
                pull = d * 0.25
                jitter = random.uniform(-noise[k], noise[k]) if noise[k] > 0 else 0.0
                lo, hi = steady_bounds[k]
                new_vals[k] = round(_clamp(cur[k] + pull + jitter, lo, hi), 1)
            still_progressing = False

        rt['hr'] = new_vals['hr']
        rt['rr'] = new_vals['rr']
        rt['sbp'] = new_vals['sbp']
        rt['t'] = new_vals['temp']
        rt['prog'] = 1 if still_progressing else 0
        rt['k'] = int(rt.get('k', 0)) + 1
        return new_vals, rt

    def get_patient_full_state(self, patient_id):
        pid = int(patient_id)
        patient = Patient.get_by_id(pid)
        if not patient:
            return None

        with self._get_lock(pid):
            st_row = db.execute_query(
                """SELECT current_scenario, previous_scenario, transition_status, last_transition_time
                   FROM simulator_patient_states WHERE patient_id = %s""",
                (pid,),
                fetch='one',
            )
            curr_scen = normalize_scenario(st_row['current_scenario']) if st_row else 'STABLE'
            prev_scen = normalize_scenario(st_row['previous_scenario']) if (st_row and st_row.get('previous_scenario')) else None
            rt, _ = self._get_or_init_runtime(pid, curr_scen)

            worker = self._workers.get(pid)
            worker_alive = bool(worker and worker['thread'].is_alive())
            is_running = bool(rt.get('run')) and worker_alive

            # Query latest vitals + EWS synchronously from DB
            latest = Vitals.get_latest(pid)
            latest_vitals = None
            total_score = None
            condition = None
            recommendation = None
            vital_id = None
            ews_id = None
            recorded_at = None

            if latest:
                vital_id = latest.get('vital_id')
                recorded_at = str(latest['recorded_at']) if latest.get('recorded_at') else None
                latest_vitals = {
                    'heart_rate': latest.get('heart_rate'),
                    'respiratory_rate': latest.get('respiratory_rate'),
                    'systolic_bp': latest.get('blood_pressure_sys'),
                    'temperature': latest.get('temperature'),
                }
                ews_row = db.execute_query(
                    "SELECT ews_id, total_score FROM ews_scores WHERE vital_id = %s ORDER BY ews_id DESC LIMIT 1",
                    (vital_id,),
                    fetch='one',
                )
                ews_id = ews_row.get('ews_id') if ews_row else None
                total_score = ews_row['total_score'] if ews_row else latest.get('ews_score', 0)
                dec = evaluate(total_score or 0)
                condition = dec['condition']
                recommendation = dec['recommendation']

            return {
                'patient_id': pid,
                'name': patient.get('name'),
                'patient_code': patient.get('patient_code'),
                'bed_number': patient.get('bed_number'),
                'current_scenario': curr_scen,
                'previous_scenario': prev_scen,
                'from_scenario': rt.get('from') or prev_scen or curr_scen,
                'transition_status': st_row.get('transition_status', 'ACTIVE') if st_row else 'ACTIVE',
                'last_transition_time': str(st_row['last_transition_time']) if (st_row and st_row.get('last_transition_time')) else None,
                'is_running': bool(rt.get('run')),
                'worker_alive': worker_alive,
                'sampling_interval_ms': int(rt.get('ms') or 5000),
                'progression_phase': 'PROGRESSING' if rt.get('prog') else 'STEADY',
                'step_count': int(rt.get('k', 0)),
                'current_vitals': {
                    'heart_rate': rt.get('hr'),
                    'respiratory_rate': rt.get('rr'),
                    'systolic_bp': rt.get('sbp'),
                    'temperature': rt.get('t'),
                },
                'latest_vitals': latest_vitals,
                'vital_id': vital_id,
                'ews_id': ews_id,
                'total_score': total_score,
                'condition': condition,
                'recommendation': recommendation,
                'recorded_at': recorded_at,
            }

    def get_all_admitted_states(self):
        rows = db.execute_query(
            """SELECT p.patient_id, p.name, p.patient_code, p.bed_number, p.status,
                      COALESCE(s.current_scenario, 'STABLE') as current_scenario,
                      s.previous_scenario,
                      s.transition_status,
                      s.last_transition_time
               FROM patients p
               LEFT JOIN simulator_patient_states s ON p.patient_id = s.patient_id
               WHERE p.status = 'admitted'
               ORDER BY p.patient_id ASC""",
            fetch=True,
        ) or []

        # Batch fetch latest runtime settings for fast response
        rt_rows = db.execute_query(
            "SELECT setting_key, setting_value FROM system_settings WHERE setting_key LIKE 'sim_p_%'",
            fetch=True,
        ) or []
        rt_map = {}
        for r in rt_rows:
            k = r.get('setting_key', '')
            if k.startswith('sim_p_'):
                try:
                    pid_k = int(k[6:])
                    rt_map[pid_k] = json.loads(r['setting_value'])
                except Exception:
                    pass

        # Batch fetch latest vital + EWS per patient
        latest_rows = db.execute_query(
            """SELECT v.patient_id, v.vital_id, v.heart_rate, v.blood_pressure_sys,
                      v.respiratory_rate, v.temperature, v.ews_score, v.recorded_at,
                      e.ews_id, e.total_score
               FROM vitals v
               INNER JOIN (
                   SELECT patient_id, MAX(vital_id) AS max_vid
                   FROM vitals
                   GROUP BY patient_id
               ) mv ON v.vital_id = mv.max_vid
               LEFT JOIN ews_scores e ON e.vital_id = v.vital_id""",
            fetch=True,
        ) or []
        latest_map = {int(r['patient_id']): r for r in latest_rows}

        states = {}
        for r in rows:
            pid = int(r['patient_id'])
            scen = normalize_scenario(r['current_scenario'])
            prev = normalize_scenario(r['previous_scenario']) if r.get('previous_scenario') else None
            rt = rt_map.get(pid)
            lat = latest_map.get(pid)

            if rt is None:
                if lat and lat.get('heart_rate') is not None:
                    hr = float(lat['heart_rate'])
                    rr = float(lat.get('respiratory_rate') or 16.0)
                    sbp = float(lat.get('blood_pressure_sys') or 120.0)
                    temp = float(lat.get('temperature') or 36.8)
                else:
                    tgt = SCENARIO_PROFILES.get(scen, SCENARIO_PROFILES['STABLE'])['target']
                    hr, rr, sbp, temp = tgt['hr'], tgt['rr'], tgt['sbp'], tgt['temp']
                rt = {'run': 0, 'ms': 5000, 'prog': 0, 'from': scen, 'hr': hr, 'rr': rr, 'sbp': sbp, 't': temp, 'k': 0}

            total_score = None
            condition = None
            recommendation = None
            latest_vitals = None
            if lat:
                total_score = lat['total_score'] if lat.get('total_score') is not None else (lat.get('ews_score') or 0)
                dec = evaluate(total_score)
                condition = dec['condition']
                recommendation = dec['recommendation']
                latest_vitals = {
                    'heart_rate': lat.get('heart_rate'),
                    'respiratory_rate': lat.get('respiratory_rate'),
                    'systolic_bp': lat.get('blood_pressure_sys'),
                    'temperature': lat.get('temperature'),
                }

            worker = self._workers.get(pid)
            worker_alive = bool(worker and worker['thread'].is_alive())

            states[str(pid)] = {
                'patient_id': pid,
                'name': r['name'],
                'patient_code': r.get('patient_code'),
                'bed_number': r.get('bed_number'),
                'current_scenario': scen,
                'previous_scenario': prev,
                'from_scenario': rt.get('from') or prev or scen,
                'transition_status': r.get('transition_status') or 'ACTIVE',
                'last_transition_time': str(r['last_transition_time']) if r.get('last_transition_time') else None,
                'is_running': bool(rt.get('run')),
                'worker_alive': worker_alive,
                'sampling_interval_ms': int(rt.get('ms') or 5000),
                'progression_phase': 'PROGRESSING' if rt.get('prog') else 'STEADY',
                'step_count': int(rt.get('k', 0)),
                'current_vitals': {
                    'heart_rate': rt.get('hr'),
                    'respiratory_rate': rt.get('rr'),
                    'systolic_bp': rt.get('sbp'),
                    'temperature': rt.get('t'),
                },
                'latest_vitals': latest_vitals,
                'vital_id': lat.get('vital_id') if lat else None,
                'ews_id': lat.get('ews_id') if lat else None,
                'total_score': total_score,
                'condition': condition,
                'recommendation': recommendation,
                'recorded_at': str(lat['recorded_at']) if (lat and lat.get('recorded_at')) else None,
            }
        return states

    def transition_scenario(self, patient_id, target_scenario, from_scenario=None,
                            allow_source_reset=False, submit_immediate=False,
                            manual_values=None, reason='Interactive test scenario transition',
                            user_id=None, user_role='DEVELOPER_TESTER', user_name='Developer Tester',
                            ip_address=None):
        pid = int(patient_id)
        patient = Patient.get_by_id(pid)
        if not patient:
            return {'success': False, 'status_code': 404, 'error': f'Patient ID {pid} does not exist in the database.'}

        target = normalize_scenario(target_scenario)
        if target not in SUPPORTED_SCENARIOS:
            return {
                'success': False,
                'status_code': 400,
                'error': f'Invalid scenario "{target_scenario}". Supported scenarios: {list(SUPPORTED_SCENARIOS)}',
            }

        req_from = normalize_scenario(from_scenario) if from_scenario else None
        if req_from and req_from not in SUPPORTED_SCENARIOS:
            return {
                'success': False,
                'status_code': 400,
                'error': f'Invalid source scenario "{from_scenario}". Supported scenarios: {list(SUPPORTED_SCENARIOS)}',
            }

        with self._get_lock(pid):
            curr_state = db.execute_query(
                "SELECT * FROM simulator_patient_states WHERE patient_id = %s",
                (pid,),
                fetch='one',
            )
            db_source = normalize_scenario(curr_state['current_scenario']) if curr_state else 'STABLE'

            if req_from:
                if req_from == target:
                    return {
                        'success': False,
                        'status_code': 400,
                        'error': 'From and To scenarios must be different.',
                    }
                if req_from != db_source and not allow_source_reset:
                    return {
                        'success': False,
                        'status_code': 409,
                        'error': f'From scenario mismatch: patient is currently in {db_source}, not {req_from}.',
                    }

            rt, _ = self._get_or_init_runtime(pid, db_source)

            # Check duplicate no-op when caller did not override source baseline
            if (not req_from or (req_from == db_source)) and db_source == target:
                return {
                    'success': True,
                    'status_code': 200,
                    'message': f'Patient {pid} is already in scenario "{target}".',
                    'data': {
                        'patient_id': pid,
                        'source_scenario': db_source,
                        'target_scenario': target,
                        'current_scenario': target,
                        'transition_status': 'ACTIVE',
                        'is_noop': True,
                        'progression_phase': 'PROGRESSING' if rt.get('prog') else 'STEADY',
                        'step_count': int(rt.get('k', 0)),
                        'timestamp': time.strftime('%Y-%m-%d %H:%M:%S'),
                    },
                }

            now_ts = time.strftime('%Y-%m-%d %H:%M:%S')

            # Explicit From baseline alignment when user requested a different starting scenario
            if req_from and req_from != db_source and allow_source_reset:
                from_prof = SCENARIO_PROFILES.get(req_from, SCENARIO_PROFILES['STABLE'])['target']
                rt['hr'] = from_prof['hr']
                rt['rr'] = from_prof['rr']
                rt['sbp'] = from_prof['sbp']
                rt['t'] = from_prof['temp']
                rt['from'] = req_from
                effective_source = req_from

                # Record explicit baseline alignment in simulator_scenario_transitions
                db.execute_query(
                    """INSERT INTO simulator_patient_states
                       (patient_id, current_scenario, previous_scenario, transition_status, last_transition_time, updated_by)
                       VALUES (%s, %s, %s, 'ACTIVE', %s, %s)
                       ON DUPLICATE KEY UPDATE
                       previous_scenario = VALUES(previous_scenario),
                       current_scenario = VALUES(current_scenario),
                       transition_status = 'ACTIVE',
                       last_transition_time = VALUES(last_transition_time),
                       updated_by = VALUES(updated_by)""",
                    (pid, req_from, db_source, now_ts, user_id),
                )
                db.execute_query(
                    """INSERT INTO simulator_scenario_transitions
                       (patient_id, source_scenario, target_scenario, status, transition_time, initiated_by, user_id, metadata)
                       VALUES (%s, %s, %s, 'SUCCESS', %s, %s, %s, %s)""",
                    (
                        pid,
                        db_source,
                        req_from,
                        now_ts,
                        user_role,
                        user_id,
                        json.dumps({'initiated_by': user_name, 'reason': f'Align starting scenario to {req_from}'}),
                    ),
                )
            else:
                effective_source = db_source

            if target == 'MANUAL' and manual_values:
                self._manual_targets[pid] = {
                    'hr': float(manual_values.get('heart_rate', 75.0)),
                    'rr': float(manual_values.get('respiratory_rate', 16.0)),
                    'sbp': float(manual_values.get('systolic_bp', 120.0)),
                    'temp': float(manual_values.get('temperature', 36.8)),
                }

            meta = {
                'initiated_by': user_name,
                'role': user_role,
                'reason': reason,
                'client_ip': ip_address,
            }

            db.execute_query(
                """INSERT INTO simulator_patient_states
                   (patient_id, current_scenario, previous_scenario, transition_status, last_transition_time, updated_by)
                   VALUES (%s, %s, %s, 'ACTIVE', %s, %s)
                   ON DUPLICATE KEY UPDATE
                   previous_scenario = VALUES(previous_scenario),
                   current_scenario = VALUES(current_scenario),
                   transition_status = 'ACTIVE',
                   last_transition_time = VALUES(last_transition_time),
                   updated_by = VALUES(updated_by)""",
                (pid, target, effective_source, now_ts, user_id),
            )

            trans_res = db.execute_query(
                """INSERT INTO simulator_scenario_transitions
                   (patient_id, source_scenario, target_scenario, status, transition_time, initiated_by, user_id, metadata)
                   VALUES (%s, %s, %s, 'SUCCESS', %s, %s, %s, %s)""",
                (pid, effective_source, target, now_ts, user_role, user_id, json.dumps(meta)),
            )
            transition_id = trans_res if isinstance(trans_res, int) else None

            # Start gradual progression from current vitals toward target scenario (NO 5-step limit!)
            rt['prog'] = 1
            rt['from'] = effective_source
            self._save_persisted_runtime(pid, rt)

            try:
                AuditLog.log(
                    action='SIMULATOR_SCENARIO_TRANSITION',
                    user_id=user_id,
                    entity_type='PATIENT',
                    entity_id=pid,
                    old_value={'scenario': effective_source},
                    new_value={'scenario': target},
                    ip_address=ip_address,
                    description=(
                        f"Transitioned patient {pid} ({patient.get('name', 'Patient')}) "
                        f"scenario from {effective_source} to {target}"
                    ),
                )
            except Exception:
                pass

            step_result = None
            if submit_immediate:
                step_result = self.step_patient(
                    pid,
                    user_id=user_id,
                    ip_address=ip_address,
                    source='SIMULATOR',
                )

            return {
                'success': True,
                'status_code': 200,
                'message': f'Successfully transitioned patient {pid} from {effective_source} to {target}.',
                'data': {
                    'patient_id': pid,
                    'source_scenario': effective_source,
                    'target_scenario': target,
                    'current_scenario': target,
                    'from_scenario': effective_source,
                    'transition_id': transition_id,
                    'transition_status': 'ACTIVE',
                    'progression_phase': 'PROGRESSING' if rt.get('prog') else 'STEADY',
                    'step_count': int(rt.get('k', 0)),
                    'is_running': bool(rt.get('run')),
                    'step_result': step_result.get('data') if (step_result and step_result.get('success')) else None,
                    'timestamp': now_ts,
                },
            }

    def step_patient(self, patient_id, user_id=None, ip_address=None, source='SIMULATOR',
                     manual_values=None, expected_token=None):
        """
        Advance one authoritative telemetry reading for a single patient,
        progressing vitals gradually toward active scenario target (or steady-state drift)
        and evaluating EWS + recommendations via existing transactional ingestion service.
        """
        pid = int(patient_id)
        patient = Patient.get_by_id(pid)
        if not patient:
            return {'success': False, 'status_code': 404, 'error': f'Patient ID {pid} not found.'}

        with self._get_lock(pid):
            if expected_token is not None:
                if self._active_tokens.get(pid) != expected_token:
                    return {'success': False, 'status_code': 200, 'skipped': True, 'error': 'Worker superseded/stopped'}

            st_row = db.execute_query(
                "SELECT current_scenario FROM simulator_patient_states WHERE patient_id = %s",
                (pid,),
                fetch='one',
            )
            curr_scen = normalize_scenario(st_row['current_scenario']) if st_row else 'STABLE'
            rt, _ = self._get_or_init_runtime(pid, curr_scen)

            if expected_token is not None and not rt.get('run'):
                return {'success': False, 'status_code': 200, 'skipped': True, 'error': 'Simulation stopped'}

            if manual_values:
                new_vitals = {
                    'hr': round(float(manual_values['heart_rate']), 1),
                    'rr': round(float(manual_values['respiratory_rate']), 1),
                    'sbp': round(float(manual_values['systolic_bp']), 1),
                    'temp': round(float(manual_values['temperature']), 1),
                }
                rt['hr'] = new_vitals['hr']
                rt['rr'] = new_vitals['rr']
                rt['sbp'] = new_vitals['sbp']
                rt['t'] = new_vitals['temp']
                rt['prog'] = 0
                rt['k'] = int(rt.get('k', 0)) + 1
            else:
                new_vitals, rt = self._compute_next_vitals(pid, rt, curr_scen)

            self._save_persisted_runtime(pid, rt)

            ingested = ingest_patient_vitals(
                patient=patient,
                respiratory_rate=new_vitals['rr'],
                heart_rate=new_vitals['hr'],
                systolic_bp=new_vitals['sbp'],
                temperature=new_vitals['temp'],
                user_id=user_id,
                ip_address=ip_address,
                source=source,
            )

            ingested['current_scenario'] = curr_scen
            ingested['from_scenario'] = rt.get('from') or curr_scen
            ingested['progression_phase'] = 'PROGRESSING' if rt.get('prog') else 'STEADY'
            ingested['step_count'] = int(rt.get('k', 0))
            ingested['is_running'] = bool(rt.get('run'))

            return {
                'success': True,
                'status_code': 201,
                'data': ingested,
            }

    def start_patient(self, patient_id, sampling_interval_ms=5000, user_id=None, ip_address=None, spawn_worker=True):
        """
        Persistently start continuous simulation for a single patient.
        Idempotent: repeated Start calls update interval if changed without creating duplicate loops.
        """
        pid = int(patient_id)
        patient = Patient.get_by_id(pid)
        if not patient:
            return {'success': False, 'status_code': 404, 'error': f'Patient ID {pid} not found.'}

        interval_ms = max(500, min(60000, int(sampling_interval_ms or 5000)))

        with self._get_lock(pid):
            rt, curr_scen = self._get_or_init_runtime(pid)
            existing_worker = self._workers.get(pid)
            already_running = bool(rt.get('run')) and bool(existing_worker and existing_worker['thread'].is_alive())

            rt['run'] = 1
            rt['ms'] = interval_ms
            self._save_persisted_runtime(pid, rt)

            if already_running:
                return {
                    'success': True,
                    'status_code': 200,
                    'already_running': True,
                    'message': f'Simulation already running for patient {pid}.',
                    'data': self.get_patient_full_state(pid),
                }

            # Ensure any dead stale worker handle is cleared cleanly
            if existing_worker:
                existing_worker['stop_event'].set()

            token = uuid.uuid4().hex
            stop_event = threading.Event()
            self._active_tokens[pid] = token

            if spawn_worker:
                thread = threading.Thread(
                    target=self._patient_worker_loop,
                    args=(pid, token, stop_event, user_id, ip_address),
                    daemon=True,
                    name=f'sim-patient-{pid}',
                )
                self._workers[pid] = {
                    'thread': thread,
                    'stop_event': stop_event,
                    'token': token,
                }
                thread.start()

            return {
                'success': True,
                'status_code': 200,
                'already_running': False,
                'message': f'Continuous simulation started for patient {pid} (interval {interval_ms} ms).',
                'data': self.get_patient_full_state(pid),
            }

    def _patient_worker_loop(self, patient_id, token, stop_event, user_id=None, ip_address=None):
        """
        Continuous per-patient server worker loop.
        Runs indefinitely at the patient's configured interval until stop_event is set
        or persistent state `run` becomes 0. No fixed step/reading limit.
        """
        pid = int(patient_id)
        logger.info("Started continuous telemetry worker for patient %s (token=%s)", pid, token[:8])

        while not stop_event.is_set():
            try:
                with self._get_lock(pid):
                    if self._active_tokens.get(pid) != token:
                        break
                    rt, _ = self._get_or_init_runtime(pid)
                    if not rt.get('run'):
                        break
                    interval_sec = max(0.5, float(rt.get('ms') or 5000) / 1000.0)

                res = self.step_patient(
                    pid,
                    user_id=user_id,
                    ip_address=ip_address,
                    source='SIMULATOR',
                    expected_token=token,
                )
                if res.get('skipped'):
                    break
            except Exception as e:
                logger.exception("Error in telemetry worker for patient %s: %s", pid, e)
                interval_sec = 5.0

            if stop_event.wait(interval_sec):
                break

        logger.info("Stopped continuous telemetry worker for patient %s (token=%s)", pid, token[:8])

    def stop_patient(self, patient_id):
        """
        Persistently stop simulation for a single patient without affecting any other patient.
        Idempotent: safe on repeated Stop calls.
        """
        pid = int(patient_id)
        with self._get_lock(pid):
            worker = self._workers.pop(pid, None)
            already_stopped = worker is None
            if worker:
                worker['stop_event'].set()
            self._active_tokens.pop(pid, None)

            st_row = db.execute_query(
                "SELECT current_scenario FROM simulator_patient_states WHERE patient_id = %s",
                (pid,),
                fetch='one',
            )
            curr_scen = normalize_scenario(st_row['current_scenario']) if st_row else 'STABLE'
            rt, _ = self._get_or_init_runtime(pid, curr_scen)
            if rt.get('run'):
                already_stopped = False
            rt['run'] = 0
            self._save_persisted_runtime(pid, rt)

            state = self.get_patient_full_state(pid)
            return {
                'success': True,
                'status_code': 200,
                'already_stopped': already_stopped,
                'message': f'Simulation stopped for patient {pid}.',
                'data': state,
            }

    def stop_all(self):
        """Stop all active patient workers and mark all persisted states stopped."""
        with self._global_lock:
            pids = set(self._workers.keys()) | set(self._active_tokens.keys())

        # Also query any DB-persisted running states
        rt_rows = db.execute_query(
            "SELECT setting_key FROM system_settings WHERE setting_key LIKE 'sim_p_%'",
            fetch=True,
        ) or []
        for r in rt_rows:
            k = r.get('setting_key', '')
            if k.startswith('sim_p_'):
                try:
                    pids.add(int(k[6:]))
                except Exception:
                    pass

        for pid in pids:
            self.stop_patient(pid)
        return {'success': True, 'stopped_count': len(pids)}

    def update_patient_interval(self, patient_id, sampling_interval_ms):
        pid = int(patient_id)
        ms = max(500, min(60000, int(sampling_interval_ms or 5000)))
        with self._get_lock(pid):
            rt, _ = self._get_or_init_runtime(pid)
            rt['ms'] = ms
            self._save_persisted_runtime(pid, rt)
            return {'success': True, 'patient_id': pid, 'sampling_interval_ms': ms}

    def reconcile_persisted_workers(self):
        """On server startup, resume any patient simulations persisted as running."""
        rt_rows = db.execute_query(
            "SELECT setting_key, setting_value FROM system_settings WHERE setting_key LIKE 'sim_p_%'",
            fetch=True,
        ) or []
        resumed = 0
        for r in rt_rows:
            k = r.get('setting_key', '')
            if not k.startswith('sim_p_'):
                continue
            try:
                pid = int(k[6:])
                data = json.loads(r['setting_value'])
                if data.get('run'):
                    self.start_patient(pid, sampling_interval_ms=data.get('ms', 5000), spawn_worker=True)
                    resumed += 1
            except Exception:
                pass
        if resumed:
            logger.info("Reconciled and resumed %d persisted telemetry simulator worker(s).", resumed)
        return resumed


simulator_service = TelemetrySimulatorService()
