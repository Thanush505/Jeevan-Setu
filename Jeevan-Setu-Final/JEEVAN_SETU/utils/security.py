"""
utils/security.py — Backend Security, Rate Limiting, HTTP Security Headers, and Sanitization.

Features:
1. Secure HTTP Headers Middleware (HSTS, CSP, X-Frame-Options, X-Content-Type-Options, Referrer-Policy)
2. CORS Headers Middleware
3. In-Memory Sliding Window Rate Limiting (Brute-force & DDoS protection)
4. Input Sanitization & SQL Injection Prevention
5. Data Redaction (Never expose password hashes, secret keys, or DB credentials)
6. Path Traversal Prevention for secure file operations
"""

import os
import re
import threading
import time
from functools import wraps
from urllib.parse import urlsplit
from flask import request, jsonify, g, make_response, current_app, has_app_context
from config import get_config, parse_trusted_proxies


# =============================================================
# 1. Trusted Client IP & Safe Redirect Helpers
# =============================================================
def get_client_ip(req=None):
    """
    Determine the authoritative client IP address.
    Strictly ignores X-Forwarded-For / X-Real-IP headers unless request.remote_addr
    is explicitly listed in TRUSTED_PROXIES configuration.
    """
    active_req = req or request
    remote_addr = (getattr(active_req, 'remote_addr', None) or '127.0.0.1').strip()

    trusted = frozenset()
    if has_app_context() and 'TRUSTED_PROXIES' in current_app.config:
        trusted = parse_trusted_proxies(current_app.config.get('TRUSTED_PROXIES'))
    else:
        cfg = get_config()
        trusted = parse_trusted_proxies(getattr(cfg, 'TRUSTED_PROXIES', None))

    if trusted and remote_addr in trusted:
        xff = (active_req.headers.get('X-Forwarded-For') or '').strip()
        if xff:
            parts = [p.strip() for p in xff.split(',') if p.strip()]
            # Walk right-to-left and pick first hop not in trusted proxies
            for hop in reversed(parts):
                if hop not in trusted:
                    return hop
            return parts[0]

    return remote_addr or '127.0.0.1'


def is_safe_redirect_url(target):
    """
    Validate that a redirect target (such as ?next=...) is a strictly local relative path.
    Rejects external domains, protocol-relative URLs (//evil.com), backslashes, and control chars.
    """
    if not target or not isinstance(target, str):
        return False
    cleaned = target.strip()
    if not cleaned:
        return False
    if any(ch in cleaned for ch in ('\r', '\n', '\x00', '\\')):
        return False
    if not cleaned.startswith('/') or cleaned.startswith('//'):
        return False
    parsed = urlsplit(cleaned)
    if parsed.scheme or parsed.netloc:
        return False
    return True


def redact_url_tokens(url_or_text):
    """Redact any token/session_token/qr_token query parameter values before logging."""
    if not url_or_text:
        return ''
    return re.sub(
        r'([?&](?:token|session_token|auth_token|reset_token|qr_token)=)[^&\s#"\']+',
        r'\1[REDACTED]',
        str(url_or_text),
        flags=re.IGNORECASE,
    )


# =============================================================
# 2. Thread-Safe Bounded Sliding Window Rate Limiter
# =============================================================
class RateLimiter:
    """In-memory thread-safe rate limiter using sliding time windows per client IP / key."""

    def __init__(self, max_keys=10000):
        self._requests = {}
        self._lock = threading.Lock()
        self._max_keys = max_keys

    def _prune_expired(self, now, max_age=3600):
        expired_keys = [
            k for k, timestamps in self._requests.items()
            if not timestamps or timestamps[-1] <= now - max_age
        ]
        for k in expired_keys:
            self._requests.pop(k, None)
        if len(self._requests) > self._max_keys:
            # Evict oldest entries if bucket capacity exceeded
            sorted_keys = sorted(
                self._requests.keys(),
                key=lambda k: self._requests[k][-1] if self._requests[k] else 0
            )
            for k in sorted_keys[:len(self._requests) - self._max_keys]:
                self._requests.pop(k, None)

    def is_allowed(self, key, limit=100, window_seconds=60):
        """Check if request is within limit for current window."""
        now = time.time()
        with self._lock:
            if len(self._requests) >= self._max_keys:
                self._prune_expired(now, max_age=max(window_seconds, 300))

            client_history = self._requests.get(key, [])
            recent = [t for t in client_history if t > now - window_seconds]
            if len(recent) >= limit:
                self._requests[key] = recent
                retry_after = max(1, int((recent[0] + window_seconds) - now))
                return False, retry_after

            recent.append(now)
            self._requests[key] = recent
            return True, 0

    def reset(self):
        """Reset all rate limiter records (useful for testing)."""
        with self._lock:
            self._requests.clear()


limiter = RateLimiter()


