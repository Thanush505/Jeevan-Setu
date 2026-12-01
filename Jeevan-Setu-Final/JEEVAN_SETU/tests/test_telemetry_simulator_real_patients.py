import os
import unittest
from unittest.mock import patch

from app import create_app
from database.db import db
from models.patient_model import Patient
from models.user_model import User
from services.auth_service import AuthService


SAMPLE_DB_PATIENTS = [
    {
        'patient_id': i,
        'patient_code': f'UHID-2026-{i:05d}',
        'name': name,
        'bed_number': bed,
        'ward': ward,
        'age': age,
        'gender': gender,
        'doctor_name': doc,
        'ews_score': ews,
        'status': 'admitted',
        'diagnosis': 'Sepsis' if ward == 'ICU' else 'Post-op monitoring',
    }
    for i, (name, bed, ward, age, gender, doc, ews) in enumerate([
        ('Rajesh Kumar', 'ICU-01', 'ICU', 58, 'Male', 'Dr. Sunita Mehta', 0),
        ('Anita Devi', 'HDU-01', 'HDU', 45, 'Female', 'Dr. Sunita Mehta', 11),
        ('Vikram Singh', 'ICU-02', 'ICU', 62, 'Male', 'Dr. Kavita Patel', 0),
        ('Sunita Rao', 'ICU-03', 'ICU', 51, 'Female', 'Dr. Kavita Patel', 11),
        ('Mohammed Ali', 'ICU-04', 'ICU', 67, 'Male', 'Dr. Ananya Gupta', 3),
        ('Priya Nair', 'HDU-02', 'HDU', 34, 'Female', 'Dr. Ananya Gupta', 0),
        ('Amit Verma', 'HDU-03', 'HDU', 42, 'Male', 'Dr. Sunita Mehta', 0),
        ('Lakshmi Iyer', 'HDU-04', 'HDU', 70, 'Female', 'Dr. Kavita Patel', 0),
        ('Deepak Joshi', 'HDU-05', 'HDU', 55, 'Male', 'Dr. Ananya Gupta', 0),
        ('Fatima Begum', 'HDU-06', 'HDU', 61, 'Female', 'Dr. Ananya Gupta', 0),
    ], start=1)
]


def _make_user(user_id, role, username, full_name):
    return User(
        user_id=user_id,
        username=username,
        full_name=full_name,
        role=role,
        department='ICU',
        email=f'{username}@jeevansetu.local',
        is_active=True,
    )


class TelemetrySimulatorRealPatientsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.app.config['TESTING'] = True

    def setUp(self):
        self.client = self.app.test_client()
        self._users = {
            9101: _make_user(9101, 'admin', 'sim_test_admin', 'Sim Admin'),
            9104: _make_user(9104, 'nurse', 'sim_test_nurse', 'Sim Nurse'),
        }
        self._patchers = [
            patch('models.user_model.User.get_by_id', side_effect=lambda uid: self._users.get(int(uid))),
            patch('services.auth_service.AuthService.is_token_blacklisted', return_value=False),
            patch('services.auth_service.AuthService.is_token_invalidated_by_password_reset', return_value=False),
        ]
        for p in self._patchers:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patchers])

    def _auth_headers(self, role='admin', user_id=9101):
        user = self._users[user_id]
        with self.app.app_context():
            tok = AuthService.generate_access_token(user)['access_token']
        return {'Authorization': f'Bearer {tok}'}

    def test_db_patients_requires_admin_or_developer(self):
        res = self.client.get('/api/v1/developer/telemetry-simulator/db-patients')
        self.assertEqual(res.status_code, 401)

        res_nurse = self.client.get(
            '/api/v1/developer/telemetry-simulator/db-patients',
            headers=self._auth_headers(role='nurse', user_id=9104),
        )
        self.assertEqual(res_nurse.status_code, 403)

    def test_db_patients_returns_real_patients_and_no_synthetic_fallback(self):
        with patch.object(Patient, 'get_all', return_value=SAMPLE_DB_PATIENTS):
            res = self.client.get(
                '/api/v1/developer/telemetry-simulator/db-patients?limit=100',
                headers=self._auth_headers(role='admin', user_id=9101),
            )

        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertTrue(body['success'])
        self.assertEqual(body['source'], 'database')
        self.assertTrue(body['simulation_only'])
        self.assertFalse(body['is_synthetic'])
        patients = body['data']
        self.assertEqual(len(patients), 10)
        self.assertEqual(patients[0]['name'], 'Rajesh Kumar')
        self.assertEqual(patients[0]['patient_code'], 'UHID-2026-00001')
        self.assertFalse(patients[0]['is_synthetic'])
        self.assertTrue(all('Synthetic ICU Case' not in p['name'] for p in patients))

    def test_db_patients_error_returns_503_without_synthetic_fallback(self):
        with patch.object(Patient, 'get_all', side_effect=RuntimeError('MySQL unavailable')):
            res = self.client.get(
                '/api/v1/developer/telemetry-simulator/db-patients?limit=100',
                headers=self._auth_headers(role='admin', user_id=9101),
            )

        self.assertEqual(res.status_code, 503)
        body = res.get_json()
        self.assertFalse(body['success'])
        self.assertNotIn('Synthetic ICU Case', str(body))

    def test_in_memory_simulation_for_real_db_patient_never_writes_clinical_tables(self):
        headers = self._auth_headers(role='admin', user_id=9101)
        with patch.object(Patient, 'get_all', return_value=SAMPLE_DB_PATIENTS):
            res = self.client.get(
                '/api/v1/developer/telemetry-simulator/db-patients?limit=100',
                headers=headers,
            )
            self.assertEqual(res.status_code, 200)

        # Ensure subsequent simulation actions never execute SQL writes against clinical tables
        with patch.object(db, 'execute_query', side_effect=AssertionError('Clinical DB write not allowed during simulation')):
            step_res = self.client.post(
                '/api/v1/developer/telemetry-simulator/patients/1/step',
                headers=headers,
                json={},
            )
            self.assertIn(step_res.status_code, (200, 201))
            step_body = step_res.get_json()
            self.assertTrue(step_body['success'])
            self.assertFalse(step_body['data']['is_synthetic'])

            trans_res = self.client.post(
                '/api/v1/developer/telemetry-simulator/patients/1/transition',
                headers=headers,
                json={'target_scenario': 'CRITICAL', 'submit_immediate': True},
            )
            self.assertEqual(trans_res.status_code, 200)
            self.assertFalse(trans_res.get_json()['data']['is_synthetic'])

            rb_res = self.client.get(
                '/api/v1/developer/telemetry-simulator/patients/1/readback',
                headers=headers,
            )
            self.assertEqual(rb_res.status_code, 200)
            self.assertFalse(rb_res.get_json()['data']['is_synthetic'])

            ews_res = self.client.get(
                '/api/v1/developer/telemetry-simulator/patients/1/ews-verify',
                headers=headers,
            )
            self.assertEqual(ews_res.status_code, 200)
            self.assertFalse(ews_res.get_json()['data']['is_synthetic'])

            start_res = self.client.post(
                '/api/v1/developer/telemetry-simulator/patients/1/start',
                headers=headers,
                json={},
            )
            self.assertEqual(start_res.status_code, 200)
            stop_res = self.client.post(
                '/api/v1/developer/telemetry-simulator/patients/1/stop',
                headers=headers,
                json={},
            )
            self.assertEqual(stop_res.status_code, 200)

        # Sandbox /patients endpoint must remain purely synthetic
        with patch.object(db, 'execute_query', side_effect=AssertionError('Sandbox endpoint must not query DB')):
            sandbox_res = self.client.get(
                '/api/v1/developer/telemetry-simulator/patients?limit=100',
                headers=headers,
            )
            self.assertEqual(sandbox_res.status_code, 200)
            sandbox_patients = sandbox_res.get_json()['data']
            self.assertTrue(all(p['patient_id'] >= 90001 for p in sandbox_patients))
            self.assertTrue(all(p['is_synthetic'] for p in sandbox_patients))

    def test_frontend_js_uses_db_patients_endpoint(self):
        js_path = os.path.abspath(
            os.path.join(
                os.path.dirname(__file__),
                '..', '..', 'Jeevan_setu_frontend', 'Developer', 'Telemetry_Simulator', 'Telemetry_Simulator.js'
            )
        )
        with open(js_path, 'r', encoding='utf-8') as f:
            js_text = f.read()
        self.assertIn('/api/v1/developer/telemetry-simulator/db-patients', js_text)
        self.assertNotIn('Synthetic ICU Case', js_text)
        self.assertNotIn('Admin / Developer Authentication Required', js_text)

    def test_dev_mode_allows_direct_simulator_access_without_login(self):
        orig_testing = self.app.config.get('TESTING')
        self.app.config['TESTING'] = False
        try:
            res_verify = self.client.get('/api/v1/developer/telemetry-simulator/verify-access')
            self.assertEqual(res_verify.status_code, 200)
            self.assertTrue(res_verify.get_json()['data']['authenticated'])

            with patch.object(Patient, 'get_all', return_value=SAMPLE_DB_PATIENTS):
                res_db = self.client.get('/api/v1/developer/telemetry-simulator/db-patients?limit=100')
                self.assertEqual(res_db.status_code, 200)
                self.assertGreaterEqual(len(res_db.get_json()['data']), 2)

            res_step = self.client.post('/api/v1/developer/telemetry-simulator/patients/1/step', json={})
            self.assertEqual(res_step.status_code, 201)

            res_read = self.client.get('/api/v1/developer/telemetry-simulator/patients/1/readback')
            self.assertEqual(res_read.status_code, 200)

            res_ews = self.client.get('/api/v1/developer/telemetry-simulator/patients/1/ews-verify')
            self.assertEqual(res_ews.status_code, 200)
        finally:
            self.app.config['TESTING'] = orig_testing


if __name__ == '__main__':
    unittest.main()
