"""
services/auth_service.py — Core Authentication, JWT Token, and Password Reset Service.
"""

import uuid
import secrets
import time
import hashlib
from datetime import datetime, timezone, timedelta
import jwt
from flask import current_app, has_app_context
from config import get_config
from database.db import db
from models.user_model import User, hash_pw, verify_pw, verify_and_upgrade_pw
from models.audit_log_model import AuditLog
from utils.validators import validate_password_strength

# Precomputed dummy hash to equalize login timing when username/email does not exist (JS-SEC-016)
_DUMMY_PW_HASH = hash_pw("JeevanSetu_Dummy_Timing_Equalizer_#2026!")


def _get_jwt_settings():
    """Retrieve active JWT secret, algorithm, and expiration respecting Flask app.config overrides."""
    cfg = get_config()
    if has_app_context():
        secret = current_app.config.get('JWT_SECRET_KEY') or getattr(cfg, 'JWT_SECRET_KEY', '')
        alg = current_app.config.get('JWT_ALGORITHM') or getattr(cfg, 'JWT_ALGORITHM', 'HS256')
        exp = int(current_app.config.get('JWT_ACCESS_TOKEN_EXPIRES') or getattr(cfg, 'JWT_ACCESS_TOKEN_EXPIRES', 86400))
    else:
        secret = getattr(cfg, 'JWT_SECRET_KEY', '')
        alg = getattr(cfg, 'JWT_ALGORITHM', 'HS256')
        exp = int(getattr(cfg, 'JWT_ACCESS_TOKEN_EXPIRES', 86400))
    return secret, alg, exp


