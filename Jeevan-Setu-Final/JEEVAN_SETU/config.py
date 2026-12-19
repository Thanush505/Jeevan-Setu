"""
config.py — Application configuration and database settings.
"""

import hashlib
import os
from dotenv import load_dotenv

# Canonical project root .env resolution (Jeevan-Setu-Final/.env)
_backend_dir = os.path.dirname(os.path.abspath(__file__))
_root_dir = os.path.dirname(_backend_dir)
_root_env = os.path.join(_root_dir, '.env')
_backend_env = os.path.join(_backend_dir, '.env')

_ACTIVE_ENV_FILE = None
_LAST_ENV_MTIME = None

if os.path.isfile(_root_env):
    _ACTIVE_ENV_FILE = _root_env
elif os.path.isfile(_backend_env):
    _ACTIVE_ENV_FILE = _backend_env

if _ACTIVE_ENV_FILE:
    load_dotenv(_ACTIVE_ENV_FILE, override=True)
    try:
        _LAST_ENV_MTIME = os.path.getmtime(_ACTIVE_ENV_FILE)
    except OSError:
        _LAST_ENV_MTIME = None


def reload_env_if_modified():
    """
    Reload .env into os.environ only when the file on disk has been modified
    since startup/last check. Preserves in-memory test monkeypatches when .env is untouched.
    """
    global _ACTIVE_ENV_FILE, _LAST_ENV_MTIME
    candidate = _root_env if os.path.isfile(_root_env) else (_backend_env if os.path.isfile(_backend_env) else None)
    if not candidate:
        return False
    try:
        mtime = os.path.getmtime(candidate)
    except OSError:
        return False
    if candidate != _ACTIVE_ENV_FILE or _LAST_ENV_MTIME is None or mtime > _LAST_ENV_MTIME:
        load_dotenv(candidate, override=True)
        _ACTIVE_ENV_FILE = candidate
        _LAST_ENV_MTIME = mtime
        return True
    return False

_INSECURE_SECRET_DEFAULTS = frozenset({
    '',
    'jeevan-setu-secret-key-change-in-production',
    'jeevan-setu-super-secret-jwt-key-2026-production',
    'your_jwt_secret_key_here',
    'your_secret_key_here',
    'changeme',
    'secret',
    'default',
})

_INSECURE_DB_PASSWORDS = frozenset({
    '',
    'your_db_password_here',
    'password',
    'changeme',
})


def _resolve_secret_key(env_names, fallback_seed, is_production=False):
    """
    Resolve a secret key from environment variables.
    - In production: returns raw value (validated strictly by validate_production_config).
    - In non-production: if unset or < 32 bytes, derives a deterministic 32-byte hex key
      from local environment + machine path so dev tokens remain stable across workers
      while meeting RFC 7518 (>= 32 bytes) without hardcoded weak literals.
    """
    raw = ''
    for name in env_names:
        val = os.getenv(name)
        if val and val.strip():
            raw = val.strip()
            break
    if is_production:
        return raw
    if raw and raw not in _INSECURE_SECRET_DEFAULTS and len(raw.encode('utf-8')) >= 32:
        return raw
    seed_material = f"{raw or fallback_seed}:{_backend_dir}:jeevan-setu-dev-key"
    return hashlib.sha256(seed_material.encode('utf-8')).hexdigest()


def parse_trusted_proxies(raw_val=None):
    """Parse comma-separated trusted reverse proxy IPs from environment."""
    val = raw_val if raw_val is not None else os.getenv('TRUSTED_PROXIES', '')
    if not val:
        return frozenset()
    if isinstance(val, (set, frozenset, list, tuple)):
        return frozenset(str(x).strip() for x in val if str(x).strip())
    return frozenset(part.strip() for part in str(val).split(',') if part.strip())


