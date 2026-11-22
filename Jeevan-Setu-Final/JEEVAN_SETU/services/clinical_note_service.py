"""
services/clinical_note_service.py — Authorized clinical & nursing documentation service.

Reuses the existing `clinical_notes` table and Patient/AuditLog models.
Does not alter EWS scores or transfer decision recommendations.
"""

import json
from datetime import datetime
from database.db import db
from models.patient_model import Patient
from models.audit_log_model import AuditLog


ALLOWED_NOTE_TYPES = (
    'General Nursing Note',
    'Patient Assessment',
    'Progress Note',
    'Procedure / Intervention',
    'Patient Care',
    'Handover Note',
)


def _ensure_columns_ready():
    """Ensure extended columns exist if migration was not yet run."""
    try:
        cols = db.execute_query("SHOW COLUMNS FROM clinical_notes", fetch=True) or []
        col_names = {c.get('Field') for c in cols}
        if 'author_user_id' not in col_names:
            from database.migration_manager import MigrationManager
            MigrationManager().run_migrations()
    except Exception:
        pass


def get_authorized_patient_or_403(patient_id, user):
    """
    Validate patient existence and RBAC authorization server-side.
    Returns (patient_dict, error_tuple_or_none).
    """
    patient = Patient.get_by_id(patient_id)
    if not patient:
        return None, ({'success': False, 'error': f'Patient #{patient_id} not found.'}, 404)

    role = str(getattr(user, 'role', '') or '').lower()
    user_id = getattr(user, 'id', getattr(user, 'user_id', None))

    if role == 'nurse':
        assigned = patient.get('assigned_nurse')
        if not assigned or int(assigned) != int(user_id):
            AuditLog.log(
                'UNAUTHORIZED_PATIENT_ACCESS_ATTEMPT',
                user_id=user_id,
                entity_type='Patient',
                entity_id=patient_id,
                description=f"Security Alert: Nurse {getattr(user, 'full_name', 'Unknown')} attempted unauthorized nursing note access for Patient #{patient_id}"
            )
            return None, ({
                'success': False,
                'error': 'Permission denied: You are not assigned to this patient.'
            }, 403)
    elif role == 'doctor':
        assigned = patient.get('assigned_doctor')
        if not assigned or int(assigned) != int(user_id):
            AuditLog.log(
                'UNAUTHORIZED_PATIENT_ACCESS_ATTEMPT',
                user_id=user_id,
                entity_type='Patient',
                entity_id=patient_id,
                description=f"Security Alert: Doctor {getattr(user, 'full_name', 'Unknown')} attempted unauthorized clinical note access for Patient #{patient_id}"
            )
            return None, ({
                'success': False,
                'error': 'Permission denied: You are not assigned to this patient.'
            }, 403)
    elif role != 'admin':
        return None, ({'success': False, 'error': 'Unauthorized role.'}, 403)

    return patient, None


def _compose_note_text(structured, fallback_text=''):
    """Build a clean readable `note_text` string from structured fields for RAG & legacy readers."""
    parts = []
    labels = [
        ('observation', 'Observation/Assessment'),
        ('intervention', 'Nursing Intervention'),
        ('response', 'Patient Response'),
        ('plan', 'Follow-up / Plan'),
        ('remarks', 'Remarks'),
        ('handover_status', 'Handover Status'),
        ('handover_care', 'Care Provided'),
        ('handover_pending', 'Pending Tasks'),
        ('handover_concerns', 'Next-Shift Concerns'),
    ]
    for key, label in labels:
        val = str(structured.get(key) or '').strip()
        if val:
            parts.append(f"{label}: {val}")
    if parts:
        return "\n".join(parts)
    return str(fallback_text or '').strip()


def _serialize_note(row, current_user_id=None):
    """Normalize a clinical_notes row into API JSON format."""
    if not row:
        return None
    structured = {}
    raw_sd = row.get('structured_data')
    if raw_sd:
        try:
            structured = json.loads(raw_sd) if isinstance(raw_sd, str) else dict(raw_sd)
        except Exception:
            structured = {}

    created_at = row.get('created_at')
    updated_at = row.get('updated_at') or created_at
    author_uid = row.get('author_user_id') or row.get('doctor_id')
    status = str(row.get('status') or 'final').lower()

    can_edit = (
        status == 'draft'
        and current_user_id is not None
        and author_uid is not None
        and int(author_uid) == int(current_user_id)
    )

    return {
        'note_id': row.get('note_id'),
        'patient_id': row.get('patient_id'),
        'author_user_id': author_uid,
        'author_name': row.get('author_name') or 'Clinician',
        'author_role': row.get('author_role') or 'nurse',
        'note_type': row.get('note_type') or 'General Nursing Note',
        'status': status,
        'is_important': bool(row.get('is_important')),
        'note_text': row.get('note_text') or '',
        'structured_data': structured,
        'created_at': created_at.isoformat() if isinstance(created_at, datetime) else str(created_at or ''),
        'updated_at': updated_at.isoformat() if isinstance(updated_at, datetime) else str(updated_at or ''),
        'can_edit': can_edit,
    }


