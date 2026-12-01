"""
models/user_model.py — User model for authentication, user management, and RBAC.
"""

import hashlib
import hmac
import math
import re
from flask_login import UserMixin
from database.db import db
from utils.constants import ROLES
try:
    from werkzeug.security import generate_password_hash, check_password_hash
    HAS_WERKZEUG = True
except ImportError:
    HAS_WERKZEUG = False

try:
    import bcrypt
    HAS_BCRYPT = True
except ImportError:
    HAS_BCRYPT = False

_LEGACY_SHA256_RE = re.compile(r'^[a-fA-F0-9]{64}$')


def hash_pw(password: str) -> str:
    """Hash password using a modern salted adaptive algorithm (scrypt/PBKDF2 via Werkzeug or bcrypt)."""
    if not isinstance(password, str) or not password:
        raise ValueError("Password must be a non-empty string.")
    if HAS_WERKZEUG:
        return generate_password_hash(password)
    elif HAS_BCRYPT:
        return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    raise RuntimeError("No secure password hashing library (Werkzeug or bcrypt) is available.")


def is_modern_password_hash(password_hash: str) -> bool:
    """Return True if password_hash uses a modern salted format (scrypt, pbkdf2, or bcrypt)."""
    if not isinstance(password_hash, str) or not password_hash:
        return False
    return password_hash.startswith(('pbkdf2:', 'scrypt:', '$2b$', '$2a$', '$2y$'))


def is_legacy_sha256_hash(password_hash: str) -> bool:
    """Return True if password_hash is a legacy 64-character hex SHA-256 digest."""
    if not isinstance(password_hash, str) or is_modern_password_hash(password_hash):
        return False
    return bool(_LEGACY_SHA256_RE.fullmatch(password_hash.strip()))


def verify_pw(password: str, password_hash: str) -> bool:
    """
    Verify password against a stored cryptographic hash.
    - Supports modern salted hashes (Werkzeug scrypt/pbkdf2 and bcrypt).
    - Never accepts raw plaintext stored passwords or cross-account demo password aliases.
    """
    if not password_hash or not password or not isinstance(password, str) or not isinstance(password_hash, str):
        return False

    if HAS_WERKZEUG and (password_hash.startswith('pbkdf2:') or password_hash.startswith('scrypt:')):
        try:
            return bool(check_password_hash(password_hash, password))
        except Exception:
            return False

    if HAS_BCRYPT and password_hash.startswith(('$2b$', '$2a$', '$2y$')):
        try:
            return bool(bcrypt.checkpw(password.encode('utf-8'), password_hash.encode('utf-8')))
        except Exception:
            return False

    return False


def verify_and_upgrade_pw(password: str, password_hash: str, user_id=None) -> tuple:
    """
    Verify password and transparently upgrade legacy SHA-256 hashes to a modern salted hash on success.
    Never accepts raw plaintext passwords.
    Returns: (verified: bool, upgraded_hash: Optional[str])
    """
    if not password_hash or not password or not isinstance(password, str) or not isinstance(password_hash, str):
        return False, None

    if verify_pw(password, password_hash):
        return True, None

    # Controlled migration path for legacy 64-hex SHA-256 hashes (never raw plaintext)
    if is_legacy_sha256_hash(password_hash):
        candidate_digest = hashlib.sha256(password.encode('utf-8')).hexdigest()
        if hmac.compare_digest(candidate_digest.lower(), password_hash.strip().lower()):
            new_hash = hash_pw(password)
            if user_id is not None:
                try:
                    db.execute_query(
                        "UPDATE users SET password_hash = %s WHERE user_id = %s",
                        (new_hash, user_id)
                    )
                    db.execute_query(
                        "UPDATE doctors SET password_hash = %s WHERE user_id = %s",
                        (new_hash, user_id)
                    )
                    db.execute_query(
                        "UPDATE nurses SET password_hash = %s WHERE user_id = %s",
                        (new_hash, user_id)
                    )
                    db.execute_query(
                        "UPDATE admins SET password_hash = %s WHERE user_id = %s",
                        (new_hash, user_id)
                    )
                except Exception:
                    pass
            return True, new_hash

    return False, None


