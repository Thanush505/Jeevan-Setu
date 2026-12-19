"""
services/simulator_service.py — Isolated Synthetic Sandbox Backend Telemetry Simulator Service.

Security & Isolation Guarantees (JS-SEC-001):
- Operates strictly on an in-memory SYNTHETIC SANDBOX patient dataset (`patient_id` 90001–90006,
  UHIDs `SIM-2026-00001`..`00006`, `is_synthetic=True`).
- NEVER queries real clinical `patients` rows and NEVER writes to live `vitals`, `ews_scores`,
  `recommendations`, `alerts`, `notifications`, or `system_settings` tables.
- Computes local EWS scores and clinical decisions strictly in-memory using the pure functions
  from `services.ews_service` and `services.decision_service`.
- Thread-safe per-patient locking (`RLock`) and continuous worker loops run exclusively on
  sandbox records.
"""

import copy
import logging
import random
import threading
import time
import uuid

from services.decision_service import evaluate, get_risk_level_from_condition
from services.ews_service import calculate_ews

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

SYNTHETIC_PATIENTS = (
    {
        'patient_id': 90001,
        'name': 'Synthetic ICU Case Alpha',
        'patient_code': 'SIM-2026-00001',
        'bed_number': 'SIM-ICU-01',
        'ward_type': 'ICU',
        'ward_name': 'Sandbox ICU',
        'age': 54,
        'gender': 'Male',
        'assigned_doctor': None,
        'doctor_name': 'Dr. Sim Intensivist (Sandbox)',
        'is_synthetic': True,
        'initial_scenario': 'STABLE',
    },
    {
        'patient_id': 90002,
        'name': 'Synthetic ICU Case Beta',
        'patient_code': 'SIM-2026-00002',
        'bed_number': 'SIM-ICU-02',
        'ward_type': 'ICU',
        'ward_name': 'Sandbox ICU',
        'age': 63,
        'gender': 'Female',
        'assigned_doctor': None,
        'doctor_name': 'Dr. Sim Pulmonologist (Sandbox)',
        'is_synthetic': True,
        'initial_scenario': 'MODERATE',
    },
    {
        'patient_id': 90003,
        'name': 'Synthetic ICU Case Gamma',
        'patient_code': 'SIM-2026-00003',
        'bed_number': 'SIM-ICU-03',
        'ward_type': 'ICU',
        'ward_name': 'Sandbox ICU',
        'age': 47,
        'gender': 'Male',
        'assigned_doctor': None,
        'doctor_name': 'Dr. Sim Intensivist (Sandbox)',
        'is_synthetic': True,
        'initial_scenario': 'CRITICAL',
    },
    {
        'patient_id': 90004,
        'name': 'Synthetic HDU Case Delta',
        'patient_code': 'SIM-2026-00004',
        'bed_number': 'SIM-HDU-01',
        'ward_type': 'HDU',
        'ward_name': 'Sandbox HDU',
        'age': 39,
        'gender': 'Female',
        'assigned_doctor': None,
        'doctor_name': 'Dr. Sim Cardiologist (Sandbox)',
        'is_synthetic': True,
        'initial_scenario': 'STABLE',
    },
    {
        'patient_id': 90005,
        'name': 'Synthetic HDU Case Epsilon',
        'patient_code': 'SIM-2026-00005',
        'bed_number': 'SIM-HDU-02',
        'ward_type': 'HDU',
        'ward_name': 'Sandbox HDU',
        'age': 71,
        'gender': 'Male',
        'assigned_doctor': None,
        'doctor_name': 'Dr. Sim Pulmonologist (Sandbox)',
        'is_synthetic': True,
        'initial_scenario': 'RECOVERY',
    },
    {
        'patient_id': 90006,
        'name': 'Synthetic ICU Case Zeta',
        'patient_code': 'SIM-2026-00006',
        'bed_number': 'SIM-ICU-04',
        'ward_type': 'ICU',
        'ward_name': 'Sandbox ICU',
        'age': 58,
        'gender': 'Other',
        'assigned_doctor': None,
        'doctor_name': 'Unassigned',
        'is_synthetic': True,
        'initial_scenario': 'STABLE',
    },
)


def normalize_scenario(name):
    """Normalize supported telemetry simulation scenario labels."""
    if not name:
        return 'STABLE'
    s = str(name).strip().upper()
    if s in ('GRADUAL_DETERIORATION', 'DETERIORATION'):
        return 'MODERATE'
    return s


def _clamp(val, low, high):
    return max(low, min(high, val))