def rate_limit(limit=60, window_seconds=60, methods=None, include_identifier=False):
    """
    Decorator to apply server-side rate limiting to sensitive routes.
    - Uses trusted client IP (ignoring spoofed X-Forwarded-For).
    - Optionally enforces an additional per-(IP, identifier) bucket for login/reset routes.
    - Returns 429 Too Many Requests with a generic error message if threshold is exceeded.
    """
    allowed_methods = tuple(m.upper() for m in methods) if methods else None

    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if allowed_methods and request.method.upper() not in allowed_methods:
                return f(*args, **kwargs)

            client_ip = get_client_ip(request)
            endpoint_key = request.endpoint or f.__name__
            ip_key = f"ip:{client_ip}:{endpoint_key}"

            allowed, retry_after = limiter.is_allowed(ip_key, limit=limit, window_seconds=window_seconds)
            if not allowed:
                response = jsonify({
                    'success': False,
                    'error': 'Too many requests. Please try again later.',
                    'retry_after_seconds': max(1, retry_after)
                })
                response.status_code = 429
                response.headers['Retry-After'] = str(max(1, retry_after))
                return response

            if include_identifier:
                data = request.get_json(silent=True) or request.form or {}
                ident = ''
                if isinstance(data, dict) or hasattr(data, 'get'):
                    ident = str(data.get('username') or data.get('email') or '').strip().lower()[:100]
                if ident:
                    acct_key = f"acct:{client_ip}:{ident}:{endpoint_key}"
                    acct_limit = max(3, min(limit, 5))
                    acct_allowed, acct_retry = limiter.is_allowed(acct_key, limit=acct_limit, window_seconds=window_seconds)
                    if not acct_allowed:
                        response = jsonify({
                            'success': False,
                            'error': 'Too many requests. Please try again later.',
                            'retry_after_seconds': max(1, acct_retry)
                        })
                        response.status_code = 429
                        response.headers['Retry-After'] = str(max(1, acct_retry))
                        return response

            return f(*args, **kwargs)
        return decorated_function
    return decorator


# =============================================================
# 2. Security Headers, CORS & Cookie CSRF Protection Middleware
# =============================================================
def get_allowed_cors_origins():
    """Retrieve explicit allowed CORS origins from Flask config."""
    if has_app_context() and 'CORS_ALLOWED_ORIGINS' in current_app.config:
        raw = current_app.config.get('CORS_ALLOWED_ORIGINS')
    else:
        raw = getattr(get_config(), 'CORS_ALLOWED_ORIGINS', frozenset())
    if isinstance(raw, (set, frozenset, list, tuple)):
        return frozenset(str(o).strip().rstrip('/') for o in raw if str(o).strip() and str(o).strip() != '*')
    if isinstance(raw, str):
        return frozenset(p.strip().rstrip('/') for p in raw.split(',') if p.strip() and p.strip() != '*')
    return frozenset()


def is_origin_allowed(origin):
    """Return True only if origin exactly matches an entry in CORS_ALLOWED_ORIGINS."""
    if not origin or not isinstance(origin, str):
        return False
    norm = origin.strip().rstrip('/')
    if not norm or norm == '*':
        return False
    return norm in get_allowed_cors_origins()


def enforce_csrf_origin_check():
    """
    Protect cookie-authenticated state-changing requests (POST/PUT/PATCH/DELETE)
    against cross-origin CSRF by validating Origin/Referer/Sec-Fetch-Site.
    Requests carrying an explicit Bearer token are exempt (immune to ambient cookie CSRF).
    """
    if request.method.upper() not in ('POST', 'PUT', 'PATCH', 'DELETE'):
        return None

    auth_header = (request.headers.get('Authorization') or '').strip()
    if auth_header.startswith('Bearer '):
        return None

    has_auth_cookie = bool(request.cookies.get('session') or request.cookies.get('jeevan_setu_token'))
    if not has_auth_cookie:
        return None

    sec_fetch_site = (request.headers.get('Sec-Fetch-Site') or '').strip().lower()
    if sec_fetch_site == 'cross-site':
        return jsonify({'success': False, 'error': 'Cross-origin request blocked by CSRF protection.'}), 403

    forwarded_proto = (request.headers.get('X-Forwarded-Proto') or '').split(',')[0].strip().lower()
    req_scheme = forwarded_proto if forwarded_proto in ('http', 'https') else request.scheme
    self_origin = f"{req_scheme}://{request.host}".rstrip('/')
    origin = (request.headers.get('Origin') or '').strip().rstrip('/')
    if origin:
        if origin == self_origin or is_origin_allowed(origin):
            return None
        return jsonify({'success': False, 'error': 'Cross-origin request blocked by CSRF protection.'}), 403

    referer = (request.headers.get('Referer') or '').strip()
    if referer:
        parsed_ref = urlsplit(referer)
        if parsed_ref.scheme and parsed_ref.netloc:
            ref_origin = f"{parsed_ref.scheme}://{parsed_ref.netloc}".rstrip('/')
            if ref_origin == self_origin or is_origin_allowed(ref_origin):
                return None
            return jsonify({'success': False, 'error': 'Cross-origin request blocked by CSRF protection.'}), 403

    return None


