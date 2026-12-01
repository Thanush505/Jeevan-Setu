"""
routes/user_routes.py — Phase 5 Administrator User Management REST APIs.
Endpoints:
    GET    /api/v1/users              (Search, filter, paginate)
    GET    /api/v1/users/{id}         (Get single user)
    POST   /api/v1/users              (Create user & role assignment)
    PUT    /api/v1/users/{id}         (Update user details)
    DELETE /api/v1/users/{id}         (Deactivate/delete user)
    PATCH  /api/v1/users/{id}/status  (Update user active status)
    POST   /api/v1/users/{id}/reset-password (Admin direct password reset)
"""

import re
from flask import Blueprint, request, jsonify
from database.db import db
from models.user_model import User, normalize_availability
from models.role_model import Role
from models.patient_model import Patient
from models.audit_log_model import AuditLog
from utils.constants import ROLES
from utils.decorators import role_required, permission_required, get_current_authenticated_user, is_admin_user
from utils.validators import validate_email, validate_username, validate_password_strength

user_mgmt_bp = Blueprint('user_mgmt', __name__)


# ─────────────────────────────────────────────────────────────
# 1. GET /api/v1/users — Search, Filter & Paginate
# ─────────────────────────────────────────────────────────────
@user_mgmt_bp.route('/', methods=['GET'])
@user_mgmt_bp.route('', methods=['GET'])
@role_required('admin')
def list_users():
    """
    List all users with search, role filtering, status filtering, and pagination.
    Query Params:
        search: string (searches username, full_name, email, department)
        role: string ('admin', 'doctor', 'nurse', 'attendant')
        status / is_active: boolean ('true', 'false', '1', '0')
        department: string
        page: int (default 1)
        limit: int (default 20)
    """
    search = request.args.get('search') or request.args.get('q')
    role = request.args.get('role')
    is_active = request.args.get('is_active') if request.args.get('is_active') is not None else request.args.get('status')
    availability = request.args.get('availability')
    department = request.args.get('department')
    sort_by = request.args.get('sort_by')
    sort_dir = request.args.get('sort_dir', 'asc')
    page = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 20, type=int)

    result = User.get_filtered(
        search=search,
        role=role,
        is_active=is_active,
        department=department,
        availability=availability,
        page=page,
        limit=limit,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )

    # Log manual staff directory access in audit logs (skip silent 5s background polls)
    is_poll = (request.args.get('poll', '').lower() in ('1', 'true')
               or request.headers.get('X-Auto-Refresh') == '1')
    current_admin = get_current_authenticated_user()
    if current_admin and not is_poll:
        filter_desc = []
        if search: filter_desc.append(f"search='{search}'")
        if role: filter_desc.append(f"role='{role}'")
        if is_active is not None: filter_desc.append(f"is_active={is_active}")
        desc_suffix = f" with filters ({', '.join(filter_desc)})" if filter_desc else ""
        AuditLog.log(
            action='view_staff_directory',
            user_id=current_admin.id,
            entity_type='user_management',
            entity_id=None,
            ip_address=request.remote_addr,
            description=f"Administrator {current_admin.username} accessed staff directory{desc_suffix}"
        )

    return jsonify({
        'success': True,
        'data': result['users'],
        'pagination': {
            'total': result['total'],
            'page': result['page'],
            'limit': result['limit'],
            'pages': result['pages']
        }
    }), 200


# ─────────────────────────────────────────────────────────────
# 2. GET /api/v1/users/{id} — Single User Details
# ─────────────────────────────────────────────────────────────
@user_mgmt_bp.route('/<int:user_id>', methods=['GET'])
@role_required('admin')
def get_user(user_id):
    """
    Get single user details by ID.
    """
    user = User.get_by_id(user_id)
    if not user:
        return jsonify({'success': False, 'error': f'User with ID {user_id} not found'}), 404

    return jsonify({
        'success': True,
        'data': user.to_dict()
    }), 200