def get_summary_metrics(user):
    """Return real database summary counts scoped to the authenticated user's authorized patients."""
    _ensure_columns_ready()
    role = str(getattr(user, 'role', '') or '').lower()
    user_id = getattr(user, 'id', getattr(user, 'user_id', None))

    scope_where = ""
    params = []
    if role == 'nurse':
        scope_where = "AND p.assigned_nurse = %s"
        params.append(user_id)
    elif role == 'doctor':
        scope_where = "AND p.assigned_doctor = %s"
        params.append(user_id)

    row = db.execute_query(
        f"""
        SELECT
            SUM(CASE WHEN cn.status = 'final' AND DATE(cn.created_at) = CURDATE() THEN 1 ELSE 0 END) AS notes_today,
            COUNT(DISTINCT CASE WHEN cn.status = 'final' THEN cn.patient_id ELSE NULL END) AS patients_documented,
            SUM(CASE WHEN cn.status = 'draft' AND cn.author_user_id = %s THEN 1 ELSE 0 END) AS pending_drafts,
            SUM(CASE WHEN COALESCE(cn.updated_at, cn.created_at) >= (NOW() - INTERVAL 24 HOUR) THEN 1 ELSE 0 END) AS recent_updates
        FROM clinical_notes cn
        INNER JOIN patients p ON cn.patient_id = p.patient_id
        WHERE 1=1 {scope_where}
        """,
        tuple([user_id] + params),
        fetch=True,
    )
    stats = row[0] if row else {}
    return {
        'notes_today': int(stats.get('notes_today') or 0),
        'patients_documented': int(stats.get('patients_documented') or 0),
        'pending_drafts': int(stats.get('pending_drafts') or 0),
        'recent_updates': int(stats.get('recent_updates') or 0),
    }


def list_patient_notes(patient_id, user, note_type='all', search='', status='all'):
    """List clinical/nursing notes for an authorized patient, newest first."""
    _ensure_columns_ready()
    _, err = get_authorized_patient_or_403(patient_id, user)
    if err:
        return None, err

    user_id = getattr(user, 'id', getattr(user, 'user_id', None))
    where = ["cn.patient_id = %s"]
    params = [patient_id]

    # Drafts are private to their author; finalized notes are visible to authorized care team
    where.append("(cn.status = 'final' OR (cn.status = 'draft' AND cn.author_user_id = %s))")
    params.append(user_id)

    if note_type and note_type.lower() != 'all':
        where.append("cn.note_type = %s")
        params.append(note_type)

    if status and status.lower() in ('draft', 'final'):
        where.append("cn.status = %s")
        params.append(status.lower())

    if search and search.strip():
        like = f"%{search.strip()}%"
        where.append("(cn.note_text LIKE %s OR cn.note_type LIKE %s OR cn.author_name LIKE %s)")
        params.extend([like, like, like])

    rows = db.execute_query(
        f"""
        SELECT cn.*
        FROM clinical_notes cn
        WHERE {' AND '.join(where)}
        ORDER BY COALESCE(cn.updated_at, cn.created_at) DESC, cn.note_id DESC
        """,
        tuple(params),
        fetch=True,
    ) or []

    return [_serialize_note(r, current_user_id=user_id) for r in rows], None


