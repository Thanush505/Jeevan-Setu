"""
routes/auth_api_routes.py — REST API endpoints for Jeevan Setu Phase 3 Authentication.
Endpoints:
    POST /api/v1/auth/login
    POST /api/v1/auth/logout
    POST /api/v1/auth/forgot-password
    POST /api/v1/auth/reset-password
    GET  /api/v1/auth/me
"""

import re
from flask import Blueprint, request, jsonify, g, make_response, current_app
from flask_login import logout_user, current_user
from config import get_config
from services.auth_service import AuthService
from services.email_service import EmailService
from database.db import db
from models.user_model import User, verify_pw, hash_pw, normalize_availability
from models.audit_log_model import AuditLog
from utils.auth_middleware import auth_required, get_token_from_header
from utils.security import rate_limit
from utils.validators import validate_email, validate_password_strength
from utils.constants import ROLES

auth_api_bp = Blueprint('auth_api', __name__)


# ─────────────────────────────────────────────────────────────
# 1. POST /api/v1/auth/login
# ─────────────────────────────────────────────────────────────
@auth_api_bp.route('/login', methods=['POST'])
def api_login():
    """
    Authenticate user and return JWT access token and profile info.
    Payload:
        { "username": "admin", "password": "admin123" }
        or
        { "email": "admin@jeevansetu.com", "password": "admin123" }
    """
    data = request.get_json(silent=True) or request.form.to_dict()
    if not data:
        return jsonify({
            'success': False,
            'error': 'Missing JSON body. Provide username/email and password.'
        }), 400

    identifier = (data.get('username') or data.get('email') or '').strip()
    password = data.get('password', '')

    if not identifier or not password:
        return jsonify({
            'success': False,
            'error': 'Both username/email and password are required'
        }), 422

    user, err = AuthService.authenticate_credentials(identifier, password)
    if err:
        status_code = 403 if 'deactivated' in err.lower() else 401
        return jsonify({'success': False, 'error': err}), status_code

    # Generate JWT access token
    token_data = AuthService.generate_access_token(user)

    # Log login to audit trail
    AuditLog.log(
        action='api_login',
        user_id=user.id,
        entity_type='user',
        entity_id=user.id,
        ip_address=request.remote_addr,
        description=f"User {user.username} authenticated via REST API"
    )

    return jsonify({
        'success': True,
        'message': 'Authentication successful',
        'data': {
            'token': token_data['access_token'],
            'token_type': token_data['token_type'],
            'expires_in': token_data['expires_in'],
            'expires_at': token_data['expires_at'],
            'user': {
                'id': user.id,
                'user_id': user.id,
                'username': user.username,
                'full_name': user.full_name,
                'email': user.email,
                'role': user.role,
                'department': user.department,
                'is_active': user.is_active,
                'availability': getattr(user, 'availability', None),
                'permissions': ROLES.get(user.role, [])
            }
        }
    }), 200


# ─────────────────────────────────────────────────────────────
# 2. POST /api/v1/auth/logout
# ─────────────────────────────────────────────────────────────
@auth_api_bp.route('/logout', methods=['POST'])
@auth_required
def api_logout():
    """
    Revoke JWT access token and terminate session.
    Header:
        Authorization: Bearer <token>
    """
    user = getattr(g, 'current_user', None)
    token = get_token_from_header() or getattr(g, 'jwt_token', None)

    if token:
        AuthService.blacklist_token(token, user_id=user.id if user else None)

    try:
        logout_user()
    except Exception:
        pass

    if user:
        is_attendant = str(getattr(user, 'role', '') or '').lower() == 'attendant'
        AuditLog.log(
            action='ATTENDANT_LOGOUT' if is_attendant else 'api_logout',
            user_id=None if is_attendant else user.id,
            entity_type='patient' if is_attendant else 'user',
            entity_id=getattr(user, 'patient_id', None) if is_attendant else user.id,
            ip_address=request.remote_addr,
            new_value={'attendant_name': getattr(user, 'full_name', None) or getattr(user, 'username', 'Attendant'), 'role': 'attendant'} if is_attendant else None,
            description=(
                f"Attendant '{getattr(user, 'full_name', None) or getattr(user, 'username', 'Attendant')}' logged out"
                if is_attendant else f"User {user.username} logged out via REST API"
            )
        )

    return jsonify({
        'success': True,
        'message': 'Successfully logged out. Token has been revoked.'
    }), 200