# ─────────────────────────────────────────────────────────────
# 2b. GET /api/v1/users/roles-summary — Roles & Metadata
# ─────────────────────────────────────────────────────────────
@user_mgmt_bp.route('/roles-summary', methods=['GET'])
@role_required('admin')
def get_roles_summary():
    """
    Get authoritative summary of roles (with counts & read-only RBAC permissions),
    account activation metrics, recently created count, departments in use, and wards.
    """
    roles = Role.get_all()
    role_agg_rows = db.execute_query(
        """SELECT role,
                  COUNT(*) AS total_count,
                  SUM(CASE WHEN is_active = 1 THEN 1 ELSE 0 END) AS active_count
           FROM users
           GROUP BY role""",
        fetch=True
    ) or []
    role_agg_map = {str(r['role']).lower(): r for r in role_agg_rows if r.get('role')}

    roles_data = []
    for r in roles:
        r_name = str(r['name']).lower()
        agg = role_agg_map.get(r_name, {})
        perms = list(ROLES.get(r_name, []))
        roles_data.append({
            'role_id': r['role_id'],
            'name': r['name'],
            'display_name': r['display_name'],
            'description': r.get('description'),
            'active_users_count': int(agg.get('active_count') or 0),
            'total_users_count': int(agg.get('total_count') or 0),
            'permissions': perms,
            'permissions_count': len(perms),
        })

    totals_row = db.execute_query(
        """SELECT COUNT(*) AS total_users,
                  SUM(CASE WHEN is_active = 1 THEN 1 ELSE 0 END) AS active_users,
                  SUM(CASE WHEN is_active = 0 THEN 1 ELSE 0 END) AS inactive_users,
                  SUM(CASE WHEN created_at >= DATE_SUB(NOW(), INTERVAL 7 DAY) THEN 1 ELSE 0 END) AS recent_users_7d
           FROM users""",
        fetch='one'
    ) or {}

    summary_stats = {
        'total_users': int(totals_row.get('total_users') or 0),
        'active_users': int(totals_row.get('active_users') or 0),
        'inactive_users': int(totals_row.get('inactive_users') or 0),
        'recent_users_7d': int(totals_row.get('recent_users_7d') or 0),
    }

    # Wards for nurse assignment
    wards_res = db.execute_query("SELECT ward_id, name, ward_type FROM wards ORDER BY name", fetch=True) or []

    # Distinct DB departments merged with hospital defaults
    used_depts_rows = db.execute_query(
        "SELECT DISTINCT department FROM users WHERE department IS NOT NULL AND TRIM(department) != '' ORDER BY department",
        fetch=True
    ) or []
    used_depts = [r['department'].strip() for r in used_depts_rows if r.get('department')]
    default_depts = [
        'Administration', 'Cardiology', 'Pulmonology', 'Critical Care / ICU',
        'High Dependency Unit (HDU)', 'General Medicine', 'Emergency Dept',
        'Neurology', 'Nephrology', 'Infectious Disease', 'Pathology', 'IT Services'
    ]
    departments = sorted(set(default_depts + used_depts), key=lambda s: s.lower())

    return jsonify({
        'success': True,
        'data': {
            'summary': summary_stats,
            'roles': roles_data,
            'departments': departments,
            'used_departments': used_depts,
            'wards': wards_res
        }
    }), 200


# ─────────────────────────────────────────────────────────────
# 3. POST /api/v1/users — Create User & Role Assignment
# ─────────────────────────────────────────────────────────────
@user_mgmt_bp.route('/', methods=['POST'])
@user_mgmt_bp.route('', methods=['POST'])
@role_required('admin')
def create_user():
    """
    Create a new user and assign role.
    Payload:
        {
            "username": "dr_smith",
            "password": "Password123!",
            "full_name": "Dr. John Smith",
            "email": "jsmith@hospital.com",
            "role": "doctor",
            "department": "Critical Care",
            "is_active": true,
            "specialization": "Cardiology",
            "license_number": "MED-2026-991",
            "qualification": "MBBS, MD",
            "experience_years": 8,
            "ward_assignment": "ICU",
            "shift": "Day"
        }
    """
    data = request.get_json(silent=True) or request.form.to_dict() or {}
    username = (data.get('username') or '').strip()
    password = data.get('password', '')
    confirm_password = data.get('confirm_password', '')
    full_name = (data.get('full_name') or '').strip()
    email = (data.get('email') or '').strip().lower()
    role = (data.get('role') or 'nurse').strip().lower()
    department = (data.get('department') or '').strip() or None
    is_active = data.get('is_active', True)
    if isinstance(is_active, str):
        is_active = is_active.lower() in ('true', '1', 'yes', 'active')
    else:
        is_active = bool(is_active)

    specialization = (data.get('specialization') or '').strip() or None
    license_number = (data.get('license_number') or '').strip() or None
    qualification = (data.get('qualification') or '').strip() or None
    experience_years = data.get('experience_years', 0)
    try:
        experience_years = int(experience_years)
    except (ValueError, TypeError):
        experience_years = 0
    ward_assignment = (data.get('ward_assignment') or '').strip() or None
    shift = (data.get('shift') or 'Rotating').strip()
    availability_raw = data.get('availability') if 'availability' in data else 'active'
    norm_availability = normalize_availability(availability_raw, role=role)
    if role in ('doctor', 'nurse') and norm_availability not in ('active', 'inactive'):
        norm_availability = 'active'

    # Input validations
    errors = []
    contact_number = (data.get('contact_number') or data.get('phone_number') or data.get('phone') or '').strip() or None
    if contact_number and not re.match(r'^\+?[0-9\s\-()]{7,20}$', contact_number):
        errors.append('Invalid contact number format. Please enter 7-20 digits with optional + country code.')
    if not username or not validate_username(username):
        errors.append('Username must be 3-50 alphanumeric characters (letters, numbers, underscores).')
    is_strong, pw_errors = validate_password_strength(password)
    if not is_strong:
        errors.extend(pw_errors)
    if confirm_password and password != confirm_password:
        errors.append('Passwords do not match.')
    if not full_name or len(full_name) < 2:
        errors.append('Full name is required (minimum 2 characters).')
    if not email or not validate_email(email):
        errors.append('A valid email address is required.')
    if role not in ('admin', 'doctor', 'nurse', 'attendant'):
        errors.append("Invalid role. Must be one of: 'admin', 'doctor', 'nurse', 'attendant'.")

    # Check uniqueness
    if not errors:
        if User.get_by_username(username):
            errors.append(f"Username '{username}' is already taken.")
        if User.get_by_email(email):
            errors.append(f"Email '{email}' is already registered.")

    if errors:
        return jsonify({'success': False, 'errors': errors, 'error': errors[0]}), 422

    # Map role to role_id if available
    role_obj = Role.get_by_name(role)
    role_id = role_obj['role_id'] if role_obj else None

    current_admin = get_current_authenticated_user()
    user_id = User.create(
        username=username,
        password=password,
        full_name=full_name,
        email=email,
        role=role,
        department=department,
        role_id=role_id,
        is_active=is_active,
        specialization=specialization,
        license_number=license_number,
        qualification=qualification,
        experience_years=experience_years,
        ward_assignment=ward_assignment,
        shift=shift,
        contact_number=contact_number,
        availability=norm_availability or 'active'
    )

    # Log to audit trail
    AuditLog.log(
        action='admin_create_user',
        user_id=current_admin.id if current_admin else None,
        entity_type='user',
        entity_id=user_id,
        new_value={
            'username': username,
            'email': email,
            'role': role,
            'department': department,
            'is_active': is_active,
            'specialization': specialization
        },
        ip_address=request.remote_addr,
        description=f"Admin created user {username} ({full_name}) with role {role}"
    )

    new_user = User.get_by_id(user_id)
    return jsonify({
        'success': True,
        'message': f"User '{username}' created successfully",
        'data': new_user.to_dict() if new_user else {'user_id': user_id}
    }), 201


