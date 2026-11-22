"""
config.py — Application configuration and database settings.
"""

import os
from dotenv import load_dotenv

# Canonical project root .env resolution (Jeevan-Setu-Final/.env)
_backend_dir = os.path.dirname(os.path.abspath(__file__))
_root_dir = os.path.dirname(_backend_dir)
_root_env = os.path.join(_root_dir, '.env')
_backend_env = os.path.join(_backend_dir, '.env')

if os.path.isfile(_root_env):
    load_dotenv(_root_env, override=True)
elif os.path.isfile(_backend_env):
    load_dotenv(_backend_env, override=True)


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
    SECRET_KEY = os.getenv('SECRET_KEY', 'jeevan-setu-secret-key-change-in-production')
    DEBUG = False
    TESTING = False

    # Dynamic Network & Server Binding (LAN access for mobile testing)
    HOST = os.getenv('HOST', '0.0.0.0')
    PORT = int(os.getenv('PORT', 5000))
    LAN_IP = get_lan_ip()
    EXTERNAL_BASE_URL = os.getenv('EXTERNAL_BASE_URL') or f"http://{get_lan_ip()}:{os.getenv('PORT', 5000)}"

    # Database
    DB_HOST = os.getenv('DB_HOST', 'localhost')
    DB_PORT = int(os.getenv('DB_PORT', 3306))
    DB_USER = os.getenv('DB_USER', 'root')
    DB_PASSWORD = os.getenv('DB_PASSWORD', '')
    DB_NAME = os.getenv('DB_NAME', 'jeevan_setu')

    # JWT Authentication
    JWT_SECRET_KEY = os.getenv('JWT_SECRET_KEY', SECRET_KEY)
    JWT_ACCESS_TOKEN_EXPIRES = int(os.getenv('JWT_ACCESS_TOKEN_EXPIRES', 86400))  # 24 hours
    JWT_ALGORITHM = 'HS256'
    PASSWORD_RESET_TIMEOUT = int(os.getenv('PASSWORD_RESET_TIMEOUT', 3600))  # 1 hour
    APP_BASE_URL = os.getenv('APP_BASE_URL', '')

    # Environment & Development Fallback Guardrails
    ENV = os.getenv('FLASK_ENV', 'development').strip().lower()
    IS_PRODUCTION = (ENV == 'production')
    DEV_MAIL_FALLBACK_ENABLED = (
        (not IS_PRODUCTION)
        and (ENV == 'development')
        and os.getenv('DEV_MAIL_FALLBACK_ENABLED', 'true').strip().lower() in ('1', 'true', 'yes', 'on')
    )
    DEMO_QUICK_FILL_ENABLED = (
        (not IS_PRODUCTION)
        and (ENV == 'development')
        and os.getenv('DEMO_QUICK_FILL_ENABLED', 'true').strip().lower() in ('1', 'true', 'yes', 'on')
    )
    DEMO_ROLE_CREDENTIALS = {
        'doctor': [p for p in (os.getenv('DEMO_DOCTOR_PASSWORD', 'Doctor@123'), 'doctor123') if p],
        'nurse': [p for p in (os.getenv('DEMO_NURSE_PASSWORD', 'Nurse@123'), 'nurse123') if p],
        'admin': [p for p in (os.getenv('DEMO_ADMIN_PASSWORD', 'Admin@123'), 'admin123') if p],
    }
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
    """Development configuration."""
    DEBUG = True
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
    ENV = 'testing'
    IS_PRODUCTION = False
    DEV_MAIL_FALLBACK_ENABLED = False
    DB_NAME = 'jeevan_setu_test'
    LOG_LEVEL = 'DEBUG'


# Configuration mapping
config_map = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'testing': TestingConfig,
    'default': DevelopmentConfig
}


def get_config():
    """Get configuration based on environment variable."""
    env = os.getenv('FLASK_ENV', 'development')
    return config_map.get(env, DevelopmentConfig)
