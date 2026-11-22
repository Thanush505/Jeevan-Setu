"""
services/backup_service.py — Real MySQL Backup, Verification, Upload, Download, Delete & Controlled Restore.

Security & Integrity:
- Stores backups strictly inside JEEVAN_SETU/database/backups/mysql/ (non-public).
- Prevents path traversal via strict ID/filename sanitization and os.path.realpath boundary checks.
- Executes mysqldump.exe / mysql.exe with MYSQL_PWD env var (never exposes credentials in args or logs).
- Computes and verifies SHA-256 checksums and SQL structural markers.
- Records all operations in AuditLog.
"""

import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import uuid
from datetime import datetime

from werkzeug.utils import secure_filename

from config import get_config
from database.db import db
from models.audit_log_model import AuditLog


_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKUP_STORAGE_DIR = os.path.realpath(os.path.join(_BACKEND_DIR, 'database', 'backups', 'mysql'))
MANIFEST_PATH = os.path.join(BACKUP_STORAGE_DIR, 'backup_manifest.json')
MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB
VALID_FILENAME_RE = re.compile(r'^[A-Za-z0-9_.-]+\.sql(\.gz)?$')

_manifest_lock = threading.Lock()
_restore_lock = threading.Lock()
_restore_in_progress_id = None


def _find_mysql_binary(name):
    """Locate mysqldump or mysql CLI binary on PATH or standard Windows MySQL Server paths."""
    found = shutil.which(name)
    if found:
        return found
    candidates = [
        rf"C:\Program Files\MySQL\MySQL Server 8.0\bin\{name}.exe",
        rf"C:\Program Files\MySQL\MySQL Server 8.4\bin\{name}.exe",
        rf"C:\Program Files\MySQL\MySQL Server 5.7\bin\{name}.exe",
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    raise FileNotFoundError(f"Required MySQL utility '{name}' was not found on this server.")


def _ensure_storage_dir():
    os.makedirs(BACKUP_STORAGE_DIR, exist_ok=True)


def _safe_backup_path(filename):
    """Resolve and strictly confine a backup filename inside BACKUP_STORAGE_DIR."""
    if not filename or not VALID_FILENAME_RE.match(filename):
        raise ValueError("Invalid backup filename.")
    candidate = os.path.realpath(os.path.join(BACKUP_STORAGE_DIR, filename))
    if not candidate.startswith(BACKUP_STORAGE_DIR + os.sep):
        raise ValueError("Access denied: path escapes backup storage directory.")
    return candidate


def _compute_sha256(filepath):
    h = hashlib.sha256()
    with open(filepath, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def _read_sql_text(filepath):
    """Read and validate .sql or .sql.gz file contents."""
    if filepath.endswith('.gz'):
        with gzip.open(filepath, 'rt', encoding='utf-8', errors='replace') as gz:
            return gz.read()
    with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
        return f.read()


def _validate_sql_structure(filepath):
    """Verify file is readable, non-empty, valid gzip (if .gz), and contains valid MySQL dump structure."""
    if not os.path.isfile(filepath):
        return False, "Backup file does not exist on disk."
    size_bytes = os.path.getsize(filepath)
    if size_bytes < 256:
        return False, "Backup file is too small or empty."

    try:
        content = _read_sql_text(filepath)
    except Exception as e:
        return False, f"Corrupted or unreadable backup stream: {str(e)}"

    has_create = 'CREATE TABLE' in content
    has_insert_or_schema = ('INSERT INTO' in content) or ('schema_migrations' in content)
    has_footer = ('Dump completed' in content) or ('SET FOREIGN_KEY_CHECKS' in content)
    if not (has_create and has_insert_or_schema and has_footer):
        return False, "File does not contain valid Jeevan Setu MySQL dump markers (CREATE TABLE / schema / footer)."

    return True, "Valid MySQL dump structure verified."


def _load_manifest():
    _ensure_storage_dir()
    if not os.path.isfile(MANIFEST_PATH):
        return []
    try:
        with open(MANIFEST_PATH, 'r', encoding='utf-8') as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_manifest(records):
    _ensure_storage_dir()
    tmp_path = MANIFEST_PATH + '.tmp'
    with open(tmp_path, 'w', encoding='utf-8') as f:
        json.dump(records, f, indent=2)
    os.replace(tmp_path, MANIFEST_PATH)


def _sync_manifest_with_disk():
    """Reconcile manifest entries with actual files in BACKUP_STORAGE_DIR."""
    with _manifest_lock:
        records = _load_manifest()
        existing_by_name = {r.get('filename'): r for r in records if r.get('filename')}
        synced = []

        for fname in sorted(os.listdir(BACKUP_STORAGE_DIR), reverse=True):
            if not VALID_FILENAME_RE.match(fname):
                continue
            fpath = os.path.join(BACKUP_STORAGE_DIR, fname)
            if not os.path.isfile(fpath):
                continue
            stat = os.stat(fpath)
            rec = existing_by_name.get(fname)
            if rec:
                rec['size_bytes'] = stat.st_size
                synced.append(rec)
            else:
                synced.append({
                    'backup_id': f"BKP-{uuid.uuid4().hex[:8].upper()}",
                    'filename': fname,
                    'backup_type': 'Full Database',
                    'created_at': datetime.fromtimestamp(stat.st_mtime).isoformat(timespec='seconds'),
                    'created_by': 'System',
                    'size_bytes': stat.st_size,
                    'sha256': _compute_sha256(fpath),
                    'db_name': get_config().DB_NAME,
                    'status': 'completed',
                    'verification_status': 'unverified',
                    'last_verified_at': None,
                    'source': 'disk',
                })

        synced.sort(key=lambda r: r.get('created_at', ''), reverse=True)
        _save_manifest(synced)
        return synced


def get_overview_and_history(search='', backup_type='all'):
    """Return real overview metrics and filtered backup history."""
    records = _sync_manifest_with_disk()
    cfg = get_config()

    # Live MySQL database size
    db_size_bytes = 0
    table_count = 0
    db_connected = False
    try:
        row = db.execute_query(
            """SELECT COUNT(*) AS tbls, COALESCE(SUM(data_length + index_length), 0) AS sz
               FROM information_schema.TABLES WHERE TABLE_SCHEMA = %s""",
            (cfg.DB_NAME,),
            fetch='one'
        )
        if row:
            db_connected = True
            table_count = int(row.get('tbls') or 0)
            db_size_bytes = int(row.get('sz') or 0)
    except Exception:
        pass

    disk = shutil.disk_usage(BACKUP_STORAGE_DIR)
    total_backup_bytes = sum(int(r.get('size_bytes') or 0) for r in records)
    last_bkp = records[0] if records else None

    q = (search or '').strip().lower()
    bt = (backup_type or 'all').strip().lower()
    filtered = []
    for r in records:
        if bt != 'all' and bt not in str(r.get('backup_type', '')).lower():
            continue
        if q:
            hay = f"{r.get('backup_id','')} {r.get('filename','')} {r.get('created_by','')} {r.get('backup_type','')}".lower()
            if q not in hay:
                continue
        filtered.append(r)

    return {
        'overview': {
            'last_successful_backup': last_bkp.get('created_at') if last_bkp else None,
            'last_backup_filename': last_bkp.get('filename') if last_bkp else None,
            'last_backup_type': last_bkp.get('backup_type') if last_bkp else None,
            'latest_backup_size_bytes': last_bkp.get('size_bytes') if last_bkp else 0,
            'total_backups': len(records),
            'total_storage_bytes': total_backup_bytes,
            'disk_free_bytes': disk.free,
            'disk_total_bytes': disk.total,
            'db_connected': db_connected,
            'db_name': cfg.DB_NAME,
            'db_size_bytes': db_size_bytes,
            'db_table_count': table_count,
            'storage_location_label': 'JEEVAN_SETU/database/backups/mysql (Protected Server Storage)',
            'supported_backup_types': ['Full Database'],
            'scheduling_supported': False,
        },
        'backups': filtered,
    }


def create_full_backup(user_id=None, username='admin', ip_address=None, label_prefix='jeevan_setu_full'):
    """Execute mysqldump to create a compressed, SHA-256 verified full MySQL backup."""
    _ensure_storage_dir()
    cfg = get_config()

    # Check minimum free space (50 MB safety threshold)
    disk = shutil.disk_usage(BACKUP_STORAGE_DIR)
    if disk.free < 50 * 1024 * 1024:
        raise RuntimeError("Insufficient disk space in backup storage directory (< 50 MB free).")

    mysqldump_bin = _find_mysql_binary('mysqldump')
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    backup_id = f"BKP-{ts}-{uuid.uuid4().hex[:4].upper()}"
    filename = f"{label_prefix}_{ts}.sql.gz"
    filepath = _safe_backup_path(filename)

    cmd = [
        mysqldump_bin,
        f"-h{cfg.DB_HOST}",
        f"-P{cfg.DB_PORT}",
        f"-u{cfg.DB_USER}",
        "--single-transaction",
        "--routines",
        "--triggers",
        "--events",
        "--add-drop-table",
        "--databases",
        cfg.DB_NAME,
    ]
    env = os.environ.copy()
    if cfg.DB_PASSWORD:
        env["MYSQL_PWD"] = cfg.DB_PASSWORD

    res = subprocess.run(cmd, env=env, capture_output=True)
    if res.returncode != 0:
        err_msg = res.stderr.decode('utf-8', errors='replace').strip()
        AuditLog.log(
            action='backup_create_failed',
            user_id=user_id,
            entity_type='backup',
            ip_address=ip_address,
            description=f"Full database backup failed: {err_msg[:200]}"
        )
        raise RuntimeError(f"mysqldump failed: {err_msg}")

    # Write gzipped dump atomically
    tmp_file = filepath + '.tmp'
    with gzip.open(tmp_file, 'wb', compresslevel=6) as gz:
        gz.write(res.stdout)
    os.replace(tmp_file, filepath)

    ok, detail = _validate_sql_structure(filepath)
    if not ok:
        if os.path.exists(filepath):
            os.remove(filepath)
        raise RuntimeError(f"Generated backup failed structural validation: {detail}")

    sha256 = _compute_sha256(filepath)
    size_bytes = os.path.getsize(filepath)
    record = {
        'backup_id': backup_id,
        'filename': filename,
        'backup_type': 'Full Database',
        'created_at': datetime.now().isoformat(timespec='seconds'),
        'created_by': username,
        'size_bytes': size_bytes,
        'sha256': sha256,
        'db_name': cfg.DB_NAME,
        'status': 'completed',
        'verification_status': 'verified',
        'last_verified_at': datetime.now().isoformat(timespec='seconds'),
        'source': 'manual',
    }

    with _manifest_lock:
        records = _load_manifest()
        records.insert(0, record)
        _save_manifest(records)

    AuditLog.log(
        action='backup_created',
        user_id=user_id,
        entity_type='backup',
        new_value={'backup_id': backup_id, 'filename': filename, 'size_bytes': size_bytes, 'sha256': sha256},
        ip_address=ip_address,
        description=f"Created full database backup {backup_id} ({filename}, {size_bytes} bytes)"
    )
    return record


def _find_record(backup_id):
    records = _sync_manifest_with_disk()
    for r in records:
        if r.get('backup_id') == backup_id:
            return r
    return None


def verify_backup(backup_id, user_id=None, ip_address=None):
    """Verify file existence, gzip/SQL structure, and SHA-256 checksum."""
    rec = _find_record(backup_id)
    if not rec:
        return None, False, "Backup record not found."

    try:
        filepath = _safe_backup_path(rec['filename'])
    except ValueError as e:
        return rec, False, str(e)

    struct_ok, struct_msg = _validate_sql_structure(filepath)
    if not struct_ok:
        status = 'failed'
        msg = struct_msg
        verified = False
    else:
        actual_sha = _compute_sha256(filepath)
        expected_sha = rec.get('sha256')
        if expected_sha and actual_sha != expected_sha:
            status = 'checksum_mismatch'
            msg = f"SHA-256 mismatch! Expected {expected_sha[:12]}..., got {actual_sha[:12]}..."
            verified = False
        else:
            status = 'verified'
            msg = f"Integrity verified (SHA-256 {actual_sha[:16]}... & SQL structure valid)."
            verified = True

    now_iso = datetime.now().isoformat(timespec='seconds')
    with _manifest_lock:
        records = _load_manifest()
        for item in records:
            if item.get('backup_id') == backup_id:
                item['verification_status'] = status
                item['last_verified_at'] = now_iso
                rec = item
                break
        _save_manifest(records)

    AuditLog.log(
        action='backup_verified',
        user_id=user_id,
        entity_type='backup',
        new_value={'backup_id': backup_id, 'verified': verified, 'status': status},
        ip_address=ip_address,
        description=f"Verified backup {backup_id}: {status}"
    )
    return rec, verified, msg


def get_download_info(backup_id, user_id=None, ip_address=None):
    rec = _find_record(backup_id)
    if not rec:
        return None, None
    filepath = _safe_backup_path(rec['filename'])
    if not os.path.isfile(filepath):
        return rec, None

    AuditLog.log(
        action='backup_downloaded',
        user_id=user_id,
        entity_type='backup',
        new_value={'backup_id': backup_id, 'filename': rec['filename']},
        ip_address=ip_address,
        description=f"Downloaded backup {backup_id} ({rec['filename']})"
    )
    return rec, filepath


def delete_backup(backup_id, user_id=None, ip_address=None):
    if _restore_in_progress_id == backup_id:
        raise RuntimeError("Cannot delete a backup that is currently being restored.")

    records = _sync_manifest_with_disk()
    rec = next((r for r in records if r.get('backup_id') == backup_id), None)
    if not rec:
        raise FileNotFoundError("Backup record not found.")

    if len(records) <= 1:
        raise ValueError("Safety policy: cannot delete the last remaining backup.")

    filepath = _safe_backup_path(rec['filename'])
    if os.path.isfile(filepath):
        os.remove(filepath)

    with _manifest_lock:
        updated = [r for r in _load_manifest() if r.get('backup_id') != backup_id]
        _save_manifest(updated)

    AuditLog.log(
        action='backup_deleted',
        user_id=user_id,
        entity_type='backup',
        old_value={'backup_id': backup_id, 'filename': rec['filename']},
        ip_address=ip_address,
        description=f"Deleted backup {backup_id} ({rec['filename']})"
    )
    return rec


def upload_backup(file_storage, user_id=None, username='admin', ip_address=None):
    """Validate and store an uploaded .sql or .sql.gz backup file."""
    _ensure_storage_dir()
    orig_name = secure_filename(file_storage.filename or '')
    if not orig_name or not VALID_FILENAME_RE.match(orig_name):
        raise ValueError("Invalid filename. Only .sql or .sql.gz files with alphanumeric characters are allowed.")

    # Avoid overwriting existing files
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    final_name = f"uploaded_{ts}_{orig_name}"
    filepath = _safe_backup_path(final_name)

    file_storage.save(filepath)
    size_bytes = os.path.getsize(filepath)
    if size_bytes > MAX_UPLOAD_BYTES:
        os.remove(filepath)
        raise ValueError(f"Uploaded file exceeds maximum allowed size ({MAX_UPLOAD_BYTES // (1024*1024)} MB).")

    ok, msg = _validate_sql_structure(filepath)
    if not ok:
        os.remove(filepath)
        raise ValueError(f"Uploaded file failed backup validation: {msg}")

    sha256 = _compute_sha256(filepath)
    backup_id = f"BKP-UPL-{uuid.uuid4().hex[:6].upper()}"
    record = {
        'backup_id': backup_id,
        'filename': final_name,
        'backup_type': 'Full Database (Uploaded)',
        'created_at': datetime.now().isoformat(timespec='seconds'),
        'created_by': username,
        'size_bytes': size_bytes,
        'sha256': sha256,
        'db_name': get_config().DB_NAME,
        'status': 'completed',
        'verification_status': 'verified',
        'last_verified_at': datetime.now().isoformat(timespec='seconds'),
        'source': 'upload',
    }
    with _manifest_lock:
        records = _load_manifest()
        records.insert(0, record)
        _save_manifest(records)

    AuditLog.log(
        action='backup_uploaded',
        user_id=user_id,
        entity_type='backup',
        new_value={'backup_id': backup_id, 'filename': final_name, 'size_bytes': size_bytes, 'sha256': sha256},
        ip_address=ip_address,
        description=f"Uploaded and verified backup {backup_id} ({final_name})"
    )
    return record


def restore_backup(backup_id, user_id=None, username='admin', ip_address=None, target_db_name=None, create_safety_backup=True):
    """
    Controlled, verified database restore:
    1. Verifies backup integrity & SHA-256.
    2. Creates a pre-restore safety backup (when restoring live DB).
    3. Executes mysql.exe with decompressed SQL stream.
    4. Verifies core tables exist after restore and logs audit entry.
    """
    global _restore_in_progress_id
    if not _restore_lock.acquire(blocking=False):
        raise RuntimeError("Another restore operation is already in progress.")

    try:
        _restore_in_progress_id = backup_id
        rec, verified, v_msg = verify_backup(backup_id, user_id=user_id, ip_address=ip_address)
        if not rec:
            raise FileNotFoundError("Backup record not found.")
        if not verified:
            raise ValueError(f"Restore aborted: backup verification failed ({v_msg})")

        filepath = _safe_backup_path(rec['filename'])
        cfg = get_config()
        dest_db = target_db_name or cfg.DB_NAME

        safety_backup = None
        if create_safety_backup and dest_db == cfg.DB_NAME:
            safety_backup = create_full_backup(
                user_id=user_id,
                username=username,
                ip_address=ip_address,
                label_prefix='pre_restore_safety'
            )

        sql_content = _read_sql_text(filepath)
        if target_db_name and target_db_name != cfg.DB_NAME:
            # Rewrite CREATE DATABASE / USE statements only when restoring to an isolated test DB
            sql_content = re.sub(
                rf'(?i)(CREATE DATABASE[^`]*`){re.escape(cfg.DB_NAME)}(`)',
                rf'\1{target_db_name}\2',
                sql_content
            )
            sql_content = re.sub(
                rf'(?i)(USE\s+`){re.escape(cfg.DB_NAME)}(`)',
                rf'\1{target_db_name}\2',
                sql_content
            )

        mysql_bin = _find_mysql_binary('mysql')
        cmd = [
            mysql_bin,
            f"-h{cfg.DB_HOST}",
            f"-P{cfg.DB_PORT}",
            f"-u{cfg.DB_USER}",
        ]
        env = os.environ.copy()
        if cfg.DB_PASSWORD:
            env["MYSQL_PWD"] = cfg.DB_PASSWORD

        res = subprocess.run(cmd, input=sql_content.encode('utf-8'), env=env, capture_output=True)
        if res.returncode != 0:
            err_msg = res.stderr.decode('utf-8', errors='replace').strip()
            AuditLog.log(
                action='backup_restore_failed',
                user_id=user_id,
                entity_type='backup',
                new_value={'backup_id': backup_id, 'target_db': dest_db},
                ip_address=ip_address,
                description=f"Restore failed for {backup_id} into {dest_db}: {err_msg[:200]}"
            )
            raise RuntimeError(f"mysql restore failed: {err_msg}")

        # Verify restored tables in destination DB
        check_rows = db.execute_query(
            f"SELECT COUNT(*) AS cnt FROM `{dest_db}`.patients",
            fetch='one'
        )
        restored_patients = int((check_rows or {}).get('cnt') or 0)

        AuditLog.log(
            action='backup_restored',
            user_id=user_id,
            entity_type='backup',
            new_value={
                'backup_id': backup_id,
                'target_db': dest_db,
                'safety_backup_id': safety_backup.get('backup_id') if safety_backup else None,
                'restored_patients': restored_patients,
            },
            ip_address=ip_address,
            description=f"Restored backup {backup_id} into database '{dest_db}' ({restored_patients} patients verified)"
        )
        return {
            'backup_id': backup_id,
            'target_db': dest_db,
            'safety_backup': safety_backup,
            'restored_patients': restored_patients,
        }
    finally:
        _restore_in_progress_id = None
        _restore_lock.release()