# ─────────────────────────────────────────────────────────────
# 4. PUT /api/v1/users/{id} — Update User Details
# ─────────────────────────────────────────────────────────────
@user_mgmt_bp.route('/<int:user_id>', methods=['PUT'])
@role_required('admin')
def update_user(user_id):
    """
    Update existing user profile and role assignment.
    Payload:
        {
            "full_name": "Dr. J. Smith",
            "email": "drsmith_new@hospital.com",
            "role": "doctor",
            "department": "Cardiology"
        }
    """
    user = User.get_by_id(user_id)
    if not user:
        return jsonify({'success': False, 'error': f'User with ID {user_id} not found'}), 404

    data = request.get_json(silent=True) or request.form.to_dict() or {}
    updates = {}

    if 'full_name' in data and data['full_name']:
        updates['full_name'] = data['full_name'].strip()

    if 'email' in data and data['email']:
        new_email = data['email'].strip().lower()
        if not validate_email(new_email):
            return jsonify({'success': False, 'error': 'Invalid email format'}), 422
        existing = User.get_by_email(new_email)
        if existing and existing['user_id'] != user_id:
            return jsonify({'success': False, 'error': f"Email '{new_email}' is already in use"}), 422
        updates['email'] = new_email

    if 'role' in data and data['role']:
        new_role = data['role'].strip().lower()
        if new_role not in ('admin', 'doctor', 'nurse', 'attendant'):
            return jsonify({'success': False, 'error': 'Invalid role specified'}), 422
        updates['role'] = new_role
        role_obj = Role.get_by_name(new_role)
        if role_obj:
            updates['role_id'] = role_obj['role_id']

    if 'department' in data:
        updates['department'] = data['department'].strip() if data['department'] else None

    if 'contact_number' in data or 'phone_number' in data or 'phone' in data:
        raw_contact = data.get('contact_number') if 'contact_number' in data else (data.get('phone_number') if 'phone_number' in data else data.get('phone'))
        contact_val = str(raw_contact).strip() if raw_contact else None
        if contact_val and not re.match(r'^\+?[0-9\s\-()]{7,20}$', contact_val):
            return jsonify({'success': False, 'error': 'Invalid contact number format. Please enter 7-20 digits with optional + country code.'}), 422
        updates['contact_number'] = contact_val

    specialization_update = None
    has_spec_update = False
    if 'specialization' in data:
        has_spec_update = True
        specialization_update = (data.get('specialization') or '').strip() or None

    if not updates and not has_spec_update:
        return jsonify({'success': False, 'error': 'No valid fields provided for update'}), 400

    current_admin = get_current_authenticated_user()
    old_data = user.to_dict()
    if updates:
        User.update(user_id, **updates)

    target_role = updates.get('role', user.role)
    if target_role == 'nurse':
        if 'contact_number' in updates:
            db.execute_query("UPDATE nurses SET phone_number = %s WHERE user_id = %s", (updates['contact_number'], user_id))
        if has_spec_update:
            db.execute_query("UPDATE nurses SET specialization = %s WHERE user_id = %s", (specialization_update, user_id))
        if 'full_name' in updates or 'email' in updates:
            db.execute_query(
                "UPDATE nurses SET full_name = COALESCE(%s, full_name), email = COALESCE(%s, email) WHERE user_id = %s",
                (updates.get('full_name'), updates.get('email'), user_id)
            )
    elif target_role == 'doctor':
        if has_spec_update:
            db.execute_query("UPDATE doctors SET specialization = %s WHERE user_id = %s", (specialization_update, user_id))
        if 'full_name' in updates or 'email' in updates:
            db.execute_query(
                "UPDATE doctors SET full_name = COALESCE(%s, full_name), email = COALESCE(%s, email) WHERE user_id = %s",
                (updates.get('full_name'), updates.get('email'), user_id)
            )
    elif target_role == 'admin':
        if 'full_name' in updates or 'email' in updates or 'department' in updates:
            db.execute_query(
                "UPDATE admins SET full_name = COALESCE(%s, full_name), email = COALESCE(%s, email), department = COALESCE(%s, department) WHERE user_id = %s",
                (updates.get('full_name'), updates.get('email'), updates.get('department'), user_id)
            )

    audit_new_val = dict(updates)
    if has_spec_update:
        audit_new_val['specialization'] = specialization_update

    AuditLog.log(
        action='admin_update_user',
        user_id=current_admin.id if current_admin else None,
        entity_type='user',
        entity_id=user_id,
        old_value=old_data,
        new_value=audit_new_val,
        ip_address=request.remote_addr,
        description=f"Admin updated user {user.username} (ID: {user_id})"
    )

    updated_user = User.get_by_id(user_id)
    return jsonify({
        'success': True,
        'message': f"User '{user.username}' updated successfully",
        'data': updated_user.to_dict()
    }), 200