def normalize_base_url(raw_url):
    """Normalize a configured HTTP/HTTPS base URL by trimming whitespace and trailing slashes."""
    if not raw_url:
        return ''
    cleaned = str(raw_url).strip().rstrip('/')
    if not cleaned:
        return ''
    from urllib.parse import urlsplit
    parsed = urlsplit(cleaned)
    if parsed.scheme in ('http', 'https') and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip('/')
    return ''


def parse_cors_origins(raw_val=None, is_production=False, port=5000, external_base_url='', attendee_portal_base_url=''):
    """
    Parse explicit allowed CORS origins.
    Never returns '*' when credentials are enabled.
    """
    from urllib.parse import urlsplit
    raw = raw_val if raw_val is not None else os.getenv('CORS_ALLOWED_ORIGINS', '')
    origins = set()
    if raw:
        for part in str(raw).split(','):
            cleaned = part.strip().rstrip('/')
            if cleaned and cleaned != '*':
                parsed = urlsplit(cleaned)
                if parsed.scheme in ('http', 'https') and parsed.netloc:
                    origins.add(f"{parsed.scheme}://{parsed.netloc}")
        if raw_val is None and attendee_portal_base_url:
            parsed_att = urlsplit(str(attendee_portal_base_url).strip())
            if parsed_att.scheme in ('http', 'https') and parsed_att.netloc:
                origins.add(f"{parsed_att.scheme}://{parsed_att.netloc}")
        return frozenset(origins)

    if not is_production:
        origins.update({
            f"http://127.0.0.1:{port}",
            f"http://localhost:{port}",
            "https://127.0.0.1:5443",
            "https://localhost:5443",
        })
        for candidate_url in (external_base_url, attendee_portal_base_url):
            if candidate_url:
                parsed_ext = urlsplit(str(candidate_url).strip())
                if parsed_ext.scheme in ('http', 'https') and parsed_ext.netloc:
                    origins.add(f"{parsed_ext.scheme}://{parsed_ext.netloc}")
    elif attendee_portal_base_url:
        parsed_att = urlsplit(str(attendee_portal_base_url).strip())
        if parsed_att.scheme in ('http', 'https') and parsed_att.netloc:
            origins.add(f"{parsed_att.scheme}://{parsed_att.netloc}")
    return frozenset(origins)


def clean_env_str(val, strip_quotes=True):
    """Trim surrounding whitespace and matching enclosing quotes from env values."""
    if val is None:
        return ''
    cleaned = str(val).strip()
    if strip_quotes and len(cleaned) >= 2:
        if (cleaned[0] == '"' and cleaned[-1] == '"') or (cleaned[0] == "'" and cleaned[-1] == "'"):
            cleaned = cleaned[1:-1].strip()
    return cleaned


def clean_smtp_password(raw_pw, smtp_host=''):
    """Normalize SMTP password from .env (strips quotes/edge whitespace and Gmail 4x4 spacing)."""
    import re
    cleaned = clean_env_str(raw_pw, strip_quotes=True)
    if not cleaned:
        return ''
    if 'gmail' in (smtp_host or '').lower() and re.fullmatch(r'[A-Za-z0-9]{4}(?:\s+[A-Za-z0-9]{4}){3}', cleaned):
        cleaned = re.sub(r'\s+', '', cleaned)
    return cleaned


