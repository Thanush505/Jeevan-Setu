import os
import unittest
from pathlib import Path

from app import create_app
from database.db import db
from models.user_model import User
from services.auth_service import AuthService


class DoctorSettingsSaveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.app.config['TESTING'] = True
        cls.client = cls.app.test_client()

    def _get_doctor_row(self):
        with self.app.app_context():
            rows = db.execute_query(
                "SELECT user_id, username, full_name, email, contact_number FROM users WHERE LOWER(role)='doctor' AND is_active=1 LIMIT 1",
                fetch=True,
            )
            self.assertTrue(rows, 'Expected at least one active doctor user in database')
            return rows[0]

    def test_portal_header_exports_persist_canonical_user_and_settings_html_guards_ui_sync(self):
        root = Path(__file__).resolve().parent.parent.parent / 'Jeevan_setu_frontend'
        portal_header = (root / 'static' / 'js' / 'portal_header.js').read_text(encoding='utf-8')
        settings_html = (root / 'Doctor' / 'Doctor_settings_jeevan' / 'Doctor_settings_jeevan.html').read_text(encoding='utf-8')

        self.assertIn('persistCanonicalUser,', portal_header)
        self.assertIn('applyPortalProfileToDOM,', portal_header)
        self.assertIn("typeof window.JeevanSetuPortalHeader.persistCanonicalUser === 'function'", settings_html)

    def test_doctor_profile_and_preferences_persist_and_restore_cleanly(self):
        row = self._get_doctor_row()
        uid = row['user_id']
        with self.app.app_context():
            user = User.get_by_id(uid)
            doc_rows = db.execute_query(
                "SELECT specialization FROM doctors WHERE user_id = %s OR username = %s LIMIT 1",
                (uid, row['username']),
                fetch=True,
            )
            orig_spec = (doc_rows[0]['specialization'] if doc_rows else None) or 'Pulmonology'
            tok = AuthService.generate_access_token(user)['access_token']

        headers = {'Authorization': f'Bearer {tok}', 'Content-Type': 'application/json'}
        try:
            r_prof = self.client.put(
                '/api/v1/auth/profile',
                headers=headers,
                json={
                    'full_name': 'Dr. Sunita Mehta Test',
                    'specialization': 'Critical Care Medicine',
                    'email': 'dr.mehta.test@jeevansetu.com',
                    'phone_number': '+91 9876501234',
                },
            )
            self.assertEqual(r_prof.status_code, 200)
            prof_body = r_prof.get_json()
            self.assertTrue(prof_body['success'])
            self.assertEqual(prof_body['data']['full_name'], 'Dr. Sunita Mehta Test')
            self.assertEqual(prof_body['data']['specialization'], 'Critical Care Medicine')
            self.assertEqual(prof_body['data']['email'], 'dr.mehta.test@jeevansetu.com')
            self.assertEqual(prof_body['data']['phone_number'], '+91 9876501234')

            r_me = self.client.get('/api/v1/auth/me', headers=headers)
            self.assertEqual(r_me.status_code, 200)
            me_data = r_me.get_json()['data']
            self.assertEqual(me_data['full_name'], 'Dr. Sunita Mehta Test')
            self.assertEqual(me_data['email'], 'dr.mehta.test@jeevansetu.com')
            self.assertEqual(me_data['phone_number'], '+91 9876501234')
            self.assertEqual(me_data['doctor_details']['specialization'], 'Critical Care Medicine')
        finally:
            # Always restore original DB values
            self.client.put(
                '/api/v1/auth/profile',
                headers=headers,
                json={
                    'full_name': row['full_name'],
                    'specialization': orig_spec,
                    'email': row['email'],
                    'phone_number': row['contact_number'] or '9876543210',
                },
            )


if __name__ == '__main__':
    unittest.main()