# ─────────────────────────────────────────────────────────────
# 5. DELETE /api/v1/users/{id} — Deactivate / Soft Delete
# ─────────────────────────────────────────────────────────────
@user_mgmt_bp.route('/<int:user_id>', methods=['DELETE'])
@role_required('admin')
def delete_user(user_id):
    """
    Deactivate a user. Admins cannot deactivate their own account.
    """
    current_admin = get_current_authenticated_user()
    if current_admin and current_admin.id == user_id:
        return jsonify({'success': False, 'error': 'Cannot deactivate your own administrator account'}), 400

    user = User.get_by_id(user_id)
    if not user:
        return jsonify({'success': False, 'error': f'User with ID {user_id} not found'}), 404

    User.delete(user_id)

    AuditLog.log(
        action='admin_deactivate_user',
        user_id=current_admin.id if current_admin else None,
        entity_type='user',
        entity_id=user_id,
        ip_address=request.remote_addr,
        description=f"Admin deactivated user {user.username} (ID: {user_id})"
    )

    return jsonify({
        'success': True,
        'message': f"User '{user.username}' has been deactivated"
    }), 200


# ─────────────────────────────────────────────────────────────
# 6. PATCH /api/v1/users/{id}/status — Update User Status
# ─────────────────────────────────────────────────────────────
@user_mgmt_bp.route('/<int:user_id>/status', methods=['PATCH'])
@role_required('admin')
def update_user_status(user_id):
    """
    Toggle or explicitly set user active status.
    Payload:
        { "status": "active" } or { "status": "inactive" }
        or
        { "is_active": true } or { "is_active": false }
    """
    current_admin = get_current_authenticated_user()
    user = User.get_by_id(user_id)
    if not user:
        return jsonify({'success': False, 'error': f'User with ID {user_id} not found'}), 404

    data = request.get_json(silent=True) or request.form.to_dict() or {}
    new_status = None

    if 'status' in data:
        raw_status = str(data['status']).strip().lower()
        if raw_status in ('active', '1', 'true'):
            new_status = True
        elif raw_status in ('inactive', '0', 'false'):
            new_status = False
        else:
            return jsonify({
                'success': False,
                'error': f"Invalid status '{data['status']}'. Supported statuses are 'active' or 'inactive'."
            }), 422
    elif 'is_active' in data:
        val = data['is_active']
        if isinstance(val, bool):
            new_status = val
        elif isinstance(val, (int, float)):
            if val in (1, 0):
                new_status = bool(val)
            else:
                return jsonify({'success': False, 'error': "Invalid is_active value. Expected boolean or 1/0."}), 422
        elif isinstance(val, str):
            val_lower = val.strip().lower()
            if val_lower in ('true', '1', 'active'):
                new_status = True
            elif val_lower in ('false', '0', 'inactive'):
                new_status = False
            else:
                return jsonify({'success': False, 'error': f"Invalid is_active value '{val}'. Expected boolean true or false."}), 422
        else:
            return jsonify({'success': False, 'error': "Invalid is_active value."}), 422
    else:
        # Toggle if not explicitly specified
        new_status = not user.is_active

    if not new_status and current_admin and getattr(current_admin, 'id', None) == user_id:
        return jsonify({'success': False, 'error': 'Cannot deactivate your own administrator account'}), 400

    User.set_status(user_id, new_status)

    action_label = 'activated' if new_status else 'deactivated'
    status_str = 'active' if new_status else 'inactive'

    AuditLog.log(
        action=f"admin_{action_label}_user",
        user_id=current_admin.id if current_admin else None,
        entity_type='user',
        entity_id=user_id,
        new_value={'is_active': new_status, 'status': status_str},
        ip_address=request.remote_addr,
        description=f"Admin {action_label} user {user.username} (ID: {user_id})"
    )

    updated_user = User.get_by_id(user_id)
    return jsonify({
        'success': True,
        'user_id': user_id,
        'status': status_str,
        'is_active': updated_user.is_active if updated_user else new_status,
        'availability': updated_user.availability if updated_user else None,
        'message': f"User status updated successfully.",
        'data': updated_user.to_dict() if updated_user else {'user_id': user_id, 'is_active': new_status}
    }), 200


