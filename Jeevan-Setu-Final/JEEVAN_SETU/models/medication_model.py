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
    ):
        """Insert a new medication order and return the created record."""
        order_id = db.execute_query(
            """INSERT INTO medication_orders
               (patient_id, prescribed_by, assigned_nurse_id, medication_name, dose, route,
                frequency, start_datetime, end_datetime, instructions, status)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                patient_id,
                prescribed_by,
                assigned_nurse_id,
                medication_name,
                dose,
                route,
                frequency,
                start_datetime,
                end_datetime,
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
        return rows[0] if rows else None

    @staticmethod
    def get_by_patient(patient_id, status=None):
        """Retrieve medication orders for a specific patient."""
        sql = MedicationOrderModel.ORDER_SELECT_SQL + " WHERE mo.patient_id = %s"
        params = [patient_id]
        if status and status != 'all':
            sql += " AND mo.status = %s"
            params.append(status)
        sql += " ORDER BY mo.created_at DESC, mo.order_id DESC"
        return db.execute_query(sql, tuple(params), fetch=True) or []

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
        return db.execute_query(sql, tuple(params), fetch=True) or []

    @staticmethod
    def get_by_nurse(nurse_user_id, patient_id=None, status=None):
        """Retrieve medication orders for patients assigned to the authenticated nurse."""
        sql = (
            MedicationOrderModel.ORDER_SELECT_SQL
            + " WHERE p.assigned_nurse = %s AND (mo.assigned_nurse_id IS NULL OR mo.assigned_nurse_id = %s)"
        )
        params = [nurse_user_id, nurse_user_id]
        if patient_id is not None:
            sql += " AND mo.patient_id = %s"
            params.append(patient_id)
        if status and status != 'all':
            sql += " AND mo.status = %s"
            params.append(status)
        sql += " ORDER BY FIELD(mo.status, 'active', 'paused', 'pending', 'completed', 'discontinued'), mo.start_datetime ASC"
        return db.execute_query(sql, tuple(params), fetch=True) or []

    @staticmethod
    def get_active_orders(patient_id=None, nurse_user_id=None):
        """Retrieve active medication orders."""
        sql = MedicationOrderModel.ORDER_SELECT_SQL + " WHERE mo.status = 'active'"
        params = []
        if patient_id is not None:
            sql += " AND mo.patient_id = %s"
            params.append(patient_id)
        if nurse_user_id is not None:
            sql += " AND p.assigned_nurse = %s AND (mo.assigned_nurse_id IS NULL OR mo.assigned_nurse_id = %s)"
            params.extend([nurse_user_id, nurse_user_id])
        sql += " ORDER BY mo.start_datetime ASC, mo.order_id DESC"
        return db.execute_query(sql, tuple(params), fetch=True) or []

    @staticmethod
    def update_fields(order_id, updates):
        """Update permitted columns on a medication order."""
        allowed = {
            'dose',
            'route',
            'frequency',
            'start_datetime',
            'end_datetime',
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
        """Retrieve MAR history for patients assigned to a nurse."""
        sql = MedicationAdministrationModel.MAR_SELECT_SQL + " WHERE p.assigned_nurse = %s"
        params = [nurse_user_id]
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