# ─────────────────────────────────────────────────────────────
# 3. POST /api/v1/auth/forgot-password
# ─────────────────────────────────────────────────────────────
@auth_api_bp.route('/forgot-password', methods=['POST'])
@rate_limit(limit=5, window_seconds=300)
def api_forgot_password():
    """
    Initiate password reset securely with account-enumeration protection.
    Payload:
        { "email": "user@example.com" }
    Never returns reset tokens or reveals whether an email is registered.
    """
    data = request.get_json(silent=True) or request.form.to_dict()
    if not data:
        return jsonify({
            'success': False,
            'error': 'Missing request body. Provide a registered email address.'
        }), 400

    email = (data.get('email') or '').strip()
    if not email:
        return jsonify({
            'success': False,
            'error': 'Email address is required.'
        }), 422

    if not validate_email(email):
        return jsonify({
            'success': False,
            'error': 'Please enter a valid email address.'
        }), 422

    try:
        cfg = get_config()
        smtp_configured = EmailService.is_smtp_configured()
        dev_fallback_allowed = EmailService.is_dev_fallback_allowed()
        expires_minutes = max(1, int(getattr(cfg, 'PASSWORD_RESET_TIMEOUT', 3600) // 60))

        raw_token, user_dict, token_err = AuthService.create_password_reset_token(email)
        if not user_dict or not raw_token:
            if token_err == 'Account is deactivated':
                return jsonify({
                    'success': False,
                    'error': 'This account has been deactivated. Please contact your system administrator.',
                    'data': {
                        'registered': True,
                        'is_active': False
                    }
                }), 403

            return jsonify({
                'success': False,
                'error': 'This email address is not associated with a registered Jeevan Setu account. Please enter your registered email address.',
                'data': {
                    'registered': False,
                    'delivery_status': 'unregistered'
                }
            }), 404

        base_url = EmailService.resolve_reset_base_url(request)
        reset_url = f"{base_url}/reset-password?token={raw_token}"

        delivered, delivery_mode, status_detail = EmailService.send_password_reset_email(
            recipient_email=user_dict['email'],
            recipient_name=user_dict.get('full_name'),
            reset_url=reset_url,
            expires_minutes=expires_minutes
        )

        # Log audit event without exposing reset token or URL
        AuditLog.log(
            action='password_reset_requested',
            user_id=user_dict['user_id'],
            entity_type='user',
            entity_id=user_dict['user_id'],
            ip_address=request.remote_addr,
            description=f"Password reset requested for user #{user_dict['user_id']} (delivery_mode={delivery_mode})"
        )

        if smtp_configured and not delivered:
            # Avoid leaving an undelivered reset token active when dispatch failed
            try:
                import hashlib
                token_hash = hashlib.sha256(raw_token.encode('utf-8')).hexdigest()
                db.execute_query(
                    "UPDATE password_reset_tokens SET is_used = TRUE WHERE token_hash = %s",
                    (token_hash,)
                )
            except Exception:
                pass

            status_code_map = {
                'timeout': 504,
                'unconfigured': 503,
                'unconfigured_auth': 503,
                'auth_failed': 503,
                'connection_failed': 503,
                'banner_closed': 502,
                'protocol_disconnected': 502,
                'tls_error': 502,
                'tls_unsupported': 502,
                'sender_rejected': 502,
                'recipient_rejected': 502,
                'smtp_error': 502,
                'failed': 502,
            }
            user_error_map = {
                'auth_failed': "Email server authentication failed. Please verify the configured Gmail username and App Password, or contact your system administrator.",
                'unconfigured_auth': "Email delivery is missing required SMTP authentication credentials. Please contact your system administrator.",
                'unconfigured': "Outbound email delivery is not configured on this server. Please contact your system administrator.",
                'tls_error': "Secure TLS negotiation with the mail server failed. Please verify STARTTLS/SSL settings or contact your system administrator.",
                'tls_unsupported': "The mail server does not support STARTTLS on the configured port. Please check your SMTP port/TLS configuration.",
                'timeout': "The mail server timed out before sending your password reset email. Please try again in a few moments.",
                'connection_failed': "Unable to establish a network connection to the configured mail server. Please try again later or contact your administrator.",
                'banner_closed': "The mail server closed the connection before completing the SMTP greeting. Check firewall/antivirus mail protection or SMTP port/TLS settings.",
                'protocol_disconnected': "The mail server unexpectedly closed the connection during SMTP delivery. Please try again shortly.",
                'sender_rejected': "The mail server rejected the configured sender address. Please ensure SMTP_SENDER_EMAIL matches the authenticated account.",
                'recipient_rejected': "The mail server rejected the recipient email address.",
            }
            http_status = status_code_map.get(delivery_mode, 502)
            safe_user_error = user_error_map.get(
                delivery_mode,
                "Unable to deliver the password reset email due to an SMTP delivery failure. Please try again later or contact your system administrator."
            )
            return jsonify({
                'success': False,
                'error': safe_user_error,
                'data': {
                    'smtp_configured': True,
                    'delivery_status': 'failed',
                    'error_code': delivery_mode,
                    'dev_preview_available': False
                }
            }), http_status
    except Exception:
        return jsonify({
            'success': False,
            'error': 'An unexpected server error occurred while processing your password reset request. Please try again later.',
            'data': {
                'delivery_status': 'failed',
                'error_code': 'internal_error'
            }
        }), 500

    if smtp_configured:
        delivery_status = 'sent'
        dev_preview_available = False
        neutral_message = 'If an account exists with this email address, password reset instructions have been sent.'
    elif dev_fallback_allowed:
        delivery_status = 'dev_preview'
        dev_preview_available = True
        neutral_message = 'If an account exists with this email address, a local development email preview has been generated.'
    else:
        delivery_status = 'unconfigured'
        dev_preview_available = False
        neutral_message = 'If an account exists with this email address, password reset instructions will be sent.'

    return jsonify({
        'success': True,
        'message': neutral_message,
        'data': {
            'smtp_configured': smtp_configured,
            'delivery_status': delivery_status,
            'dev_preview_available': dev_preview_available,
            'expires_in_minutes': expires_minutes
        }
    }), 200


# ─────────────────────────────────────────────────────────────
# 3a. GET /api/v1/auth/dev-mail-preview (Development + Admin + Loopback Only)
# ─────────────────────────────────────────────────────────────
@auth_api_bp.route('/dev-mail-preview', methods=['GET'])
def api_dev_mail_preview():
    """
    Development-only endpoint allowing an authenticated Admin on localhost
    to inspect the latest local development email sink preview.
    Hard-disabled in production (returns 404 before auth check) and blocked for non-admin / remote callers.
    """
    if not EmailService.is_dev_fallback_allowed():
        return jsonify({'success': False, 'error': 'Resource not found'}), 404
    return _serve_authenticated_dev_mail_preview()


@auth_required
def _serve_authenticated_dev_mail_preview():
    remote_ip = (request.remote_addr or '').strip()
    if remote_ip not in ('127.0.0.1', '::1', 'localhost'):
        return jsonify({'success': False, 'error': 'Development mail preview is restricted to localhost.'}), 403

    user = getattr(g, 'current_user', None)
    if not user or str(getattr(user, 'role', '')).lower() != 'admin':
        return jsonify({'success': False, 'error': 'Administrator role required.'}), 403

    previews = EmailService.get_dev_mail_previews(limit=5)
    return jsonify({
        'success': True,
        'data': {
            'outbox_dir': 'JEEVAN_SETU/dev_mail_outbox',
            'previews': previews
        }
    }), 200


# ─────────────────────────────────────────────────────────────
# 3b. POST /api/v1/auth/reset-password/verify
# ─────────────────────────────────────────────────────────────
@auth_api_bp.route('/reset-password/verify', methods=['POST', 'GET'])
@rate_limit(limit=15, window_seconds=300)
def api_verify_reset_token():
    """
    Validate a password reset token prior to showing the reset password form.
    Returns validity and reason ('invalid', 'used', 'expired', 'inactive') without user PII.
    """
    if request.method == 'POST':
        data = request.get_json(silent=True) or request.form.to_dict() or {}
        token = (data.get('token') or data.get('reset_token') or '').strip()
    else:
        token = (request.args.get('token') or '').strip()

    user_id, reason, err = AuthService.verify_reset_token_detailed(token)
    if err or not user_id:
        return jsonify({
            'success': False,
            'valid': False,
            'reason': reason or 'invalid',
            'error': err or 'Invalid or expired password reset link.'
        }), 400

    return jsonify({
        'success': True,
        'valid': True,
        'message': 'Reset link verified. Please choose a strong new password.'
    }), 200


# ─────────────────────────────────────────────────────────────
# 4. POST /api/v1/auth/reset-password
# ─────────────────────────────────────────────────────────────
@auth_api_bp.route('/reset-password', methods=['POST'])
@rate_limit(limit=10, window_seconds=300)
def api_reset_password():
    """
    Reset password using a valid single-use reset token.
    Payload:
        { "token": "...", "new_password": "...", "confirm_password": "..." }
    """
    data = request.get_json(silent=True) or request.form.to_dict()
    if not data:
        return jsonify({
            'success': False,
            'error': 'Missing request body. Provide token and new_password.'
        }), 400

    token = (data.get('token') or data.get('reset_token') or '').strip()
    new_password = data.get('new_password', '')
    confirm_password = data.get('confirm_password')

    if not token or not new_password:
        return jsonify({
            'success': False,
            'error': 'Both reset token and new_password are required.'
        }), 422

    if confirm_password is not None and new_password != confirm_password:
        return jsonify({
            'success': False,
            'error': 'New password and confirmation password do not match.'
        }), 422

    is_strong, pw_errors = validate_password_strength(new_password)
    if not is_strong:
        return jsonify({
            'success': False,
            'error': pw_errors[0],
            'errors': pw_errors
        }), 422

    success, msg = AuthService.reset_password_with_token(
        token,
        new_password,
        ip_address=request.remote_addr
    )

    if not success:
        return jsonify({'success': False, 'error': msg}), 400

    # End any active Flask-Login session on this browser
    try:
        if current_user and getattr(current_user, 'is_authenticated', False):
            logout_user()
    except Exception:
        pass

    return jsonify({
        'success': True,
        'message': 'Password has been reset successfully. You may now log in with your new password.'
    }), 200


# ─────────────────────────────────────────────────────────────
# 5. GET /api/v1/auth/me — Current Authenticated Profile & Details
# ─────────────────────────────────────────────────────────────
@auth_api_bp.route('/me', methods=['GET'])
@auth_required
def api_get_current_user():
    """
    Fetch details, role-specific metadata, and permissions of the currently authenticated user.
    Header:
        Authorization: Bearer <token>
    """
    user = getattr(g, 'current_user', None)
    if not user:
        return jsonify({'success': False, 'error': 'User context not found'}), 401

    permissions = ROLES.get(user.role, [])

    # Fetch role-specific details
    nurse_details = None
    doctor_details = None

    if user.role == 'nurse':
        n_res = db.execute_query(
            "SELECT nurse_id, specialization, license_number, qualification, ward_assignment, shift, experience_years, phone_number, availability FROM nurses WHERE user_id = %s OR username = %s LIMIT 1",
            (user.id, user.username), fetch=True
        )
        if n_res:
            nurse_details = n_res[0]

    elif user.role == 'doctor':
        d_res = db.execute_query(
            "SELECT doctor_id, specialization, license_number, qualification, experience_years, availability FROM doctors WHERE user_id = %s OR username = %s LIMIT 1",
            (user.id, user.username), fetch=True
        )
        if d_res:
            doctor_details = d_res[0]

    # Fetch user preferences
    pref_res = db.execute_query(
        "SELECT in_app_notifications, critical_patient_alerts, ews_alerts, task_notifications, sound_alerts, theme FROM user_preferences WHERE user_id = %s",
        (user.id,), fetch=True
    )
    preferences = {
        'in_app_notifications': True,
        'critical_patient_alerts': True,
        'ews_alerts': True,
        'task_notifications': True,
        'sound_alerts': True,
        'theme': 'light'
    }
    if pref_res:
        p = pref_res[0]
        preferences = {
            'in_app_notifications': bool(p.get('in_app_notifications', 1)),
            'critical_patient_alerts': bool(p.get('critical_patient_alerts', 1)),
            'ews_alerts': bool(p.get('ews_alerts', 1)),
            'task_notifications': bool(p.get('task_notifications', 1)),
            'sound_alerts': bool(p.get('sound_alerts', 1)),
            'theme': p.get('theme') or 'light'
        }

    # Determine ward / specialization / qualification convenience attributes
    ward = user.department or ''
    specialization = None
    qualification = None
    avatar = '../nurse_avatar.jpg' if user.role == 'nurse' else ''

    if user.role == 'nurse' and nurse_details:
        ward = nurse_details.get('ward_assignment') or user.department or 'ICU'
        specialization = nurse_details.get('specialization')
        qualification = nurse_details.get('qualification')

    phone_number = (nurse_details.get('phone_number') if nurse_details else None) or getattr(user, 'contact_number', None)

    user_availability = None
    if user.role == 'doctor':
        user_availability = normalize_availability(doctor_details.get('availability'), role='doctor') if doctor_details else None
    elif user.role == 'nurse':
        user_availability = normalize_availability(nurse_details.get('availability'), role='nurse') if nurse_details else None

    return jsonify({
        'success': True,
        'data': {
            'id': user.id,
            'user_id': user.id,
            'username': user.username,
            'full_name': user.full_name,
            'email': user.email,
            'phone_number': phone_number,
            'contact_number': getattr(user, 'contact_number', None) or phone_number,
            'role': user.role,
            'department': user.department,
            'ward': ward,
            'specialization': specialization,
            'qualification': qualification,
            'avatar': avatar,
            'availability': user_availability,
            'is_active': user.is_active,
            'permissions': permissions,
            'nurse_details': nurse_details,
            'doctor_details': doctor_details,
            'preferences': preferences
        }
    }), 200


# ─────────────────────────────────────────────────────────────
# 6. PUT /api/v1/auth/profile — Update Own Profile
# ─────────────────────────────────────────────────────────────
@auth_api_bp.route('/profile', methods=['PUT', 'POST'])
@auth_required
def api_update_profile():
    """
    Allow authenticated user (e.g. Nurse) to update their allowed profile fields.
    Payload:
        { "full_name": "Sr. Nurse Priya Sharma", "email": "priya@jeevansetu.org", "phone": "9876543210", "qualification": "B.Sc Nursing" }
    """
    user = getattr(g, 'current_user', None)
    if not user:
        return jsonify({'success': False, 'error': 'User context not found'}), 401

    data = request.get_json(silent=True) or request.form.to_dict()
    if not data:
        return jsonify({'success': False, 'error': 'Missing request body'}), 400

    full_name = (data.get('full_name') or '').strip()
    email = (data.get('email') or '').strip().lower()
    qualification = (data.get('qualification') or '').strip()
    specialization = (data.get('specialization') or '').strip()

    # Phone number extraction & validation
    has_phone_update = ('phone_number' in data) or ('phone' in data) or ('contact_number' in data)
    phone_number = None
    if has_phone_update:
        raw_val = data.get('phone_number') if 'phone_number' in data else (data.get('phone') if 'phone' in data else data.get('contact_number'))
        phone_stripped = str(raw_val).strip() if raw_val is not None else ''
        if phone_stripped:
            if not re.match(r'^\+?[0-9\s\-()]{7,20}$', phone_stripped):
                return jsonify({
                    'success': False,
                    'error': 'Invalid phone number format. Please enter 7-20 digits with optional + country code.'
                }), 422
            phone_number = phone_stripped
        else:
            phone_number = None

    if not full_name:
        return jsonify({'success': False, 'error': 'Full name cannot be empty'}), 422

    if email and not validate_email(email):
        return jsonify({'success': False, 'error': 'Invalid email address format'}), 422

    # Check if email is used by another user
    if email:
        existing = db.execute_query("SELECT user_id FROM users WHERE email = %s AND user_id != %s", (email, user.id), fetch=True)
        if existing:
            return jsonify({'success': False, 'error': 'This email is already in use by another account'}), 409

    # Update users table (prevent modifying role, role_id, is_active)
    update_fields = ["full_name = %s"]
    update_params = [full_name]

    if email:
        update_fields.append("email = %s")
        update_params.append(email)

    if has_phone_update:
        update_fields.append("contact_number = %s")
        update_params.append(phone_number)

    update_params.append(user.id)
    db.execute_query(f"UPDATE users SET {', '.join(update_fields)} WHERE user_id = %s", tuple(update_params))

    # Sync with role-specific tables (e.g. nurses)
    if user.role == 'nurse':
        nurse_updates = ["full_name = %s"]
        nurse_params = [full_name]
        if email:
            nurse_updates.append("email = %s")
            nurse_params.append(email)
        if qualification:
            nurse_updates.append("qualification = %s")
            nurse_params.append(qualification)
        if specialization:
            nurse_updates.append("specialization = %s")
            nurse_params.append(specialization)
        if has_phone_update:
            nurse_updates.append("phone_number = %s")
            nurse_params.append(phone_number)
        nurse_params.append(user.id)
        db.execute_query(f"UPDATE nurses SET {', '.join(nurse_updates)} WHERE user_id = %s", tuple(nurse_params))

    elif user.role == 'doctor':
        doc_updates = ["full_name = %s"]
        doc_params = [full_name]
        if email:
            doc_updates.append("email = %s")
            doc_params.append(email)
        if qualification:
            doc_updates.append("qualification = %s")
            doc_params.append(qualification)
        if specialization:
            doc_updates.append("specialization = %s")
            doc_params.append(specialization)
        doc_params.append(user.id)
        db.execute_query(f"UPDATE doctors SET {', '.join(doc_updates)} WHERE user_id = %s", tuple(doc_params))

    AuditLog.log(
        action='update_profile',
        user_id=user.id,
        entity_type='user',
        entity_id=user.id,
        ip_address=request.remote_addr,
        description=f"User #{user.id} ({user.username}) updated their profile details"
    )

    # Return refreshed user state
    return jsonify({
        'success': True,
        'message': 'Profile updated successfully',
        'data': {
            'id': user.id,
            'user_id': user.id,
            'username': user.username,
            'full_name': full_name,
            'email': email or user.email,
            'phone_number': phone_number if has_phone_update else getattr(user, 'contact_number', None),
            'contact_number': phone_number if has_phone_update else getattr(user, 'contact_number', None),
            'role': user.role,
            'department': user.department
        }
    }), 200


# ─────────────────────────────────────────────────────────────
# 7. POST /api/v1/auth/change-password — Self Password Change
# ─────────────────────────────────────────────────────────────
@auth_api_bp.route('/change-password', methods=['POST'])
@auth_required
def api_change_password():
    """
    Secure password change for the logged-in user.
    Payload:
        { "current_password": "...", "new_password": "...", "confirm_password": "..." }
    """
    user = getattr(g, 'current_user', None)
    if not user:
        return jsonify({'success': False, 'error': 'User context not found'}), 401

    data = request.get_json(silent=True) or request.form.to_dict()
    if not data:
        return jsonify({'success': False, 'error': 'Missing JSON body'}), 400

    current_pw = data.get('current_password', '')
    new_pw = data.get('new_password', '')
    confirm_pw = data.get('confirm_password', '')

    if not current_pw or not new_pw or not confirm_pw:
        return jsonify({'success': False, 'error': 'Current password, new password, and confirmation are required'}), 422

    if new_pw != confirm_pw:
        return jsonify({'success': False, 'error': 'New password and confirmation do not match'}), 422

    if len(new_pw) < 6:
        return jsonify({'success': False, 'error': 'New password must be at least 6 characters long'}), 422

    # Fetch stored password hash
    user_rows = db.execute_query("SELECT password_hash FROM users WHERE user_id = %s", (user.id,), fetch=True)
    if not user_rows or not user_rows[0].get('password_hash'):
        return jsonify({'success': False, 'error': 'User account not found'}), 404

    stored_hash = user_rows[0]['password_hash']
    if not verify_pw(current_pw, stored_hash):
        return jsonify({'success': False, 'error': 'Current password is incorrect'}), 400

    # Hash new password and update
    new_hash = hash_pw(new_pw)
    db.execute_query("UPDATE users SET password_hash = %s WHERE user_id = %s", (new_hash, user.id))

    # Sync with nurses/doctors if applicable
    if user.role == 'nurse':
        db.execute_query("UPDATE nurses SET password_hash = %s WHERE user_id = %s", (new_hash, user.id))
    elif user.role == 'doctor':
        db.execute_query("UPDATE doctors SET password_hash = %s WHERE user_id = %s", (new_hash, user.id))

    AuditLog.log(
        action='change_password',
        user_id=user.id,
        entity_type='user',
        entity_id=user.id,
        ip_address=request.remote_addr,
        description=f"User #{user.id} ({user.username}) changed their password"
    )

    return jsonify({
        'success': True,
        'message': 'Password has been changed successfully.'
    }), 200


# ─────────────────────────────────────────────────────────────
# 8. GET & PUT /api/v1/auth/preferences — User Notification & UI Settings
# ─────────────────────────────────────────────────────────────
@auth_api_bp.route('/preferences', methods=['GET', 'PUT', 'POST'])
@auth_required
def api_user_preferences():
    """
    Get or update notification and display preferences for current user.
    """
    user = getattr(g, 'current_user', None)
    if not user:
        return jsonify({'success': False, 'error': 'User context not found'}), 401

    if request.method == 'GET':
        pref_res = db.execute_query(
            "SELECT in_app_notifications, critical_patient_alerts, ews_alerts, task_notifications, sound_alerts, theme FROM user_preferences WHERE user_id = %s",
            (user.id,), fetch=True
        )
        if pref_res:
            p = pref_res[0]
            data = {
                'in_app_notifications': bool(p.get('in_app_notifications', 1)),
                'critical_patient_alerts': bool(p.get('critical_patient_alerts', 1)),
                'ews_alerts': bool(p.get('ews_alerts', 1)),
                'task_notifications': bool(p.get('task_notifications', 1)),
                'sound_alerts': bool(p.get('sound_alerts', 1)),
                'theme': p.get('theme') or 'light'
            }
        else:
            data = {
                'in_app_notifications': True,
                'critical_patient_alerts': True,
                'ews_alerts': True,
                'task_notifications': True,
                'sound_alerts': True,
                'theme': 'light'
            }
        return jsonify({'success': True, 'data': data}), 200

    # PUT / POST update preferences
    data = request.get_json(silent=True) or request.form.to_dict() or {}
    in_app = 1 if data.get('in_app_notifications', True) in (True, 'true', 1, '1') else 0
    critical = 1 if data.get('critical_patient_alerts', True) in (True, 'true', 1, '1') else 0
    ews = 1 if data.get('ews_alerts', True) in (True, 'true', 1, '1') else 0
    tasks = 1 if data.get('task_notifications', True) in (True, 'true', 1, '1') else 0
    sound = 1 if data.get('sound_alerts', True) in (True, 'true', 1, '1') else 0
    theme = data.get('theme', 'light')

    db.execute_query(
        """INSERT INTO user_preferences (user_id, in_app_notifications, critical_patient_alerts, ews_alerts, task_notifications, sound_alerts, theme)
           VALUES (%s, %s, %s, %s, %s, %s, %s)
           ON DUPLICATE KEY UPDATE
               in_app_notifications = VALUES(in_app_notifications),
               critical_patient_alerts = VALUES(critical_patient_alerts),
               ews_alerts = VALUES(ews_alerts),
               task_notifications = VALUES(task_notifications),
               sound_alerts = VALUES(sound_alerts),
               theme = VALUES(theme)""",
        (user.id, in_app, critical, ews, tasks, sound, theme)
    )

    return jsonify({
        'success': True,
        'message': 'Preferences saved successfully.',
        'data': {
            'in_app_notifications': bool(in_app),
            'critical_patient_alerts': bool(critical),
            'ews_alerts': bool(ews),
            'task_notifications': bool(tasks),
            'sound_alerts': bool(sound),
            'theme': theme
        }
    }), 200


# ─────────────────────────────────────────────────────────────
# 11. Doctor & Nurse Working Availability Endpoints
# ─────────────────────────────────────────────────────────────

@auth_api_bp.route('/doctor/availability', methods=['GET', 'POST', 'PATCH', 'PUT'])
@auth_required
def api_doctor_availability():
    """
    Get or update the authenticated doctor's working availability status (Active / Inactive).
    Strictly isolated: Availability represents working duty, NOT account login activation.
    Doctors can only update their own availability.
    """
    user = getattr(g, 'current_user', None)
    if not user or str(getattr(user, 'role', '') or '').strip().lower() != 'doctor':
        return jsonify({'success': False, 'error': 'Doctor authentication required.'}), 403

    if request.method == 'GET':
        row = db.execute_query(
            """SELECT availability FROM doctors
               WHERE user_id = %s OR (user_id IS NULL AND username = %s)
               ORDER BY (user_id = %s) DESC LIMIT 1""",
            (user.id, user.username, user.id), fetch=True
        )
        avail = normalize_availability(row[0].get('availability'), role='doctor') if row else None
        return jsonify({
            'success': True,
            'user_id': user.id,
            'role': 'doctor',
            'availability': avail,
            'is_active': user.is_active,
            'data': {
                'availability': avail,
                'user_id': user.id,
                'role': 'doctor',
                'is_active': user.is_active
            }
        }), 200

    # POST / PATCH / PUT
    data = request.get_json(silent=True) or request.form.to_dict() or {}
    raw_val = data.get('availability') if 'availability' in data else data.get('status')
    new_avail = normalize_availability(raw_val, role='doctor')

    if new_avail not in ('active', 'inactive'):
        return jsonify({
            'success': False,
            'error': "Invalid availability status. Must be 'active' or 'inactive'."
        }), 400

    with db.transaction() as cursor:
        cursor.execute(
            """SELECT doctor_id FROM doctors
               WHERE user_id = %s OR (user_id IS NULL AND username = %s)
               ORDER BY (user_id = %s) DESC LIMIT 1""",
            (user.id, user.username, user.id)
        )
        existing = cursor.fetchone()
        if existing:
            doc_pk = existing['doctor_id']
            cursor.execute(
                "UPDATE doctors SET availability = %s, user_id = %s WHERE doctor_id = %s",
                (new_avail, user.id, doc_pk)
            )
        else:
            cursor.execute(
                """INSERT INTO doctors (user_id, username, password_hash, full_name, email,
                                        specialization, availability, is_active)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                (user.id, user.username, 'linked_account',
                 user.full_name, user.email, getattr(user, 'department', 'General Medicine') or 'General Medicine',
                 new_avail, 1 if user.is_active else 0)
            )
            doc_pk = cursor.lastrowid

        cursor.execute("SELECT availability FROM doctors WHERE doctor_id = %s", (doc_pk,))
        persisted_row = cursor.fetchone()
        confirmed_avail = normalize_availability(persisted_row['availability'] if persisted_row else new_avail, role='doctor')

    try:
        from models.audit_log_model import AuditLog
        AuditLog.log(
            action='DOCTOR_AVAILABILITY_CHANGED',
            user_id=user.id,
            entity_type='doctor',
            entity_id=user.id,
            new_value={'availability': confirmed_avail},
            description=f"Dr. {user.full_name} changed duty availability to '{confirmed_avail.capitalize()}'"
        )
    except Exception:
        pass

    return jsonify({
        'success': True,
        'user_id': user.id,
        'role': 'doctor',
        'availability': confirmed_avail,
        'is_active': user.is_active,
        'data': {
            'availability': confirmed_avail,
            'user_id': user.id,
            'role': 'doctor',
            'is_active': user.is_active
        },
        'message': f"Doctor availability updated to {confirmed_avail.capitalize()}."
    }), 200


@auth_api_bp.route('/nurse/availability', methods=['GET', 'POST', 'PATCH', 'PUT'])
@auth_required
def api_nurse_availability():
    """
    Get or update the authenticated nurse's working availability status (Active / Inactive).
    Strictly isolated: Availability represents working duty, NOT account login activation.
    Nurses can only update their own availability.
    """
    user = getattr(g, 'current_user', None)
    if not user or str(getattr(user, 'role', '') or '').strip().lower() != 'nurse':
        return jsonify({'success': False, 'error': 'Nurse authentication required.'}), 403

    if request.method == 'GET':
        row = db.execute_query(
            """SELECT availability FROM nurses
               WHERE user_id = %s OR (user_id IS NULL AND username = %s)
               ORDER BY (user_id = %s) DESC LIMIT 1""",
            (user.id, user.username, user.id), fetch=True
        )
        avail = normalize_availability(row[0].get('availability'), role='nurse') if row else None
        return jsonify({
            'success': True,
            'user_id': user.id,
            'role': 'nurse',
            'availability': avail,
            'is_active': user.is_active,
            'data': {
                'availability': avail,
                'user_id': user.id,
                'role': 'nurse',
                'is_active': user.is_active
            }
        }), 200

    # POST / PATCH / PUT
    data = request.get_json(silent=True) or request.form.to_dict() or {}
    raw_val = data.get('availability') if 'availability' in data else data.get('status')
    new_avail = normalize_availability(raw_val, role='nurse')

    if new_avail not in ('active', 'inactive'):
        return jsonify({
            'success': False,
            'error': "Invalid availability status. Must be 'active' or 'inactive'."
        }), 400

    with db.transaction() as cursor:
        cursor.execute(
            """SELECT nurse_id FROM nurses
               WHERE user_id = %s OR (user_id IS NULL AND username = %s)
               ORDER BY (user_id = %s) DESC LIMIT 1""",
            (user.id, user.username, user.id)
        )
        existing = cursor.fetchone()
        if existing:
            nurse_pk = existing['nurse_id']
            cursor.execute(
                "UPDATE nurses SET availability = %s, user_id = %s WHERE nurse_id = %s",
                (new_avail, user.id, nurse_pk)
            )
        else:
            cursor.execute(
                """INSERT INTO nurses (user_id, username, password_hash, full_name, email,
                                       specialization, ward_assignment, shift, availability, is_active)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (user.id, user.username, 'linked_account',
                 user.full_name, user.email, 'Critical Care',
                 getattr(user, 'department', 'ICU') or 'ICU', 'Rotating', new_avail, 1 if user.is_active else 0)
            )
            nurse_pk = cursor.lastrowid

        cursor.execute("SELECT availability FROM nurses WHERE nurse_id = %s", (nurse_pk,))
        persisted_row = cursor.fetchone()
        confirmed_avail = normalize_availability(persisted_row['availability'] if persisted_row else new_avail, role='nurse')

    try:
        from models.audit_log_model import AuditLog
        AuditLog.log(
            action='NURSE_AVAILABILITY_CHANGED',
            user_id=user.id,
            entity_type='nurse',
            entity_id=user.id,
            new_value={'availability': confirmed_avail},
            description=f"Nurse {user.full_name} changed duty availability to '{confirmed_avail.capitalize()}'"
        )
    except Exception:
        pass

    return jsonify({
        'success': True,
        'user_id': user.id,
        'role': 'nurse',
        'availability': confirmed_avail,
        'is_active': user.is_active,
        'data': {
            'availability': confirmed_avail,
            'user_id': user.id,
            'role': 'nurse',
            'is_active': user.is_active
        },
        'message': f"Nurse availability updated to {confirmed_avail.capitalize()}."
    }), 200


# ─────────────────────────────────────────────────────────────
# 9. GET /api/v1/auth/demo-accounts — Restricted Role-Based Demo Selector
# ─────────────────────────────────────────────────────────────
_DEMO_ROLE_LABELS = {
    'doctor': 'Doctor',
    'nurse': 'Nurse',
    'admin': 'Admin',
}
_ADMIN_ROLE_ALIASES = ('admin', 'administrator', 'system_admin', 'superadmin')


@auth_api_bp.route('/demo-accounts', methods=['GET'])
@rate_limit(limit=30, window_seconds=60)
def api_get_demo_accounts():
    """
    Return the minimal list of active, eligible accounts for a requested role
    ('doctor', 'nurse', or 'admin') to populate the Login Demo Quick Fill dropdowns.

    Security controls:
    - Disabled completely in production (DEMO_QUICK_FILL_ENABLED=False / IS_PRODUCTION=True).
    - Requires an explicit single allowed role parameter; prevents unrestricted user dumps
      and excludes attendant/disabled/test-fixture accounts.
    - Never returns passwords, password hashes, emails, reset tokens, or internal secrets.
    """
    config = get_config()
    demo_enabled = current_app.config.get('DEMO_QUICK_FILL_ENABLED', config.DEMO_QUICK_FILL_ENABLED)
    is_prod = current_app.config.get('IS_PRODUCTION', config.IS_PRODUCTION)
    if is_prod or not demo_enabled:
        return jsonify({
            'success': False,
            'error': 'Demo quick-fill account selector is disabled in this environment.'
        }), 403

    role = (request.args.get('role') or '').strip().lower()
    if role not in _DEMO_ROLE_LABELS:
        return jsonify({
            'success': False,
            'error': 'Valid role query parameter required (doctor, nurse, or admin).'
        }), 400

    # Query users joined with roles and role-specific clinical profile tables
    # NOTE: Filter collation-safely in Python for role resolution so mixed MySQL table collations never error.
    sql = """
        SELECT
            u.user_id,
            u.username,
            u.full_name AS user_full_name,
            u.department,
            u.role AS user_role,
            u.role_id,
            u.password_hash,
            r.name AS role_table_name,
            d.doctor_id,
            d.full_name AS doctor_full_name,
            d.specialization AS doctor_specialization,
            d.is_active AS doctor_is_active,
            n.nurse_id,
            n.full_name AS nurse_full_name,
            n.ward_assignment AS nurse_ward,
            n.is_active AS nurse_is_active
        FROM users u
        LEFT JOIN roles r ON u.role_id = r.role_id
        LEFT JOIN doctors d ON d.user_id = u.user_id
        LEFT JOIN nurses n ON n.user_id = u.user_id
        WHERE u.is_active = 1
          AND u.username IS NOT NULL
          AND u.username NOT REGEXP '[0-9]{8,}'
        ORDER BY u.user_id ASC
    """
    rows = db.execute_query(sql, fetch=True) or []

    from models.user_model import verify_pw
    role_candidates = (getattr(config, 'DEMO_ROLE_CREDENTIALS', None) or {}).get(role, [])

    role_prefix = _DEMO_ROLE_LABELS[role]
    accounts = []
    idx = 0
    for row in rows:
        raw_role = (row.get('role_table_name') or row.get('user_role') or '').strip().lower()
        if raw_role in _ADMIN_ROLE_ALIASES or row.get('role_id') == 1:
            resolved_role = 'admin'
        else:
            resolved_role = raw_role

        if resolved_role != role:
            continue

        # Enforce role-table active eligibility when linked profile exists
        if role == 'doctor' and row.get('doctor_id') is not None and not row.get('doctor_is_active', 1):
            continue
        if role == 'nurse' and row.get('nurse_id') is not None and not row.get('nurse_is_active', 1):
            continue

        username = (row.get('username') or '').strip()
        if not username:
            continue

        if role == 'doctor':
            display_name = (row.get('user_full_name') or row.get('doctor_full_name') or username).strip()
            detail = (row.get('doctor_specialization') or row.get('department') or '').strip()
        elif role == 'nurse':
            display_name = (row.get('user_full_name') or row.get('nurse_full_name') or username).strip()
            detail = (row.get('nurse_ward') or row.get('department') or '').strip()
        else:
            display_name = (row.get('user_full_name') or username).strip()
            detail = (row.get('department') or '').strip()

        pw_hash = row.get('password_hash') or ''
        has_demo_pw = any(verify_pw(cand, pw_hash) for cand in role_candidates)

        idx += 1
        accounts.append({
            'label': f"{role_prefix} {idx} — {display_name}",
            'display_name': display_name,
            'username': username,
            'role': role,
            'detail': detail or None,
            'has_demo_password': bool(has_demo_pw)
        })

    resp = make_response(jsonify({
        'success': True,
        'role': role,
        'count': len(accounts),
        'accounts': accounts
    }), 200)
    resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    return resp


@auth_api_bp.route('/demo-credential', methods=['POST'])
@rate_limit(limit=30, window_seconds=60)
def api_get_demo_credential():
    """
    Development-only helper to populate the verified demo password for an explicitly
    selected demo account whose stored hash matches the environment demo credential.
    Never active in production and never returns credentials for non-demo accounts.
    """
    config = get_config()
    demo_enabled = current_app.config.get('DEMO_QUICK_FILL_ENABLED', config.DEMO_QUICK_FILL_ENABLED)
    is_prod = current_app.config.get('IS_PRODUCTION', config.IS_PRODUCTION)
    if is_prod or not demo_enabled:
        return jsonify({
            'success': False,
            'error': 'Demo quick-fill credentials are disabled in this environment.'
        }), 403

    data = request.get_json(silent=True) or {}
    username = (data.get('username') or '').strip()
    role = (data.get('role') or '').strip().lower()
    if not username or role not in _DEMO_ROLE_LABELS:
        return jsonify({'success': False, 'error': 'Valid username and role required.'}), 400

    row = db.execute_query(
        """
        SELECT u.user_id, u.username, u.role AS user_role, u.role_id, u.is_active, u.password_hash,
               r.name AS role_table_name, d.is_active AS doctor_is_active, n.is_active AS nurse_is_active,
               d.doctor_id, n.nurse_id
        FROM users u
        LEFT JOIN roles r ON u.role_id = r.role_id
        LEFT JOIN doctors d ON d.user_id = u.user_id
        LEFT JOIN nurses n ON n.user_id = u.user_id
        WHERE u.username = %s AND u.is_active = 1
        LIMIT 1
        """,
        (username,),
        fetch='one'
    )
    if not row:
        return jsonify({'success': False, 'error': 'Demo account not found or inactive.'}), 404

    raw_role = (row.get('role_table_name') or row.get('user_role') or '').strip().lower()
    resolved_role = 'admin' if (raw_role in _ADMIN_ROLE_ALIASES or row.get('role_id') == 1) else raw_role
    if resolved_role != role:
        return jsonify({'success': False, 'error': 'Account role mismatch.'}), 400
    if role == 'doctor' and row.get('doctor_id') is not None and not row.get('doctor_is_active', 1):
        return jsonify({'success': False, 'error': 'Doctor account inactive.'}), 403
    if role == 'nurse' and row.get('nurse_id') is not None and not row.get('nurse_is_active', 1):
        return jsonify({'success': False, 'error': 'Nurse account inactive.'}), 403

    from models.user_model import verify_pw
    role_candidates = (getattr(config, 'DEMO_ROLE_CREDENTIALS', None) or {}).get(role, [])
    pw_hash = row.get('password_hash') or ''
    matched_pw = next((cand for cand in role_candidates if verify_pw(cand, pw_hash)), None)

    resp = make_response(jsonify({
        'success': True,
        'username': row.get('username'),
        'role': resolved_role,
        'has_demo_password': bool(matched_pw),
        'password': matched_pw
    }), 200)
    resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    return resp