# ─────────────────────────────────────────────────────────────
# 6b. POST /api/v1/users/bulk-status — Validated Bulk Account Status Update
# ─────────────────────────────────────────────────────────────
@user_mgmt_bp.route('/bulk-status', methods=['POST'])
@role_required('admin')
def bulk_update_user_status():
    """
    Safely activate or deactivate multiple selected user accounts.
    Validates admin role, rejects empty/oversized selections, refuses self-deactivation,
    never deletes records, and writes an AuditLog entry.
    """
    current_admin = get_current_authenticated_user()
    admin_id = getattr(current_admin, 'id', None) if current_admin else None
    data = request.get_json(silent=True) or {}

    raw_ids = data.get('user_ids')
    if not isinstance(raw_ids, list) or len(raw_ids) == 0:
        return jsonify({'success': False, 'error': 'Select at least one user ID for bulk action.'}), 400
    if len(raw_ids) > 100:
        return jsonify({'success': False, 'error': 'Bulk action limited to 100 users per batch.'}), 400

    raw_status = str(data.get('status', '')).strip().lower()
    if raw_status in ('active', 'enable', 'enabled', '1', 'true'):
        new_status = True
        status_str = 'active'
    elif raw_status in ('inactive', 'disable', 'disabled', '0', 'false'):
        new_status = False
        status_str = 'inactive'
    else:
        return jsonify({'success': False, 'error': "Invalid target status. Must be 'active' or 'inactive'."}), 422

    clean_ids = []
    seen = set()
    for x in raw_ids:
        try:
            uid = int(x)
            if uid > 0 and uid not in seen:
                seen.add(uid)
                clean_ids.append(uid)
        except (ValueError, TypeError):
            pass

    if not clean_ids:
        return jsonify({'success': False, 'error': 'No valid integer user IDs supplied.'}), 422

    updated_ids = []
    skipped = []
    not_found = []

    for uid in clean_ids:
        u = User.get_by_id(uid)
        if not u:
            not_found.append(uid)
            continue
        if not new_status and admin_id and uid == int(admin_id):
            skipped.append({'user_id': uid, 'username': u.username, 'reason': 'Cannot deactivate your own administrator account.'})
            continue
        User.set_status(uid, new_status)
        updated_ids.append(uid)

    if updated_ids:
        AuditLog.log(
            action='admin_bulk_status_update',
            user_id=admin_id,
            entity_type='user_management',
            entity_id=None,
            new_value={'status': status_str, 'updated_user_ids': updated_ids, 'skipped_count': len(skipped)},
            ip_address=request.remote_addr,
            description=f"Admin bulk-{status_str} {len(updated_ids)} user account(s): {updated_ids}"
        )

    return jsonify({
        'success': True,
        'status': status_str,
        'updated_count': len(updated_ids),
        'updated_ids': updated_ids,
        'skipped': skipped,
        'not_found': not_found,
        'message': f"Updated {len(updated_ids)} account(s) to {status_str}." + (f" Skipped {len(skipped)}." if skipped else "")
    }), 200


# ─────────────────────────────────────────────────────────────
# 7. POST /api/v1/users/{id}/reset-password — Admin Password Reset
# ─────────────────────────────────────────────────────────────
@user_mgmt_bp.route('/<int:user_id>/reset-password', methods=['POST'])
@role_required('admin')
def admin_reset_password(user_id):
    """
    Directly set a new password for a user.
    Payload:
        { "new_password": "NewSecurePassword123!" }
    """
    user = User.get_by_id(user_id)
    if not user:
        return jsonify({'success': False, 'error': f'User with ID {user_id} not found'}), 404

    data = request.get_json(silent=True) or request.form.to_dict() or {}
    new_password = data.get('new_password', '')

    is_strong, pw_errors = validate_password_strength(new_password)
    if not is_strong:
        return jsonify({'success': False, 'error': pw_errors[0], 'errors': pw_errors}), 422

    current_admin = get_current_authenticated_user()
    User.update_password(user_id, new_password)
    from services.auth_service import AuthService
    AuthService.revoke_user_tokens(user_id)

    AuditLog.log(
        action='admin_reset_user_password',
        user_id=current_admin.id if current_admin else None,
        entity_type='user',
        entity_id=user_id,
        ip_address=request.remote_addr,
        description=f"Admin reset password for user {user.username} (ID: {user_id})"
    )

    return jsonify({
        'success': True,
        'message': f"Password for user '{user.username}' has been updated successfully"
    }), 200