def apply_security_headers(response):
    """
    Apply comprehensive HTTP security headers to all outgoing responses.
    Prevents XSS, Clickjacking, MIME sniffing, and enforces strict CORS & CSP policies.
    """
    # X-Content-Type-Options: Prevents browsers from MIME-sniffing away from the declared content-type
    response.headers['X-Content-Type-Options'] = 'nosniff'

    # X-Frame-Options: Protects against Clickjacking
    response.headers['X-Frame-Options'] = 'SAMEORIGIN'

    # X-XSS-Protection: Enables browser cross-site scripting filter
    response.headers['X-XSS-Protection'] = '1; mode=block'

    # Strict-Transport-Security (HSTS): Enforce HTTPS connections
    response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'

    # Content-Security-Policy (CSP): Hardened (no 'unsafe-eval', no 'connect-src *', explicit frame-ancestors/object-src/base-uri)
    response.headers['Content-Security-Policy'] = (
        "default-src 'self' 'unsafe-inline' data:; "
        "script-src 'self' 'unsafe-inline' https://cdn.tailwindcss.com https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; "
        "style-src 'self' 'unsafe-inline' https://cdn.tailwindcss.com https://cdn.jsdelivr.net https://fonts.googleapis.com https://cdnjs.cloudflare.com; "
        "font-src 'self' data: https://fonts.gstatic.com https://fonts.googleapis.com https://cdnjs.cloudflare.com; "
        "img-src 'self' data: https: http: blob:; "
        "connect-src 'self'; "
        "object-src 'none'; "
        "base-uri 'self'; "
        "frame-ancestors 'self';"
    )

    # Referrer-Policy: Prevents sensitive path leakage in Referer header
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'

    # Permissions-Policy
    response.headers['Permissions-Policy'] = 'geolocation=(), microphone=(), camera=()'

    # Cross-Origin Resource Sharing (CORS): Strict allowlist, never reflect arbitrary Origin or '*' with credentials
    origin = (request.headers.get('Origin') or '').strip().rstrip('/')
    if origin and is_origin_allowed(origin):
        response.headers['Access-Control-Allow-Origin'] = origin
        response.headers['Access-Control-Allow-Credentials'] = 'true'
        response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, PATCH, OPTIONS'
        response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization, X-Requested-With, Accept, X-CSRF-Token'
        existing_vary = response.headers.get('Vary', '')
        if 'Origin' not in existing_vary:
            response.headers['Vary'] = f"{existing_vary}, Origin".strip(', ')
    else:
        response.headers.pop('Access-Control-Allow-Origin', None)
        response.headers.pop('Access-Control-Allow-Credentials', None)

    return response


# =============================================================
# 3. Data Protection & Redaction (Never Expose Passwords/Secrets)
# =============================================================
SENSITIVE_FIELDS = {
    'password', 'password_hash', 'password_hash_bcrypt', 'token_hash',
    'reset_token', 'secret_key', 'db_password', 'jwt_secret_key'
}


def sanitize_dict(data):
    """Recursively redact password hashes, reset tokens, and secrets from dictionaries."""
    if not isinstance(data, dict):
        return data

    sanitized = {}
    for key, value in data.items():
        if key.lower() in SENSITIVE_FIELDS:
            continue  # Strip completely
        elif isinstance(value, dict):
            sanitized[key] = sanitize_dict(value)
        elif isinstance(value, list):
            sanitized[key] = [sanitize_dict(item) if isinstance(item, dict) else item for item in value]
        else:
            sanitized[key] = value

    return sanitized


# =============================================================
# 4. Safe File Path Validation (Path Traversal Protection)
# =============================================================
def validate_safe_path(base_directory, requested_path):
    """
    Validate that requested_path is strictly inside base_directory.
    Prevents path traversal attacks (e.g., ../../etc/passwd or ..\\..\\windows\\system32).
    """
    base_dir = os.path.abspath(base_directory)
    full_path = os.path.abspath(os.path.join(base_directory, requested_path))

    # Ensure full_path starts with base_dir path
    if os.path.commonpath([base_dir, full_path]) != base_dir:
        raise ValueError(f"Access Denied: Path traversal detected for path '{requested_path}'")

    return full_path


# =============================================================
# 5. Input Validation & XSS Sanitization Helpers
# =============================================================
def sanitize_input_string(val, max_length=500):
    """Sanitize input string, remove HTML script tags, and enforce length bounds."""
    if val is None:
        return ''
    s = str(val).strip()
    # Strip dangerous HTML script tags
    s = re.sub(r'<script.*?>.*?</script>', '', s, flags=re.IGNORECASE | re.DOTALL)
    s = re.sub(r'[<>]', '', s)
    return s[:max_length]
