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
from config import get_config, reload_env_if_modified
from services.auth_service import AuthService
from services.email_service import EmailService, mask_email
from database.db import db
from models.user_model import User, verify_pw, hash_pw, normalize_availability
from models.audit_log_model import AuditLog
from utils.auth_middleware import auth_required, get_token_from_header
from utils.security import rate_limit, get_client_ip
from utils.validators import validate_email, validate_password_strength
from utils.constants import ROLES

auth_api_bp = Blueprint('auth_api', __name__)


# ─────────────────────────────────────────────────────────────
# 1. POST /api/v1/auth/login
# ─────────────────────────────────────────────────────────────
@auth_api_bp.route('/login', methods=['POST'])
@rate_limit(limit=10, window_seconds=60, include_identifier=True)
def api_login():
    """
    Authenticate user and return JWT access token and profile info.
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
    if err or not user:
        # Uniform 401 response to prevent account and status enumeration (JS-SEC-016)
        return jsonify({'success': False, 'error': 'Invalid username or password'}), 401

    # Generate JWT access token
    token_data = AuthService.generate_access_token(user)

    # Log login to audit trail
    AuditLog.log(
        action='api_login',
        user_id=user.id,
        entity_type='user',
        entity_id=user.id,
        ip_address=get_client_ip(request),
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
        reload_env_if_modified()
        cfg = get_config()
        client_ip = get_client_ip(request)
        current_app.logger.info(
            f"Password reset request received: email={mask_email(email)} ip={client_ip}"
        )

        smtp_settings = EmailService._get_smtp_settings()
        smtp_configured, smtp_cfg_code, smtp_cfg_msg, _ = EmailService.validate_smtp_config(smtp_settings)
        dev_fallback_allowed = EmailService.is_dev_fallback_allowed()
        expires_minutes = max(1, int(smtp_settings.get('password_reset_timeout', getattr(cfg, 'PASSWORD_RESET_TIMEOUT', 3600)) // 60))

        # If SMTP is partially configured with missing credentials (e.g. SMTP_HOST set without SMTP_PASSWORD),
        # fail clearly and uniformly without exposing whether the requested email exists.
        if not smtp_configured and smtp_cfg_code != 'unconfigured':
            current_app.logger.error(
                f"Password reset aborted due to incomplete SMTP configuration: code={smtp_cfg_code} detail={smtp_cfg_msg}"
            )
            return jsonify({
                'success': False,
                'error': 'Password reset email delivery is misconfigured on the server. Please contact your system administrator.',
                'data': {
                    'smtp_configured': False,
                    'delivery_status': 'failed',
                    'error_code': smtp_cfg_code,
                }
            }), 503

        raw_token, user_dict, token_err = AuthService.create_password_reset_token(email)
        current_app.logger.info(
            f"Password reset user lookup completed: eligible_account_found={bool(user_dict and raw_token)}"
            + (f" user_id={user_dict['user_id']}" if user_dict else "")
        )

        if user_dict and raw_token:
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
                ip_address=client_ip,
                description=f"Password reset requested for user #{user_dict['user_id']} (delivery_mode={delivery_mode})"
            )

            if smtp_configured and not delivered:
                try:
                    import hashlib
                    token_hash = hashlib.sha256(raw_token.encode('utf-8')).hexdigest()
                    db.execute_query(
                        "UPDATE password_reset_tokens SET is_used = TRUE WHERE token_hash = %s",
                        (token_hash,)
                    )
                except Exception:
                    pass
                current_app.logger.error(
                    f"Password reset email delivery failed for user #{user_dict['user_id']}: mode={delivery_mode}"
                )
                http_code = 504 if delivery_mode == 'timeout' else 503
                return jsonify({
                    'success': False,
                    'error': (
                        'The mail server timed out while sending password reset instructions. Please try again shortly.'
                        if delivery_mode == 'timeout'
                        else 'Unable to dispatch password reset email right now due to an outbound mail server error. Please try again later or contact your administrator.'
                    ),
                    'data': {
                        'smtp_configured': True,
                        'delivery_status': 'failed',
                        'error_code': delivery_mode,
                    }
                }), http_code
        else:
            # Log non-existent or inactive reset attempt internally without disclosing account status to client (JS-SEC-016)
            current_app.logger.info(
                f"Password reset requested for non-eligible or unregistered email ({mask_email(email)})."
            )
    except Exception as exc:
        current_app.logger.error(f"Unexpected error in forgot-password flow: {exc}")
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
        neutral_message = 'If an account exists with this email address, password reset instructions have been processed.'
    else:
        delivery_status = 'unconfigured'
        dev_preview_available = False
        neutral_message = 'If an account exists with this email address, your request was recorded, but outbound SMTP email delivery is not configured.'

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
# 3aa. GET/POST /api/v1/auth/smtp/diagnostics (Admin Only)
# ─────────────────────────────────────────────────────────────
@auth_api_bp.route('/smtp/diagnostics', methods=['GET', 'POST'])
@auth_required
@rate_limit(limit=5, window_seconds=300)
def api_smtp_diagnostics():
    """
    Secure administrator-only SMTP diagnostic endpoint.
    - GET: Verifies SMTP env loading, TCP reachability, SMTP greeting, STARTTLS, and authentication.
    - POST: Optionally sends a diagnostic verification email when { "send_test_email": true } is provided.
    """
    user = getattr(g, 'current_user', None)
    if not user or str(getattr(user, 'role', '')).strip().lower() != 'admin':
        return jsonify({'success': False, 'error': 'Administrator authorization required.'}), 403

    send_test = False
    recipient = None
    if request.method == 'POST':
        payload = request.get_json(silent=True) or request.form.to_dict() or {}
        send_test = str(payload.get('send_test_email', 'false')).strip().lower() in ('1', 'true', 'yes', 'on')
        if payload.get('recipient_email'):
            recipient = str(payload.get('recipient_email')).strip()
            if not validate_email(recipient):
                return jsonify({'success': False, 'error': 'Invalid recipient_email format.'}), 422

    report = EmailService.run_smtp_diagnostics(
        send_test_email=send_test,
        recipient_email=recipient,
    )

    try:
        AuditLog.log(
            action='smtp_diagnostics_executed',
            user_id=user.id,
            entity_type='system',
            entity_id=user.id,
            ip_address=get_client_ip(request),
            description=(
                f"Admin #{user.id} executed SMTP diagnostics "
                f"(send_test_email={send_test}, overall_success={report.get('overall_success')})"
            ),
        )
    except Exception:
        pass

    status_code = 200 if report.get('overall_success') else 503
    return jsonify({
        'success': bool(report.get('overall_success')),
        'message': report.get('message'),
        'data': report,
    }), status_code


# ─────────────────────────────────────────────────────────────
# 3a. GET /api/v1/auth/dev-mail-preview (Development + Admin + Loopback Only)
# ─────────────────────────────────────────────────────────────
@auth_api_bp.route('/dev-mail-preview', methods=['GET'])
def api_dev_mail_preview():
    """
    Development-only endpoint allowing an authenticated Admin on localhost
    to inspect the latest local development email sink preview (with tokens redacted).
    Hard-disabled in production and non-development environments.
    """
    if (
        current_app.config.get('IS_PRODUCTION')
        or str(current_app.config.get('ENV', '')).lower() != 'development'
        or not current_app.config.get('DEV_MAIL_FALLBACK_ENABLED', False)
        or not EmailService.is_dev_fallback_allowed()
    ):
        return jsonify({'success': False, 'error': 'Resource not found'}), 404
    return _serve_authenticated_dev_mail_preview()


@auth_required
def _serve_authenticated_dev_mail_preview():
    remote_ip = get_client_ip(request)
    if remote_ip not in ('127.0.0.1', '::1', 'localhost'):
        return jsonify({'success': False, 'error': 'Development mail preview is restricted to localhost.'}), 403

    user = getattr(g, 'current_user', None)
    if not user or str(getattr(user, 'role', '')).lower() != 'admin':
        return jsonify({'success': False, 'error': 'Administrator role required.'}), 403

    previews = EmailService.get_dev_mail_previews(limit=5, redact_sensitive=True)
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
    admin_details = None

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

    elif user.role == 'admin':
        try:
            a_res = db.execute_query(
                "SELECT admin_id, admin_level, department, is_active, last_login_at, created_at FROM admins WHERE user_id = %s OR username = %s LIMIT 1",
                (user.id, user.username), fetch=True
            )
            if a_res:
                admin_details = a_res[0]
        except Exception:
            admin_details = None

    # Fetch user preferences
    try:
        pref_res = db.execute_query(
            """SELECT in_app_notifications, critical_patient_alerts, ews_alerts,
                      task_notifications, sound_alerts, theme,
                      default_ward_view, patient_list_density, auto_refresh
               FROM user_preferences WHERE user_id = %s""",
            (user.id,), fetch=True
        )
    except Exception:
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
        'theme': 'light',
        'default_ward_view': 'ICU - General Ward',
        'patient_list_density': 'Compact (High Data)',
        'auto_refresh': True,
    }
    if pref_res:
        p = pref_res[0]
        preferences = {
            'in_app_notifications': bool(p.get('in_app_notifications', 1)),
            'critical_patient_alerts': bool(p.get('critical_patient_alerts', 1)),
            'ews_alerts': bool(p.get('ews_alerts', 1)),
            'task_notifications': bool(p.get('task_notifications', 1)),
            'sound_alerts': bool(p.get('sound_alerts', 1)),
            'theme': p.get('theme') or 'light',
            'default_ward_view': p.get('default_ward_view') or 'ICU - General Ward',
            'patient_list_density': p.get('patient_list_density') or 'Compact (High Data)',
            'auto_refresh': bool(p.get('auto_refresh', 1)) if p.get('auto_refresh') is not None else True,
        }

    # Determine ward / specialization / qualification convenience attributes
    ward = user.department or ''
    specialization = getattr(user, 'specialization', None)
    qualification = None
    avatar = '../nurse_avatar.jpg' if user.role == 'nurse' else ''

    if user.role == 'nurse' and nurse_details:
        ward = nurse_details.get('ward_assignment') or user.department or 'ICU'
        specialization = nurse_details.get('specialization')
        qualification = nurse_details.get('qualification')
    elif user.role == 'doctor' and doctor_details:
        specialization = doctor_details.get('specialization') or user.department or specialization
        qualification = doctor_details.get('qualification')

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
            'admin_details': admin_details,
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
    Allow authenticated user (Doctor / Nurse / Admin) to update their own allowed profile fields.
    Prevents cross-user modification and persists changes atomically across users and role tables.
    """
    user = getattr(g, 'current_user', None)
    if not user:
        return jsonify({'success': False, 'error': 'User context not found'}), 401

    data = request.get_json(silent=True) or request.form.to_dict()
    if not data:
        return jsonify({'success': False, 'error': 'Missing request body'}), 400

    # Authorization guard: prevent modifying another user's profile via manipulated user_id/doctor_id
    req_user_id = data.get('user_id')
    if req_user_id is not None and str(req_user_id).strip() != '' and str(req_user_id).strip() != str(user.id):
        if str(getattr(user, 'role', '')).lower() != 'admin':
            return jsonify({'success': False, 'error': 'Forbidden: You can only update your own profile.'}), 403

    req_doctor_id = data.get('doctor_id')
    if req_doctor_id is not None and str(req_doctor_id).strip() != '' and str(getattr(user, 'role', '')).lower() == 'doctor':
        own_doc = db.execute_query(
            "SELECT doctor_id FROM doctors WHERE user_id = %s OR (user_id IS NULL AND username = %s) LIMIT 1",
            (user.id, user.username),
            fetch=True,
        )
        own_doc_id = str(own_doc[0]['doctor_id']) if own_doc else None
        if own_doc_id and str(req_doctor_id).strip() != own_doc_id:
            return jsonify({'success': False, 'error': 'Forbidden: You cannot modify another doctor profile.'}), 403

    full_name = (data.get('full_name') or '').strip()
    email = (data.get('email') or '').strip().lower()
    qualification = (data.get('qualification') or '').strip()
    raw_spec = data.get('specialization') if 'specialization' in data else data.get('specialty')
    specialization = (raw_spec or '').strip()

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

    if not full_name or len(full_name) < 2 or len(full_name) > 100:
        return jsonify({'success': False, 'error': 'Full name must be between 2 and 100 characters.'}), 422

    if specialization and len(specialization) > 100:
        return jsonify({'success': False, 'error': 'Specialty must be 100 characters or fewer.'}), 422

    if email and not validate_email(email):
        return jsonify({'success': False, 'error': 'Invalid email address format'}), 422

    # Check if email is used by another user across users and role tables
    if email:
        existing = db.execute_query(
            "SELECT user_id FROM users WHERE LOWER(TRIM(email)) = LOWER(%s) AND user_id != %s",
            (email, user.id),
            fetch=True,
        )
        if existing:
            return jsonify({'success': False, 'error': 'This email is already in use by another account'}), 409
        if user.role == 'doctor':
            existing_doc = db.execute_query(
                "SELECT doctor_id FROM doctors WHERE LOWER(TRIM(email)) = LOWER(%s) AND (user_id IS NULL OR user_id != %s) AND username != %s",
                (email, user.id, user.username),
                fetch=True,
            )
            if existing_doc:
                return jsonify({'success': False, 'error': 'This email is already in use by another doctor account'}), 409
        elif user.role == 'nurse':
            existing_nurse = db.execute_query(
                "SELECT nurse_id FROM nurses WHERE LOWER(TRIM(email)) = LOWER(%s) AND (user_id IS NULL OR user_id != %s) AND username != %s",
                (email, user.id, user.username),
                fetch=True,
            )
            if existing_nurse:
                return jsonify({'success': False, 'error': 'This email is already in use by another nurse account'}), 409

    # Persist atomically across users and role-specific tables
    update_fields = ["full_name = %s"]
    update_params = [full_name]
    if email:
        update_fields.append("email = %s")
        update_params.append(email)
    if has_phone_update:
        update_fields.append("contact_number = %s")
        update_params.append(phone_number)
    update_params.append(user.id)

    try:
        with db.transaction() as cursor:
            cursor.execute(f"UPDATE users SET {', '.join(update_fields)} WHERE user_id = %s", tuple(update_params))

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
                ward_assignment = (data.get('ward_assignment') or '').strip()
                if ward_assignment and len(ward_assignment) <= 60:
                    nurse_updates.append("ward_assignment = %s")
                    nurse_params.append(ward_assignment)
                shift_val = (data.get('shift') or '').strip()
                if shift_val and shift_val in ('Day', 'Night', 'Evening', 'Rotating', 'Morning'):
                    nurse_updates.append("shift = %s")
                    nurse_params.append(shift_val)
                if has_phone_update:
                    nurse_updates.append("phone_number = %s")
                    nurse_params.append(phone_number)
                nurse_params.extend([user.id, user.username])
                cursor.execute(
                    f"UPDATE nurses SET {', '.join(nurse_updates)} WHERE user_id = %s OR (user_id IS NULL AND username = %s)",
                    tuple(nurse_params),
                )

            elif user.role == 'doctor':
                doc_updates = ["full_name = %s", "user_id = COALESCE(user_id, %s)"]
                doc_params = [full_name, user.id]
                if email:
                    doc_updates.append("email = %s")
                    doc_params.append(email)
                if qualification:
                    doc_updates.append("qualification = %s")
                    doc_params.append(qualification)
                if specialization:
                    doc_updates.append("specialization = %s")
                    doc_params.append(specialization)
                doc_params.extend([user.id, user.username])
                cursor.execute(
                    f"UPDATE doctors SET {', '.join(doc_updates)} WHERE user_id = %s OR (user_id IS NULL AND username = %s)",
                    tuple(doc_params),
                )
            elif user.role == 'admin':
                admin_updates = ["full_name = %s", "user_id = COALESCE(user_id, %s)"]
                admin_params = [full_name, user.id]
                if email:
                    admin_updates.append("email = %s")
                    admin_params.append(email)
                admin_params.extend([user.id, user.username])
                cursor.execute(
                    f"UPDATE admins SET {', '.join(admin_updates)} WHERE user_id = %s OR (user_id IS NULL AND username = %s)",
                    tuple(admin_params),
                )
    except Exception as exc:
        current_app.logger.error(f"Database error updating profile for user #{user.id}: {exc}")
        return jsonify({'success': False, 'error': 'Unable to save profile changes due to a database error.'}), 500

    doctor_details = None
    nurse_details = None
    if user.role == 'doctor':
        d_res = db.execute_query(
            "SELECT doctor_id, specialization, license_number, qualification, experience_years, availability FROM doctors WHERE user_id = %s OR username = %s LIMIT 1",
            (user.id, user.username),
            fetch=True,
        )
        if d_res:
            doctor_details = d_res[0]
    elif user.role == 'nurse':
        n_res = db.execute_query(
            "SELECT nurse_id, specialization, license_number, qualification, ward_assignment, shift, experience_years, phone_number, availability FROM nurses WHERE user_id = %s OR username = %s LIMIT 1",
            (user.id, user.username),
            fetch=True,
        )
        if n_res:
            nurse_details = n_res[0]

    AuditLog.log(
        action='update_profile',
        user_id=user.id,
        entity_type='user',
        entity_id=user.id,
        ip_address=get_client_ip(request),
        description=f"User #{user.id} ({user.username}) updated their profile details"
    )

    resolved_phone = phone_number if has_phone_update else getattr(user, 'contact_number', None)
    resolved_spec = (
        (doctor_details.get('specialization') if doctor_details else None)
        or (nurse_details.get('specialization') if nurse_details else None)
        or specialization
        or getattr(user, 'specialization', None)
        or user.department
    )

    return jsonify({
        'success': True,
        'message': 'Profile updated successfully',
        'data': {
            'id': user.id,
            'user_id': user.id,
            'username': user.username,
            'full_name': full_name,
            'email': email or user.email,
            'phone_number': resolved_phone,
            'contact_number': resolved_phone,
            'role': user.role,
            'department': user.department,
            'specialization': resolved_spec,
            'doctor_details': doctor_details,
            'nurse_details': nurse_details,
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

    is_strong, pw_errors = validate_password_strength(new_pw)
    if not is_strong:
        return jsonify({
            'success': False,
            'error': pw_errors[0],
            'errors': pw_errors
        }), 422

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

    # Sync with nurses/doctors/admins if applicable
    if user.role == 'nurse':
        db.execute_query("UPDATE nurses SET password_hash = %s WHERE user_id = %s", (new_hash, user.id))
    elif user.role == 'doctor':
        db.execute_query("UPDATE doctors SET password_hash = %s WHERE user_id = %s", (new_hash, user.id))
    elif user.role == 'admin':
        db.execute_query("UPDATE admins SET password_hash = %s WHERE user_id = %s", (new_hash, user.id))

    # Revoke all prior active JWT access tokens for this user (JS-SEC-014)
    AuthService.revoke_user_tokens(user.id)
    current_token = get_token_from_header() or getattr(g, 'jwt_token', None)
    if current_token:
        AuthService.blacklist_token(current_token, user_id=user.id)

    AuditLog.log(
        action='change_password',
        user_id=user.id,
        entity_type='user',
        entity_id=user.id,
        ip_address=get_client_ip(request),
        description=f"User #{user.id} ({user.username}) changed their password"
    )

    return jsonify({
        'success': True,
        'message': 'Password has been changed successfully.'
    }), 200


@auth_api_bp.route('/revoke-sessions', methods=['POST'])
@auth_required
def api_revoke_sessions():
    """Revoke all active JWT sessions for the authenticated user."""
    user = getattr(g, 'current_user', None)
    if not user:
        return jsonify({'success': False, 'error': 'User context not found'}), 401
    AuthService.revoke_user_tokens(user.id)
    current_token = get_token_from_header() or getattr(g, 'jwt_token', None)
    if current_token:
        AuthService.blacklist_token(current_token, user_id=user.id)
    AuditLog.log(
        action='revoke_sessions',
        user_id=user.id,
        entity_type='user',
        entity_id=user.id,
        ip_address=get_client_ip(request),
        description=f"User #{user.id} ({user.username}) revoked all active sessions"
    )
    return jsonify({
        'success': True,
        'message': 'All active sessions have been signed out.'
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
        try:
            pref_res = db.execute_query(
                """SELECT in_app_notifications, critical_patient_alerts, ews_alerts,
                          task_notifications, sound_alerts, theme,
                          default_ward_view, patient_list_density, auto_refresh
                   FROM user_preferences WHERE user_id = %s""",
                (user.id,), fetch=True
            )
        except Exception:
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
                'theme': p.get('theme') or 'light',
                'default_ward_view': p.get('default_ward_view') or 'ICU - General Ward',
                'patient_list_density': p.get('patient_list_density') or 'Compact (High Data)',
                'auto_refresh': bool(p.get('auto_refresh', 1)) if p.get('auto_refresh') is not None else True,
            }
        else:
            data = {
                'in_app_notifications': True,
                'critical_patient_alerts': True,
                'ews_alerts': True,
                'task_notifications': True,
                'sound_alerts': True,
                'theme': 'light',
                'default_ward_view': 'ICU - General Ward',
                'patient_list_density': 'Compact (High Data)',
                'auto_refresh': True,
            }
        return jsonify({'success': True, 'data': data}), 200

    # PUT / POST update preferences (preserve omitted fields so partial updates never clobber other settings)
    data = request.get_json(silent=True) or request.form.to_dict() or {}
    try:
        existing_rows = db.execute_query(
            """SELECT in_app_notifications, critical_patient_alerts, ews_alerts,
                      task_notifications, sound_alerts, theme,
                      default_ward_view, patient_list_density, auto_refresh
               FROM user_preferences WHERE user_id = %s""",
            (user.id,), fetch=True
        )
    except Exception:
        existing_rows = db.execute_query(
            "SELECT in_app_notifications, critical_patient_alerts, ews_alerts, task_notifications, sound_alerts, theme FROM user_preferences WHERE user_id = %s",
            (user.id,), fetch=True
        )
    cur = existing_rows[0] if existing_rows else {}

    def _bool_pref(key, default_val=True):
        if key not in data:
            v = cur.get(key)
            return 1 if (default_val if v is None else bool(v)) else 0
        return 1 if data.get(key) in (True, 'true', 1, '1', 'on', 'yes') else 0

    in_app = _bool_pref('in_app_notifications', True)
    critical = _bool_pref('critical_patient_alerts', True)
    ews = _bool_pref('ews_alerts', True)
    tasks = _bool_pref('task_notifications', True)
    sound = _bool_pref('sound_alerts', True)
    auto_refresh = _bool_pref('auto_refresh', True)

    raw_theme = str(data.get('theme') if 'theme' in data else (cur.get('theme') or 'light')).strip().lower()
    theme = raw_theme if raw_theme in ('light', 'dark', 'system') else 'light'

    default_ward_view = str(
        data.get('default_ward_view') if 'default_ward_view' in data else (cur.get('default_ward_view') or 'ICU - General Ward')
    ).strip()[:80] or 'ICU - General Ward'
    patient_list_density = str(
        data.get('patient_list_density') if 'patient_list_density' in data else (cur.get('patient_list_density') or 'Compact (High Data)')
    ).strip()[:40] or 'Compact (High Data)'

    try:
        db.execute_query(
            """INSERT INTO user_preferences (user_id, in_app_notifications, critical_patient_alerts, ews_alerts, task_notifications, sound_alerts, theme, default_ward_view, patient_list_density, auto_refresh)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON DUPLICATE KEY UPDATE
                   in_app_notifications = VALUES(in_app_notifications),
                   critical_patient_alerts = VALUES(critical_patient_alerts),
                   ews_alerts = VALUES(ews_alerts),
                   task_notifications = VALUES(task_notifications),
                   sound_alerts = VALUES(sound_alerts),
                   theme = VALUES(theme),
                   default_ward_view = VALUES(default_ward_view),
                   patient_list_density = VALUES(patient_list_density),
                   auto_refresh = VALUES(auto_refresh)""",
            (user.id, in_app, critical, ews, tasks, sound, theme, default_ward_view, patient_list_density, auto_refresh)
        )
    except Exception:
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
            'theme': theme,
            'default_ward_view': default_ward_view,
            'patient_list_density': patient_list_density,
            'auto_refresh': bool(auto_refresh),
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
    env_name = str(current_app.config.get('ENV', getattr(config, 'ENV', 'development'))).strip().lower()
    is_prod = bool(current_app.config.get('IS_PRODUCTION', getattr(config, 'IS_PRODUCTION', False)) or env_name == 'production')
    demo_enabled = bool(current_app.config.get('DEMO_QUICK_FILL_ENABLED', getattr(config, 'DEMO_QUICK_FILL_ENABLED', False)))
    if is_prod or env_name != 'development' or not demo_enabled:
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

        has_demo = any(verify_pw(cand, row.get('password_hash') or '') for cand in role_candidates)

        idx += 1
        accounts.append({
            'label': f"{role_prefix} {idx} — {display_name}",
            'display_name': display_name,
            'username': username,
            'role': role,
            'detail': detail or None,
            'has_demo_password': has_demo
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
    Strictly disabled in production and non-development environments (returns 403).
    """
    config = get_config()
    env_name = str(current_app.config.get('ENV', getattr(config, 'ENV', 'development'))).strip().lower()
    is_prod = bool(current_app.config.get('IS_PRODUCTION', getattr(config, 'IS_PRODUCTION', False)) or env_name == 'production')
    demo_enabled = bool(current_app.config.get('DEMO_QUICK_FILL_ENABLED', getattr(config, 'DEMO_QUICK_FILL_ENABLED', False)))
    if is_prod or env_name != 'development' or not demo_enabled:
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