class AuthService:
    """Provides JWT token management, user authentication, and password reset flows."""

    @staticmethod
    def generate_access_token(user, expires_in_seconds=None):
        """Generate a signed JWT access token for a user."""
        jwt_secret, jwt_alg, default_expires = _get_jwt_settings()
        expires_in = expires_in_seconds or default_expires
        now = datetime.now(timezone.utc)
        jti = uuid.uuid4().hex

        user_id = user.id if hasattr(user, 'id') else user['user_id']
        payload = {
            'sub': str(user_id),
            'username': user.username if hasattr(user, 'username') else user['username'],
            'email': user.email if hasattr(user, 'email') else user['email'],
            'role': user.role if hasattr(user, 'role') else user['role'],
            'department': user.department if hasattr(user, 'department') else user.get('department'),
            'patient_id': getattr(user, 'patient_id', None) or (user.get('patient_id') if isinstance(user, dict) else None),
            'jti': jti,
            'iat': now,
            'iat_ms': int(now.timestamp() * 1000),
            'exp': now + timedelta(seconds=expires_in)
        }

        token = jwt.encode(
            payload,
            jwt_secret,
            algorithm=jwt_alg
        )

        return {
            'access_token': token,
            'token_type': 'Bearer',
            'expires_in': expires_in,
            'expires_at': (now + timedelta(seconds=expires_in)).isoformat(),
            'jti': jti
        }

    @staticmethod
    def decode_access_token(token):
        """
        Validate and decode a JWT access token.
        Checks signature, expiration, and checks against the token blacklist.
        """
        jwt_secret, jwt_alg, _ = _get_jwt_settings()
        try:
            payload = jwt.decode(
                token,
                jwt_secret,
                algorithms=[jwt_alg]
            )

            # Check if token JTI is blacklisted
            jti = payload.get('jti')
            if jti and AuthService.is_token_blacklisted(jti):
                return None, 'Token has been revoked/logged out'

            # Check if user had a password-change/reset cutoff invalidating prior tokens
            sub = payload.get('sub')
            iat_ms = payload.get('iat_ms')
            if iat_ms is None and payload.get('iat') is not None:
                try:
                    iat_ms = int(float(payload.get('iat')) * 1000)
                except (TypeError, ValueError):
                    iat_ms = None
            if sub is not None and iat_ms is not None and AuthService.is_token_invalidated_by_password_reset(sub, iat_ms):
                return None, 'Token invalidated after password change or reset. Please log in again.'

            return payload, None
        except jwt.ExpiredSignatureError:
            return None, 'Token has expired'
        except jwt.InvalidTokenError as e:
            return None, f'Invalid token: {str(e)}'

    @staticmethod
    def is_token_blacklisted(jti):
        """Check if a token JTI is present in the blacklist table."""
        try:
            result = db.execute_query(
                "SELECT blacklist_id FROM token_blacklist WHERE token_jti = %s",
                (jti,), fetch=True
            )
            return len(result) > 0
        except Exception:
            return False

    @staticmethod
    def blacklist_token(token_or_jti, user_id=None, expires_at=None):
        """Revoke a token by adding its JTI to the blacklist table."""
        if not token_or_jti:
            return False

        jti = token_or_jti
        if len(token_or_jti) > 64:  # Likely a full JWT string
            payload, _ = AuthService.decode_access_token(token_or_jti)
            if payload:
                jti = payload.get('jti')
                user_id = user_id or payload.get('sub')
                if 'exp' in payload:
                    expires_at = datetime.fromtimestamp(payload['exp'], tz=timezone.utc)

        if not jti:
            return False

        exp = expires_at or (datetime.now(timezone.utc) + timedelta(days=7))
        try:
            db.execute_query(
                """INSERT IGNORE INTO token_blacklist (token_jti, token_type, user_id, expires_at)
                   VALUES (%s, 'access', %s, %s)""",
                (jti, user_id, exp)
            )
            return True
        except Exception as e:
            print(f"[AUTH ERROR] Failed to blacklist token: {e}")
            return False

    @staticmethod
    def authenticate_credentials(username_or_email, password):
        """
        Authenticate user with username or email and password.
        Enforces constant-message anti-enumeration (JS-SEC-016) and transparent
        legacy SHA-256 hash migration (JS-SEC-013).
        Returns: (user_obj, error_message)
        """
        if not username_or_email or not password:
            return None, 'Username/Email and password are required'

        identifier = username_or_email.strip()
        user_row = User.get_by_username(identifier)
        if not user_row:
            user_row = User.get_by_email(identifier)

        if not user_row:
            # Verify against dummy hash to prevent timing-based user enumeration
            verify_pw(password, _DUMMY_PW_HASH)
            return None, 'Invalid username or password'

        verified, _ = verify_and_upgrade_pw(
            password,
            user_row.get('password_hash', ''),
            user_id=user_row.get('user_id')
        )
        if not verified:
            return None, 'Invalid username or password'

        # Check account active status only after password check, returning uniform error to client
        if not user_row.get('is_active', True):
            return None, 'Invalid username or password'

        role_val = (user_row.get('role') or '').strip().lower()
        if user_row.get('role_id') == 1 or role_val in ('admin', 'administrator', 'system_admin', 'superadmin'):
            role_val = 'admin'
            User.record_admin_login(user_row['user_id'])

        user_obj = User(
            user_row['user_id'], user_row['username'], user_row['full_name'],
            user_row['email'], role_val, user_row.get('department'),
            user_row.get('is_active', True), user_row.get('role_id'),
            user_row.get('contact_number'),
            user_row.get('availability')
        )
        return user_obj, None

    @staticmethod
    def revoke_user_tokens(user_id):
        """
        Invalidate all JWT access tokens issued for user_id at or before this timestamp.
        Uses the existing token_blacklist table (zero schema migration required).
        """
        try:
            uid = int(user_id)
        except (TypeError, ValueError):
            return False

        _, _, exp_seconds = _get_jwt_settings()
        cutoff_ms = int(time.time() * 1000)
        revocation_jti = f"PW_RESET_BEFORE:{uid}:{cutoff_ms}:{secrets.token_hex(4)}"
        revocation_expires = datetime.now() + timedelta(seconds=exp_seconds + 60)
        try:
            db.execute_query(
                """INSERT INTO token_blacklist (token_jti, token_type, user_id, expires_at)
                   VALUES (%s, 'access', %s, %s)""",
                (revocation_jti, uid, revocation_expires)
            )
            return True
        except Exception:
            return False

    @staticmethod
    def is_token_invalidated_by_password_reset(user_id, token_iat_ms):
        """Return True if user changed or reset their password at or after this token was issued."""
        try:
            uid = int(user_id)
        except (TypeError, ValueError):
            return False
        try:
            rows = db.execute_query(
                """SELECT token_jti FROM token_blacklist
                   WHERE user_id = %s AND token_jti LIKE 'PW_RESET_BEFORE:%%' AND expires_at > NOW()""",
                (uid,), fetch=True
            )
            if not rows:
                return False
            for r in rows:
                parts = str(r.get('token_jti', '')).split(':')
                if len(parts) >= 3:
                    try:
                        cutoff_ms = int(parts[2])
                        if int(token_iat_ms) <= cutoff_ms:
                            return True
                    except (TypeError, ValueError):
                        continue
            return False
        except Exception:
            return False

    @staticmethod
    def create_password_reset_token(email_or_username):
        """
        Generate a cryptographically secure, single-use, time-limited password reset token.
        Stores only SHA-256 hash in password_reset_tokens and invalidates prior active tokens.
        Returns: (raw_token, user_dict, error)
        """
        identifier = (email_or_username or '').strip()
        if not identifier:
            return None, None, 'Email address is required'

        user_row = User.get_by_email(identifier)
        if not user_row and '@' not in identifier:
            user_row = User.get_by_username(identifier)

        if not user_row:
            return None, None, 'User not found with provided identifier'

        if not user_row.get('is_active', True):
            return None, None, 'Account is deactivated'

        config = get_config()
        raw_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw_token.encode('utf-8')).hexdigest()
        expires_at = datetime.now() + timedelta(seconds=config.PASSWORD_RESET_TIMEOUT)

        # Invalidate old unused reset tokens for this user
        db.execute_query(
            "UPDATE password_reset_tokens SET is_used = TRUE WHERE user_id = %s AND is_used = FALSE",
            (user_row['user_id'],)
        )

        # Insert hashed reset token only (raw token is never persisted)
        db.execute_query(
            """INSERT INTO password_reset_tokens (user_id, token_hash, expires_at, is_used)
               VALUES (%s, %s, %s, FALSE)""",
            (user_row['user_id'], token_hash, expires_at)
        )

        return raw_token, user_row, None

    @staticmethod
    def verify_reset_token_detailed(raw_token):
        """
        Validate password reset token and classify reason when invalid.
        Returns: (user_id, reason_code, error_message)
          reason_code is None when valid, or one of: 'missing', 'invalid', 'used', 'expired', 'inactive'.
        """
        if not raw_token or not isinstance(raw_token, str):
            return None, 'missing', 'Reset token is required.'

        cleaned_token = raw_token.strip()
        if not cleaned_token or len(cleaned_token) > 512:
            return None, 'invalid', 'This password reset link is invalid.'

        token_hash = hashlib.sha256(cleaned_token.encode('utf-8')).hexdigest()
        result = db.execute_query(
            """SELECT prt.user_id, prt.expires_at, prt.is_used, u.is_active
               FROM password_reset_tokens prt
               JOIN users u ON prt.user_id = u.user_id
               WHERE prt.token_hash = %s
               LIMIT 1""",
            (token_hash,), fetch=True
        )

        if not result:
            return None, 'invalid', 'This password reset link is invalid or unrecognized.'

        row = result[0]
        if row.get('is_used'):
            return None, 'used', 'This password reset link has already been used. Please request a new reset link.'

        exp = row.get('expires_at')
        if exp is None or exp <= datetime.now():
            return None, 'expired', 'This password reset link has expired. Please request a new reset link.'

        if not row.get('is_active', True):
            return None, 'inactive', 'This account is deactivated and cannot reset its password.'

        return row['user_id'], None, None

    @staticmethod
    def verify_reset_token(raw_token):
        """
        Verify password reset token validity.
        Returns: (user_id, error_message)
        """
        user_id, _, err = AuthService.verify_reset_token_detailed(raw_token)
        return user_id, err

    @staticmethod
    def reset_password_with_token(raw_token, new_password, ip_address=None):
        """
        Reset user password using token in an atomic transaction.
        Enforces password policy, prevents token replay, syncs role tables,
        and revokes existing JWT access tokens for that user.
        """
        is_strong, pw_errors = validate_password_strength(new_password)
        if not is_strong:
            return False, pw_errors[0]

        user_id, _, err = AuthService.verify_reset_token_detailed(raw_token)
        if err:
            return False, err

        cleaned_token = raw_token.strip()
        token_hash = hashlib.sha256(cleaned_token.encode('utf-8')).hexdigest()
        pw_hash = hash_pw(new_password)
        config = get_config()
        cutoff_ms = int(time.time() * 1000)
        revocation_jti = f"PW_RESET_BEFORE:{user_id}:{cutoff_ms}:{secrets.token_hex(4)}"
        revocation_expires = datetime.now() + timedelta(seconds=config.JWT_ACCESS_TOKEN_EXPIRES + 60)

        with db.transaction() as cursor:
            # Atomically consume this token only if unused & unexpired (prevents concurrent replay)
            cursor.execute(
                """UPDATE password_reset_tokens
                   SET is_used = TRUE
                   WHERE token_hash = %s AND is_used = FALSE AND expires_at > NOW()""",
                (token_hash,)
            )
            if cursor.rowcount != 1:
                return False, 'This password reset link has expired or was already used.'

            # Update primary user credentials
            cursor.execute(
                "UPDATE users SET password_hash = %s WHERE user_id = %s",
                (pw_hash, user_id)
            )

            # Sync password hash on role-specific tables if rows exist
            cursor.execute(
                "UPDATE doctors SET password_hash = %s WHERE user_id = %s",
                (pw_hash, user_id)
            )
            cursor.execute(
                "UPDATE nurses SET password_hash = %s WHERE user_id = %s",
                (pw_hash, user_id)
            )
            cursor.execute(
                "UPDATE admins SET password_hash = %s WHERE user_id = %s",
                (pw_hash, user_id)
            )

            # Invalidate any other pending unused reset tokens for this user
            cursor.execute(
                "UPDATE password_reset_tokens SET is_used = TRUE WHERE user_id = %s AND is_used = FALSE",
                (user_id,)
            )

            # Record JWT revocation cutoff marker in existing token_blacklist table
            cursor.execute(
                """INSERT INTO token_blacklist (token_jti, token_type, user_id, expires_at)
                   VALUES (%s, 'access', %s, %s)""",
                (revocation_jti, user_id, revocation_expires)
            )

        # Log to audit trail (never log tokens or passwords)
        try:
            AuditLog.log(
                action='password_reset_token_success',
                user_id=user_id,
                entity_type='user',
                entity_id=user_id,
                ip_address=ip_address,
                description='Password reset successfully using single-use reset token'
            )
        except Exception:
            pass

        return True, 'Password has been reset successfully'