def get_lan_ip():
    """
    Dynamically determine the host machine's active local Wi-Fi / Ethernet / Hotspot IPv4 address.
    Filters out loopback (127.0.0.1), VirtualBox (192.168.56.x), and APIPA (169.254.x.x).
    Adapts in real-time if network changes between Wi-Fi and mobile hotspot.
    """
    import sys, subprocess, socket
    
    # 1. Explicit environment override
    env_ip = os.getenv('LAN_IP')
    if env_ip and env_ip != '0.0.0.0' and not env_ip.startswith(('127.', '192.168.56.', '169.254.')):
        return env_ip.strip()

    # 2. Quick UDP routing socket detection
    for target in [('8.8.8.8', 80), ('1.1.1.1', 80), ('10.255.255.255', 1)]:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.3)
            s.connect(target)
            ip = s.getsockname()[0]
            s.close()
            if ip and not ip.startswith(('127.', '192.168.56.', '169.254.')):
                return ip
        except Exception:
            pass

    # 3. Windows PowerShell NetIPAddress query (ordered by active interface metric)
    if sys.platform == 'win32':
        try:
            ps_cmd = "Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.InterfaceAlias -notlike '*Loopback*' -and $_.InterfaceAlias -notlike '*VirtualBox*' -and $_.IPAddress -notlike '169.254.*' } | Select-Object -ExpandProperty IPAddress"
            res = subprocess.run(['powershell', '-Command', ps_cmd], capture_output=True, text=True, timeout=2)
            if res.returncode == 0 and res.stdout.strip():
                lines = [l.strip() for l in res.stdout.strip().splitlines() if l.strip()]
                for ip in lines:
                    if ip and not ip.startswith(('127.', '192.168.56.', '169.254.')):
                        return ip
        except Exception:
            pass

    # 4. Hostname interface enumeration
    try:
        hostname = socket.gethostname()
        _, _, ip_list = socket.gethostbyname_ex(hostname)
        for ip in ip_list:
            if ip.startswith(('127.', '192.168.56.', '169.254.')):
                continue
            if ip.startswith(('192.168.', '10.', '172.')):
                return ip
    except Exception:
        pass

    return '127.0.0.1'


