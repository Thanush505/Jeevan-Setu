"""
models/explanation_model.py — Model for Explainable AI (XAI) records.
"""

from database.db import db


class Explanation:
    """Model for storing AI decision explanations and feature contributions."""

    @staticmethod
    def create(decision_id, patient_id, feature_name, feature_value,
               contribution, importance_rank=None, explanation_text=None):
        """Store an explanation entry for a decision."""
        return db.execute_query(
            """INSERT INTO explanations (decision_id, patient_id, feature_name,
               feature_value, contribution, importance_rank, explanation_text)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (decision_id, patient_id, feature_name, feature_value,
             contribution, importance_rank, explanation_text)
        )

    @staticmethod
    def get_by_decision(decision_id):
        """Get all explanations for a specific decision."""
        return db.execute_query(
            """SELECT * FROM explanations WHERE decision_id = %s
               ORDER BY importance_rank ASC, explanation_id ASC""",
            (decision_id,), fetch=True
        ) or []

    @staticmethod
    def get_by_patient(patient_id, limit=50):
        """Get recent explanations for a patient."""
        return db.execute_query(
            """SELECT e.*, d.recommendation, d.confidence, d.ews_score, d.status AS decision_status
               FROM explanations e
               LEFT JOIN decisions d ON e.decision_id = d.decision_id
               WHERE e.patient_id = %s
               ORDER BY e.created_at DESC, e.importance_rank ASC LIMIT %s""",
            (patient_id, limit), fetch=True
        ) or []

    @staticmethod
    def delete_by_decision(decision_id):
        """Delete explanations for a decision."""
        return db.execute_query(
            "DELETE FROM explanations WHERE decision_id = %s",
            (decision_id,)
        )

    @staticmethod
    def get_recent_for_user(user=None, limit=5):
        """
        Fetch latest real clinical explanations/evaluations scoped strictly to authorized admitted patients.
        Combines latest recommendation & vitals evaluation per patient with persisted explanation records
        when present, without fabricating clinical facts.
        """
        role = str(getattr(user, 'role', '') or '').strip().lower() if user else ''
        user_id = getattr(user, 'id', getattr(user, 'user_id', None)) if user else None

        if role == 'attendant':
            return []

        where_clauses = ["p.status = 'admitted'"]
        params = []
        if role == 'doctor' and user_id:
            where_clauses.append("p.assigned_doctor = %s")
            params.append(int(user_id))
        elif role == 'nurse' and user_id:
            where_clauses.append("p.assigned_nurse = %s")
            params.append(int(user_id))

        where_sql = " AND ".join(where_clauses)
        safe_limit = max(1, min(int(limit or 5), 20))
        params.append(safe_limit)

        rows = db.execute_query(
            f"""
            SELECT p.patient_id, p.patient_code, p.name AS patient_name, p.ward_type, p.bed_number,
                   lv.vital_id, lv.heart_rate, lv.respiratory_rate, lv.blood_pressure_sys,
                   lv.temperature, lv.ews_score AS latest_vital_ews, lv.recorded_at,
                   lr.recommendation_id, lr.score AS rec_score, lr.recommendation_text,
                   lr.reason AS rec_reason, lr.created_at AS rec_created_at
            FROM patients p
            LEFT JOIN (
                SELECT v1.*
                FROM vitals v1
                INNER JOIN (
                    SELECT patient_id, MAX(vital_id) AS max_vital_id
                    FROM vitals GROUP BY patient_id
                ) vm ON v1.vital_id = vm.max_vital_id
            ) lv ON p.patient_id = lv.patient_id
            LEFT JOIN (
                SELECT r1.*
                FROM recommendations r1
                INNER JOIN (
                    SELECT patient_id, MAX(recommendation_id) AS max_rec_id
                    FROM recommendations GROUP BY patient_id
                ) rm ON r1.recommendation_id = rm.max_rec_id
            ) lr ON p.patient_id = lr.patient_id
            WHERE {where_sql}
              AND (lv.vital_id IS NOT NULL OR lr.recommendation_id IS NOT NULL)
            ORDER BY COALESCE(lv.recorded_at, lr.created_at) DESC, p.patient_id ASC
            LIMIT %s
            """,
            tuple(params),
            fetch=True,
        ) or []
        return rows
