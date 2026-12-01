"""
utils/decorators.py — Role-Based Access Control (RBAC) and Permission Decorators.
Supports JWT Bearer Tokens (REST APIs) and Flask-Login Browser Sessions.
"""

from functools import wraps
from flask import flash, redirect, url_for, jsonify, request, g, current_app
from flask_login import current_user
from services.auth_service import AuthService
from models.user_model import User
from utils.constants import ROLES


def get_current_authenticated_user():
    """
    Retrieve authenticated user from:
    1. Bearer token in Authorization header (query-string JWTs are rejected per JS-SEC-017)
    2. Flask g.current_user (if already decoded for this token/session)
    3. Flask-Login current_user session
    """
    # 1. Check Authorization Header Only (Never accept JWTs in URL query parameters)
    auth_header = request.headers.get('Authorization', '')
    token = None
    if auth_header.startswith('Bearer '):
        token = auth_header.split(' ', 1)[1].strip()
    elif request.args.get('token'):
        # Explicitly reject query-string JWT authentication on protected endpoints
        return None

    if token:
        # Check if already decoded for this specific token
        if getattr(g, 'jwt_token', None) == token and hasattr(g, 'current_user') and g.current_user:
            return g.current_user

        payload, err = AuthService.decode_access_token(token)
        if err or not payload:
            # Explicit token provided but invalid/expired/revoked: NEVER fall back to session cookie or dev admin
            return None

        sub = payload.get('sub')
        user = None
        if sub is not None:
            try:
                user_id = int(sub)
                user = User.get_by_id(user_id)
            except (ValueError, TypeError):
                pass

        if not user:
            return None

        # Enforce authoritative database role; never allow untrusted JWT role claims to override user.role (JS-SEC-014)
        db_role = (getattr(user, 'role', '') or '').strip().lower()
        if getattr(user, 'role_id', None) == 1 or db_role in ('admin', 'administrator', 'system_admin', 'superadmin'):
            db_role = 'admin'
            user.role = 'admin'

        token_role = (payload.get('role') or '').strip().lower()
        if token_role in ('admin', 'administrator', 'system_admin', 'superadmin'):
            token_role = 'admin'
        if token_role and db_role and token_role != db_role:
            # Reject tokens with manipulated or mismatched role claims
            return None

        g.current_user = user
        g.jwt_payload = payload
        g.jwt_token = token
        return user

    # 2. Already decoded in request context (only if no new auth token was provided)
    if hasattr(g, 'current_user') and g.current_user and not auth_header:
        return g.current_user

    # 3. Check Flask-Login current_user
    if current_user and current_user.is_authenticated:
        user_role = (getattr(current_user, 'role', '') or '').strip().lower()
        if user_role in ('admin', 'administrator', 'system_admin', 'superadmin') or getattr(current_user, 'role_id', None) == 1:
            current_user.role = 'admin'
        g.current_user = current_user
        return current_user

    # 4. Never silently fall back to a hardcoded/default System Administrator account.
    return None


def is_admin_user(user):
    """Return True strictly for active users whose authoritative DB role is admin."""
    if not user:
        return False
    user_role = (getattr(user, 'role', '') or '').strip().lower()
    user_role_id = getattr(user, 'role_id', None)
    return user_role in ('admin', 'administrator', 'system_admin', 'superadmin') or user_role_id == 1


def authorize_patient_access(patient, user, allow_command_center=False):
    """
    Centralized fail-closed patient-level authorization (JS-SEC-008):
    - Admin: full access
    - Command Center (if allow_command_center=True): read-only access
    - Doctor: strictly requires patient.assigned_doctor == user.id (NULL denies)
    - Nurse: strictly requires patient.assigned_nurse == user.id (NULL denies)
    - Attendant / Unknown: denied on staff patient endpoints
    Returns (is_authorized: bool, error_message: str).
    """
    if not user or not getattr(user, 'is_active', True):
        return False, 'Authentication required.'

    if is_admin_user(user):
        return True, ''

    user_role = (getattr(user, 'role', '') or '').strip().lower()
    user_id = getattr(user, 'id', getattr(user, 'user_id', None))

    if allow_command_center and user_role == 'command_center':
        return True, ''

    if not patient:
        return False, 'Patient not found.'

    get_field = patient.get if isinstance(patient, dict) else lambda k: getattr(patient, k, None)

    if user_role == 'doctor':
        assigned_doc = get_field('assigned_doctor')
        if assigned_doc is not None and user_id is not None:
            try:
                if int(assigned_doc) == int(user_id):
                    return True, ''
            except (ValueError, TypeError):
                pass
        return False, 'Permission denied: Access forbidden. You are not assigned to this patient.'

    if user_role == 'nurse':
        assigned_nurse = get_field('assigned_nurse')
        if assigned_nurse is not None and user_id is not None:
            try:
                if int(assigned_nurse) == int(user_id):
                    return True, ''
            except (ValueError, TypeError):
                pass
        pid = get_field('patient_id') or get_field('id')
        if pid is not None and user_id is not None:
            try:
                from models.patient_nurse_assignment_model import PatientNurseAssignment
                if PatientNurseAssignment.is_nurse_assigned(pid, user_id):
                    return True, ''
            except Exception:
                pass
        return False, 'Permission denied: Access forbidden. You are not assigned to this patient.'

    return False, 'Permission denied: Access forbidden. Insufficient permissions for this patient.'


