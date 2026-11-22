"""
tests/test_forgot_password_smtp.py — Offline SMTP & Forgot Password Lifecycle Verification.
Uses unittest.mock exclusively so NO external SMTP connections or live emails are sent.
"""

import json
import os
import smtplib
import ssl
import sys
import time
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from config import Config, clean_env_str, clean_smtp_password
from database.db import db
from models.user_model import User
from services.auth_service import AuthService
from services.email_service import EmailService


class TestForgotPasswordSMTP(unittest.TestCase):
    """Comprehensive offline verification for Forgot Password SMTP & UI API contracts."""

    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.app.config['TESTING'] = True
        cls.client = cls.app.test_client()

        ts = int(time.time())
        cls.test_username = f"smtp_qa_{ts}"
        cls.test_email = f"smtp_qa_{ts}@jeevansetu.org"
        cls.test_user_id = User.create(
            username=cls.test_username,
            full_name="Dr. SMTP Offline Tester",
            email=cls.test_email,
            password="OldPassword@123",
            role="doctor",
            department="Critical Care",
            is_active=True,
        )
        assert cls.test_user_id is not None

    @classmethod
    def tearDownClass(cls):
        try:
            db.execute_query("DELETE FROM password_reset_tokens WHERE user_id = %s", (cls.test_user_id,))
            db.execute_query("DELETE FROM token_blacklist WHERE user_id = %s", (cls.test_user_id,))
            db.execute_query("DELETE FROM audit_logs WHERE user_id = %s", (cls.test_user_id,))
            db.execute_query("DELETE FROM doctors WHERE user_id = %s", (cls.test_user_id,))
            db.execute_query("DELETE FROM users WHERE user_id = %s", (cls.test_user_id,))
        except Exception:
            pass

    def test_01_smtp_config_loading_and_sanitization(self):
        """Verify env cleaning strips quotes/whitespace and aligns SSL vs STARTTLS ports."""
        self.assertEqual(clean_env_str('  "smtp.gmail.com"  '), 'smtp.gmail.com')
        self.assertEqual(clean_env_str(" 'user@example.com' "), 'user@example.com')
        self.assertEqual(
            clean_smtp_password('"abcd efgh ijkl mnop"', 'smtp.gmail.com'),
            'abcdefghijklmnop'
        )
        self.assertEqual(
            clean_smtp_password('  "custom pass with space"  ', 'smtp.custom.org'),
            'custom pass with space'
        )

        # Port 587 STARTTLS normalization
        with patch.dict(os.environ, {
            'SMTP_HOST': ' "smtp.gmail.com" ',
            'SMTP_PORT': '587',
            'SMTP_USERNAME': ' sender@gmail.com ',
            'SMTP_PASSWORD': ' "abcd efgh ijkl mnop" ',
            'SMTP_SENDER_EMAIL': '',
            'SMTP_SENDER_NAME': ' Jeevan Setu Portal ',
            'SMTP_USE_TLS': 'true',
            'SMTP_USE_SSL': 'true',
            'SMTP_TIMEOUT': '20',
        }):
            cfg = EmailService._get_smtp_settings()
            self.assertEqual(cfg['host'], 'smtp.gmail.com')
            self.assertEqual(cfg['port'], 587)
            self.assertEqual(cfg['username'], 'sender@gmail.com')
            self.assertEqual(cfg['sender_email'], 'sender@gmail.com')
            self.assertEqual(cfg['password'], 'abcdefghijklmnop')
            self.assertTrue(cfg['use_tls'])
            self.assertFalse(cfg['use_ssl'])
            self.assertEqual(cfg['timeout'], 20)

        # Port 465 implicit SSL normalization
        with patch.dict(os.environ, {
            'SMTP_HOST': 'smtp.gmail.com',
            'SMTP_PORT': '465',
            'SMTP_USE_TLS': 'true',
            'SMTP_USE_SSL': 'false',
        }):
            cfg465 = EmailService._get_smtp_settings()
            self.assertTrue(cfg465['use_ssl'])
            self.assertFalse(cfg465['use_tls'])

    def test_02_smtp_starttls_sequence_and_tls_context(self):
        """Verify exact STARTTLS sequence: connect -> ehlo -> starttls(TLS) -> ehlo -> login -> send_message -> quit."""
        mock_server = MagicMock()
        mock_smtp_cls = MagicMock(return_value=mock_server)

        with patch.dict(os.environ, {
            'SMTP_HOST': 'smtp.gmail.com',
            'SMTP_PORT': '587',
            'SMTP_USERNAME': 'portal@gmail.com',
            'SMTP_PASSWORD': 'mockapppassword16',
            'SMTP_SENDER_EMAIL': 'portal@gmail.com',
            'SMTP_SENDER_NAME': 'Jeevan Setu Clinical Portal',
            'SMTP_USE_TLS': 'true',
            'SMTP_USE_SSL': 'false',
        }):
            with patch('services.email_service.smtplib.SMTP', mock_smtp_cls):
                delivered, mode, _ = EmailService.send_password_reset_email(
                    recipient_email=self.test_email,
                    recipient_name='Dr. SMTP Offline Tester',
                    reset_url='http://127.0.0.1:5000/reset-password?token=abc123token',
                    expires_minutes=60,
                )

        self.assertTrue(delivered)
        self.assertEqual(mode, 'sent')
        mock_smtp_cls.assert_called_once_with('smtp.gmail.com', 587, local_hostname='localhost', timeout=15)
        self.assertEqual(mock_server.ehlo.call_count, 2)
        mock_server.starttls.assert_called_once()
        tls_kwargs = mock_server.starttls.call_args.kwargs
        self.assertIsInstance(tls_kwargs.get('context'), ssl.SSLContext)
        mock_server.login.assert_called_once_with('portal@gmail.com', 'mockapppassword16')
        mock_server.send_message.assert_called_once()
        mock_server.quit.assert_called_once()

        sent_msg = mock_server.send_message.call_args.args[0]
        self.assertIn('Jeevan Setu', sent_msg['Subject'])
        self.assertEqual(sent_msg['To'], self.test_email)
        self.assertIn('portal@gmail.com', sent_msg['From'])
        plain_part = sent_msg.get_body(preferencelist=('plain',)).get_content()
        html_part = sent_msg.get_body(preferencelist=('html',)).get_content()
        self.assertIn('http://127.0.0.1:5000/reset-password?token=abc123token', plain_part)
        self.assertIn('http://127.0.0.1:5000/reset-password?token=abc123token', html_part)
        self.assertIn('60 minutes', plain_part)

    def test_03_smtp_failure_classification_without_credential_leak(self):
        """Verify auth/TLS/timeout/disconnect exceptions return clean modes and never leak secrets."""
        secret_pw = 'SuperSecretAppPw99'
        base_env = {
            'SMTP_HOST': 'smtp.gmail.com',
            'SMTP_PORT': '587',
            'SMTP_USERNAME': 'portal@gmail.com',
            'SMTP_PASSWORD': secret_pw,
            'SMTP_SENDER_EMAIL': 'portal@gmail.com',
            'SMTP_USE_TLS': 'true',
            'SMTP_USE_SSL': 'false',
        }

        cases = [
            (smtplib.SMTPAuthenticationError(535, b'5.7.8 Username and Password not accepted'), 'auth_failed'),
            (ssl.SSLError('TLS handshake failed'), 'tls_error'),
            (TimeoutError('timed out'), 'timeout'),
            (smtplib.SMTPServerDisconnected('Connection unexpectedly closed'), 'banner_closed'),
            (OSError('Network is unreachable'), 'connection_failed'),
            (smtplib.SMTPSenderRefused(550, b'Sender rejected', 'portal@gmail.com'), 'sender_rejected'),
        ]

        with patch.dict(os.environ, base_env):
            for exc, expected_mode in cases:
                mock_server = MagicMock()
                mock_server.starttls.side_effect = exc if isinstance(exc, ssl.SSLError) else None
                mock_server.login.side_effect = exc if isinstance(exc, smtplib.SMTPAuthenticationError) else None
                mock_server.send_message.side_effect = exc if isinstance(exc, smtplib.SMTPSenderRefused) else None
                mock_smtp_cls = MagicMock(return_value=mock_server)
                if isinstance(exc, (TimeoutError, smtplib.SMTPServerDisconnected, OSError)):
                    mock_smtp_cls.side_effect = exc

                with patch('services.email_service.smtplib.SMTP', mock_smtp_cls):
                    delivered, mode, status_msg = EmailService.send_password_reset_email(
                        recipient_email=self.test_email,
                        recipient_name='Dr. Tester',
                        reset_url='http://127.0.0.1:5000/reset-password?token=xyz',
                        expires_minutes=60,
                    )
                self.assertFalse(delivered)
                self.assertEqual(mode, expected_mode)
                self.assertNotIn(secret_pw, status_msg)

        # Verify secret password (raw and base64) is scrubbed from any error string
        b64_pw = __import__('base64').b64encode(secret_pw.encode()).decode()
        scrubbed = EmailService._scrub_secrets(
            f"Error using {secret_pw} or {b64_pw}",
            {'password': secret_pw, 'username': 'portal@gmail.com'}
        )
        self.assertNotIn(secret_pw, scrubbed)
        self.assertNotIn(b64_pw, scrubbed)

    def test_04_api_forgot_password_failure_and_success_contracts(self):
        """Verify HTTP 502 on SMTP failure (no false success) and HTTP 200 on SMTP success with hashed DB token."""
        mock_env = {
            'SMTP_HOST': 'smtp.gmail.com',
            'SMTP_PORT': '587',
            'SMTP_USERNAME': 'portal@gmail.com',
            'SMTP_PASSWORD': 'SecretMockPassword12',
            'SMTP_SENDER_EMAIL': 'portal@gmail.com',
            'SMTP_USE_TLS': 'true',
            'SMTP_USE_SSL': 'false',
            'PASSWORD_RESET_TIMEOUT': '3600',
        }

        # Case A: Mocked SMTP failure -> proper HTTP status mapping (never blindly 502), user-friendly error, no secret leak
        with patch.dict(os.environ, mock_env), \
             patch('services.email_service.smtplib.SMTP', side_effect=smtplib.SMTPAuthenticationError(535, b'Auth failed')):
            res_auth_fail = self.client.post(
                '/api/v1/auth/forgot-password',
                json={'email': self.test_email},
                environ_base={'REMOTE_ADDR': '127.0.1.1'},
            )
        self.assertEqual(res_auth_fail.status_code, 503)
        fail_json = res_auth_fail.get_json()
        self.assertFalse(fail_json['success'])
        self.assertEqual(fail_json['data']['delivery_status'], 'failed')
        self.assertEqual(fail_json['data']['error_code'], 'auth_failed')
        self.assertNotIn('SecretMockPassword12', json.dumps(fail_json))
        self.assertIn('authentication failed', fail_json['error'].lower())

        with patch.dict(os.environ, mock_env), \
             patch('services.email_service.smtplib.SMTP', side_effect=TimeoutError('timed out')):
            res_timeout = self.client.post(
                '/api/v1/auth/forgot-password',
                json={'email': self.test_email},
                environ_base={'REMOTE_ADDR': '127.0.1.2'},
            )
        self.assertEqual(res_timeout.status_code, 504)
        self.assertEqual(res_timeout.get_json()['data']['error_code'], 'timeout')

        with patch.dict(os.environ, mock_env), \
             patch('services.email_service.smtplib.SMTP', side_effect=ssl.SSLError('TLS failed')):
            res_tls = self.client.post(
                '/api/v1/auth/forgot-password',
                json={'email': self.test_email},
                environ_base={'REMOTE_ADDR': '127.0.1.3'},
            )
        self.assertEqual(res_tls.status_code, 502)
        self.assertEqual(res_tls.get_json()['data']['error_code'], 'tls_error')

        with patch.dict(os.environ, mock_env), \
             patch('routes.auth_api_routes.AuthService.create_password_reset_token', side_effect=RuntimeError('unexpected db failure')):
            res_err = self.client.post(
                '/api/v1/auth/forgot-password',
                json={'email': self.test_email},
                environ_base={'REMOTE_ADDR': '127.0.1.4'},
            )
        self.assertEqual(res_err.status_code, 500)
        self.assertEqual(res_err.get_json()['data']['error_code'], 'internal_error')

        # Case B: Mocked SMTP success -> 200, token hashed in DB, unknown email neutral 200
        mock_server = MagicMock()
        with patch.dict(os.environ, mock_env), \
             patch('services.email_service.smtplib.SMTP', return_value=mock_server):
            res_ok = self.client.post(
                '/api/v1/auth/forgot-password',
                json={'email': self.test_email},
                environ_base={'REMOTE_ADDR': '127.0.1.5'},
            )
            res_unknown = self.client.post(
                '/api/v1/auth/forgot-password',
                json={'email': 'nonexistent@example.org'},
                environ_base={'REMOTE_ADDR': '127.0.1.6'},
            )

        self.assertEqual(res_ok.status_code, 200)
        ok_json = res_ok.get_json()
        self.assertTrue(ok_json['success'])
        self.assertEqual(ok_json['data']['delivery_status'], 'sent')
        self.assertEqual(ok_json['data']['expires_in_minutes'], 60)
        self.assertNotIn('reset_token', json.dumps(ok_json))

        # Unregistered email returns 404 with helpful prompt and does not persist tokens
        self.assertEqual(res_unknown.status_code, 404)
        unknown_json = res_unknown.get_json()
        self.assertFalse(unknown_json['success'])
        self.assertEqual(
            unknown_json['error'],
            'This email address is not associated with a registered Jeevan Setu account. Please enter your registered email address.'
        )
        self.assertFalse(unknown_json['data']['registered'])

        # Confirm hashed token row exists in DB and is unused
        rows = db.execute_query(
            "SELECT token_hash, is_used, expires_at FROM password_reset_tokens WHERE user_id = %s ORDER BY expires_at DESC LIMIT 1",
            (self.test_user_id,),
            fetch=True,
        )
        self.assertTrue(bool(rows))
        self.assertEqual(len(rows[0]['token_hash']), 64)
        self.assertFalse(bool(rows[0]['is_used']))

    def test_05_reset_token_expiry_configuration(self):
        """Verify AuthService honors PASSWORD_RESET_TIMEOUT expiry duration."""
        with patch.object(Config, 'PASSWORD_RESET_TIMEOUT', 900):
            raw_token, _, err = AuthService.create_password_reset_token(self.test_email)
            self.assertIsNone(err)
            self.assertTrue(bool(raw_token))
            uid, reason, verr = AuthService.verify_reset_token_detailed(raw_token)
            self.assertEqual(uid, self.test_user_id)
            self.assertIsNone(reason)
            self.assertIsNone(verr)


if __name__ == '__main__':
    unittest.main()