_AVAIL_ACTIVE_VALUES = frozenset({'active', 'available', '1', 'true', 'on_duty', 'online'})
_AVAIL_INACTIVE_VALUES = frozenset({'inactive', 'unavailable', '0', 'false', 'off_duty', 'offline'})


def normalize_availability(val, role=None):
    """
    Normalize persisted doctor/nurse working availability without silently
    defaulting missing, null, or unrecognized values to 'active'.
    Non-clinical roles (admin/attendant) return None.
    """
    if role and str(role).strip().lower() not in ('doctor', 'nurse'):
        return None
    if val is None:
        return None
    if isinstance(val, bool):
        return 'active' if val else 'inactive'
    if isinstance(val, (int, float)):
        if int(val) == 1:
            return 'active'
        if int(val) == 0:
            return 'inactive'
        return 'unknown'
    cleaned = str(val).strip().lower()
    if not cleaned:
        return None
    if cleaned in _AVAIL_ACTIVE_VALUES:
        return 'active'
    if cleaned in _AVAIL_INACTIVE_VALUES:
        return 'inactive'
    return 'unknown'


def normalize_is_active(val):
    """Normalize account activation flag while preserving None when absent."""
    if val is None:
        return None
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(int(val))
    cleaned = str(val).strip().lower()
    if cleaned in ('true', '1', 'active', 'yes', 'enabled'):
        return True
    if cleaned in ('false', '0', 'inactive', 'no', 'disabled'):
        return False
    return None


_AVAILABILITY_SCALAR_SQL = """CASE
    WHEN u.role = 'doctor' THEN (
        SELECT d.availability FROM doctors d
        WHERE d.user_id = u.user_id OR (d.user_id IS NULL AND d.username = u.username)
        ORDER BY (d.user_id = u.user_id) DESC
        LIMIT 1
    )
    WHEN u.role = 'nurse' THEN (
        SELECT n.availability FROM nurses n
        WHERE n.user_id = u.user_id OR (n.user_id IS NULL AND n.username = u.username)
        ORDER BY (n.user_id = u.user_id) DESC
        LIMIT 1
    )
    ELSE NULL
END"""

_SPECIALIZATION_SCALAR_SQL = """CASE
    WHEN u.role = 'doctor' THEN (
        SELECT d.specialization FROM doctors d
        WHERE d.user_id = u.user_id OR (d.user_id IS NULL AND d.username = u.username)
        ORDER BY (d.user_id = u.user_id) DESC
        LIMIT 1
    )
    WHEN u.role = 'nurse' THEN (
        SELECT n.specialization FROM nurses n
        WHERE n.user_id = u.user_id OR (n.user_id IS NULL AND n.username = u.username)
        ORDER BY (n.user_id = u.user_id) DESC
        LIMIT 1
    )
    ELSE NULL
END"""