def has_permission(user, permission):
    """Check if user role has the specified permission."""
    if not user:
        return False
    user_role = (getattr(user, 'role', None) or '').strip().lower()
    user_role_id = getattr(user, 'role_id', None)
    if not user_role and user_role_id == 1:
        user_role = 'admin'
    if not user_role:
        return False
    if user_role in ('admin', 'administrator', 'system_admin', 'superadmin') or user_role_id == 1:
        return True
    user_permissions = ROLES.get(user_role, [])
    return 'all' in user_permissions or permission in user_permissions


def get_role_dashboard_url(user):
    """Return the correct frontend dashboard URL for a user's role."""
    if not user:
        return '/auth/login'
    role = (getattr(user, 'role', '') or '').strip().lower()
    if role in ('admin', 'administrator'):
        return '/Admin/Administrator_dashboard_/Administrator_dashboard_.html'
    elif role == 'doctor':
        return '/Doctor/Doctor_dashboard_/Doctor_dashboard_.html'
    elif role == 'nurse':
        return '/Nurse/Nurse_dashboard/Nurse_dashboard.html'
    elif role == 'attendant':
        return '/Attendant/patient_update_mobile_view_replica/patient_update_mobile_view_replica.html'
    return '/Doctor/Doctor_dashboard_/Doctor_dashboard_.html'


def role_required(*allowed_roles):
    """
    Decorator restricting route access to specified roles.
    Admins are always authorized.
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            user = get_current_authenticated_user()
            if not user:
                if _is_api_request():
                    return jsonify({'success': False, 'error': 'Authentication required'}), 401
                flash('Please log in to continue.', 'warning')
                return redirect(url_for('auth.login', next=request.url))

            if not user.is_active:
                if _is_api_request():
                    return jsonify({'success': False, 'error': 'Account has been deactivated'}), 403
                flash('Account has been deactivated.', 'error')
                return redirect(url_for('auth.login'))

            user_role = (getattr(user, 'role', '') or '').strip().lower()
            user_role_id = getattr(user, 'role_id', None)
            is_admin = user_role in ('admin', 'administrator', 'system_admin', 'superadmin') or user_role_id == 1

            norm_allowed = set(r.strip().lower() for r in allowed_roles)
            if not is_admin and user_role not in norm_allowed:
                if _is_api_request():
                    return jsonify({
                        'success': False,
                        'error': f"Access denied. Requires one of roles: {', '.join(allowed_roles)}"
                    }), 403
                flash('You do not have permission to access this page.', 'error')
                return redirect(get_role_dashboard_url(user))

            return f(*args, **kwargs)
        return decorated_function
    return decorator


def permission_required(permission):
    """
    Decorator restricting route access by granular permission.
    Checks the user's role against the ROLES permission matrix.
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            user = get_current_authenticated_user()
            if not user:
                if _is_api_request():
                    return jsonify({'success': False, 'error': 'Authentication required'}), 401
                flash('Please log in to continue.', 'warning')
                return redirect(url_for('auth.login', next=request.url))

            if not user.is_active:
                if _is_api_request():
                    return jsonify({'success': False, 'error': 'Account has been deactivated'}), 403
                flash('Account has been deactivated.', 'error')
                return redirect(url_for('auth.login'))

            if not has_permission(user, permission):
                if _is_api_request():
                    return jsonify({
                        'success': False,
                        'error': f"Permission denied: '{permission}' is required"
                    }), 403
                flash('You do not have permission to perform this action.', 'error')
                return redirect(get_role_dashboard_url(user))

            return f(*args, **kwargs)
        return decorated_function
    return decorator


def _is_api_request():
    """Detect if current request is an API request (JSON)."""
    return (
        request.path.startswith('/api/') or
        request.path.startswith('/analytics/') or
        request.path.startswith('/analytics') or
        request.path.startswith('/reports/') or
        request.path.startswith('/reports') or
        request.path.startswith('/notifications/') or
        request.path.startswith('/notifications') or
        request.path.startswith('/decision/') or
        request.path.startswith('/reports/generate/') or
        request.path.startswith('/alerts/api/') or
        request.path.startswith('/alerts/acknowledge') or
        request.path.startswith('/vitals/history') or
        request.path.startswith('/vitals/latest') or
        request.path.startswith('/vitals/critical') or
        request.path.startswith('/explanation/api/') or
        request.headers.get('Authorization', '').startswith('Bearer ') or
        request.accept_mimetypes.best == 'application/json' or
        request.content_type == 'application/json' or
        request.is_json
    )
