"""
models/audit_log_model.py — Model for audit trail and compliance activity logging.
"""

import json
from database.db import db


class AuditLog:
    """Model for recording system actions and compliance audit trails."""

    @staticmethod
    def log(action, user_id=None, entity_type=None, entity_id=None,
            old_value=None, new_value=None, ip_address=None, description=None):
        """Create an audit log entry."""
        val_old = json.dumps(old_value, default=str) if (old_value and not isinstance(old_value, str)) else old_value
        val_new = json.dumps(new_value, default=str) if (new_value and not isinstance(new_value, str)) else new_value
        
        try:
            return db.execute_query(
                """INSERT INTO audit_logs (user_id, action, entity_type, entity_id,
                   old_value, new_value, ip_address, description)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                (user_id, action, entity_type, entity_id, val_old, val_new, ip_address, description)
            )
        except Exception:
            # Fallback to audit_log table if alias used
            return db.execute_query(
                """INSERT INTO audit_log (user_id, action, entity_type, entity_id,
                   old_value, new_value, ip_address, description)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                (user_id, action, entity_type, entity_id, val_old, val_new, ip_address, description)
            )

    @staticmethod
    def get_recent(limit=100):
        """Get recent audit log entries."""
        try:
            return db.execute_query(
                """SELECT al.*, u.full_name as user_name
                   FROM audit_logs al
                   LEFT JOIN users u ON al.user_id = u.user_id
                   ORDER BY al.created_at DESC LIMIT %s""",
                (limit,), fetch=True
            )
        except Exception:
            return db.execute_query(
                """SELECT al.*, u.full_name as user_name
                   FROM audit_log al
                   LEFT JOIN users u ON al.user_id = u.user_id
                   ORDER BY al.created_at DESC LIMIT %s""",
                (limit,), fetch=True
            )

    @staticmethod
    def get_by_user(user_id, limit=50):
        """Get audit logs for a specific user."""
        try:
            return db.execute_query(
                "SELECT * FROM audit_logs WHERE user_id = %s ORDER BY created_at DESC LIMIT %s",
                (user_id, limit), fetch=True
            )
        except Exception:
            return db.execute_query(
                "SELECT * FROM audit_log WHERE user_id = %s ORDER BY created_at DESC LIMIT %s",
                (user_id, limit), fetch=True
            )

    @staticmethod
    def get_by_entity(entity_type, entity_id):
        """Get audit logs for a specific entity."""
        try:
            return db.execute_query(
                """SELECT * FROM audit_logs
                   WHERE entity_type = %s AND entity_id = %s
                   ORDER BY created_at DESC""",
                (entity_type, entity_id), fetch=True
            )
        except Exception:
            return db.execute_query(
                """SELECT * FROM audit_log
                   WHERE entity_type = %s AND entity_id = %s
                   ORDER BY created_at DESC""",
                (entity_type, entity_id), fetch=True
            )

    _DENIED_SQL = (
        "(al.action LIKE 'UNAUTHORIZED\\_%%' "
        "OR UPPER(al.action) LIKE '%%FAILED%%' "
        "OR UPPER(al.action) LIKE '%%REJECTED%%' "
        "OR al.action IN ('qr_scan_rejected', 'qr_validation_failed', 'qr_validation_revoked', "
        "'MEDICATION_DUPLICATE_MAR_ATTEMPT', 'TRANSFER_APPROVAL_REJECTED_STALE', 'DECISION_APPROVAL_REJECTED_STALE'))"
    )

    @staticmethod
    def _build_search_where(query=None, action=None, category=None, role=None,
                            date_from=None, date_to=None, status_filter=None, ip_address=None):
        """Build parameterized WHERE clause shared between search() and count_filtered()."""
        where_clauses = []
        params = []

        if action and action != 'all':
            where_clauses.append("al.action = %s")
            params.append(action)

        attendant_cond = "(LOWER(u.role) = 'attendant' OR al.action LIKE 'ATTENDANT\\_%%' OR al.action IN ('ASSISTANCE_REQUEST_CREATED', 'ASSISTANCE_REQUEST_CANCELLED'))"
        if role and role.lower() != 'all':
            r_low = role.strip().lower()
            if r_low == 'attendant':
                where_clauses.append(attendant_cond)
            elif r_low == 'system':
                where_clauses.append("(al.user_id IS NULL AND NOT (al.action LIKE 'ATTENDANT\\_%%' OR al.action IN ('ASSISTANCE_REQUEST_CREATED', 'ASSISTANCE_REQUEST_CANCELLED')))")
            else:
                where_clauses.append("LOWER(u.role) = %s")
                params.append(r_low)

        if category and category.lower() != 'all':
            c_low = category.strip().lower()
            if c_low == 'auth':
                where_clauses.append("(al.action IN ('login', 'api_login', 'api_logout', 'ATTENDANT_LOGOUT', 'ATTENDANT_MANUAL_LOGIN_GRANTED', 'change_password') OR al.action LIKE 'password_reset\\_%%')")
            elif c_low == 'user_mgmt':
                where_clauses.append("(al.action LIKE 'admin\\_%%' OR al.action IN ('view_staff_directory', 'update_profile', 'DOCTOR_AVAILABILITY_CHANGED', 'NURSE_AVAILABILITY_CHANGED'))")
            elif c_low in ('patient', 'access'):
                where_clauses.append("(al.entity_type IN ('patient', 'Patient') OR al.action LIKE '%%PATIENT%%' OR al.action LIKE '%%ATTENDANT%%' OR al.action LIKE '%%QR%%' OR al.action LIKE '%%VIEW%%' OR al.action LIKE '%%ACCESS%%')")
            elif c_low in ('clinical', 'vitals'):
                where_clauses.append("(al.action IN ('submit_vitals', 'record_vitals', 'RECORD_FLUID_IO', 'SIMULATOR_SCENARIO_TRANSITION') OR al.action LIKE 'NURSING_NOTE\\_%%' OR al.action LIKE '%%VITAL%%' OR al.action LIKE '%%EWS%%')")
            elif c_low == 'medication':
                where_clauses.append("(al.action LIKE '%%MEDICATION%%' OR al.action LIKE 'MAR\\_%%')")
            elif c_low == 'mar':
                where_clauses.append("(al.action LIKE 'MAR\\_%%' OR al.action IN ('ADMINISTER_MEDICATION', 'MEDICATION_DUPLICATE_MAR_ATTEMPT'))")
            elif c_low == 'transfer':
                where_clauses.append("(al.action LIKE '%%TRANSFER%%' OR al.action LIKE '%%DECISION%%' OR al.action LIKE '%%RECOMMENDATION%%' OR al.action IN ('allocate_bed', 'release_bed', 'bulk_assign_doctor'))")
            elif c_low == 'alerts':
                where_clauses.append("(al.action LIKE '%%ALERT%%' OR al.action LIKE 'ASSISTANCE_REQUEST\\_%%' OR al.action = 'ACKNOWLEDGE_ALL_NON_URGENT')")
            elif c_low == 'reports':
                where_clauses.append("(al.action LIKE '%%REPORT%%')")
            elif c_low == 'config':
                where_clauses.append("(al.action LIKE 'backup\\_%%' OR al.action LIKE '%%THRESHOLD%%' OR al.action LIKE '%%SETTINGS%%' OR al.action LIKE '%%TOKEN%%' OR al.action IN ('create_bed', 'set_bed_maintenance', 'create_ward', 'update_ward'))")
            elif c_low == 'security':
                where_clauses.append(AuditLog._DENIED_SQL)
            elif c_low == 'assistance':
                where_clauses.append("(al.action LIKE '%%ASSISTANCE%%')")

        if status_filter and status_filter.lower() != 'all':
            st = status_filter.strip().lower()
            if st in ('denied', 'failed', 'rejected'):
                where_clauses.append(AuditLog._DENIED_SQL)
            elif st in ('success', 'ok', 'permitted'):
                where_clauses.append(f"NOT {AuditLog._DENIED_SQL}")

        if date_from:
            where_clauses.append("DATE(al.created_at) >= %s")
            params.append(date_from)

        if date_to:
            where_clauses.append("DATE(al.created_at) <= %s")
            params.append(date_to)

        if ip_address and ip_address.strip():
            where_clauses.append("al.ip_address LIKE %s")
            params.append(f"%{ip_address.strip()}%")

        if query and query.strip():
            q = f"%{query.strip()}%"
            where_clauses.append("(al.action LIKE %s OR al.description LIKE %s OR u.full_name LIKE %s OR u.username LIKE %s OR CAST(al.entity_id AS CHAR) LIKE %s OR al.entity_type LIKE %s OR al.ip_address LIKE %s OR al.new_value LIKE %s)")
            params.extend([q, q, q, q, q, q, q, q])

        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
        return where_sql, params

    @staticmethod
    def count_filtered(query=None, action=None, category=None, role=None,
                       date_from=None, date_to=None, status_filter=None, ip_address=None):
        """Count total audit log rows matching the given filters."""
        where_sql, params = AuditLog._build_search_where(
            query=query, action=action, category=category, role=role,
            date_from=date_from, date_to=date_to, status_filter=status_filter, ip_address=ip_address
        )
        sql = f"""
            SELECT COUNT(*) as total
            FROM audit_logs al
            LEFT JOIN users u ON al.user_id = u.user_id
            {where_sql}
        """
        try:
            res = db.execute_query(sql, tuple(params), fetch=True)
            return int((res or [{}])[0].get('total') or 0)
        except Exception:
            sql_fb = sql.replace('FROM audit_logs al', 'FROM audit_log al')
            res = db.execute_query(sql_fb, tuple(params), fetch=True)
            return int((res or [{}])[0].get('total') or 0)

    @staticmethod
    def get_summary_metrics():
        """Compute database-wide read-only audit summary metrics from audit_logs."""
        sql = f"""
            SELECT
                COUNT(*) AS total_events,
                SUM(CASE WHEN al.action IN ('login', 'api_login', 'ATTENDANT_MANUAL_LOGIN_GRANTED') THEN 1 ELSE 0 END) AS login_events,
                SUM(CASE WHEN (LOWER(al.action) LIKE '%%failed_login%%' OR LOWER(al.action) LIKE '%%login_failed%%') THEN 1 ELSE 0 END) AS failed_login_events,
                SUM(CASE WHEN {AuditLog._DENIED_SQL} THEN 1 ELSE 0 END) AS security_events,
                SUM(CASE WHEN LOWER(u.role) = 'admin' THEN 1 ELSE 0 END) AS admin_actions,
                SUM(CASE WHEN (al.entity_type IN ('patient', 'Patient') OR al.action LIKE '%%PATIENT%%' OR al.action LIKE '%%VITAL%%' OR al.action LIKE '%%TRANSFER%%' OR al.action LIKE '%%MEDICATION%%' OR al.action LIKE 'MAR\\_%%' OR al.action LIKE 'NURSING_NOTE\\_%%') THEN 1 ELSE 0 END) AS patient_events
            FROM audit_logs al
            LEFT JOIN users u ON al.user_id = u.user_id
        """
        try:
            res = db.execute_query(sql, fetch=True) or [{}]
        except Exception:
            res = db.execute_query(sql.replace('FROM audit_logs al', 'FROM audit_log al'), fetch=True) or [{}]
        row = res[0] if res else {}
        return {
            'total_events': int(row.get('total_events') or 0),
            'login_events': int(row.get('login_events') or 0),
            'failed_login_events': int(row.get('failed_login_events') or 0),
            'security_events': int(row.get('security_events') or 0),
            'admin_actions': int(row.get('admin_actions') or 0),
            'patient_events': int(row.get('patient_events') or 0),
        }

    @staticmethod
    def search(query=None, action=None, category=None, role=None, limit=100, offset=0,
               date_from=None, date_to=None, status_filter=None, ip_address=None):
        """Search and filter audit logs safely with parameterized query."""
        where_sql, params = AuditLog._build_search_where(
            query=query, action=action, category=category, role=role,
            date_from=date_from, date_to=date_to, status_filter=status_filter, ip_address=ip_address
        )

        sql = f"""
            SELECT al.*, u.full_name as user_name, u.role as user_role, u.username
            FROM audit_logs al
            LEFT JOIN users u ON al.user_id = u.user_id
            {where_sql}
            ORDER BY al.created_at DESC, al.log_id DESC
            LIMIT %s OFFSET %s
        """
        params.extend([limit, offset])
        try:
            rows = db.execute_query(sql, tuple(params), fetch=True) or []
        except Exception:
            sql_fallback = f"""
                SELECT al.*, u.full_name as user_name, u.role as user_role, u.username
                FROM audit_log al
                LEFT JOIN users u ON al.user_id = u.user_id
                {where_sql}
                ORDER BY al.created_at DESC
                LIMIT %s OFFSET %s
            """
            rows = db.execute_query(sql_fallback, tuple(params), fetch=True) or []

        for r in rows:
            act = str(r.get('action') or '')
            if not r.get('user_role') and (act.startswith('ATTENDANT_') or act in ('ASSISTANCE_REQUEST_CREATED', 'ASSISTANCE_REQUEST_CANCELLED')):
                r['user_role'] = 'attendant'
            if not r.get('user_name') and str(r.get('user_role') or '').lower() == 'attendant':
                att_name = None
                nv = r.get('new_value')
                if nv:
                    try:
                        parsed = json.loads(nv) if isinstance(nv, str) else nv
                        if isinstance(parsed, dict):
                            att_name = parsed.get('attendant_name')
                    except Exception:
                        pass
                r['user_name'] = att_name or 'Attendant'
        return rows

