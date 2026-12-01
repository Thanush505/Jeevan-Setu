"""
models/medication_model.py — Data access layer for medication_orders and medication_administrations (MAR).
"""

from database.db import db


class MedicationOrderModel:
    """Parameterized SQL operations for medication_orders."""

    ORDER_SELECT_SQL = """
        SELECT mo.*,
               p.name AS patient_name,
               p.patient_code,
               p.ward_type,
               p.bed_number,
               p.status AS patient_status,
               p.assigned_doctor AS patient_assigned_doctor,
               p.assigned_nurse AS patient_assigned_nurse,
               doc.full_name AS prescriber_name,
               nur.full_name AS assigned_nurse_name,
               disc.full_name AS discontinued_by_name
        FROM medication_orders mo
        JOIN patients p ON mo.patient_id = p.patient_id
        LEFT JOIN users doc ON mo.prescribed_by = doc.user_id
        LEFT JOIN users nur ON mo.assigned_nurse_id = nur.user_id
        LEFT JOIN users disc ON mo.discontinued_by = disc.user_id
    """

    @staticmethod
    def _enrich_orders(orders):
        """Attach assigned_nurses list and assigned_nurse_names to medication order dicts."""
        if not orders:
            return orders
        oids = [int(o['order_id']) for o in orders if o.get('order_id') is not None]
        nurses_map = MedicationOrderModel.get_assigned_nurses_map(oids)
        for o in orders:
            oid = int(o['order_id'])
            n_list = nurses_map.get(oid, [])
            if not n_list and o.get('assigned_nurse_id') and o.get('assigned_nurse_name'):
                n_list = [{
                    'nurse_id': o['assigned_nurse_id'],
                    'user_id': o['assigned_nurse_id'],
                    'full_name': o['assigned_nurse_name'],
                }]
            o['assigned_nurses'] = n_list
            o['assigned_nurse_ids'] = [int(n['nurse_id']) for n in n_list if n.get('nurse_id') is not None]
            o['assigned_nurse_names'] = ", ".join(
                n['full_name'] for n in n_list if n.get('full_name')
            ) or o.get('assigned_nurse_name') or 'All Patient Nurses'
        return orders

    @staticmethod
    def get_assigned_nurses(order_id, include_inactive=False):
        """Return nurses assigned to a specific medication order."""
        status_clause = "" if include_inactive else "AND mna.assignment_status = 'active'"
        return db.execute_query(
            f"""SELECT mna.assignment_id, mna.order_id, mna.nurse_id, mna.assigned_by_doctor_id,
                       mna.assigned_at, mna.assignment_status, mna.unassigned_at, mna.unassigned_by, mna.notes,
                       u.user_id, u.username, u.full_name, u.email,
                       n.nurse_id AS nurse_record_id, n.ward_assignment, n.shift, n.availability
                FROM medication_nurse_assignments mna
                JOIN users u ON mna.nurse_id = u.user_id
                LEFT JOIN nurses n ON (n.user_id = u.user_id OR (n.user_id IS NULL AND n.username = u.username))
                WHERE mna.order_id = %s {status_clause}
                ORDER BY mna.assignment_status ASC, mna.assigned_at ASC, u.full_name ASC""",
            (int(order_id),),
            fetch=True,
        ) or []

    @staticmethod
    def get_assigned_nurses_map(order_ids):
        """Bulk fetch active nurses assigned to a list of medication order IDs."""
        oids = [int(oid) for oid in (order_ids or []) if oid is not None]
        if not oids:
            return {}
        placeholders = ", ".join(["%s"] * len(oids))
        rows = db.execute_query(
            f"""SELECT mna.assignment_id, mna.order_id, mna.nurse_id, mna.assigned_at,
                       u.user_id, u.username, u.full_name, u.email,
                       n.nurse_id AS nurse_record_id, n.ward_assignment, n.shift, n.availability
                FROM medication_nurse_assignments mna
                JOIN users u ON mna.nurse_id = u.user_id
                LEFT JOIN nurses n ON (n.user_id = u.user_id OR (n.user_id IS NULL AND n.username = u.username))
                WHERE mna.order_id IN ({placeholders}) AND mna.assignment_status = 'active'
                ORDER BY mna.assigned_at ASC, u.full_name ASC""",
            tuple(oids),
            fetch=True,
        ) or []
        out = {oid: [] for oid in oids}
        for r in rows:
            out.setdefault(int(r['order_id']), []).append(r)
        return out

    @staticmethod
    def has_specific_nurses(order_id):
        rows = db.execute_query(
            "SELECT 1 FROM medication_nurse_assignments WHERE order_id = %s AND assignment_status = 'active' LIMIT 1",
            (int(order_id),),
            fetch=True,
        )
        return bool(rows)

    @staticmethod
    def is_nurse_assigned_to_order(order_id, nurse_user_id):
        rows = db.execute_query(
            """SELECT 1 FROM medication_nurse_assignments
               WHERE order_id = %s AND nurse_id = %s AND assignment_status = 'active'
               LIMIT 1""",
            (int(order_id), int(nurse_user_id)),
            fetch=True,
        )
        return bool(rows)

    @staticmethod
    def set_order_nurses(order_id, nurse_ids, doctor_user_id=None, replace=True, notes=None):
        """Persist medication-specific nurse assignments in a transaction."""
        oid = int(order_id)
        cleaned = []
        seen = set()
        for nid in (nurse_ids or []):
            n_int = int(nid)
            if n_int not in seen:
                seen.add(n_int)
                cleaned.append(n_int)

        added_ids = []
        removed_ids = []
        with db.transaction() as cursor:
            cursor.execute(
                "SELECT nurse_id FROM medication_nurse_assignments WHERE order_id = %s AND assignment_status = 'active'",
                (oid,),
            )
            existing_rows = cursor.fetchall() or []
            existing_ids = {int(r['nurse_id'] if isinstance(r, dict) else r[0]) for r in existing_rows}

            if replace:
                for nid in existing_ids:
                    if nid not in seen:
                        cursor.execute(
                            """UPDATE medication_nurse_assignments
                               SET assignment_status = 'inactive', unassigned_at = NOW(), unassigned_by = %s
                               WHERE order_id = %s AND nurse_id = %s AND assignment_status = 'active'""",
                            (doctor_user_id, oid, nid),
                        )
                        removed_ids.append(nid)

            for nid in cleaned:
                if nid not in existing_ids:
                    cursor.execute(
                        """INSERT INTO medication_nurse_assignments
                           (order_id, nurse_id, assigned_by_doctor_id, assignment_status, notes)
                           VALUES (%s, %s, %s, 'active', %s)""",
                        (oid, nid, doctor_user_id, notes),
                    )
                    added_ids.append(nid)

            cursor.execute(
                """SELECT nurse_id FROM medication_nurse_assignments
                   WHERE order_id = %s AND assignment_status = 'active'
                   ORDER BY assigned_at ASC, assignment_id ASC LIMIT 1""",
                (oid,),
            )
            first_row = cursor.fetchone()
            primary_nid = first_row['nurse_id'] if isinstance(first_row, dict) else (first_row[0] if first_row else None)
            cursor.execute("UPDATE medication_orders SET assigned_nurse_id = %s WHERE order_id = %s", (primary_nid, oid))

        return MedicationOrderModel.get_assigned_nurses(oid), added_ids, removed_ids

    @staticmethod
    def remove_order_nurse(order_id, nurse_id, actor_user_id=None):
        oid = int(order_id)
        nid = int(nurse_id)
        with db.transaction() as cursor:
            cursor.execute(
                """UPDATE medication_nurse_assignments
                   SET assignment_status = 'inactive', unassigned_at = NOW(), unassigned_by = %s
                   WHERE order_id = %s AND nurse_id = %s AND assignment_status = 'active'""",
                (actor_user_id, oid, nid),
            )
            cursor.execute(
                """SELECT nurse_id FROM medication_nurse_assignments
                   WHERE order_id = %s AND assignment_status = 'active'
                   ORDER BY assigned_at ASC, assignment_id ASC LIMIT 1""",
                (oid,),
            )
            first_row = cursor.fetchone()
            primary_nid = first_row['nurse_id'] if isinstance(first_row, dict) else (first_row[0] if first_row else None)
            cursor.execute("UPDATE medication_orders SET assigned_nurse_id = %s WHERE order_id = %s", (primary_nid, oid))
        return MedicationOrderModel.get_assigned_nurses(oid)

    @staticmethod
    def create(
        patient_id,
        prescribed_by,
        assigned_nurse_id,
        medication_name,
        dose,
        route,
        frequency,
        start_datetime,
        end_datetime=None,
        instructions=None,
        status='active',
        generic_name=None,
        dosage_unit=None,
        administration_schedule=None,
        is_prn=0,
        prn_indication=None,
    ):
        """Insert a new medication order and return the created record."""
        order_id = db.execute_query(
            """INSERT INTO medication_orders
               (patient_id, prescribed_by, assigned_nurse_id, medication_name, generic_name,
                dose, dosage_unit, route, frequency, administration_schedule,
                start_datetime, end_datetime, is_prn, prn_indication, instructions, status)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                patient_id,
                prescribed_by,
                assigned_nurse_id,
                medication_name,
                generic_name,
                dose,
                dosage_unit,
                route,
                frequency,
                administration_schedule,
                start_datetime,
                end_datetime,
                1 if is_prn else 0,
                prn_indication,
                instructions,
                status,
            ),
        )
        return MedicationOrderModel.get_by_id(order_id)

    @staticmethod
    def get_by_id(order_id):
        """Retrieve a single medication order with patient and clinician names."""
        rows = db.execute_query(
            MedicationOrderModel.ORDER_SELECT_SQL + " WHERE mo.order_id = %s LIMIT 1",
            (order_id,),
            fetch=True,
        )
        if not rows:
            return None
        return MedicationOrderModel._enrich_orders(rows)[0]

    @staticmethod
    def get_by_patient(patient_id, status=None):
        """Retrieve medication orders for a specific patient."""
        sql = MedicationOrderModel.ORDER_SELECT_SQL + " WHERE mo.patient_id = %s"
        params = [patient_id]
        if status and status != 'all':
            sql += " AND mo.status = %s"
            params.append(status)
        sql += " ORDER BY mo.created_at DESC, mo.order_id DESC"
        rows = db.execute_query(sql, tuple(params), fetch=True) or []
        return MedicationOrderModel._enrich_orders(rows)

    @staticmethod
    def get_by_prescriber(prescribed_by, patient_id=None, status=None):
        """Retrieve medication orders scoped to patients assigned to or prescribed by a doctor."""
        sql = (
            MedicationOrderModel.ORDER_SELECT_SQL
            + " WHERE (mo.prescribed_by = %s OR p.assigned_doctor = %s)"
        )
        params = [prescribed_by, prescribed_by]
        if patient_id is not None:
            sql += " AND mo.patient_id = %s"
            params.append(patient_id)
        if status and status != 'all':
            sql += " AND mo.status = %s"
            params.append(status)
        sql += " ORDER BY mo.created_at DESC, mo.order_id DESC"
        rows = db.execute_query(sql, tuple(params), fetch=True) or []
        return MedicationOrderModel._enrich_orders(rows)

    @staticmethod
    def get_by_nurse(nurse_user_id, patient_id=None, status=None):
        """Retrieve medication orders assigned to the authenticated nurse (or unassigned patient-level orders for their patients)."""
        sql = (
            MedicationOrderModel.ORDER_SELECT_SQL
            + """ WHERE (
                    EXISTS (
                        SELECT 1 FROM medication_nurse_assignments mna
                        WHERE mna.order_id = mo.order_id AND mna.nurse_id = %s AND mna.assignment_status = 'active'
                    )
                    OR mo.assigned_nurse_id = %s
                    OR (
                        mo.assigned_nurse_id IS NULL
                        AND NOT EXISTS (
                            SELECT 1 FROM medication_nurse_assignments mna2
                            WHERE mna2.order_id = mo.order_id AND mna2.assignment_status = 'active'
                        )
                        AND (
                            p.assigned_nurse = %s
                            OR EXISTS (
                                SELECT 1 FROM patient_nurse_assignments pna
                                WHERE pna.patient_id = p.patient_id AND pna.nurse_id = %s AND pna.assignment_status = 'active'
                            )
                        )
                    )
                )"""
        )
        params = [nurse_user_id, nurse_user_id, nurse_user_id, nurse_user_id]
        if patient_id is not None:
            sql += " AND mo.patient_id = %s"
            params.append(patient_id)
        if status and status != 'all':
            sql += " AND mo.status = %s"
            params.append(status)
        sql += " ORDER BY FIELD(mo.status, 'active', 'paused', 'pending', 'completed', 'discontinued'), mo.start_datetime ASC"
        rows = db.execute_query(sql, tuple(params), fetch=True) or []
        return MedicationOrderModel._enrich_orders(rows)

    @staticmethod
    def get_active_orders(patient_id=None, nurse_user_id=None):
        """Retrieve active medication orders."""
        sql = MedicationOrderModel.ORDER_SELECT_SQL + " WHERE mo.status = 'active'"
        params = []
        if patient_id is not None:
            sql += " AND mo.patient_id = %s"
            params.append(patient_id)
        if nurse_user_id is not None:
            sql += """ AND (
                    EXISTS (
                        SELECT 1 FROM medication_nurse_assignments mna
                        WHERE mna.order_id = mo.order_id AND mna.nurse_id = %s AND mna.assignment_status = 'active'
                    )
                    OR mo.assigned_nurse_id = %s
                    OR (
                        mo.assigned_nurse_id IS NULL
                        AND NOT EXISTS (
                            SELECT 1 FROM medication_nurse_assignments mna2
                            WHERE mna2.order_id = mo.order_id AND mna2.assignment_status = 'active'
                        )
                        AND (
                            p.assigned_nurse = %s
                            OR EXISTS (
                                SELECT 1 FROM patient_nurse_assignments pna
                                WHERE pna.patient_id = p.patient_id AND pna.nurse_id = %s AND pna.assignment_status = 'active'
                            )
                        )
                    )
                )"""
            params.extend([nurse_user_id, nurse_user_id, nurse_user_id, nurse_user_id])
        sql += " ORDER BY mo.start_datetime ASC, mo.order_id DESC"
        rows = db.execute_query(sql, tuple(params), fetch=True) or []
        return MedicationOrderModel._enrich_orders(rows)

    @staticmethod
    def update_fields(order_id, updates):
        """Update permitted columns on a medication order."""
        allowed = {
            'generic_name',
            'dose',
            'dosage_unit',
            'route',
            'frequency',
            'administration_schedule',
            'start_datetime',
            'end_datetime',
            'is_prn',
            'prn_indication',
            'instructions',
            'assigned_nurse_id',
            'status',
        }
        filtered = {k: v for k, v in updates.items() if k in allowed}
        if not filtered:
            return MedicationOrderModel.get_by_id(order_id)

        set_clause = ", ".join(f"{col} = %s" for col in filtered.keys())
        params = list(filtered.values()) + [order_id]
        db.execute_query(
            f"UPDATE medication_orders SET {set_clause} WHERE order_id = %s",
            tuple(params),
        )
        return MedicationOrderModel.get_by_id(order_id)

    @staticmethod
    def discontinue(order_id, discontinued_by, discontinued_at, reason):
        """Mark a medication order as discontinued with prescriber audit fields."""
        db.execute_query(
            """UPDATE medication_orders
               SET status = 'discontinued',
                   discontinued_by = %s,
                   discontinued_at = %s,
                   discontinue_reason = %s
               WHERE order_id = %s""",
            (discontinued_by, discontinued_at, reason, order_id),
        )
        return MedicationOrderModel.get_by_id(order_id)


class MedicationAdministrationModel:
    """Parameterized SQL operations for medication_administrations (MAR)."""

    MAR_SELECT_SQL = """
        SELECT ma.*,
               mo.medication_name,
               mo.dose AS ordered_dose,
               mo.route AS ordered_route,
               mo.frequency AS ordered_frequency,
               mo.status AS order_status,
               p.name AS patient_name,
               p.patient_code,
               p.ward_type,
               p.bed_number,
               u.full_name AS administered_by_name
        FROM medication_administrations ma
        JOIN medication_orders mo ON ma.order_id = mo.order_id
        JOIN patients p ON ma.patient_id = p.patient_id
        LEFT JOIN users u ON ma.administered_by = u.user_id
    """

    @staticmethod
    def create(
        order_id,
        patient_id,
        administered_by,
        actual_time,
        status,
        scheduled_time=None,
        actual_dose=None,
        reason_or_notes=None,
    ):
        """Insert an immutable MAR administration/exception record."""
        mar_id = db.execute_query(
            """INSERT INTO medication_administrations
               (order_id, patient_id, administered_by, scheduled_time, actual_time,
                actual_dose, status, reason_or_notes)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                order_id,
                patient_id,
                administered_by,
                scheduled_time,
                actual_time,
                actual_dose,
                status,
                reason_or_notes,
            ),
        )
        return MedicationAdministrationModel.get_by_id(mar_id)

    @staticmethod
    def get_by_id(mar_id):
        """Retrieve a single MAR entry."""
        rows = db.execute_query(
            MedicationAdministrationModel.MAR_SELECT_SQL + " WHERE ma.mar_id = %s LIMIT 1",
            (mar_id,),
            fetch=True,
        )
        return rows[0] if rows else None

    @staticmethod
    def get_by_order(order_id):
        """Retrieve all MAR entries for an order, newest first."""
        return (
            db.execute_query(
                MedicationAdministrationModel.MAR_SELECT_SQL
                + " WHERE ma.order_id = %s ORDER BY ma.actual_time DESC, ma.mar_id DESC",
                (order_id,),
                fetch=True,
            )
            or []
        )

    @staticmethod
    def get_by_patient(patient_id, limit=100):
        """Retrieve MAR history for a patient, newest first."""
        return (
            db.execute_query(
                MedicationAdministrationModel.MAR_SELECT_SQL
                + " WHERE ma.patient_id = %s ORDER BY ma.actual_time DESC, ma.mar_id DESC LIMIT %s",
                (patient_id, int(limit)),
                fetch=True,
            )
            or []
        )

    @staticmethod
    def get_by_nurse(nurse_user_id, patient_id=None, limit=100):
        """Retrieve MAR history for patients/orders assigned to a nurse."""
        sql = (
            MedicationAdministrationModel.MAR_SELECT_SQL
            + """ WHERE (
                    p.assigned_nurse = %s
                    OR EXISTS (
                        SELECT 1 FROM patient_nurse_assignments pna
                        WHERE pna.patient_id = p.patient_id AND pna.nurse_id = %s AND pna.assignment_status = 'active'
                    )
                    OR EXISTS (
                        SELECT 1 FROM medication_nurse_assignments mna
                        WHERE mna.order_id = ma.order_id AND mna.nurse_id = %s AND mna.assignment_status = 'active'
                    )
                )"""
        )
        params = [nurse_user_id, nurse_user_id, nurse_user_id]
        if patient_id is not None:
            sql += " AND ma.patient_id = %s"
            params.append(patient_id)
        sql += " ORDER BY ma.actual_time DESC, ma.mar_id DESC LIMIT %s"
        params.append(int(limit))
        return db.execute_query(sql, tuple(params), fetch=True) or []

    @staticmethod
    def find_duplicate_slot(order_id, scheduled_time):
        """Check whether a MAR entry already exists for the exact (order_id, scheduled_time) slot."""
        if scheduled_time is None:
            return None
        rows = db.execute_query(
            "SELECT * FROM medication_administrations WHERE order_id = %s AND scheduled_time = %s LIMIT 1",
            (order_id, scheduled_time),
            fetch=True,
        )
        return rows[0] if rows else None

    @staticmethod
    def find_recent_duplicate(order_id, actual_time, window_minutes=15):
        """Prevent accidental double-submissions for unscheduled/PRN doses within a short window."""
        rows = db.execute_query(
            """SELECT * FROM medication_administrations
               WHERE order_id = %s
                 AND ABS(TIMESTAMPDIFF(MINUTE, actual_time, %s)) <= %s
               ORDER BY mar_id DESC
               LIMIT 1""",
            (order_id, actual_time, int(window_minutes)),
            fetch=True,
        )
        return rows[0] if rows else None
