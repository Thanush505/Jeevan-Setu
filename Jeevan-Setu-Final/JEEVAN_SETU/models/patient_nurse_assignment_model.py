"""
models/patient_nurse_assignment_model.py — Many-to-many patient-to-nurse assignment model.
"""

from database.db import db
from models.audit_log_model import AuditLog
from models.notification_model import Notification


class PatientNurseAssignment:
    """Database-backed many-to-many patient nurse assignment management."""

    @staticmethod
    def _validate_nurse_ids(nurse_ids):
        """Validate that all nurse_ids belong to active, eligible nurse accounts."""
        cleaned = []
        seen = set()
        for raw_id in (nurse_ids or []):
            try:
                nid = int(raw_id)
            except (TypeError, ValueError):
                return None, f"Invalid nurse ID: {raw_id}"
            if nid > 0 and nid not in seen:
                seen.add(nid)
                cleaned.append(nid)

        if not cleaned:
            return [], None

        placeholders = ", ".join(["%s"] * len(cleaned))
        rows = db.execute_query(
            f"""SELECT u.user_id, u.username, u.full_name, u.email, u.role, u.is_active AS user_active,
                       n.nurse_id AS nurse_record_id, n.ward_assignment, n.shift, n.availability,
                       n.is_active AS nurse_active
                FROM users u
                LEFT JOIN nurses n ON (n.user_id = u.user_id OR (n.user_id IS NULL AND n.username = u.username))
                WHERE u.user_id IN ({placeholders})""",
            tuple(cleaned),
            fetch=True,
        ) or []
        by_id = {int(r['user_id']): r for r in rows}

        for nid in cleaned:
            rec = by_id.get(nid)
            if not rec:
                return None, f"Nurse user #{nid} does not exist."
            if str(rec.get('role') or '').lower() != 'nurse':
                return None, f"User #{nid} ({rec.get('full_name') or rec.get('username')}) is not a nurse."
            if not rec.get('user_active', 1):
                return None, f"Nurse {rec.get('full_name') or nid} account is inactive and cannot be assigned."
            if rec.get('nurse_record_id') is not None:
                if not rec.get('nurse_active', 1) or str(rec.get('availability') or 'active').lower() != 'active':
                    return None, f"Nurse {rec.get('full_name') or nid} is currently inactive/unavailable."

        return cleaned, None

    @staticmethod
    def get_assigned_nurses(patient_id, include_inactive=False):
        """Return all nurses assigned to a patient with profile details and active medication count."""
        status_clause = "" if include_inactive else "AND pna.assignment_status = 'active'"
        rows = db.execute_query(
            f"""SELECT pna.assignment_id, pna.patient_id, pna.nurse_id, pna.assigned_by_admin_id,
                       pna.assigned_at, pna.assignment_status, pna.shift_coverage,
                       pna.unassigned_at, pna.unassigned_by, pna.assignment_notes,
                       u.user_id, u.username, u.full_name, u.email, u.contact_number,
                       n.nurse_id AS nurse_record_id, n.ward_assignment, n.shift, n.availability,
                       n.license_number, n.qualification,
                       adm.full_name AS assigned_by_name,
                       (SELECT COUNT(*)
                        FROM medication_nurse_assignments mna
                        JOIN medication_orders mo ON mna.order_id = mo.order_id
                        WHERE mna.nurse_id = pna.nurse_id
                          AND mna.assignment_status = 'active'
                          AND mo.patient_id = pna.patient_id
                          AND mo.status IN ('pending', 'active', 'paused')) AS active_med_count
                FROM patient_nurse_assignments pna
                JOIN users u ON pna.nurse_id = u.user_id
                LEFT JOIN nurses n ON (n.user_id = u.user_id OR (n.user_id IS NULL AND n.username = u.username))
                LEFT JOIN users adm ON pna.assigned_by_admin_id = adm.user_id
                WHERE pna.patient_id = %s {status_clause}
                ORDER BY pna.assignment_status ASC, pna.assigned_at ASC, u.full_name ASC""",
            (patient_id,),
            fetch=True,
        ) or []

        if not rows and not include_inactive:
            # Legacy fallback if patients.assigned_nurse was set directly without migration row
            leg = db.execute_query(
                """SELECT p.patient_id, p.assigned_nurse AS nurse_id, u.user_id, u.username, u.full_name,
                          u.email, u.contact_number, n.nurse_id AS nurse_record_id,
                          n.ward_assignment, n.shift, n.availability
                   FROM patients p
                   JOIN users u ON p.assigned_nurse = u.user_id
                   LEFT JOIN nurses n ON (n.user_id = u.user_id OR (n.user_id IS NULL AND n.username = u.username))
                   WHERE p.patient_id = %s AND p.assigned_nurse IS NOT NULL""",
                (patient_id,),
                fetch=True,
            ) or []
            for r in leg:
                r['assignment_status'] = 'active'
                r['active_med_count'] = 0
            return leg

        return rows

    @staticmethod
    def get_assigned_nurses_map(patient_ids):
        """Bulk fetch active assigned nurses for a list of patient_ids."""
        pids = []
        for pid in (patient_ids or []):
            try:
                pids.append(int(pid))
            except (TypeError, ValueError):
                continue
        if not pids:
            return {}
        placeholders = ", ".join(["%s"] * len(pids))
        rows = db.execute_query(
            f"""SELECT pna.assignment_id, pna.patient_id, pna.nurse_id, pna.assigned_at,
                       pna.shift_coverage, u.user_id, u.username, u.full_name, u.email,
                       n.nurse_id AS nurse_record_id, n.ward_assignment, n.shift, n.availability
                FROM patient_nurse_assignments pna
                JOIN users u ON pna.nurse_id = u.user_id
                LEFT JOIN nurses n ON (n.user_id = u.user_id OR (n.user_id IS NULL AND n.username = u.username))
                WHERE pna.patient_id IN ({placeholders}) AND pna.assignment_status = 'active'
                ORDER BY pna.assigned_at ASC, u.full_name ASC""",
            tuple(pids),
            fetch=True,
        ) or []
        result = {pid: [] for pid in pids}
        for r in rows:
            result.setdefault(int(r['patient_id']), []).append(r)
        return result

    @staticmethod
    def is_nurse_assigned(patient_id, nurse_user_id):
        """Check whether a nurse is actively assigned to a patient."""
        if patient_id is None or nurse_user_id is None:
            return False
        try:
            pid = int(patient_id)
            nid = int(nurse_user_id)
        except (TypeError, ValueError):
            return False
        rows = db.execute_query(
            """SELECT assignment_id FROM patient_nurse_assignments
               WHERE patient_id = %s AND nurse_id = %s AND assignment_status = 'active'
               LIMIT 1""",
            (pid, nid),
            fetch=True,
        ) or []
        if rows and rows[0].get('assignment_id') is not None:
            return True
        leg = db.execute_query(
            "SELECT assigned_nurse FROM patients WHERE patient_id = %s AND assigned_nurse = %s LIMIT 1",
            (pid, nid),
            fetch=True,
        ) or []
        return bool(leg and leg[0].get('assigned_nurse') == nid)

    @staticmethod
    def get_assigned_patient_ids(nurse_user_id):
        """Return set of patient IDs actively assigned to a nurse."""
        if nurse_user_id is None:
            return set()
        nid = int(nurse_user_id)
        rows = db.execute_query(
            """SELECT patient_id FROM patient_nurse_assignments
               WHERE nurse_id = %s AND assignment_status = 'active'
               UNION
               SELECT patient_id FROM patients WHERE assigned_nurse = %s""",
            (nid, nid),
            fetch=True,
        ) or []
        return {int(r['patient_id']) for r in rows}

    @staticmethod
    def get_active_medication_count(patient_id, nurse_id):
        """Return count of active/pending/paused medication orders assigned to this nurse for this patient."""
        rows = db.execute_query(
            """SELECT COUNT(*) AS cnt
               FROM medication_nurse_assignments mna
               JOIN medication_orders mo ON mna.order_id = mo.order_id
               WHERE mna.nurse_id = %s
                 AND mna.assignment_status = 'active'
                 AND mo.patient_id = %s
                 AND mo.status IN ('pending', 'active', 'paused')""",
            (int(nurse_id), int(patient_id)),
            fetch=True,
        ) or []
        return int(rows[0]['cnt']) if rows else 0

    @staticmethod
    def _sync_legacy_primary_nurse(cursor, patient_id):
        """Keep patients.assigned_nurse synced to first active nurse in patient_nurse_assignments."""
        cursor.execute(
            """SELECT nurse_id FROM patient_nurse_assignments
               WHERE patient_id = %s AND assignment_status = 'active'
               ORDER BY assigned_at ASC, assignment_id ASC LIMIT 1""",
            (patient_id,),
        )
        row = cursor.fetchone()
        primary_nid = row['nurse_id'] if isinstance(row, dict) else (row[0] if row else None)
        cursor.execute(
            "UPDATE patients SET assigned_nurse = %s WHERE patient_id = %s",
            (primary_nid, patient_id),
        )

    @staticmethod
    def assign_nurses(patient_id, nurse_ids, admin_user_id=None, replace=False, shift_coverage=None, notes=None):
        """
        Assign one or more active nurses to a patient inside a transaction.
        If replace=False, adds new nurses while preserving existing active assignments.
        If replace=True, sets active assignments strictly to nurse_ids.
        """
        p_rows = db.execute_query(
            "SELECT patient_id, name, patient_code, ward_type, bed_number FROM patients WHERE patient_id = %s LIMIT 1",
            (int(patient_id),),
            fetch=True,
        )
        if not p_rows:
            return None, "Patient not found."
        patient = p_rows[0]

        cleaned_ids, err = PatientNurseAssignment._validate_nurse_ids(nurse_ids)
        if err:
            return None, err

        added_ids = []
        removed_ids = []
        with db.transaction() as cursor:
            cursor.execute(
                """SELECT nurse_id FROM patient_nurse_assignments
                   WHERE patient_id = %s AND assignment_status = 'active'""",
                (int(patient_id),),
            )
            existing_rows = cursor.fetchall() or []
            existing_ids = {
                int(r['nurse_id'] if isinstance(r, dict) else r[0]) for r in existing_rows
            }

            if replace:
                to_remove = [nid for nid in existing_ids if nid not in set(cleaned_ids)]
                for nid in to_remove:
                    cursor.execute(
                        """UPDATE patient_nurse_assignments
                           SET assignment_status = 'inactive', unassigned_at = NOW(), unassigned_by = %s
                           WHERE patient_id = %s AND nurse_id = %s AND assignment_status = 'active'""",
                        (admin_user_id, int(patient_id), nid),
                    )
                    cursor.execute(
                        """UPDATE medication_nurse_assignments mna
                           JOIN medication_orders mo ON mna.order_id = mo.order_id
                           SET mna.assignment_status = 'inactive', mna.unassigned_at = NOW(), mna.unassigned_by = %s
                           WHERE mo.patient_id = %s AND mna.nurse_id = %s AND mna.assignment_status = 'active'""",
                        (admin_user_id, int(patient_id), nid),
                    )
                    cursor.execute(
                        """UPDATE medication_orders mo
                           SET mo.assigned_nurse_id = (
                               SELECT mna2.nurse_id FROM medication_nurse_assignments mna2
                               WHERE mna2.order_id = mo.order_id AND mna2.assignment_status = 'active'
                               ORDER BY mna2.assigned_at ASC, mna2.assignment_id ASC LIMIT 1
                           )
                           WHERE mo.patient_id = %s AND mo.assigned_nurse_id = %s""",
                        (int(patient_id), nid),
                    )
                    removed_ids.append(nid)

            for nid in cleaned_ids:
                if nid in existing_ids:
                    continue
                cursor.execute(
                    """INSERT INTO patient_nurse_assignments
                       (patient_id, nurse_id, assigned_by_admin_id, assignment_status, shift_coverage, assignment_notes)
                       VALUES (%s, %s, %s, 'active', %s, %s)""",
                    (int(patient_id), nid, admin_user_id, shift_coverage, notes),
                )
                added_ids.append(nid)

            PatientNurseAssignment._sync_legacy_primary_nurse(cursor, int(patient_id))

        for nid in added_ids:
            try:
                Notification.create(
                    user_id=nid,
                    title='New Patient Care Assignment',
                    message=(
                        f"You have been assigned to patient {patient['name']} "
                        f"({patient.get('patient_code') or ''}, {patient.get('ward_type')} {patient.get('bed_number') or ''})."
                    ),
                    notif_type='system',
                    patient_id=int(patient_id),
                    severity='INFO',
                )
            except Exception:
                pass
            AuditLog.log(
                action='ASSIGN_PATIENT_NURSE',
                user_id=admin_user_id,
                entity_type='patient_nurse_assignment',
                entity_id=int(patient_id),
                description=f"Assigned nurse #{nid} to patient #{patient_id} ({patient['name']})",
            )

        for nid in removed_ids:
            try:
                Notification.create(
                    user_id=nid,
                    title='Patient Care Assignment Removed',
                    message=f"You have been unassigned from patient {patient['name']}.",
                    notif_type='system',
                    patient_id=int(patient_id),
                    severity='INFO',
                )
            except Exception:
                pass
            AuditLog.log(
                action='UNASSIGN_PATIENT_NURSE',
                user_id=admin_user_id,
                entity_type='patient_nurse_assignment',
                entity_id=int(patient_id),
                description=f"Unassigned nurse #{nid} from patient #{patient_id} ({patient['name']})",
            )

        return PatientNurseAssignment.get_assigned_nurses(int(patient_id)), None

    @staticmethod
    def remove_nurse(patient_id, nurse_id, admin_user_id=None, deactivate_med_assignments=True):
        """Remove a specific nurse from a patient while preserving assignment history."""
        pid = int(patient_id)
        nid = int(nurse_id)
        p_rows = db.execute_query(
            "SELECT patient_id, name FROM patients WHERE patient_id = %s LIMIT 1",
            (pid,),
            fetch=True,
        )
        if not p_rows:
            return None, "Patient not found."
        patient = p_rows[0]

        with db.transaction() as cursor:
            cursor.execute(
                """UPDATE patient_nurse_assignments
                   SET assignment_status = 'inactive', unassigned_at = NOW(), unassigned_by = %s
                   WHERE patient_id = %s AND nurse_id = %s AND assignment_status = 'active'""",
                (admin_user_id, pid, nid),
            )
            if deactivate_med_assignments:
                cursor.execute(
                    """UPDATE medication_nurse_assignments mna
                       JOIN medication_orders mo ON mna.order_id = mo.order_id
                       SET mna.assignment_status = 'inactive', mna.unassigned_at = NOW(), mna.unassigned_by = %s
                       WHERE mo.patient_id = %s AND mna.nurse_id = %s AND mna.assignment_status = 'active'""",
                    (admin_user_id, pid, nid),
                )
                cursor.execute(
                    """UPDATE medication_orders mo
                       SET mo.assigned_nurse_id = (
                           SELECT mna2.nurse_id FROM medication_nurse_assignments mna2
                           WHERE mna2.order_id = mo.order_id AND mna2.assignment_status = 'active'
                           ORDER BY mna2.assigned_at ASC, mna2.assignment_id ASC LIMIT 1
                       )
                       WHERE mo.patient_id = %s AND mo.assigned_nurse_id = %s""",
                    (pid, nid),
                )
            PatientNurseAssignment._sync_legacy_primary_nurse(cursor, pid)

        try:
            Notification.create(
                user_id=nid,
                title='Patient Care Assignment Removed',
                message=f"Your assignment to patient {patient['name']} has been removed.",
                notif_type='system',
                patient_id=pid,
                severity='INFO',
            )
        except Exception:
            pass
        AuditLog.log(
            action='UNASSIGN_PATIENT_NURSE',
            user_id=admin_user_id,
            entity_type='patient_nurse_assignment',
            entity_id=pid,
            description=f"Removed nurse #{nid} from patient #{pid} ({patient['name']})",
        )
        return PatientNurseAssignment.get_assigned_nurses(pid), None