# ─────────────────────────────────────────────────────────────
# 8. GET /api/v1/users/global-search & /api/v1/admin/global-search
# ─────────────────────────────────────────────────────────────
@user_mgmt_bp.route('/global-search', methods=['GET'])
@user_mgmt_bp.route('/admin/global-search', methods=['GET'])
@permission_required('view_patients')
def admin_global_search():
    """
    Unified global search endpoint for Admin top navbar search bar.
    Searches across Patients, Beds/Wards, and Users/Staff in real-time.
    Query params: ?q=... or ?search=...
    """
    user = get_current_authenticated_user()
    user_role = getattr(user, 'role', '').lower() if user else ''
    user_id = getattr(user, 'id', getattr(user, 'user_id', None)) if user else None

    q = (request.args.get('q') or request.args.get('query') or request.args.get('search') or '').strip()
    if not q:
        return jsonify({
            'success': True,
            'query': '',
            'results': {'patients': [], 'beds': [], 'users': []},
            'total': 0
        }), 200

    # 1. Search Patients (strictly scoped for doctor/nurse, hospital-wide for admin)
    try:
        patients = Patient.search(q)
        if is_admin_user(user) or user_role == 'command_center':
            pass
        elif user_role == 'doctor' and user_id is not None:
            patients = [p for p in patients if p.get('assigned_doctor') is not None and int(p.get('assigned_doctor')) == int(user_id)]
        elif user_role == 'nurse' and user_id is not None:
            patients = [p for p in patients if p.get('assigned_nurse') is not None and int(p.get('assigned_nurse')) == int(user_id)]
        else:
            patients = []
        patients = patients[:10]
        formatted_patients = []
        for p in patients:
            formatted_patients.append({
                'id': p.get('patient_id'),
                'name': p.get('name'),
                'patient_code': p.get('patient_code'),
                'ward': p.get('ward_name') or p.get('ward_type') or 'General',
                'bed': p.get('bed_number') or 'Unassigned',
                'diagnosis': p.get('diagnosis') or 'Under Observation',
                'status': p.get('status') or 'admitted',
                'risk_level': p.get('risk_level') or 'normal'
            })
    except Exception as e:
        formatted_patients = []

    # 2. Search Users & Staff (Admin-only to prevent non-admin staff enumeration per JS-SEC-015)
    formatted_users = []
    if is_admin_user(user):
        try:
            users = User.search(q)[:6]
            for u in users:
                formatted_users.append({
                    'id': u.get('user_id') or u.get('id'),
                    'name': u.get('full_name') or u.get('username'),
                    'username': u.get('username'),
                    'role': u.get('role'),
                    'department': u.get('department') or 'General',
                    'is_active': u.get('is_active'),
                    'availability': u.get('availability')
                })
        except Exception as e:
            formatted_users = []

    # 3. Search Beds & Wards
    try:
        bed_term = f"%{q}%"
        beds = db.execute_query(
            """SELECT b.bed_id, b.bed_number, b.status, w.name AS ward_name, w.ward_type
               FROM beds b
               LEFT JOIN wards w ON b.ward_id = w.ward_id
               WHERE b.bed_number LIKE %s OR w.name LIKE %s
               ORDER BY b.bed_number ASC LIMIT 6""",
            (bed_term, bed_term), fetch=True
        ) or []
    except Exception as e:
        beds = []

    total_count = len(formatted_patients) + len(formatted_users) + len(beds)

    return jsonify({
        'success': True,
        'query': q,
        'results': {
            'patients': formatted_patients,
            'beds': beds,
            'users': formatted_users
        },
        'total': total_count
    }), 200