def save_nursing_note(payload, user):
    """Create or update (draft-only) a nursing note for an authorized patient."""
    _ensure_columns_ready()
    patient_id = payload.get('patient_id')
    if not patient_id:
        return None, ({'success': False, 'error': 'patient_id is required.'}, 400)

    try:
        patient_id = int(patient_id)
    except (TypeError, ValueError):
        return None, ({'success': False, 'error': 'Invalid patient_id.'}, 400)

    patient, err = get_authorized_patient_or_403(patient_id, user)
    if err:
        return None, err

    user_id = getattr(user, 'id', getattr(user, 'user_id', None))
    author_name = getattr(user, 'full_name', None) or getattr(user, 'username', 'Nurse')
    author_role = str(getattr(user, 'role', 'nurse') or 'nurse').lower()

    note_type = str(payload.get('note_type') or 'General Nursing Note').strip()
    if note_type not in ALLOWED_NOTE_TYPES:
        note_type = 'General Nursing Note'

    status = str(payload.get('status') or 'final').strip().lower()
    if status not in ('draft', 'final'):
        return None, ({'success': False, 'error': "Invalid status. Must be 'draft' or 'final'."}, 400)

    is_important = 1 if payload.get('is_important') else 0
    structured = payload.get('structured_data') or {}
    if not isinstance(structured, dict):
        structured = {}

    note_text = _compose_note_text(structured, payload.get('note_text', ''))
    if not note_text:
        return None, ({'success': False, 'error': 'Please enter clinical observation or note content before saving.'}, 400)

    note_id = payload.get('note_id')
    structured_json = json.dumps(structured, ensure_ascii=False)

    # Updating an existing draft
    if note_id:
        try:
            note_id = int(note_id)
        except (TypeError, ValueError):
            return None, ({'success': False, 'error': 'Invalid note_id.'}, 400)

        existing_rows = db.execute_query("SELECT * FROM clinical_notes WHERE note_id = %s", (note_id,), fetch=True)
        if not existing_rows:
            return None, ({'success': False, 'error': 'Note not found.'}, 404)
        existing = existing_rows[0]

        if int(existing.get('patient_id')) != patient_id:
            return None, ({'success': False, 'error': 'Note does not belong to the selected patient.'}, 400)

        if str(existing.get('status') or 'final').lower() != 'draft':
            return None, ({'success': False, 'error': 'Finalized clinical records cannot be modified.'}, 403)

        if int(existing.get('author_user_id') or 0) != int(user_id):
            return None, ({'success': False, 'error': 'You can only edit your own draft notes.'}, 403)

        db.execute_query(
            """
            UPDATE clinical_notes
            SET note_type = %s,
                status = %s,
                is_important = %s,
                note_text = %s,
                structured_data = %s,
                updated_at = NOW()
            WHERE note_id = %s
            """,
            (note_type, status, is_important, note_text, structured_json, note_id),
        )
        updated_rows = db.execute_query("SELECT * FROM clinical_notes WHERE note_id = %s", (note_id,), fetch=True)
        AuditLog.log(
            'NURSING_NOTE_FINALIZED' if status == 'final' else 'NURSING_NOTE_DRAFT_UPDATED',
            user_id=user_id,
            entity_type='ClinicalNote',
            entity_id=note_id,
            description=f"{author_name} {'finalized' if status == 'final' else 'updated draft'} {note_type} for {patient.get('name')} (Patient #{patient_id})",
        )
        return _serialize_note(updated_rows[0], current_user_id=user_id), None

    # Duplicate submission prevention for finalized notes within 10 seconds
    if status == 'final':
        dup_rows = db.execute_query(
            """
            SELECT * FROM clinical_notes
            WHERE patient_id = %s
              AND author_user_id = %s
              AND status = 'final'
              AND note_text = %s
              AND created_at >= (NOW() - INTERVAL 10 SECOND)
            ORDER BY note_id DESC
            LIMIT 1
            """,
            (patient_id, user_id, note_text),
            fetch=True,
        )
        if dup_rows:
            return _serialize_note(dup_rows[0], current_user_id=user_id), None

    doctor_id_val = user_id if author_role == 'doctor' else None
    new_id = db.execute_query(
        """
        INSERT INTO clinical_notes
            (patient_id, doctor_id, author_user_id, author_name, author_role, note_type, status, is_important, note_text, structured_data)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            patient_id,
            doctor_id_val,
            user_id,
            author_name,
            author_role,
            note_type,
            status,
            is_important,
            note_text,
            structured_json,
        ),
    )
    created_rows = db.execute_query("SELECT * FROM clinical_notes WHERE note_id = %s", (new_id,), fetch=True)
    AuditLog.log(
        'NURSING_NOTE_CREATED' if status == 'final' else 'NURSING_NOTE_DRAFT_SAVED',
        user_id=user_id,
        entity_type='ClinicalNote',
        entity_id=new_id,
        description=f"{author_name} {'submitted' if status == 'final' else 'saved draft'} {note_type} for {patient.get('name')} (Patient #{patient_id})",
    )
    return _serialize_note(created_rows[0], current_user_id=user_id), None


def delete_draft_note(note_id, user):
    """Allow deleting ONLY an unpublished draft authored by the authenticated user."""
    _ensure_columns_ready()
    user_id = getattr(user, 'id', getattr(user, 'user_id', None))
    rows = db.execute_query("SELECT * FROM clinical_notes WHERE note_id = %s", (note_id,), fetch=True)
    if not rows:
        return False, ({'success': False, 'error': 'Note not found.'}, 404)
    row = rows[0]

    _, err = get_authorized_patient_or_403(row['patient_id'], user)
    if err:
        return False, err

    if str(row.get('status') or 'final').lower() != 'draft':
        return False, ({'success': False, 'error': 'Finalized clinical records cannot be deleted.'}, 403)

    if int(row.get('author_user_id') or 0) != int(user_id):
        return False, ({'success': False, 'error': 'You can only delete your own draft notes.'}, 403)

    db.execute_query("DELETE FROM clinical_notes WHERE note_id = %s", (note_id,))
    AuditLog.log(
        'NURSING_NOTE_DRAFT_DELETED',
        user_id=user_id,
        entity_type='ClinicalNote',
        entity_id=note_id,
        description=f"Deleted draft note #{note_id} for Patient #{row['patient_id']}",
    )
    return True, None