class Config:
    """Base configuration."""
    ENV = os.getenv('FLASK_ENV', 'development').strip().lower()
    IS_PRODUCTION = (ENV == 'production')

    SECRET_KEY = _resolve_secret_key(('SECRET_KEY',), 'flask-secret', is_production=IS_PRODUCTION)
    DEBUG = (
        (not IS_PRODUCTION)
        and os.getenv('FLASK_DEBUG', os.getenv('DEBUG', 'false')).strip().lower() in ('1', 'true', 'yes', 'on')
    )
    TESTING = False

    # Dynamic Network & Server Binding (LAN access / Dev Tunnel / Production)
    HOST = os.getenv('HOST', '0.0.0.0')
    PORT = int(os.getenv('PORT', 5000))
    LAN_IP = get_lan_ip()
    ATTENDEE_PORTAL_BASE_URL = normalize_base_url(os.getenv('ATTENDEE_PORTAL_BASE_URL', ''))
    EXTERNAL_BASE_URL = (
        normalize_base_url(os.getenv('EXTERNAL_BASE_URL', ''))
        or f"http://{get_lan_ip()}:{os.getenv('PORT', 5000)}"
    )

    # Trusted Reverse Proxies (empty by default; X-Forwarded-For is ignored unless remote_addr is trusted)
    TRUSTED_PROXIES = parse_trusted_proxies()

    # CORS, Cookie Security, Simulator & Vision Privacy Controls
    CORS_ALLOWED_ORIGINS = parse_cors_origins(
        is_production=IS_PRODUCTION,
        port=PORT,
        external_base_url=EXTERNAL_BASE_URL,
        attendee_portal_base_url=ATTENDEE_PORTAL_BASE_URL,
    )
    TELEMETRY_SIMULATOR_ENABLED = (
        (not IS_PRODUCTION)
        and os.getenv('TELEMETRY_SIMULATOR_ENABLED', 'true').strip().lower() in ('1', 'true', 'yes', 'on')
    )
    ALLOW_EXTERNAL_PATIENT_VISION = (
        os.getenv('ALLOW_EXTERNAL_PATIENT_VISION', 'false').strip().lower() in ('1', 'true', 'yes', 'on')
    )
    OPENROUTER_MODEL = os.getenv('OPENROUTER_MODEL', 'inclusionai/lingsante-3.1-air-vl').strip()
    OPENROUTER_MODEL_FALLBACK_ENABLED = False
    OPENROUTER_VISION_FALLBACK_MODELS = ''
    OPENROUTER_TEXT_FALLBACK_MODELS = ''
    OPENROUTER_MODEL_COOLDOWN_SECONDS = int(os.getenv('OPENROUTER_MODEL_COOLDOWN_SECONDS', 45))
    OPENROUTER_UNAVAILABLE_MODEL_TTL_SECONDS = int(os.getenv('OPENROUTER_UNAVAILABLE_MODEL_TTL_SECONDS', 3600))
    AI_DEMO_MODE_ENABLED = (
        (not IS_PRODUCTION)
        and os.getenv('AI_DEMO_MODE_ENABLED', 'false').strip().lower() in ('1', 'true', 'yes', 'on')
    )
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_SECURE = (
        IS_PRODUCTION
        or os.getenv('SESSION_COOKIE_SECURE', 'false').strip().lower() in ('1', 'true', 'yes', 'on')
    )
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = 'Lax'
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE

    # Database
    DB_HOST = os.getenv('DB_HOST', 'localhost')
    DB_PORT = int(os.getenv('DB_PORT', 3306))
    DB_USER = os.getenv('DB_USER', 'root')
    DB_PASSWORD = os.getenv('DB_PASSWORD', '')
    DB_NAME = os.getenv('DB_NAME', 'jeevan_setu')

    # JWT Authentication
    JWT_SECRET_KEY = _resolve_secret_key(('JWT_SECRET_KEY', 'JWT_SECRET', 'SECRET_KEY'), 'jwt-secret', is_production=IS_PRODUCTION)
    JWT_ACCESS_TOKEN_EXPIRES = int(os.getenv('JWT_ACCESS_TOKEN_EXPIRES', 86400))  # 24 hours
    JWT_ALGORITHM = 'HS256'
    PASSWORD_RESET_TIMEOUT = int(os.getenv('PASSWORD_RESET_TIMEOUT', 3600))  # 1 hour
    APP_BASE_URL = os.getenv('APP_BASE_URL', '')

    # Environment & Development Fallback Guardrails (Disabled by default; must be explicitly enabled in dev)
    DEV_MAIL_FALLBACK_ENABLED = (
        (not IS_PRODUCTION)
        and (ENV == 'development')
        and os.getenv('DEV_MAIL_FALLBACK_ENABLED', 'false').strip().lower() in ('1', 'true', 'yes', 'on')
    )
    DEMO_QUICK_FILL_ENABLED = (
        (not IS_PRODUCTION)
        and (ENV == 'development')
        and os.getenv('DEMO_QUICK_FILL_ENABLED', 'true').strip().lower() in ('1', 'true', 'yes', 'on')
    )
    DEMO_ROLE_CREDENTIALS = (
        {
            'doctor': [p for p in (os.getenv('DEMO_DOCTOR_PASSWORD', 'Doctor@123').strip(), 'doctor123') if p],
            'nurse': [p for p in (os.getenv('DEMO_NURSE_PASSWORD', 'Nurse@123').strip(), 'nurse123') if p],
            'admin': [p for p in (os.getenv('DEMO_ADMIN_PASSWORD', 'Admin@123').strip(), 'admin123') if p],
        }
        if (not IS_PRODUCTION and ENV == 'development')
        else {'doctor': [], 'nurse': [], 'admin': []}
    )
    DEV_MAIL_OUTBOX_DIR = os.path.join(_backend_dir, 'dev_mail_outbox')

    # Outbound Email (SMTP) Configuration (read exclusively from environment variables)
    SMTP_HOST = clean_env_str(os.getenv('SMTP_HOST', ''))
    SMTP_PORT = int(clean_env_str(os.getenv('SMTP_PORT', '587')) or 587)
    SMTP_USERNAME = clean_env_str(os.getenv('SMTP_USERNAME', ''))
    SMTP_PASSWORD = clean_smtp_password(os.getenv('SMTP_PASSWORD', ''), SMTP_HOST)
    SMTP_SENDER_EMAIL = clean_env_str(os.getenv('SMTP_SENDER_EMAIL', '')) or SMTP_USERNAME
    SMTP_SENDER_NAME = clean_env_str(os.getenv('SMTP_SENDER_NAME', 'Jeevan Setu Clinical Portal')) or 'Jeevan Setu Clinical Portal'
    SMTP_USE_TLS = clean_env_str(os.getenv('SMTP_USE_TLS', 'true')).lower() in ('1', 'true', 'yes', 'on')
    SMTP_USE_SSL = clean_env_str(os.getenv('SMTP_USE_SSL', 'false')).lower() in ('1', 'true', 'yes', 'on')
    try:
        SMTP_TIMEOUT = max(5, min(60, int(clean_env_str(os.getenv('SMTP_TIMEOUT', '15')) or 15)))
    except (TypeError, ValueError):
        SMTP_TIMEOUT = 15

    # Session
    SESSION_TYPE = 'filesystem'
    PERMANENT_SESSION_LIFETIME = 3600  # 1 hour

    # Logging
    LOG_DIR = os.path.join(os.path.dirname(__file__), 'logs')
    LOG_LEVEL = 'INFO'

    # Alert thresholds
    CRITICAL_EWS_THRESHOLD = 7
    HIGH_EWS_THRESHOLD = 5
    MEDIUM_EWS_THRESHOLD = 3

    # Transfer Waiting Period (Prolonged Ready-to-Transfer Alert Threshold)
    TRANSFER_WAITING_PERIOD_MINUTES = int(os.getenv('TRANSFER_WAITING_PERIOD_MINUTES', 120))  # 2 hours default

    # Scheduler
    VITALS_CHECK_INTERVAL_SECONDS = 300  # 5 minutes
    ALERT_CHECK_INTERVAL_SECONDS = 60    # 1 minute

    # Hospital Information (Permanent Clinical Reports & Official Documentation)
    HOSPITAL_NAME = os.getenv('HOSPITAL_NAME', 'JEEVAN SETU MULTISPECIALTY HOSPITAL')
    HOSPITAL_TAGLINE = os.getenv('HOSPITAL_TAGLINE', 'Intelligent Clinical Decision & Critical Care Transfer System')
    HOSPITAL_ADDRESS = os.getenv('HOSPITAL_ADDRESS', 'Jeevan Setu Medical Enclave, Health City, Sector 12')
    HOSPITAL_LOCATION = os.getenv('HOSPITAL_LOCATION', 'New Delhi, Delhi - 110029, India')
    HOSPITAL_PHONE = os.getenv('HOSPITAL_PHONE', '+91 11 2658 8500 / +91 1800 123 4567')
    HOSPITAL_EMAIL = os.getenv('HOSPITAL_EMAIL', 'clinical.reports@jeevansetu.org')
    HOSPITAL_WEBSITE = os.getenv('HOSPITAL_WEBSITE', 'www.jeevansetu.org')


