"""
services/clinical_config_service.py — Authoritative persisted clinical EWS threshold configuration.

Provides a single source of truth for Critical, High, and Medium EWS thresholds
backed by the `system_settings` MySQL table, with strict Admin-only updates,
backend validation, short-TTL caching, and AuditLog recording.
"""

import threading
import time
from config import get_config
from database.db import db
from models.audit_log_model import AuditLog

_CACHE_LOCK = threading.Lock()
_CACHE = {'data': None, 'expires_at': 0.0}
_CACHE_TTL_SECONDS = 5.0

SETTING_KEYS = (
    'ews_critical_threshold',
    'ews_high_threshold',
    'ews_medium_threshold',
)


def _default_thresholds():
    cfg = get_config()
    return {
        'ews_critical_threshold': int(getattr(cfg, 'CRITICAL_EWS_THRESHOLD', 7)),
        'ews_high_threshold': int(getattr(cfg, 'HIGH_EWS_THRESHOLD', 5)),
        'ews_medium_threshold': int(getattr(cfg, 'MEDIUM_EWS_THRESHOLD', 3)),
        'updated_by_name': 'System Default',
        'updated_at': None,
    }


def invalidate_cache():
    with _CACHE_LOCK:
        _CACHE['data'] = None
        _CACHE['expires_at'] = 0.0


def get_ews_thresholds(force_refresh=False):
    """
    Return the authoritative EWS thresholds from `system_settings` (cached 5s),
    falling back safely to Config defaults if the table is not yet initialized.
    """
    now = time.monotonic()
    if not force_refresh:
        with _CACHE_LOCK:
            if _CACHE['data'] is not None and now < _CACHE['expires_at']:
                return dict(_CACHE['data'])

    result = _default_thresholds()
    try:
        rows = db.execute_query(
            """
            SELECT setting_key, setting_value, updated_by_name, updated_at
            FROM system_settings
            WHERE setting_key IN ('ews_critical_threshold', 'ews_high_threshold', 'ews_medium_threshold')
            """,
            fetch=True,
        ) or []
        latest_ts = None
        latest_by = None
        for r in rows:
            k = r.get('setting_key')
            if k in SETTING_KEYS:
                try:
                    result[k] = int(r.get('setting_value'))
                except (TypeError, ValueError):
                    pass
                ts = r.get('updated_at')
                if ts and (latest_ts is None or str(ts) > str(latest_ts)):
                    latest_ts = ts
                    latest_by = r.get('updated_by_name')
        if latest_by:
            result['updated_by_name'] = latest_by
        if latest_ts:
            result['updated_at'] = latest_ts.isoformat() if hasattr(latest_ts, 'isoformat') else str(latest_ts)
    except Exception:
        pass

    with _CACHE_LOCK:
        _CACHE['data'] = dict(result)
        _CACHE['expires_at'] = time.monotonic() + _CACHE_TTL_SECONDS

    return result


def _parse_strict_int(val, field_name):
    if isinstance(val, bool) or val is None or val == '':
        raise ValueError(f"{field_name} must be a valid integer.")
    if isinstance(val, float):
        if not val.is_integer():
            raise ValueError(f"{field_name} must be a whole integer.")
        return int(val)
    if isinstance(val, int):
        return val
    s = str(val).strip()
    if not s.lstrip('-').isdigit():
        raise ValueError(f"{field_name} must be a valid integer.")
    return int(s)


def update_ews_thresholds(critical_raw, high_raw, medium_raw, admin_user):
    """
    Validate and persist EWS thresholds (1 <= medium < high < critical <= 20).
    Records an AuditLog entry with before/after values and Admin identity.
    """
    critical = _parse_strict_int(critical_raw, 'Critical EWS Threshold')
    high = _parse_strict_int(high_raw, 'High EWS Threshold')
    medium = _parse_strict_int(medium_raw, 'Medium EWS Threshold')

    for label, v in [('Critical EWS Threshold', critical), ('High EWS Threshold', high), ('Medium EWS Threshold', medium)]:
        if v < 1 or v > 20:
            raise ValueError(f"{label} must be between 1 and 20.")

    if not (medium < high < critical):
        raise ValueError(
            "Thresholds must be strictly ordered: Medium < High < Critical (e.g., 3 < 5 < 7)."
        )

    before = get_ews_thresholds(force_refresh=True)
    user_id = getattr(admin_user, 'id', getattr(admin_user, 'user_id', None)) if admin_user else None
    admin_name = (getattr(admin_user, 'full_name', None) or getattr(admin_user, 'username', 'Admin')) if admin_user else 'Admin'

    for key, val in [
        ('ews_critical_threshold', critical),
        ('ews_high_threshold', high),
        ('ews_medium_threshold', medium),
    ]:
        db.execute_query(
            """
            INSERT INTO system_settings (setting_key, setting_value, updated_by, updated_by_name, updated_at)
            VALUES (%s, %s, %s, %s, NOW())
            ON DUPLICATE KEY UPDATE
                setting_value = VALUES(setting_value),
                updated_by = VALUES(updated_by),
                updated_by_name = VALUES(updated_by_name),
                updated_at = NOW()
            """,
            (key, str(val), user_id, admin_name),
        )

    invalidate_cache()
    after = get_ews_thresholds(force_refresh=True)

    try:
        AuditLog.log(
            'CLINICAL_THRESHOLDS_UPDATED',
            user_id=user_id,
            entity_type='SystemSettings',
            entity_id=None,
            description=(
                f"Admin {admin_name} updated EWS thresholds: "
                f"Critical {before['ews_critical_threshold']}->{critical}, "
                f"High {before['ews_high_threshold']}->{high}, "
                f"Medium {before['ews_medium_threshold']}->{medium}"
            ),
        )
    except Exception:
        pass

    return after