@user_mgmt_bp.route('/system-settings', methods=['GET'])
@role_required('admin')
def get_admin_system_settings():
    """
    Return sanitized, real-time system configuration, clinical thresholds (read-only),
    RBAC summary, SMTP status (without credentials), database health, and maintenance info.
    Admin-only access enforced.
    """
    import time
    import platform
    import flask
    from config import get_config
    from services.email_service import EmailService
    from utils.constants import ROLES
    from utils.decorators import get_current_authenticated_user

    cfg = get_config()
    current_admin = get_current_authenticated_user()

    # Database health & latency
    start_t = time.perf_counter()
    db_connected = False
    db_latency_ms = None
    db_counts = {}
    latest_migration = None
    migration_count = 0
    try:
        ping = db.execute_query("SELECT 1 AS ok", fetch='one')
        db_latency_ms = round((time.perf_counter() - start_t) * 1000, 2)
        db_connected = bool(ping and ping.get('ok') == 1)

        for tbl in ('patients', 'users', 'admins', 'doctors', 'nurses', 'wards', 'beds', 'vitals', 'audit_logs', 'token_blacklist', 'password_reset_tokens'):
            row = db.execute_query(f"SELECT COUNT(*) AS cnt FROM `{tbl}`", fetch='one')
            db_counts[tbl] = int((row or {}).get('cnt') or 0)

        mig_row = db.execute_query(
            "SELECT COUNT(*) AS cnt, MAX(version) AS latest_ver, MAX(applied_at) AS latest_at FROM schema_migrations",
            fetch='one'
        ) or {}
        migration_count = int(mig_row.get('cnt') or 0)
        latest_migration = {
            'version': mig_row.get('latest_ver'),
            'applied_at': str(mig_row.get('latest_at')) if mig_row.get('latest_at') else None,
        }
    except Exception:
        db_latency_ms = round((time.perf_counter() - start_t) * 1000, 2)

    # Wards summary
    wards_list = db.execute_query("""
        SELECT w.ward_id, w.name, w.ward_type, w.floor_number, w.total_beds,
               COUNT(CASE WHEN b.status = 'occupied' AND (b.is_active IS NULL OR b.is_active = 1) THEN 1 END) AS occupied_beds,
               COUNT(CASE WHEN b.status = 'available' AND (b.is_active IS NULL OR b.is_active = 1) THEN 1 END) AS available_beds
        FROM wards w
        LEFT JOIN beds b ON w.ward_id = b.ward_id
        WHERE w.is_active = 1 OR w.is_active IS NULL
        GROUP BY w.ward_id, w.name, w.ward_type, w.floor_number, w.total_beds
        ORDER BY w.ward_id
    """, fetch=True) or []

    # Active user counts per role
    role_counts_rows = db.execute_query(
        "SELECT role, COUNT(*) AS total, SUM(CASE WHEN is_active = 1 THEN 1 ELSE 0 END) AS active FROM users GROUP BY role",
        fetch=True
    ) or []
    role_counts = {r['role']: {'total': int(r['total']), 'active': int(r['active'] or 0)} for r in role_counts_rows}

    # Admin user preferences from user_preferences table
    prefs = {
        'in_app_notifications': True,
        'critical_patient_alerts': True,
        'ews_alerts': True,
        'task_notifications': True,
        'sound_alerts': True,
        'theme': 'dark',
    }
    if current_admin:
        pref_row = db.execute_query(
            "SELECT in_app_notifications, critical_patient_alerts, ews_alerts, task_notifications, sound_alerts, theme FROM user_preferences WHERE user_id = %s",
            (current_admin.id,),
            fetch='one'
        )
        if pref_row:
            prefs = {
                'in_app_notifications': bool(pref_row.get('in_app_notifications', 1)),
                'critical_patient_alerts': bool(pref_row.get('critical_patient_alerts', 1)),
                'ews_alerts': bool(pref_row.get('ews_alerts', 1)),
                'task_notifications': bool(pref_row.get('task_notifications', 1)),
                'sound_alerts': bool(pref_row.get('sound_alerts', 1)),
                'theme': pref_row.get('theme') or 'dark',
            }

    # Sanitized SMTP status (never expose SMTP_PASSWORD or secret credentials)
    smtp_cfg = EmailService._get_smtp_settings()
    smtp_configured = EmailService.is_smtp_configured()

    return jsonify({
        'success': True,
        'data': {
            'general': {
                'application_name': 'Jeevan Setu Intelligent Patient Transfer DSS',
                'hospital_name': getattr(cfg, 'HOSPITAL_NAME', 'Jeevan Setu Multispecialty Hospital'),
                'hospital_tagline': getattr(cfg, 'HOSPITAL_TAGLINE', ''),
                'hospital_address': getattr(cfg, 'HOSPITAL_ADDRESS', ''),
                'hospital_location': getattr(cfg, 'HOSPITAL_LOCATION', ''),
                'hospital_email': getattr(cfg, 'HOSPITAL_EMAIL', ''),
                'timezone': 'Asia/Kolkata (IST)',
                'date_format': 'DD/MM/YYYY',
                'time_format': '12-hour / 24-hour ISO',
            },
            'preferences': prefs,
            'clinical': (lambda th: {
                'ews_critical_threshold': th.get('ews_critical_threshold', 7),
                'ews_high_threshold': th.get('ews_high_threshold', 5),
                'ews_medium_threshold': th.get('ews_medium_threshold', 3),
                'updated_by_name': th.get('updated_by_name', 'System Default'),
                'updated_at': th.get('updated_at'),
                'transfer_waiting_period_minutes': getattr(cfg, 'TRANSFER_WAITING_PERIOD_MINUTES', 120),
                'vitals_check_interval_seconds': getattr(cfg, 'VITALS_CHECK_INTERVAL_SECONDS', 300),
                'alert_check_interval_seconds': getattr(cfg, 'ALERT_CHECK_INTERVAL_SECONDS', 60),
                'system_controlled': False,
                'editable_by_admin': True,
                'wards': wards_list,
            })(__import__('services.clinical_config_service', fromlist=['get_ews_thresholds']).get_ews_thresholds()),
            'access_and_security': {
                'environment': getattr(cfg, 'ENV', 'development'),
                'debug_mode': bool(getattr(cfg, 'DEBUG', False)),
                'jwt_algorithm': getattr(cfg, 'JWT_ALGORITHM', 'HS256'),
                'jwt_expiration_hours': round(getattr(cfg, 'JWT_ACCESS_TOKEN_EXPIRES', 86400) / 3600, 1),
                'session_lifetime_minutes': int(getattr(cfg, 'PERMANENT_SESSION_LIFETIME', 3600) // 60),
                'password_reset_timeout_minutes': int(getattr(cfg, 'PASSWORD_RESET_TIMEOUT', 3600) // 60),
                'password_hashing': 'Werkzeug scrypt / PBKDF2',
                'token_revocation': 'Active (MySQL token_blacklist)',
                'rate_limiting': 'Active (Auth & Reset Endpoints)',
                'roles': [
                    {
                        'role': role_name,
                        'permissions_count': len(perms),
                        'permissions': perms,
                        'users': role_counts.get(role_name, {'total': 0, 'active': 0}),
                    }
                    for role_name, perms in ROLES.items()
                ],
            },
            'notifications_smtp': {
                'smtp_configured': smtp_configured,
                'smtp_host': smtp_cfg.get('host') or 'Not configured',
                'smtp_port': smtp_cfg.get('port'),
                'smtp_use_tls': bool(smtp_cfg.get('use_tls')),
                'smtp_use_ssl': bool(smtp_cfg.get('use_ssl')),
                'smtp_sender_name': smtp_cfg.get('sender_name') or 'Jeevan Setu Clinical Portal',
                'smtp_sender_email': smtp_cfg.get('sender_email') or 'Not configured',
                'dev_mail_fallback_allowed': EmailService.is_dev_fallback_allowed(),
            },
            'database_and_system': {
                'db_connected': db_connected,
                'db_name': getattr(cfg, 'DB_NAME', 'jeevan_setu'),
                'db_host': getattr(cfg, 'DB_HOST', 'localhost'),
                'db_port': getattr(cfg, 'DB_PORT', 3306),
                'db_latency_ms': db_latency_ms,
                'pool_active': getattr(db, '_pool', None) is not None,
                'python_version': platform.python_version(),
                'flask_version': getattr(flask, '__version__', '3.x'),
                'migration_count': migration_count,
                'latest_migration': latest_migration,
                'table_counts': db_counts,
            },
        }
    }), 200


@user_mgmt_bp.route('/system-settings/clinical-thresholds', methods=['PUT'])
@role_required('admin')
def update_admin_clinical_thresholds():
    """
    Admin-only endpoint to update persisted EWS Critical, High, and Medium thresholds.
    Validates strict integer ordering (1 <= medium < high < critical <= 20) and logs AuditLog.
    """
    from services.clinical_config_service import update_ews_thresholds
    from utils.decorators import get_current_authenticated_user

    current_admin = get_current_authenticated_user()
    payload = request.get_json(silent=True) or {}
    try:
        updated = update_ews_thresholds(
            payload.get('ews_critical_threshold'),
            payload.get('ews_high_threshold'),
            payload.get('ews_medium_threshold'),
            current_admin,
        )
        return jsonify({
            'success': True,
            'message': 'Clinical EWS thresholds updated and applied.',
            'data': updated,
        }), 200
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'error': f'Failed to save thresholds: {str(e)}'}), 500