class User(UserMixin):
    """User model representing doctors, nurses, admins, and attendants."""

    def __init__(self, user_id, username, full_name, email, role, department, is_active=True, role_id=None, contact_number=None, availability=None, specialization=None, created_at=None, updated_at=None):
        self.id = user_id
        self.username = username
        self.full_name = full_name
        self.email = email
        self.role = role
        self.department = department
        self._is_active = normalize_is_active(is_active)
        self.role_id = role_id
        self.contact_number = contact_number
        self.availability = normalize_availability(availability, role=role)
        self.specialization = specialization
        self.created_at = created_at
        self.updated_at = updated_at

    @property
    def is_active(self):
        """Flask-Login property indicating if account is enabled."""
        return bool(self._is_active) if self._is_active is not None else False

    def to_dict(self):
        """Return safe dictionary representation without password hash."""
        return {
            'id': self.id,
            'user_id': self.id,
            'username': self.username,
            'full_name': self.full_name,
            'email': self.email,
            'contact_number': self.contact_number,
            'role': self.role,
            'department': self.department,
            'specialization': getattr(self, 'specialization', None),
            'is_active': self._is_active,
            'availability': getattr(self, 'availability', None),
            'role_id': self.role_id,
            'created_at': str(self.created_at) if getattr(self, 'created_at', None) else None,
            'updated_at': str(self.updated_at) if getattr(self, 'updated_at', None) else None,
            'permissions': ROLES.get(self.role, [])
        }

    @staticmethod
    def get_by_id(user_id):
        """Fetch a user by ID with normalized role resolution and working availability."""
        result = db.execute_query(
            f"""SELECT u.*, r.name as role_name,
                      ({_AVAILABILITY_SCALAR_SQL}) AS availability,
                      ({_SPECIALIZATION_SCALAR_SQL}) AS specialization
               FROM users u 
               LEFT JOIN roles r ON u.role_id = r.role_id 
               WHERE u.user_id = %s""", (user_id,), fetch=True
        )
        if result:
            row = result[0]
            role_val = (row.get('role') or row.get('role_name') or '').strip().lower()
            if row.get('role_id') == 1 or role_val in ('admin', 'administrator', 'system_admin', 'superadmin'):
                role_val = 'admin'
            return User(
                row['user_id'], row['username'], row['full_name'],
                row['email'], role_val, row.get('department'),
                row.get('is_active'), row.get('role_id'),
                row.get('contact_number'),
                normalize_availability(row.get('availability'), role=role_val),
                row.get('specialization'),
                row.get('created_at'),
                row.get('updated_at'),
            )
        return None

    @staticmethod
    def get_by_username(username):
        """Fetch a user by username with normalized role and duty availability."""
        result = db.execute_query(
            f"""SELECT u.*, r.name as role_name,
                       ({_AVAILABILITY_SCALAR_SQL}) AS availability
               FROM users u 
               LEFT JOIN roles r ON u.role_id = r.role_id 
               WHERE u.username = %s""", (username,), fetch=True
        )
        if result:
            row = result[0]
            role_val = (row.get('role') or row.get('role_name') or '').strip().lower()
            if row.get('role_id') == 1 or role_val in ('admin', 'administrator', 'system_admin', 'superadmin'):
                row['role'] = 'admin'
            row['availability'] = normalize_availability(row.get('availability'), role=row.get('role'))
            return row
        return None

    @staticmethod
    def get_by_email(email):
        """Fetch a user by email with normalized role and duty availability."""
        result = db.execute_query(
            f"""SELECT u.*, r.name as role_name,
                       ({_AVAILABILITY_SCALAR_SQL}) AS availability
               FROM users u 
               LEFT JOIN roles r ON u.role_id = r.role_id 
               WHERE u.email = %s""", (email,), fetch=True
        )
        if result:
            row = result[0]
            role_val = (row.get('role') or row.get('role_name') or '').strip().lower()
            if row.get('role_id') == 1 or role_val in ('admin', 'administrator', 'system_admin', 'superadmin'):
                row['role'] = 'admin'
            row['availability'] = normalize_availability(row.get('availability'), role=row.get('role'))
            return row
        return None

    @staticmethod
    def authenticate(username, password):
        """Authenticate user with username or email and password."""
        if not username or not password:
            return None
        user_data = User.get_by_username(username)
        if not user_data:
            user_data = User.get_by_email(username)

        if user_data and user_data.get('is_active'):
            verified, _ = verify_and_upgrade_pw(
                password,
                user_data.get('password_hash', ''),
                user_id=user_data.get('user_id')
            )
            if verified:
                role_val = (user_data.get('role') or '').strip().lower()
                if user_data.get('role_id') == 1 or role_val in ('admin', 'administrator', 'system_admin', 'superadmin'):
                    role_val = 'admin'
                return User(
                    user_data['user_id'], user_data['username'], user_data['full_name'],
                    user_data['email'], role_val, user_data.get('department'),
                    user_data.get('is_active', True), user_data.get('role_id'),
                    user_data.get('contact_number'),
                    normalize_availability(user_data.get('availability'), role=role_val)
                )
        return None

    @staticmethod
    def create(username, password, full_name, email, role='nurse', department=None, role_id=None,
               is_active=1, specialization=None, license_number=None, qualification=None,
               experience_years=0, ward_assignment=None, shift='Rotating', contact_number=None,
               availability='active'):
        """Create a new user and sync with role-specific tables (doctors, nurses)."""
        password_hash = hash_pw(password)
        norm_avail = normalize_availability(availability, role=role) or 'active'
        if norm_avail not in ('active', 'inactive'):
            norm_avail = 'active'
        with db.transaction() as cursor:
            cursor.execute(
                """INSERT INTO users (username, password_hash, full_name, email, role, department, role_id, is_active, contact_number)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (username, password_hash, full_name, email, role, department, role_id, int(bool(is_active)), contact_number)
            )
            user_id = cursor.lastrowid

            if role == 'doctor':
                cursor.execute(
                    """INSERT INTO doctors (user_id, username, password_hash, full_name, email,
                                            specialization, license_number, qualification, experience_years, availability, is_active)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                       ON DUPLICATE KEY UPDATE
                           user_id = VALUES(user_id),
                           password_hash = VALUES(password_hash),
                           full_name = VALUES(full_name),
                           email = VALUES(email),
                           specialization = VALUES(specialization),
                           license_number = VALUES(license_number),
                           qualification = VALUES(qualification),
                           experience_years = VALUES(experience_years),
                           availability = VALUES(availability),
                           is_active = VALUES(is_active)""",
                    (user_id, username, password_hash, full_name, email,
                     specialization or department or 'General Medicine', license_number, qualification, experience_years or 0, norm_avail, int(bool(is_active)))
                )
            elif role == 'nurse':
                cursor.execute(
                    """INSERT INTO nurses (user_id, username, password_hash, full_name, email, phone_number,
                                           specialization, license_number, qualification, ward_assignment, shift, experience_years, availability, is_active)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                       ON DUPLICATE KEY UPDATE
                           user_id = VALUES(user_id),
                           password_hash = VALUES(password_hash),
                           full_name = VALUES(full_name),
                           email = VALUES(email),
                           phone_number = VALUES(phone_number),
                           specialization = VALUES(specialization),
                           license_number = VALUES(license_number),
                           qualification = VALUES(qualification),
                           ward_assignment = VALUES(ward_assignment),
                           shift = VALUES(shift),
                           experience_years = VALUES(experience_years),
                           availability = VALUES(availability),
                           is_active = VALUES(is_active)""",
                    (user_id, username, password_hash, full_name, email, contact_number,
                     specialization or 'Critical Care', license_number, qualification, ward_assignment, shift or 'Rotating', experience_years or 0, norm_avail, int(bool(is_active)))
                )
            elif role == 'admin':
                cursor.execute(
                    """INSERT INTO admins (user_id, username, password_hash, full_name, email, admin_level, department, is_active)
                       VALUES (%s, %s, %s, %s, %s, 'admin', %s, %s)
                       ON DUPLICATE KEY UPDATE
                           user_id = VALUES(user_id),
                           password_hash = VALUES(password_hash),
                           full_name = VALUES(full_name),
                           email = VALUES(email),
                           department = VALUES(department),
                           is_active = VALUES(is_active)""",
                    (user_id, username, password_hash, full_name, email, department or 'Administration', int(bool(is_active)))
                )

        return user_id

    @staticmethod
    def get_all(include_inactive=False):
        """Fetch users."""
        if include_inactive:
            return db.execute_query(
                "SELECT user_id, username, full_name, email, role, department, contact_number, is_active, created_at, updated_at FROM users ORDER BY full_name",
                fetch=True
            )
        return db.execute_query(
            "SELECT user_id, username, full_name, email, role, department, contact_number, is_active, created_at, updated_at FROM users WHERE is_active = TRUE ORDER BY full_name",
            fetch=True
        )

    @staticmethod
    def get_filtered(search=None, role=None, is_active=None, department=None, availability=None, page=1, limit=20, sort_by=None, sort_dir='asc'):
        """
        Search, filter, sort, and paginate users with total count and authoritative doctor/nurse duty availability.
        """
        where_clauses = []
        params = []

        if search and str(search).strip():
            raw_search = str(search).strip()
            s_term = f"%{raw_search}%"
            where_clauses.append(
                f"(u.username LIKE %s OR u.full_name LIKE %s OR u.email LIKE %s OR u.department LIKE %s OR CAST(u.user_id AS CHAR) LIKE %s OR COALESCE({_SPECIALIZATION_SCALAR_SQL}, '') LIKE %s)"
            )
            params.extend([s_term, s_term, s_term, s_term, s_term, s_term])

        if role:
            where_clauses.append("u.role = %s")
            params.append(role.lower().strip())

        if is_active is not None and str(is_active).strip() != '':
            norm_active = normalize_is_active(is_active)
            if norm_active is not None:
                where_clauses.append("u.is_active = %s")
                params.append(1 if norm_active else 0)

        if department:
            where_clauses.append("u.department = %s")
            params.append(department.strip())

        if availability is not None and str(availability).strip() != '':
            norm_avail_filter = normalize_availability(availability)
            if norm_avail_filter == 'active':
                where_clauses.append(
                    f"u.role IN ('doctor', 'nurse') AND LOWER(TRIM({_AVAILABILITY_SCALAR_SQL})) IN ('active', 'available', '1', 'true', 'on_duty', 'online')"
                )
            elif norm_avail_filter == 'inactive':
                where_clauses.append(
                    f"u.role IN ('doctor', 'nurse') AND LOWER(TRIM({_AVAILABILITY_SCALAR_SQL})) IN ('inactive', 'unavailable', '0', 'false', 'off_duty', 'offline')"
                )
            elif norm_avail_filter == 'unknown':
                where_clauses.append(
                    f"u.role IN ('doctor', 'nurse') AND (({_AVAILABILITY_SCALAR_SQL}) IS NULL OR LOWER(TRIM({_AVAILABILITY_SCALAR_SQL})) NOT IN ('active', 'available', '1', 'true', 'on_duty', 'online', 'inactive', 'unavailable', '0', 'false', 'off_duty', 'offline'))"
                )

        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

        # Count total
        count_sql = f"SELECT COUNT(*) as total FROM users u {where_sql}"
        count_res = db.execute_query(count_sql, tuple(params), fetch=True)
        total = count_res[0]['total'] if count_res else 0

        # Pagination calculations
        page = max(1, int(page))
        limit = max(1, min(100, int(limit)))
        offset = (page - 1) * limit
        pages = math.ceil(total / limit) if total > 0 else 1

        # Safe allowlisted ORDER BY mapping
        direction = 'DESC' if str(sort_dir or '').strip().lower() == 'desc' else 'ASC'
        sort_map = {
            'user_id': f"u.user_id {direction}",
            'id': f"u.user_id {direction}",
            'user': f"LOWER(COALESCE(NULLIF(u.full_name, ''), u.username)) {direction}, u.user_id ASC",
            'name': f"LOWER(COALESCE(NULLIF(u.full_name, ''), u.username)) {direction}, u.user_id ASC",
            'role': f"u.role {direction}, LOWER(COALESCE(u.full_name, u.username)) ASC",
            'department': f"LOWER(COALESCE(u.department, '')) {direction}, u.user_id ASC",
            'status': f"u.is_active {'ASC' if direction == 'DESC' else 'DESC'}, u.user_id ASC",
            'availability': f"availability {direction}, u.user_id ASC",
            'created': f"u.created_at {direction}, u.user_id {direction}",
            'created_at': f"u.created_at {direction}, u.user_id {direction}",
        }
        order_sql = sort_map.get(str(sort_by or '').strip().lower(), "u.user_id ASC")

        # Fetch records selecting authoritative doctor/nurse availability & specialization without coercing NULL
        query_sql = f"""
            SELECT u.user_id, u.username, u.full_name, u.email, u.role, u.department, u.contact_number, 
                   u.is_active, u.role_id, u.created_at, u.updated_at,
                   ({_AVAILABILITY_SCALAR_SQL}) AS availability,
                   ({_SPECIALIZATION_SCALAR_SQL}) AS specialization
            FROM users u
            {where_sql}
            ORDER BY {order_sql}
            LIMIT %s OFFSET %s
        """
        query_params = tuple(params) + (limit, offset)
        users = db.execute_query(query_sql, query_params, fetch=True) or []

        # Enrich with normalized status, availability & permissions
        for u in users:
            u['id'] = u['user_id']
            u['is_active'] = normalize_is_active(u.get('is_active'))
            u['availability'] = normalize_availability(u.get('availability'), role=u.get('role'))
            u['permissions'] = ROLES.get(u['role'], [])

        return {
            'users': users,
            'total': total,
            'page': page,
            'limit': limit,
            'pages': pages
        }

    @staticmethod
    def update(user_id, **kwargs):
        """Update user fields."""
        allowed = ['full_name', 'email', 'role', 'department', 'is_active', 'role_id', 'contact_number']
        fields = {k: v for k, v in kwargs.items() if k in allowed}
        if not fields:
            return
        set_clause = ', '.join(f"{k} = %s" for k in fields)
        values = list(fields.values()) + [user_id]
        db.execute_query(f"UPDATE users SET {set_clause} WHERE user_id = %s", values)

    @staticmethod
    def set_status(user_id, is_active: bool):
        """Update user account enabled/disabled status and sync role table is_active."""
        active_int = 1 if is_active else 0
        with db.transaction() as cursor:
            cursor.execute(
                "UPDATE users SET is_active = %s WHERE user_id = %s",
                (active_int, user_id)
            )
            cursor.execute(
                "UPDATE doctors SET is_active = %s WHERE user_id = %s",
                (active_int, user_id)
            )
            cursor.execute(
                "UPDATE nurses SET is_active = %s WHERE user_id = %s",
                (active_int, user_id)
            )
            cursor.execute(
                "UPDATE admins SET is_active = %s WHERE user_id = %s",
                (active_int, user_id)
            )

    @staticmethod
    def update_password(user_id, new_password):
        """Update user's password and sync role tables."""
        p_hash = hash_pw(new_password)
        db.execute_query("UPDATE users SET password_hash = %s WHERE user_id = %s", (p_hash, user_id))
        db.execute_query("UPDATE doctors SET password_hash = %s WHERE user_id = %s", (p_hash, user_id))
        db.execute_query("UPDATE nurses SET password_hash = %s WHERE user_id = %s", (p_hash, user_id))
        db.execute_query("UPDATE admins SET password_hash = %s WHERE user_id = %s", (p_hash, user_id))

    @staticmethod
    def record_admin_login(user_id):
        """Update last_login_at in admins table on successful admin authentication."""
        try:
            db.execute_query(
                "UPDATE admins SET last_login_at = CURRENT_TIMESTAMP WHERE user_id = %s",
                (user_id,)
            )
        except Exception:
            pass

    @staticmethod
    def delete(user_id):
        """Soft-delete a user (deactivate)."""
        User.set_status(user_id, False)

    @staticmethod
    def search(query):
        """Search users by username, full name, email, or department."""
        search_term = f"%{query.strip()}%"
        users = db.execute_query(
            f"""SELECT u.user_id, u.username, u.full_name, u.email, u.role, u.department,
                       u.contact_number, u.is_active, u.role_id, u.created_at, u.updated_at,
                       ({_AVAILABILITY_SCALAR_SQL}) AS availability
               FROM users u
               WHERE (u.username LIKE %s OR u.full_name LIKE %s OR u.email LIKE %s OR u.department LIKE %s)
               ORDER BY u.is_active DESC, u.full_name ASC""",
            (search_term, search_term, search_term, search_term), fetch=True
        ) or []
        for u in users:
            u['id'] = u['user_id']
            u['is_active'] = normalize_is_active(u.get('is_active'))
            u['availability'] = normalize_availability(u.get('availability'), role=u.get('role'))
            u['permissions'] = ROLES.get(u['role'], [])
        return users