class TelemetrySimulatorService:
    """Thread-safe singleton simulator managing isolated synthetic patients and in-memory telemetry."""

    def __init__(self):
        self._global_lock = threading.Lock()
        self._patient_locks = {}
        self._workers = {}
        self._active_tokens = {}
        self._manual_targets = {}
        self._vital_seq = 900000
        self._ews_seq = 950000
        self._trans_seq = 800000
        self._sandbox_patients = {}
        self._sandbox_states = {}
        self._sandbox_transitions = {}
        self._init_sandbox()

    def _init_sandbox(self):
        """Initialize the in-memory synthetic patients without touching any clinical DB table."""
        now_ts = time.strftime('%Y-%m-%d %H:%M:%S')
        for template in SYNTHETIC_PATIENTS:
            pid = int(template['patient_id'])
            scen = normalize_scenario(template.get('initial_scenario', 'STABLE'))
            tgt = SCENARIO_PROFILES.get(scen, SCENARIO_PROFILES['STABLE'])['target']

            patient_rec = copy.deepcopy(template)
            self._sandbox_patients[pid] = patient_rec
            self._sandbox_transitions[pid] = []

            self._vital_seq += 1
            self._ews_seq += 1
            vid = self._vital_seq
            eid = self._ews_seq
            ews_res = calculate_ews(tgt['rr'], tgt['hr'], tgt['sbp'], tgt['temp'])
            total_score = int(ews_res['total_score'])
            dec = evaluate(total_score)
            risk_level = get_risk_level_from_condition(dec['condition'])

            self._sandbox_states[pid] = {
                'current_scenario': scen,
                'previous_scenario': None,
                'from_scenario': scen,
                'transition_status': 'ACTIVE',
                'last_transition_time': None,
                'run': 0,
                'ms': 5000,
                'prog': 0,
                'hr': tgt['hr'],
                'rr': tgt['rr'],
                'sbp': tgt['sbp'],
                't': tgt['temp'],
                'k': 0,
                'latest_vital': {
                    'vital_id': vid,
                    'patient_id': pid,
                    'heart_rate': tgt['hr'],
                    'respiratory_rate': tgt['rr'],
                    'systolic_bp': tgt['sbp'],
                    'blood_pressure_sys': tgt['sbp'],
                    'temperature': tgt['temp'],
                    'ews_score': total_score,
                    'recorded_at': now_ts,
                    'source': 'SYNTHETIC_SANDBOX',
                },
                'latest_ews': {
                    'ews_id': eid,
                    'patient_id': pid,
                    'vital_id': vid,
                    'hr_score': int(ews_res['heart_rate_score']),
                    'bp_score': int(ews_res['systolic_bp_score']),
                    'rr_score': int(ews_res['respiratory_rate_score']),
                    'temp_score': int(ews_res['temperature_score']),
                    'total_score': total_score,
                    'risk_level': risk_level,
                    'calculated_at': now_ts,
                },
                'condition': dec['condition'],
                'recommendation': dec['recommendation'],
                'history': [],
            }

    def _get_lock(self, patient_id):
        pid = int(patient_id)
        with self._global_lock:
            if pid not in self._patient_locks:
                self._patient_locks[pid] = threading.RLock()
            return self._patient_locks[pid]

    def get_sandbox_patient(self, patient_id):
        """Return a shallow copy of the synthetic patient record or None."""
        try:
            pid = int(patient_id)
        except (ValueError, TypeError):
            return None
        rec = self._sandbox_patients.get(pid)
        return dict(rec) if rec else None

    def list_sandbox_patients(self, limit=100):
        """List all synthetic sandbox patients enriched with current in-memory vitals/EWS."""
        items = []
        synthetic_pids = [
            pid for pid in sorted(self._sandbox_patients.keys())
            if self._sandbox_patients[pid].get('is_synthetic', True)
        ]
        for pid in synthetic_pids[:max(1, min(int(limit or 100), 200))]:
            p = dict(self._sandbox_patients[pid])
            with self._get_lock(pid):
                st = self._sandbox_states[pid]
                lat_v = dict(st['latest_vital'])
                lat_e = dict(st['latest_ews'])
                p.update({
                    'ews_score': lat_e['total_score'],
                    'condition': st['condition'],
                    'recommendation': st['recommendation'],
                    'vital_id': lat_v['vital_id'],
                    'latest_vitals': {
                        'heart_rate': lat_v['heart_rate'],
                        'respiratory_rate': lat_v['respiratory_rate'],
                        'systolic_bp': lat_v['systolic_bp'],
                        'temperature': lat_v['temperature'],
                        'recorded_at': lat_v['recorded_at'],
                    },
                    'is_synthetic': True,
                    'sandbox_mode': True,
                })
            items.append(p)
        return items

    def get_readback_snapshot(self, patient_id):
        """Return synthetic read-back snapshot matching simulator_engine.js contract."""
        state = self.get_patient_full_state(patient_id)
        if not state:
            return None
        with self._get_lock(int(patient_id)):
            st = self._sandbox_states[int(patient_id)]
            lat_e = st.get('latest_ews') or {}
            return {
                'patient_id': state['patient_id'],
                'latest_vitals': state.get('latest_vitals'),
                'vital_id': state.get('vital_id'),
                'ews_id': state.get('ews_id'),
                'ews_vital_id': lat_e.get('vital_id'),
                'total_score': state.get('total_score'),
                'condition': state.get('condition'),
                'recommendation': state.get('recommendation'),
                'recorded_at': state.get('recorded_at'),
                'is_synthetic': bool(state.get('is_synthetic', False)),
            }

    def get_ews_verify_snapshot(self, patient_id):
        """Return in-memory vitals + EWS relationship verification snapshot."""
        try:
            pid = int(patient_id)
        except (ValueError, TypeError):
            return None
        patient = self._ensure_patient_registered(pid)
        if not patient:
            return None
        with self._get_lock(pid):
            st = self._sandbox_states[pid]
            return {
                'vitals': dict(st['latest_vital']) if st.get('latest_vital') else None,
                'ews': dict(st['latest_ews']) if st.get('latest_ews') else None,
                'is_synthetic': bool(patient.get('is_synthetic', False)),
            }

    def get_patient_transitions(self, patient_id, limit=50):
        """Return in-memory transition history for a patient."""
        try:
            pid = int(patient_id)
        except (ValueError, TypeError):
            return []
        if not self._ensure_patient_registered(pid):
            return None
        with self._get_lock(pid):
            rows = list(self._sandbox_transitions.get(pid, []))
        return rows[:max(1, min(int(limit or 50), 200))]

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

    def _infer_scenario_from_ews(self, score):
        try:
            s = int(score)
        except (TypeError, ValueError):
            return 'STABLE'
        if s >= 7:
            return 'CRITICAL'
        if s >= 4:
            return 'MODERATE'
        return 'STABLE'

    def sync_db_patients(self, db_patients):
        """
        Register or refresh real database patient identities in the simulator registry
        and seed each patient's initial state from their latest persisted MySQL vitals/EWS.
        """
        from models.vitals_model import Vitals
        from models.ews_score_model import EWSScore

        synced = []
        for p in (db_patients or []):
            try:
                pid = int(p.get('patient_id'))
            except (TypeError, ValueError):
                continue

            # Fetch latest persisted vitals & EWS from MySQL for accurate initial state / refresh
            db_vital = None
            db_ews = None
            try:
                db_vital = Vitals.get_latest(pid)
                db_ews = EWSScore.get_latest(pid)
            except Exception:
                db_vital = None
                db_ews = None

            with self._get_lock(pid):
                existing_st = self._sandbox_states.get(pid)
                if existing_st and existing_st.get('run'):
                    # Preserve active running simulation state in memory
                    lat_v = existing_st.get('latest_vital') or {}
                    lat_e = existing_st.get('latest_ews') or {}
                    ews_score = lat_e.get('total_score', int(p.get('ews_score') or 0))
                    cond = existing_st.get('condition') or 'Stable'
                    rec_txt = existing_st.get('recommendation') or 'Fit for HDU Transfer'
                    vid = lat_v.get('vital_id')
                    latest_vitals_out = {
                        'heart_rate': lat_v.get('heart_rate'),
                        'respiratory_rate': lat_v.get('respiratory_rate'),
                        'systolic_bp': lat_v.get('systolic_bp'),
                        'temperature': lat_v.get('temperature'),
                        'recorded_at': lat_v.get('recorded_at'),
                    } if lat_v else None
                else:
                    if db_vital:
                        hr = float(db_vital.get('heart_rate') if db_vital.get('heart_rate') is not None else 76.0)
                        rr = float(db_vital.get('respiratory_rate') if db_vital.get('respiratory_rate') is not None else 16.0)
                        sbp_raw = db_vital.get('blood_pressure_sys')
                        if sbp_raw is None:
                            sbp_raw = db_vital.get('systolic_bp')
                        sbp = float(sbp_raw if sbp_raw is not None else 118.0)
                        temp = float(db_vital.get('temperature') if db_vital.get('temperature') is not None else 36.8)
                        rec_at = str(db_vital.get('recorded_at') or time.strftime('%Y-%m-%d %H:%M:%S'))
                        vid = db_vital.get('vital_id')
                        ews_res = calculate_ews(rr, hr, sbp, temp)
                        total_score = int(db_ews['total_score']) if (db_ews and db_ews.get('total_score') is not None) else int(ews_res['total_score'])
                        dec = evaluate(total_score)
                        risk_level = (db_ews.get('risk_level') if db_ews and db_ews.get('risk_level') else get_risk_level_from_condition(dec['condition']))
                        eid = db_ews.get('ews_id') if db_ews else None
                        init_scen = existing_st['current_scenario'] if existing_st else self._infer_scenario_from_ews(total_score)
                        latest_vital_dict = {
                            'vital_id': vid,
                            'patient_id': pid,
                            'heart_rate': hr,
                            'respiratory_rate': rr,
                            'systolic_bp': sbp,
                            'blood_pressure_sys': sbp,
                            'temperature': temp,
                            'ews_score': total_score,
                            'recorded_at': rec_at,
                            'source': 'MYSQL_DB',
                        }
                        latest_ews_dict = {
                            'ews_id': eid,
                            'patient_id': pid,
                            'vital_id': vid,
                            'hr_score': int(db_ews.get('hr_score', ews_res['heart_rate_score'])) if db_ews else int(ews_res['heart_rate_score']),
                            'bp_score': int(db_ews.get('bp_score', ews_res['systolic_bp_score'])) if db_ews else int(ews_res['systolic_bp_score']),
                            'rr_score': int(db_ews.get('rr_score', ews_res['respiratory_rate_score'])) if db_ews else int(ews_res['respiratory_rate_score']),
                            'temp_score': int(db_ews.get('temp_score', ews_res['temperature_score'])) if db_ews else int(ews_res['temperature_score']),
                            'total_score': total_score,
                            'risk_level': risk_level,
                            'calculated_at': str(db_ews.get('calculated_at') or rec_at) if db_ews else rec_at,
                        }
                        ews_score = total_score
                        cond = dec['condition']
                        rec_txt = dec['recommendation']
                        latest_vitals_out = {
                            'heart_rate': hr,
                            'respiratory_rate': rr,
                            'systolic_bp': sbp,
                            'temperature': temp,
                            'recorded_at': rec_at,
                        }
                    else:
                        hr, rr, sbp, temp = 76.0, 16.0, 118.0, 36.8
                        vid = None
                        ews_score = int(p.get('ews_score') or 0)
                        dec = evaluate(ews_score)
                        cond = dec['condition']
                        rec_txt = dec['recommendation']
                        init_scen = existing_st['current_scenario'] if existing_st else self._infer_scenario_from_ews(ews_score)
                        latest_vital_dict = existing_st.get('latest_vital') if existing_st else None
                        latest_ews_dict = existing_st.get('latest_ews') if existing_st else None
                        latest_vitals_out = None

                    if existing_st is None:
                        self._sandbox_states[pid] = {
                            'patient_id': pid,
                            'current_scenario': init_scen,
                            'previous_scenario': None,
                            'from_scenario': init_scen,
                            'transition_status': 'ACTIVE',
                            'last_transition_time': None,
                            'run': 0,
                            'ms': 5000,
                            'prog': 0,
                            'k': 0,
                            'hr': hr,
                            'rr': rr,
                            'sbp': sbp,
                            't': temp,
                            'latest_vital': latest_vital_dict,
                            'latest_ews': latest_ews_dict,
                            'condition': cond,
                            'recommendation': rec_txt,
                            'history': [],
                        }
                    elif db_vital and not existing_st.get('latest_vital'):
                        existing_st['hr'] = hr
                        existing_st['rr'] = rr
                        existing_st['sbp'] = sbp
                        existing_st['t'] = temp
                        existing_st['latest_vital'] = latest_vital_dict
                        existing_st['latest_ews'] = latest_ews_dict
                        existing_st['condition'] = cond
                        existing_st['recommendation'] = rec_txt

                p_rec = {
                    'patient_id': pid,
                    'patient_code': p.get('patient_code') or f'UHID-2026-{pid:05d}',
                    'name': p.get('name') or f'Patient #{pid}',
                    'age': p.get('age'),
                    'gender': p.get('gender'),
                    'ward_type': p.get('ward_type') or p.get('ward') or 'ICU',
                    'bed_number': p.get('bed_number') or 'Unassigned',
                    'doctor_name': p.get('doctor_name') or 'Unassigned',
                    'ews_score': int(ews_score or 0),
                    'condition': cond,
                    'recommendation': rec_txt,
                    'vital_id': vid,
                    'latest_vitals': latest_vitals_out,
                    'status': p.get('status') or 'admitted',
                    'is_synthetic': False,
                    'simulation_only': True,
                }
                self._sandbox_patients[pid] = p_rec
                synced.append(dict(p_rec))
        return synced

    def _ensure_patient_registered(self, pid):
        """Return registered patient metadata, lazily loading real DB patient (<90000) if needed."""
        if pid in self._sandbox_patients:
            return self._sandbox_patients[pid]
        if pid < 90000:
            try:
                from models.patient_model import Patient
                row = Patient.get_by_id(pid)
                if row:
                    self.sync_db_patients([row])
                    return self._sandbox_patients.get(pid)
            except Exception:
                pass
        return None

    def get_patient_full_state(self, patient_id):
        try:
            pid = int(patient_id)
        except (ValueError, TypeError):
            return None
        patient = self._ensure_patient_registered(pid)
        if not patient:
            return None

        with self._get_lock(pid):
            st = self._sandbox_states[pid]
            worker = self._workers.get(pid)
            worker_alive = bool(worker and worker['thread'].is_alive())
            lat_v = st.get('latest_vital') or {}
            lat_e = st.get('latest_ews') or {}

            return {
                'patient_id': pid,
                'name': patient.get('name'),
                'patient_code': patient.get('patient_code'),
                'bed_number': patient.get('bed_number'),
                'doctor_name': patient.get('doctor_name'),
                'is_synthetic': bool(patient.get('is_synthetic', False)),
                'sandbox_mode': True,
                'current_scenario': st['current_scenario'],
                'previous_scenario': st.get('previous_scenario'),
                'from_scenario': st.get('from_scenario') or st.get('previous_scenario') or st['current_scenario'],
                'transition_status': st.get('transition_status', 'ACTIVE'),
                'last_transition_time': st.get('last_transition_time'),
                'is_running': bool(st.get('run')),
                'worker_alive': worker_alive,
                'sampling_interval_ms': int(st.get('ms') or 5000),
                'progression_phase': 'PROGRESSING' if st.get('prog') else 'STEADY',
                'step_count': int(st.get('k', 0)),
                'current_vitals': {
                    'heart_rate': st.get('hr'),
                    'respiratory_rate': st.get('rr'),
                    'systolic_bp': st.get('sbp'),
                    'temperature': st.get('t'),
                },
                'latest_vitals': {
                    'heart_rate': lat_v.get('heart_rate'),
                    'respiratory_rate': lat_v.get('respiratory_rate'),
                    'systolic_bp': lat_v.get('systolic_bp'),
                    'temperature': lat_v.get('temperature'),
                } if lat_v else None,
                'vital_id': lat_v.get('vital_id'),
                'ews_id': lat_e.get('ews_id'),
                'total_score': lat_e.get('total_score'),
                'condition': st.get('condition'),
                'recommendation': st.get('recommendation'),
                'recorded_at': lat_v.get('recorded_at'),
            }

    def get_all_admitted_states(self):
        states = {}
        for pid in sorted(self._sandbox_patients.keys()):
            st = self.get_patient_full_state(pid)
            if st:
                states[str(pid)] = st
        return states

    def transition_scenario(self, patient_id, target_scenario, from_scenario=None,
                            allow_source_reset=False, submit_immediate=False,
                            manual_values=None, reason='Interactive test scenario transition',
                            user_id=None, user_role='ADMIN', user_name='Administrator',
                            ip_address=None):
        try:
            pid = int(patient_id)
        except (ValueError, TypeError):
            return {'success': False, 'status_code': 400, 'error': 'Invalid patient_id'}

        patient = self._ensure_patient_registered(pid)
        if not patient:
            return {'success': False, 'status_code': 404, 'error': f'Patient ID {pid} does not exist in simulator.'}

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
            st = self._sandbox_states[pid]
            db_source = normalize_scenario(st['current_scenario'])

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

            if (not req_from or (req_from == db_source)) and db_source == target:
                return {
                    'success': True,
                    'status_code': 200,
                    'message': f'Synthetic patient {pid} is already in scenario "{target}".',
                    'data': {
                        'patient_id': pid,
                        'source_scenario': db_source,
                        'target_scenario': target,
                        'current_scenario': target,
                        'transition_status': 'ACTIVE',
                        'is_noop': True,
                        'is_synthetic': bool(self._sandbox_patients.get(pid, {}).get('is_synthetic', False)),
                        'progression_phase': 'PROGRESSING' if st.get('prog') else 'STEADY',
                        'step_count': int(st.get('k', 0)),
                        'timestamp': time.strftime('%Y-%m-%d %H:%M:%S'),
                    },
                }

            now_ts = time.strftime('%Y-%m-%d %H:%M:%S')
            if req_from and req_from != db_source and allow_source_reset:
                from_prof = SCENARIO_PROFILES.get(req_from, SCENARIO_PROFILES['STABLE'])['target']
                st['hr'] = from_prof['hr']
                st['rr'] = from_prof['rr']
                st['sbp'] = from_prof['sbp']
                st['t'] = from_prof['temp']
                st['from_scenario'] = req_from
                effective_source = req_from
            else:
                effective_source = db_source

            if target == 'MANUAL' and manual_values:
                self._manual_targets[pid] = {
                    'hr': float(manual_values.get('heart_rate', 75.0)),
                    'rr': float(manual_values.get('respiratory_rate', 16.0)),
                    'sbp': float(manual_values.get('systolic_bp', 120.0)),
                    'temp': float(manual_values.get('temperature', 36.8)),
                }

            st['previous_scenario'] = effective_source
            st['current_scenario'] = target
            st['from_scenario'] = effective_source
            st['transition_status'] = 'ACTIVE'
            st['last_transition_time'] = now_ts
            st['prog'] = 1

            self._trans_seq += 1
            transition_id = self._trans_seq
            self._sandbox_transitions.setdefault(pid, []).insert(0, {
                'transition_id': transition_id,
                'patient_id': pid,
                'source_scenario': effective_source,
                'target_scenario': target,
                'status': 'SUCCESS',
                'error_message': None,
                'transition_time': now_ts,
                'initiated_by': user_role,
                'user_id': user_id,
                'metadata': {'initiated_by': user_name, 'reason': reason, 'sandbox': True},
            })
            self._sandbox_transitions[pid] = self._sandbox_transitions[pid][:100]

            step_result = None
            if submit_immediate:
                step_result = self.step_patient(
                    pid,
                    user_id=user_id,
                    ip_address=ip_address,
                    source='SIMULATOR_SANDBOX',
                )

            return {
                'success': True,
                'status_code': 200,
                'message': f'Successfully transitioned synthetic patient {pid} from {effective_source} to {target}.',
                'data': {
                    'patient_id': pid,
                    'source_scenario': effective_source,
                    'target_scenario': target,
                    'current_scenario': target,
                    'from_scenario': effective_source,
                    'transition_id': transition_id,
                    'transition_status': 'ACTIVE',
                    'progression_phase': 'PROGRESSING' if st.get('prog') else 'STEADY',
                    'step_count': int(st.get('k', 0)),
                    'is_running': bool(st.get('run')),
                    'is_synthetic': bool(self._sandbox_patients.get(pid, {}).get('is_synthetic', False)),
                    'step_result': step_result.get('data') if (step_result and step_result.get('success')) else None,
                    'timestamp': now_ts,
                },
            }

    def step_patient(self, patient_id, user_id=None, ip_address=None, source='SIMULATOR_SANDBOX',
                     manual_values=None, expected_token=None):
        """Advance one synthetic telemetry reading purely in memory (never writes to live MySQL clinical tables)."""
        try:
            pid = int(patient_id)
        except (ValueError, TypeError):
            return {'success': False, 'status_code': 400, 'error': 'Invalid patient ID.'}

        if not self._ensure_patient_registered(pid):
            return {'success': False, 'status_code': 404, 'error': f'Patient ID {pid} not found.'}

        with self._get_lock(pid):
            if expected_token is not None and self._active_tokens.get(pid) != expected_token:
                return {'success': False, 'status_code': 200, 'skipped': True, 'error': 'Worker superseded/stopped'}

            st = self._sandbox_states[pid]
            if expected_token is not None and not st.get('run'):
                return {'success': False, 'status_code': 200, 'skipped': True, 'error': 'Simulation stopped'}

            curr_scen = normalize_scenario(st['current_scenario'])
            if manual_values:
                new_vitals = {
                    'hr': round(float(manual_values['heart_rate']), 1),
                    'rr': round(float(manual_values['respiratory_rate']), 1),
                    'sbp': round(float(manual_values['systolic_bp']), 1),
                    'temp': round(float(manual_values['temperature']), 1),
                }
                st['hr'] = new_vitals['hr']
                st['rr'] = new_vitals['rr']
                st['sbp'] = new_vitals['sbp']
                st['t'] = new_vitals['temp']
                st['prog'] = 0
                st['k'] = int(st.get('k', 0)) + 1
            else:
                new_vitals, _ = self._compute_next_vitals(pid, st, curr_scen)

            now_ts = time.strftime('%Y-%m-%d %H:%M:%S')
            ews_res = calculate_ews(new_vitals['rr'], new_vitals['hr'], new_vitals['sbp'], new_vitals['temp'])
            total_score = int(ews_res['total_score'])
            dec = evaluate(total_score)
            risk_level = get_risk_level_from_condition(dec['condition'])

            is_synth = bool(self._sandbox_patients.get(pid, {}).get('is_synthetic', False))
            vid = None
            eid = None
            db_persisted = False

            # Persist simulated vitals & EWS to MySQL for real database patients (<90000)
            # so Doctor, Nurse, Admin, and Attendant monitoring interfaces stay synchronized.
            # Synthetic sandbox patients (>=90000) remain strictly in-memory.
            if not is_synth and pid < 90000:
                try:
                    from models.vitals_model import Vitals
                    from models.ews_score_model import EWSScore
                    rec_by = user_id if (user_id is not None and int(user_id) > 0) else None
                    vid = Vitals.record(
                        patient_id=pid,
                        heart_rate=new_vitals['hr'],
                        blood_pressure_sys=new_vitals['sbp'],
                        respiratory_rate=new_vitals['rr'],
                        temperature=new_vitals['temp'],
                        ews_score=total_score,
                        recorded_by=rec_by,
                    )
                    if vid:
                        p_name = self._sandbox_patients.get(pid, {}).get('name')
                        eid = EWSScore.record(
                            patient_id=pid,
                            vital_id=vid,
                            total_score=total_score,
                            risk_level=risk_level,
                            hr_score=int(ews_res['heart_rate_score']),
                            bp_score=int(ews_res['systolic_bp_score']),
                            rr_score=int(ews_res['respiratory_rate_score']),
                            temp_score=int(ews_res['temperature_score']),
                            patient_name=p_name,
                        )
                        db_persisted = True
                except Exception as db_exc:
                    logger.warning("Simulator DB sync skipped for patient %s: %s", pid, db_exc)

            if not vid:
                with self._global_lock:
                    self._vital_seq += 1
                    vid = self._vital_seq
            if not eid:
                with self._global_lock:
                    self._ews_seq += 1
                    eid = self._ews_seq

            if pid in self._sandbox_patients:
                self._sandbox_patients[pid]['ews_score'] = total_score
                self._sandbox_patients[pid]['condition'] = dec['condition']
                self._sandbox_patients[pid]['recommendation'] = dec['recommendation']
                self._sandbox_patients[pid]['vital_id'] = vid

            st['latest_vital'] = {
                'vital_id': vid,
                'patient_id': pid,
                'heart_rate': new_vitals['hr'],
                'respiratory_rate': new_vitals['rr'],
                'systolic_bp': new_vitals['sbp'],
                'blood_pressure_sys': new_vitals['sbp'],
                'temperature': new_vitals['temp'],
                'ews_score': total_score,
                'recorded_at': now_ts,
                'source': source,
            }
            st['latest_ews'] = {
                'ews_id': eid,
                'patient_id': pid,
                'vital_id': vid,
                'hr_score': int(ews_res['heart_rate_score']),
                'bp_score': int(ews_res['systolic_bp_score']),
                'rr_score': int(ews_res['respiratory_rate_score']),
                'temp_score': int(ews_res['temperature_score']),
                'total_score': total_score,
                'risk_level': risk_level,
                'calculated_at': now_ts,
            }
            st['condition'] = dec['condition']
            st['recommendation'] = dec['recommendation']

            reading_payload = {
                'patient_id': pid,
                'vital_id': vid,
                'ews_id': eid,
                'total_score': total_score,
                'ews_score': total_score,
                'risk_level': risk_level,
                'condition': dec['condition'],
                'recommendation': dec['recommendation'],
                'recorded_at': now_ts,
                'latest_vitals': {
                    'heart_rate': new_vitals['hr'],
                    'respiratory_rate': new_vitals['rr'],
                    'systolic_bp': new_vitals['sbp'],
                    'temperature': new_vitals['temp'],
                },
                'current_scenario': curr_scen,
                'from_scenario': st.get('from_scenario') or curr_scen,
                'progression_phase': 'PROGRESSING' if st.get('prog') else 'STEADY',
                'step_count': int(st.get('k', 0)),
                'is_running': bool(st.get('run')),
                'is_synthetic': is_synth,
                'db_persisted': db_persisted,
                'sandbox_mode': is_synth,
            }

            st.setdefault('history', []).insert(0, reading_payload)
            st['history'] = st['history'][:50]

            return {
                'success': True,
                'status_code': 201,
                'data': reading_payload,
            }

    def start_patient(self, patient_id, sampling_interval_ms=5000, user_id=None, ip_address=None, spawn_worker=True):
        """Start continuous in-memory simulation for a synthetic patient."""
        try:
            pid = int(patient_id)
        except (ValueError, TypeError):
            return {'success': False, 'status_code': 400, 'error': 'Invalid patient ID.'}

        if not self._ensure_patient_registered(pid):
            return {'success': False, 'status_code': 404, 'error': f'Patient ID {pid} not found.'}

        interval_ms = max(500, min(60000, int(sampling_interval_ms or 5000)))

        with self._get_lock(pid):
            st = self._sandbox_states[pid]
            existing_worker = self._workers.get(pid)
            already_running = bool(st.get('run')) and bool(existing_worker and existing_worker['thread'].is_alive())

            st['run'] = 1
            st['ms'] = interval_ms

            if already_running:
                return {
                    'success': True,
                    'status_code': 200,
                    'already_running': True,
                    'message': f'Simulation already running for synthetic patient {pid}.',
                    'data': self.get_patient_full_state(pid),
                }

            if existing_worker:
                existing_worker['stop_event'].set()

            token = uuid.uuid4().hex
            stop_event = threading.Event()
            self._active_tokens[pid] = token

            # Execute an immediate initial telemetry step so vitals & EWS update right away on Start
            self.step_patient(
                pid,
                user_id=user_id,
                ip_address=ip_address,
                source='SIMULATOR_SANDBOX',
                expected_token=token,
            )

            if spawn_worker:
                thread = threading.Thread(
                    target=self._patient_worker_loop,
                    args=(pid, token, stop_event, user_id, ip_address, True),
                    daemon=True,
                    name=f'sim-sandbox-{pid}',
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

    def _patient_worker_loop(self, patient_id, token, stop_event, user_id=None, ip_address=None, wait_first=False):
        pid = int(patient_id)
        logger.info("Started telemetry worker for patient %s", pid)
        if wait_first:
            with self._get_lock(pid):
                st = self._sandbox_states.get(pid)
                init_wait = max(0.5, float((st or {}).get('ms') or 5000) / 1000.0)
            if stop_event.wait(init_wait):
                logger.info("Stopped telemetry worker for patient %s", pid)
                return
        while not stop_event.is_set():
            try:
                with self._get_lock(pid):
                    if self._active_tokens.get(pid) != token:
                        break
                    st = self._sandbox_states.get(pid)
                    if not st or not st.get('run'):
                        break
                    interval_sec = max(0.5, float(st.get('ms') or 5000) / 1000.0)

                res = self.step_patient(
                    pid,
                    user_id=user_id,
                    ip_address=ip_address,
                    source='SIMULATOR_SANDBOX',
                    expected_token=token,
                )
                if res.get('skipped'):
                    break
            except Exception as e:
                logger.exception("Error in sandbox telemetry worker for synthetic patient %s: %s", pid, e)
                interval_sec = 5.0

            if stop_event.wait(interval_sec):
                break
        logger.info("Stopped sandbox telemetry worker for synthetic patient %s", pid)

    def stop_patient(self, patient_id):
        """Stop simulation for a single synthetic patient."""
        pid = int(patient_id)
        if not self._ensure_patient_registered(pid):
            return {'success': False, 'status_code': 404, 'error': f'Patient ID {pid} not found.'}
        with self._get_lock(pid):
            worker = self._workers.pop(pid, None)
            already_stopped = worker is None
            if worker:
                worker['stop_event'].set()
            self._active_tokens.pop(pid, None)
            st = self._sandbox_states[pid]
            if st.get('run'):
                already_stopped = False
            st['run'] = 0
            state = self.get_patient_full_state(pid)
            return {
                'success': True,
                'status_code': 200,
                'already_stopped': already_stopped,
                'message': f'Simulation stopped for synthetic patient {pid}.',
                'data': state,
            }

    def stop_all(self):
        """Stop all active synthetic patient workers cleanly."""
        with self._global_lock:
            pids = set(self._workers.keys()) | set(self._active_tokens.keys()) | set(self._sandbox_patients.keys())
        stopped = 0
        for pid in pids:
            if pid in self._sandbox_patients:
                self.stop_patient(pid)
                stopped += 1
        return {'success': True, 'stopped_count': stopped, 'sandbox_mode': True}

    def update_patient_interval(self, patient_id, sampling_interval_ms):
        pid = int(patient_id)
        if not self._ensure_patient_registered(pid):
            return {'success': False, 'error': f'Patient ID {pid} not found.'}
        ms = max(500, min(60000, int(sampling_interval_ms or 5000)))
        with self._get_lock(pid):
            self._sandbox_states[pid]['ms'] = ms
            return {
                'success': True,
                'patient_id': pid,
                'sampling_interval_ms': ms,
                'is_synthetic': bool(self._sandbox_patients.get(pid, {}).get('is_synthetic', False)),
            }

    def reconcile_persisted_workers(self):
        """No-op in sandbox mode: simulator never reads system_settings or auto-starts live workers."""
        return 0


simulator_service = TelemetrySimulatorService()