@user_mgmt_bp.route('/system-settings/cleanup-tokens', methods=['POST'])
@role_required('admin')
def cleanup_expired_auth_tokens():
    """
    Safe maintenance action: purge expired/used password_reset_tokens and expired token_blacklist rows.
    Requires Admin role and logs an audit entry.
    """
    from utils.decorators import get_current_authenticated_user
    admin = get_current_authenticated_user()
    try:
        del_reset = db.execute_query(
            "DELETE FROM password_reset_tokens WHERE is_used = TRUE OR expires_at < NOW()"
        )
        del_blacklist = db.execute_query(
            "DELETE FROM token_blacklist WHERE expires_at IS NOT NULL AND expires_at < NOW()"
        )
        AuditLog.log(
            action='maintenance_cleanup_tokens',
            user_id=admin.id if admin else None,
            entity_type='system',
            ip_address=request.remote_addr,
            description='Administrator purged expired/used password reset tokens and expired blacklisted JWTs'
        )
        return jsonify({
            'success': True,
            'message': 'Expired and used authentication tokens cleaned up successfully.',
            'data': {
                'purged_reset_tokens': del_reset if isinstance(del_reset, int) else 0,
                'purged_blacklisted_tokens': del_blacklist if isinstance(del_blacklist, int) else 0,
            }
        }), 200
    except Exception as e:
        return jsonify({'success': False, 'error': f'Token cleanup failed: {str(e)}'}), 500