class DevelopmentConfig(Config):
    """Development configuration (debug disabled by default unless FLASK_DEBUG/DEBUG=true)."""
    DEBUG = (
        os.getenv('FLASK_DEBUG', os.getenv('DEBUG', 'false')).strip().lower() in ('1', 'true', 'yes', 'on')
    )
    LOG_LEVEL = 'DEBUG'


class ProductionConfig(Config):
    """Production configuration."""
    DEBUG = False
    ENV = 'production'
    IS_PRODUCTION = True
    DEV_MAIL_FALLBACK_ENABLED = False
    DEMO_QUICK_FILL_ENABLED = False
    LOG_LEVEL = 'WARNING'


class TestingConfig(Config):
    """Testing configuration."""
    TESTING = True
    DEBUG = False
    ENV = 'testing'
    IS_PRODUCTION = False
    DEV_MAIL_FALLBACK_ENABLED = False
    DEMO_QUICK_FILL_ENABLED = False
    DB_NAME = 'jeevan_setu_test'
    LOG_LEVEL = 'DEBUG'


def validate_production_config(cfg_or_mapping):
    """
    Validate required production security settings.
    Raises RuntimeError with a safe message (never printing secret values) if:
    - DEBUG is enabled in production
    - SECRET_KEY or JWT_SECRET_KEY is missing, a known placeholder, or < 32 bytes
    - DEMO_QUICK_FILL_ENABLED or DEV_MAIL_FALLBACK_ENABLED is enabled in production
    """
    def _get(key, default=None):
        if isinstance(cfg_or_mapping, dict):
            return cfg_or_mapping.get(key, default)
        return getattr(cfg_or_mapping, key, default)

    env_val = str(_get('ENV', os.getenv('FLASK_ENV', 'development')) or '').strip().lower()
    is_prod = bool(_get('IS_PRODUCTION', False) or env_val == 'production')
    if not is_prod:
        return True

    if _get('DEBUG', False):
        raise RuntimeError("Production startup blocked: DEBUG mode must be disabled in production.")

    if _get('DEMO_QUICK_FILL_ENABLED', False):
        raise RuntimeError("Production startup blocked: DEMO_QUICK_FILL_ENABLED must be disabled in production.")

    if _get('DEV_MAIL_FALLBACK_ENABLED', False):
        raise RuntimeError("Production startup blocked: DEV_MAIL_FALLBACK_ENABLED must be disabled in production.")

    raw_secret = _get('SECRET_KEY')
    if raw_secret is None:
        raw_secret = os.getenv('SECRET_KEY', '').strip()
    else:
        raw_secret = str(raw_secret).strip()

    if not raw_secret or raw_secret in _INSECURE_SECRET_DEFAULTS or len(raw_secret.encode('utf-8')) < 32:
        raise RuntimeError(
            "Production startup blocked: SECRET_KEY is missing, uses a known default placeholder, "
            "or is shorter than 32 bytes."
        )

    raw_jwt = _get('JWT_SECRET_KEY')
    if raw_jwt is None:
        raw_jwt = (os.getenv('JWT_SECRET_KEY') or os.getenv('JWT_SECRET') or '').strip()
    else:
        raw_jwt = str(raw_jwt).strip()

    if not raw_jwt or raw_jwt in _INSECURE_SECRET_DEFAULTS or len(raw_jwt.encode('utf-8')) < 32:
        raise RuntimeError(
            "Production startup blocked: JWT_SECRET_KEY is missing, uses a known default placeholder, "
            "or is shorter than 32 bytes (256 bits required for HS256)."
        )

    raw_db_pw = _get('DB_PASSWORD')
    if raw_db_pw is None:
        raw_db_pw = os.getenv('DB_PASSWORD', '').strip()
    else:
        raw_db_pw = str(raw_db_pw).strip()

    if not raw_db_pw or raw_db_pw in _INSECURE_DB_PASSWORDS:
        raise RuntimeError(
            "Production startup blocked: DB_PASSWORD is missing or uses an insecure placeholder."
        )

    return True


# Configuration mapping
config_map = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'testing': TestingConfig,
    'default': DevelopmentConfig
}


def get_config():
    """Get configuration based on environment variable."""
    env = os.getenv('FLASK_ENV', 'development').strip().lower()
    if env == 'production':
        # Re-read raw env secrets for production validation so dev fallback hash isn't used
        ProductionConfig.SECRET_KEY = (os.getenv('SECRET_KEY') or '').strip()
        ProductionConfig.JWT_SECRET_KEY = (os.getenv('JWT_SECRET_KEY') or os.getenv('JWT_SECRET') or '').strip()
        ProductionConfig.DB_PASSWORD = (os.getenv('DB_PASSWORD') or '').strip()
        ProductionConfig.DEBUG = os.getenv('FLASK_DEBUG', os.getenv('DEBUG', 'false')).strip().lower() in ('1', 'true', 'yes', 'on')
        return ProductionConfig
    return config_map.get(env, DevelopmentConfig)
