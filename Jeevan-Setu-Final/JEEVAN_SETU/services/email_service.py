"""
services/email_service.py — Transactional Email Delivery Service (SMTP) & Safe Dev Fallback.

Reads SMTP settings strictly from environment / Config without hardcoding secrets.
Never logs raw reset tokens, full reset URLs, or SMTP credentials in ordinary logs.
"""

import base64
import html
import json
import logging
import os
import secrets
import smtplib
import socket
import ssl
import traceback
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr

from flask import current_app, has_app_context
from config import (
    get_config,
    clean_env_str,
    clean_smtp_password,
    normalize_base_url,
    reload_env_if_modified,
)

logger = logging.getLogger(__name__)


def mask_email(addr):
    """Return a privacy-preserving masked email identifier safe for structured logs."""
    raw = str(addr or '').strip()
    if '@' not in raw:
        return '[invalid-email]'
    local, _, domain = raw.partition('@')
    if len(local) <= 2:
        masked_local = (local[:1] or '*') + '***'
    else:
        masked_local = f"{local[0]}***{local[-1]}"
    return f"{masked_local}@{domain}"


class _StageError(Exception):
    """Internal wrapper carrying the exact SMTP transaction stage where an error occurred."""

    def __init__(self, stage, exc):
        super().__init__(str(exc))
        self.stage = stage
        self.exc = exc


class EmailService:
    """Environment-driven SMTP transactional email sender with strict dev-only outbox fallback."""

    @staticmethod
    def _get_smtp_settings():
        """Resolve and sanitize SMTP configuration from environment and Config (reloading .env if modified)."""
        reload_env_if_modified()
        cfg = get_config()
        raw_host = os.getenv('SMTP_HOST') if os.getenv('SMTP_HOST') is not None else getattr(cfg, 'SMTP_HOST', '')
        host = clean_env_str(raw_host)

        port_raw = os.getenv('SMTP_PORT') if os.getenv('SMTP_PORT') is not None else getattr(cfg, 'SMTP_PORT', 587)
        try:
            port = int(clean_env_str(port_raw) or 587)
        except (TypeError, ValueError):
            port = 587

        raw_user = os.getenv('SMTP_USERNAME') if os.getenv('SMTP_USERNAME') is not None else getattr(cfg, 'SMTP_USERNAME', '')
        username = clean_env_str(raw_user)

        raw_pw = os.getenv('SMTP_PASSWORD') if os.getenv('SMTP_PASSWORD') is not None else getattr(cfg, 'SMTP_PASSWORD', '')
        password = clean_smtp_password(raw_pw, host)

        raw_sender = os.getenv('SMTP_SENDER_EMAIL') if os.getenv('SMTP_SENDER_EMAIL') is not None else getattr(cfg, 'SMTP_SENDER_EMAIL', '')
        sender_email = clean_env_str(raw_sender) or username

        raw_name = os.getenv('SMTP_SENDER_NAME') if os.getenv('SMTP_SENDER_NAME') is not None else getattr(cfg, 'SMTP_SENDER_NAME', 'Jeevan Setu Clinical Portal')
        sender_name = clean_env_str(raw_name) or 'Jeevan Setu Clinical Portal'

        tls_env = os.getenv('SMTP_USE_TLS')
        use_tls = clean_env_str(tls_env).lower() in ('1', 'true', 'yes', 'on') if tls_env is not None else bool(getattr(cfg, 'SMTP_USE_TLS', True))
        ssl_env = os.getenv('SMTP_USE_SSL')
        use_ssl = clean_env_str(ssl_env).lower() in ('1', 'true', 'yes', 'on') if ssl_env is not None else bool(getattr(cfg, 'SMTP_USE_SSL', False))

        # Align SSL vs STARTTLS mode with standard ports so port 465 never opens plaintext
        # and port 587 STARTTLS never opens implicit SSL.
        if port == 465:
            use_ssl = True
            use_tls = False
        elif port == 587 and use_tls:
            use_ssl = False

        timeout_raw = os.getenv('SMTP_TIMEOUT') if os.getenv('SMTP_TIMEOUT') is not None else getattr(cfg, 'SMTP_TIMEOUT', 15)
        try:
            timeout = max(5, min(60, int(clean_env_str(timeout_raw) or 15)))
        except (TypeError, ValueError):
            timeout = 15

        reset_timeout_raw = (
            os.getenv('PASSWORD_RESET_TIMEOUT')
            if os.getenv('PASSWORD_RESET_TIMEOUT') is not None
            else getattr(cfg, 'PASSWORD_RESET_TIMEOUT', 3600)
        )
        try:
            password_reset_timeout = max(60, int(clean_env_str(reset_timeout_raw) or 3600))
        except (TypeError, ValueError):
            password_reset_timeout = 3600

        return {
            'host': host,
            'port': port,
            'username': username,
            'password': password or '',
            'sender_email': sender_email,
            'sender_name': sender_name,
            'use_tls': use_tls,
            'use_ssl': use_ssl,
            'timeout': timeout,
            'password_reset_timeout': password_reset_timeout,
        }

    @staticmethod
    def validate_smtp_config(settings=None):
        """
        Validate SMTP settings completeness without exposing secret values.
        Returns: (is_valid: bool, error_code: str, error_message: str, missing_fields: list[str])
        """
        s = settings or EmailService._get_smtp_settings()
        host = s.get('host') or ''
        sender_email = s.get('sender_email') or ''
        username = s.get('username') or ''
        password = s.get('password') or ''

        if not host and not username and not password:
            return (
                False,
                'unconfigured',
                'Outbound SMTP is not configured (missing SMTP_HOST and SMTP_SENDER_EMAIL).',
                ['SMTP_HOST', 'SMTP_SENDER_EMAIL'],
            )

        missing = []
        if not host:
            missing.append('SMTP_HOST')
        if not sender_email:
            missing.append('SMTP_SENDER_EMAIL')

        requires_auth = bool('gmail' in host.lower() or username or password)
        if requires_auth:
            if not username:
                missing.append('SMTP_USERNAME')
            if not password:
                missing.append('SMTP_PASSWORD')

        if missing:
            code = 'unconfigured_auth' if ('SMTP_USERNAME' in missing or 'SMTP_PASSWORD' in missing) else 'incomplete_config'
            return (
                False,
                code,
                f"Incomplete SMTP configuration; missing required setting(s): {', '.join(missing)}.",
                missing,
            )

        return True, 'ready', 'SMTP configuration verified.', []

    @staticmethod
    def is_smtp_configured():
        """Return True only when required SMTP host, sender, and (if required) auth credentials are present."""
        valid, _, _, _ = EmailService.validate_smtp_config()
        return valid

    @staticmethod
    def _scrub_secrets(text, settings):
        """Redact SMTP credentials and base64-encoded AUTH tokens before logging."""
        sanitized = str(text or '')
        pw = (settings or {}).get('password') or ''
        user = (settings or {}).get('username') or ''
        if pw:
            sanitized = sanitized.replace(pw, '***')
            try:
                b64_pw = base64.b64encode(pw.encode('utf-8')).decode('ascii')
                sanitized = sanitized.replace(b64_pw, '***')
            except Exception:
                pass
            if user:
                try:
                    plain_blob = base64.b64encode(f'\x00{user}\x00{pw}'.encode('utf-8')).decode('ascii')
                    sanitized = sanitized.replace(plain_blob, '***')
                except Exception:
                    pass
        return sanitized

    @staticmethod
    def _log_smtp_error(msg_text, exc, settings):
        """Log scrubbed SMTP diagnostics and traceback without leaking secrets."""
        tb_raw = ''.join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        safe_tb = EmailService._scrub_secrets(tb_raw, settings)
        safe_msg = EmailService._scrub_secrets(msg_text, settings)
        logger.error('%s\n%s', safe_msg, safe_tb)
        if has_app_context():
            try:
                current_app.logger.error('%s\n%s', safe_msg, safe_tb)
            except Exception:
                pass

    @staticmethod
    def _send_via_smtp_once(settings, msg, context, ipv4_only=False):
        """
        Execute single SMTP transaction tracking exact stage:
        connect -> ehlo_pre_tls -> starttls -> ehlo_post_tls -> auth -> send_message.
        """
        host = settings['host']
        port = settings['port']
        timeout_sec = settings['timeout']
        stage = 'connect'
        server = None

        try:
            logger.info(
                'SMTP connection initiated: host=%s port=%s ipv4_only=%s use_tls=%s use_ssl=%s',
                host,
                port,
                ipv4_only,
                settings['use_tls'],
                settings['use_ssl'],
            )
            if ipv4_only:
                addrs = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
                if not addrs:
                    raise OSError(f'No IPv4 address resolved for {host}:{port}')
                ipv4_addr = addrs[0][4][0]
                tcp_sock = socket.create_connection((ipv4_addr, port), timeout=timeout_sec)
                if settings['use_ssl']:
                    tls_sock = context.wrap_socket(tcp_sock, server_hostname=host)
                    server = smtplib.SMTP_SSL(host='', port=0, local_hostname='localhost', timeout=timeout_sec, context=context)
                    server.sock = tls_sock
                    server.file = tls_sock.makefile('rb')
                    server._host = host
                    code, resp = server.getreply()
                    if code != 220:
                        server.close()
                        raise smtplib.SMTPConnectError(code, resp)
                else:
                    server = smtplib.SMTP(host='', port=0, local_hostname='localhost', timeout=timeout_sec)
                    server.sock = tcp_sock
                    server.file = tcp_sock.makefile('rb')
                    server._host = host
                    code, resp = server.getreply()
                    if code != 220:
                        server.close()
                        raise smtplib.SMTPConnectError(code, resp)
            elif settings['use_ssl']:
                server = smtplib.SMTP_SSL(host, port, local_hostname='localhost', timeout=timeout_sec, context=context)
            else:
                server = smtplib.SMTP(host, port, local_hostname='localhost', timeout=timeout_sec)

            stage = 'ehlo_pre_tls'
            server.ehlo()

            if not settings['use_ssl'] and settings['use_tls']:
                stage = 'starttls'
                server.starttls(context=context)
                stage = 'ehlo_post_tls'
                server.ehlo()
                logger.info('SMTP STARTTLS negotiated successfully: host=%s port=%s', host, port)

            if settings['username'] and settings['password']:
                stage = 'auth'
                server.login(settings['username'], settings['password'])
                logger.info(
                    'SMTP authentication succeeded: host=%s port=%s account=%s',
                    host,
                    port,
                    mask_email(settings['username']),
                )

            stage = 'send_message'
            refused = server.send_message(msg)
            if refused:
                raise smtplib.SMTPRecipientsRefused(refused)
            logger.info(
                'Email successfully accepted by SMTP server: host=%s port=%s to=%s',
                host,
                port,
                mask_email(msg.get('To', '')),
            )
        except Exception as exc:
            raise _StageError(stage, exc) from exc
        finally:
            if server is not None:
                try:
                    server.quit()
                except Exception:
                    try:
                        server.close()
                    except Exception:
                        pass

    @staticmethod
    def _classify_smtp_error(stage, exc):
        """Map exact SMTP exception and protocol stage to structured error mode."""
        if isinstance(exc, smtplib.SMTPAuthenticationError):
            return 'auth_failed', 'SMTP server authentication failed.'
        if isinstance(exc, smtplib.SMTPSenderRefused):
            return 'sender_rejected', 'Mail server rejected the configured sender email address.'
        if isinstance(exc, smtplib.SMTPRecipientsRefused):
            return 'recipient_rejected', 'Mail server rejected the recipient email address.'
        if isinstance(exc, smtplib.SMTPNotSupportedError):
            return 'tls_unsupported', 'STARTTLS extension is not supported on configured port.'
        if isinstance(exc, ssl.SSLError):
            return 'tls_error', 'Secure TLS connection to mail server failed.'
        if isinstance(exc, (TimeoutError, socket.timeout)):
            return 'timeout', 'Mail server connection timed out.'
        if isinstance(exc, smtplib.SMTPServerDisconnected):
            if stage == 'connect':
                return 'banner_closed', 'Mail server closed the connection before completing the SMTP greeting.'
            if stage == 'starttls':
                return 'tls_error', 'Mail server disconnected during TLS negotiation.'
            if stage == 'auth':
                return 'auth_failed', 'Mail server disconnected during SMTP authentication.'
            return 'protocol_disconnected', 'Mail server unexpectedly disconnected during SMTP delivery.'
        if isinstance(exc, (smtplib.SMTPConnectError, OSError)):
            return 'connection_failed', 'Unable to connect to the mail server.'
        if isinstance(exc, smtplib.SMTPException):
            return 'smtp_error', 'SMTP protocol error while dispatching password reset email.'
        return 'failed', 'Failed to dispatch password reset email.'

    @staticmethod
    def _deliver_smtp_message(settings, msg):
        """Send an EmailMessage through configured SMTP with stage diagnostics and typed errors."""
        valid_cfg, cfg_code, cfg_msg, _ = EmailService.validate_smtp_config(settings)
        if not valid_cfg:
            logger.error('SMTP configuration invalid prior to send: code=%s detail=%s', cfg_code, cfg_msg)
            return False, cfg_code, cfg_msg

        if 'gmail' in settings['host'].lower() and settings['username'] and settings['sender_email'].lower() != settings['username'].lower():
            logger.warning('SMTP_SENDER_EMAIL differs from Gmail SMTP_USERNAME; Gmail may rewrite or reject unauthorized sender aliases.')

        context = ssl.create_default_context()
        can_retry_ipv4 = (
            getattr(smtplib.SMTP, '__module__', '') == 'smtplib'
            and settings['host'].lower() not in ('localhost', '127.0.0.1', '::1')
        )

        try:
            try:
                EmailService._send_via_smtp_once(settings, msg, context, ipv4_only=False)
            except _StageError as stage_err:
                # Safe to retry over explicit IPv4 at any pre-transmission stage when dual-stack/IPv6 drops
                if (
                    stage_err.stage in ('connect', 'ehlo_pre_tls', 'starttls', 'ehlo_post_tls', 'auth')
                    and can_retry_ipv4
                    and isinstance(stage_err.exc, (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, TimeoutError, socket.timeout, OSError))
                    and not isinstance(stage_err.exc, (ssl.SSLError, smtplib.SMTPAuthenticationError))
                ):
                    logger.warning(
                        'SMTP stage=%s to %s:%s disconnected/failed (%s); retrying once via IPv4.',
                        stage_err.stage,
                        settings['host'],
                        settings['port'],
                        type(stage_err.exc).__name__,
                    )
                    EmailService._send_via_smtp_once(settings, msg, context, ipv4_only=True)
                else:
                    raise

            logger.info('Transactional email dispatched via SMTP host=%s port=%s.', settings['host'], settings['port'])
            return True, 'sent', 'Password reset email dispatched.'
        except _StageError as stage_err:
            orig_exc = stage_err.exc
            mode, safe_msg = EmailService._classify_smtp_error(stage_err.stage, orig_exc)
            detail_text = EmailService._scrub_secrets(str(orig_exc), settings)
            EmailService._log_smtp_error(
                f"SMTP failure [stage={stage_err.stage}] host={settings['host']} port={settings['port']} ({type(orig_exc).__name__}: {detail_text})",
                orig_exc,
                settings,
            )
            return False, mode, safe_msg
        except Exception as exc:
            EmailService._log_smtp_error(
                f"Unexpected SMTP failure ({type(exc).__name__})",
                exc,
                settings,
            )
            return False, 'failed', 'Failed to dispatch password reset email.'

    @staticmethod
    def is_dev_fallback_allowed():
        """
        Return True strictly when running in development mode, NOT production,
        and DEV_MAIL_FALLBACK_ENABLED is explicitly enabled.
        Cannot activate in production under any circumstance.
        """
        cfg = get_config()
        if getattr(cfg, 'IS_PRODUCTION', False):
            return False

        if has_app_context():
            if current_app.config.get('IS_PRODUCTION') or str(current_app.config.get('ENV', '')).lower() == 'production':
                return False
            app_env = str(current_app.config.get('ENV', getattr(cfg, 'ENV', 'development'))).strip().lower()
            if app_env != 'development':
                return False
            if 'DEV_MAIL_FALLBACK_ENABLED' in current_app.config:
                return bool(current_app.config.get('DEV_MAIL_FALLBACK_ENABLED'))

        env_var = os.getenv('FLASK_ENV')
        resolved_env = (env_var if env_var is not None else getattr(cfg, 'ENV', 'development')).strip().lower()
        if resolved_env != 'development':
            return False

        fallback_flag = os.getenv('DEV_MAIL_FALLBACK_ENABLED')
        if fallback_flag is not None:
            return fallback_flag.strip().lower() in ('1', 'true', 'yes', 'on')
        return bool(getattr(cfg, 'DEV_MAIL_FALLBACK_ENABLED', False))

    @staticmethod
    def get_dev_outbox_dir():
        """Return directory path for local development email sink previews."""
        cfg = get_config()
        override = os.getenv('DEV_MAIL_OUTBOX_DIR')
        if override:
            return override.strip()
        return getattr(cfg, 'DEV_MAIL_OUTBOX_DIR', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'dev_mail_outbox'))

    @staticmethod
    def _is_loopback_host_or_url(val):
        if not val:
            return True
        lowered = str(val).strip().lower()
        for prefix in ('http://', 'https://'):
            if lowered.startswith(prefix):
                lowered = lowered[len(prefix):]
        host_part = lowered.split('/', 1)[0]
        return host_part.startswith(('localhost', '127.0.0.1', '::1', '[::1]', '0.0.0.0'))

    @staticmethod
    def resolve_reset_base_url(req=None):
        """
        Resolve external base URL dynamically for password-reset links.
        Precedence:
        1. Explicit `APP_BASE_URL` (environment or Flask app.config)
        2. Active non-loopback request host / X-Forwarded-Host / trusted Origin-Referer (e.g. VS Code Dev Tunnel or reverse proxy)
        3. Configured `ATTENDEE_PORTAL_BASE_URL` (non-loopback)
        4. Configured `EXTERNAL_BASE_URL` (non-loopback)
        5. Local request host fallback (`http://127.0.0.1:5000`)
        """
        from urllib.parse import urlsplit
        reload_env_if_modified()
        cfg = get_config()

        app_base = ''
        if has_app_context():
            app_base = current_app.config.get('APP_BASE_URL', '') or ''
        if not app_base:
            app_base = os.getenv('APP_BASE_URL') or getattr(cfg, 'APP_BASE_URL', '') or ''
        norm_app_base = normalize_base_url(app_base)
        if norm_app_base:
            return norm_app_base

        if req is not None:
            fwd_host = (req.headers.get('X-Forwarded-Host') or '').split(',')[0].strip()
            fwd_proto = (req.headers.get('X-Forwarded-Proto') or '').split(',')[0].strip().lower()
            if fwd_host and not EmailService._is_loopback_host_or_url(fwd_host):
                proto = 'https' if '.devtunnels.ms' in fwd_host.lower() else (
                    fwd_proto if fwd_proto in ('http', 'https') else (req.scheme or 'http')
                )
                return f"{proto}://{fwd_host}".rstrip('/')

            # When VS Code Dev Tunnel relays to localhost:5000, Origin/Referer carries the public tunnel origin
            try:
                from utils.security import is_origin_allowed
                for hdr_name in ('Origin', 'Referer'):
                    hdr_val = (req.headers.get(hdr_name) or '').strip()
                    if hdr_val:
                        parsed = urlsplit(hdr_val)
                        if parsed.scheme in ('http', 'https') and parsed.netloc:
                            candidate_origin = f"{parsed.scheme}://{parsed.netloc}".rstrip('/')
                            if not EmailService._is_loopback_host_or_url(candidate_origin) and is_origin_allowed(candidate_origin):
                                return candidate_origin
            except Exception:
                pass

            req_host = (getattr(req, 'host', '') or '').strip()
            if req_host and not EmailService._is_loopback_host_or_url(req_host):
                proto = 'https' if '.devtunnels.ms' in req_host.lower() else (
                    fwd_proto if fwd_proto in ('http', 'https') else (getattr(req, 'scheme', '') or 'http')
                )
                return f"{proto}://{req_host}".rstrip('/')

        att_base = ''
        if has_app_context():
            att_base = current_app.config.get('ATTENDEE_PORTAL_BASE_URL', '') or ''
        if not att_base:
            att_base = os.getenv('ATTENDEE_PORTAL_BASE_URL') or getattr(cfg, 'ATTENDEE_PORTAL_BASE_URL', '') or ''
        norm_att = normalize_base_url(att_base)
        if norm_att and not EmailService._is_loopback_host_or_url(norm_att):
            return norm_att

        ext_base = ''
        if has_app_context():
            ext_base = current_app.config.get('EXTERNAL_BASE_URL', '') or ''
        if not ext_base:
            ext_base = os.getenv('EXTERNAL_BASE_URL') or getattr(cfg, 'EXTERNAL_BASE_URL', '') or ''
        norm_ext = normalize_base_url(ext_base)
        if norm_ext and not EmailService._is_loopback_host_or_url(norm_ext) and '192.168.1.3' not in norm_ext:
            return norm_ext

        if req is not None:
            host_url = (getattr(req, 'host_url', '') or getattr(req, 'url_root', '') or '').strip().rstrip('/')
            if host_url and '0.0.0.0' not in host_url:
                return host_url
        return 'http://127.0.0.1:5000'

    @staticmethod
    def build_password_reset_message(recipient_email, recipient_name, reset_url, expires_minutes=60, sender_email='noreply@jeevansetu.local', sender_name='Jeevan Setu Clinical Portal'):
        """Compose branded multipart plain-text and HTML password reset EmailMessage."""
        display_name = (recipient_name or 'Clinical User').strip()
        safe_name = html.escape(display_name)
        safe_url = html.escape(reset_url, quote=True)
        expires_label = f"{max(1, int(expires_minutes))} minutes"

        msg = EmailMessage()
        msg['Subject'] = 'Jeevan Setu — Password Reset Instructions'
        msg['From'] = formataddr((sender_name, sender_email))
        msg['To'] = recipient_email

        plain_body = (
            f"Hello {display_name},\n\n"
            "We received a request to reset the password for your Jeevan Setu Clinical Portal account.\n\n"
            f"Use the secure single-use link below to choose a new password (expires in {expires_label}):\n"
            f"{reset_url}\n\n"
            "Security Notice:\n"
            "- This link can only be used once and will expire automatically.\n"
            "- If you did not request a password reset, please ignore this email; your password has not been changed.\n"
            "- Never forward this link or share your credentials with anyone.\n\n"
            "— Jeevan Setu Security Gateway"
        )

        html_body = f"""<!DOCTYPE html>
<html lang="en">
<body style="margin:0;padding:24px;background:#f4f7ff;font-family:Arial,Helvetica,sans-serif;color:#111c2d;">
  <div style="max-width:560px;margin:0 auto;background:#ffffff;border:1px solid #d8e3fb;border-radius:12px;overflow:hidden;box-shadow:0 4px 16px rgba(17,28,45,0.06);">
    <div style="background:linear-gradient(135deg,#004ac6 0%,#2563eb 100%);color:#ffffff;padding:22px 24px;">
      <h1 style="margin:0;font-size:20px;font-weight:700;letter-spacing:-0.01em;">Jeevan Setu</h1>
      <p style="margin:4px 0 0;font-size:12px;opacity:0.9;">Clinical Decision &amp; Critical Care Transfer Portal</p>
    </div>
    <div style="padding:24px;font-size:14px;line-height:1.6;">
      <p style="margin-top:0;">Hello <strong>{safe_name}</strong>,</p>
      <p>We received a request to reset the password associated with your Jeevan Setu account.</p>
      <p style="margin:24px 0;">
        <a href="{safe_url}"
           style="display:inline-block;background:#004ac6;color:#ffffff;text-decoration:none;font-weight:700;padding:12px 24px;border-radius:8px;">
          Reset Your Password
        </a>
      </p>
      <div style="background:#f0f3ff;border:1px solid #dbe1ff;border-radius:8px;padding:12px 14px;margin-bottom:16px;font-size:13px;color:#111c2d;">
        <strong>Expiration Notice:</strong> This password reset link is valid for <strong>{expires_label}</strong> and can only be used once.
      </div>
      <p style="font-size:13px;color:#434655;">
        If the button above does not open, copy and paste this URL into your browser:
      </p>
      <p style="font-size:12px;word-break:break-all;background:#f9f9ff;border:1px solid #d8e3fb;padding:10px;border-radius:6px;color:#111c2d;">
        {safe_url}
      </p>
      <hr style="border:none;border-top:1px solid #e7eeff;margin:20px 0;">
      <p style="font-size:12px;color:#434655;margin-bottom:0;">
        <strong>Didn&rsquo;t request this?</strong> If you did not request a password reset, you can safely ignore this email. Your existing password remains unchanged, and no action is needed. If you suspect unauthorized activity, notify your hospital system administrator.
      </p>
    </div>
  </div>
</body>
</html>"""

        msg.set_content(plain_body)
        msg.add_alternative(html_body, subtype='html')
        return msg, plain_body, html_body

    @staticmethod
    def _write_dev_mail_preview(recipient_email, recipient_name, msg, plain_body, html_body):
        """Write rendered email preview into local dev_mail_outbox without logging tokens."""
        outbox_dir = EmailService.get_dev_outbox_dir()
        os.makedirs(outbox_dir, exist_ok=True)

        stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        suffix = secrets.token_hex(4)
        base_name = f"reset_{stamp}_{suffix}"

        eml_path = os.path.join(outbox_dir, f"{base_name}.eml")
        html_path = os.path.join(outbox_dir, f"{base_name}.html")
        latest_html_path = os.path.join(outbox_dir, "latest_reset_preview.html")
        latest_meta_path = os.path.join(outbox_dir, "latest_reset_preview.json")

        with open(eml_path, 'wb') as f:
            f.write(msg.as_bytes())
        with open(html_path, 'w', encoding='utf-8') as f:
            f.write(html_body)
        with open(latest_html_path, 'w', encoding='utf-8') as f:
            f.write(html_body)

        meta_record = {
            'id': base_name,
            'created_at': datetime.now().isoformat(),
            'to': recipient_email,
            'recipient_name': recipient_name or 'Clinical User',
            'subject': msg['Subject'],
            'text_body': plain_body,
            'html_file': f"{base_name}.html",
        }
        item_meta_path = os.path.join(outbox_dir, f"{base_name}.json")
        with open(item_meta_path, 'w', encoding='utf-8') as f:
            json.dump(meta_record, f, indent=2)
        with open(latest_meta_path, 'w', encoding='utf-8') as f:
            json.dump(meta_record, f, indent=2)

        domain_hint = recipient_email.split('@')[-1] if '@' in recipient_email else 'local'
        logger.info(
            'Development mail preview written to local dev_mail_outbox (%s.html) for domain=%s.',
            base_name,
            domain_hint,
        )
        return base_name

    @staticmethod
    def _enrich_preview_record(record, outbox_dir, redact_sensitive=True):
        """Attach metadata for dev preview rendering while redacting raw reset tokens by default."""
        import re
        enriched = dict(record or {})
        text_body = enriched.get('text_body') or ''
        token_url_re = re.compile(r'(https?://[^\s"\'<>]+/reset-password\?token=)([A-Za-z0-9_\-]+)')

        if redact_sensitive:
            enriched['reset_url'] = None
            enriched['text_body'] = token_url_re.sub(r'\1[REDACTED_RESET_TOKEN]', text_body)
            enriched['html_body'] = None
        else:
            m = token_url_re.search(text_body)
            if not enriched.get('reset_url') and m:
                enriched['reset_url'] = m.group(0)
            html_file = enriched.get('html_file')
            if html_file:
                safe_name = os.path.basename(html_file)
                candidate = os.path.join(outbox_dir, safe_name)
                if os.path.isfile(candidate):
                    try:
                        with open(candidate, 'r', encoding='utf-8') as hf:
                            enriched['html_body'] = hf.read()
                    except Exception:
                        pass
        return enriched

    @staticmethod
    def get_dev_mail_previews(limit=5, redact_sensitive=True):
        """
        Return recent local development email previews newest-first.
        Hard-blocked outside development mode. Redacts raw reset tokens by default.
        """
        if not EmailService.is_dev_fallback_allowed():
            return []
        outbox_dir = EmailService.get_dev_outbox_dir()
        if not os.path.isdir(outbox_dir):
            return []

        max_items = max(1, int(limit))
        previews = []
        json_files = sorted(
            [
                f for f in os.listdir(outbox_dir)
                if f.endswith('.json') and f != 'latest_reset_preview.json'
            ],
            reverse=True
        )
        for fname in json_files[:max_items]:
            fpath = os.path.join(outbox_dir, fname)
            try:
                with open(fpath, 'r', encoding='utf-8') as f:
                    previews.append(EmailService._enrich_preview_record(json.load(f), outbox_dir, redact_sensitive=redact_sensitive))
            except Exception:
                continue

        if not previews:
            latest_meta_path = os.path.join(outbox_dir, "latest_reset_preview.json")
            if os.path.isfile(latest_meta_path):
                try:
                    with open(latest_meta_path, 'r', encoding='utf-8') as f:
                        previews.append(EmailService._enrich_preview_record(json.load(f), outbox_dir, redact_sensitive=redact_sensitive))
                except Exception:
                    return []
        return previews[:max_items]

    @staticmethod
    def send_password_reset_email(recipient_email, recipient_name, reset_url, expires_minutes=60):
        """
        Dispatch password reset instructions via SMTP or local dev-only outbox fallback.

        Returns:
            (delivered: bool, delivery_mode: str, status_message: str)
            delivery_mode in {'sent', 'dev_preview', 'failed', 'unconfigured'}
        Never logs reset tokens, full reset URLs, or SMTP credentials.
        """
        if not recipient_email or not reset_url:
            return False, 'failed', 'Recipient email and reset link are required.'

        settings = EmailService._get_smtp_settings()
        smtp_ready, cfg_code, cfg_msg, _ = EmailService.validate_smtp_config(settings)

        logger.info(
            'EmailService.send_password_reset_email invoked: to=%s smtp_ready=%s host=%s port=%s',
            mask_email(recipient_email),
            smtp_ready,
            settings.get('host') or '[unset]',
            settings.get('port'),
        )

        sender_email = settings['sender_email'] or 'dev-noreply@jeevansetu.local'
        sender_name = settings['sender_name'] or 'Jeevan Setu Clinical Portal'
        msg, plain_body, html_body = EmailService.build_password_reset_message(
            recipient_email=recipient_email,
            recipient_name=recipient_name,
            reset_url=reset_url,
            expires_minutes=expires_minutes,
            sender_email=sender_email,
            sender_name=sender_name,
        )

        if not smtp_ready:
            if cfg_code == 'unconfigured' and EmailService.is_dev_fallback_allowed():
                EmailService._write_dev_mail_preview(recipient_email, recipient_name, msg, plain_body, html_body)
                return True, 'dev_preview', 'Development mail preview saved to local dev_mail_outbox.'
            logger.warning(
                'SMTP configuration cannot send email (code=%s): %s',
                cfg_code,
                cfg_msg,
            )
            return False, cfg_code, cfg_msg

        return EmailService._deliver_smtp_message(settings, msg)

    @staticmethod
    def run_smtp_diagnostics(send_test_email=False, recipient_email=None):
        """
        Execute a secure, step-by-step independent SMTP diagnostic check:
        1. Environment configuration loaded
        2. SMTP host reachable (DNS + TCP)
        3. SMTP connection & EHLO greeting successful
        4. TLS negotiation (STARTTLS / SSL) successful
        5. Authentication successful
        6. Optional test email accepted by SMTP server

        Never exposes passwords or secret values in return data or logs.
        """
        settings = EmailService._get_smtp_settings()
        valid_cfg, cfg_code, cfg_msg, missing_fields = EmailService.validate_smtp_config(settings)

        checks = {
            'config_loaded': {
                'passed': valid_cfg,
                'status': cfg_code,
                'detail': cfg_msg,
                'missing_fields': missing_fields,
            },
            'host_reachable': {'passed': False, 'detail': 'Not executed'},
            'connection_successful': {'passed': False, 'detail': 'Not executed'},
            'tls_negotiation_successful': {'passed': False, 'detail': 'Not executed'},
            'authentication_successful': {'passed': False, 'detail': 'Not executed'},
            'test_email_accepted': {
                'passed': False if send_test_email else None,
                'detail': 'Pending' if send_test_email else 'Skipped (send_test_email=false)',
            },
        }

        config_summary = {
            'smtp_host': settings['host'],
            'smtp_port': settings['port'],
            'smtp_username_masked': mask_email(settings['username']) if settings['username'] else '',
            'smtp_password_configured': bool(settings['password']),
            'smtp_sender_email_masked': mask_email(settings['sender_email']) if settings['sender_email'] else '',
            'smtp_sender_name': settings['sender_name'],
            'smtp_use_tls': settings['use_tls'],
            'smtp_use_ssl': settings['use_ssl'],
            'password_reset_timeout': settings['password_reset_timeout'],
        }

        if not valid_cfg:
            return {
                'overall_success': False,
                'error_category': cfg_code,
                'message': cfg_msg,
                'config': config_summary,
                'checks': checks,
            }

        host = settings['host']
        port = settings['port']
        timeout_sec = settings['timeout']
        context = ssl.create_default_context()

        # Step 2: DNS + TCP reachability (preferring IPv4 fallback if dual-stack fails)
        resolved_ip = None
        try:
            addrs = socket.getaddrinfo(host, port, socket.AF_UNSPEC, socket.SOCK_STREAM)
            if not addrs:
                raise OSError(f'DNS resolution returned no addresses for {host}')
            last_sock_err = None
            for family, socktype, proto, _, sockaddr in addrs:
                try:
                    with socket.socket(family, socktype, proto) as probe_sock:
                        probe_sock.settimeout(timeout_sec)
                        probe_sock.connect(sockaddr)
                        resolved_ip = sockaddr[0]
                        break
                except OSError as se:
                    last_sock_err = se
            if not resolved_ip:
                raise last_sock_err or OSError(f'Unable to establish TCP connection to {host}:{port}')
            checks['host_reachable'] = {
                'passed': True,
                'detail': f'TCP reachable at {host}:{port}',
            }
        except Exception as exc:
            safe_err = EmailService._scrub_secrets(str(exc), settings)
            checks['host_reachable'] = {'passed': False, 'detail': safe_err}
            logger.error('SMTP diagnostic host reachability failed for %s:%s: %s', host, port, safe_err)
            return {
                'overall_success': False,
                'error_category': 'connection_failed',
                'message': 'Unable to reach configured SMTP host/port.',
                'config': config_summary,
                'checks': checks,
            }

        # Steps 3-6: SMTP session -> STARTTLS -> AUTH -> optional test message
        server = None
        stage = 'connect'
        try:
            if settings['use_ssl']:
                server = smtplib.SMTP_SSL(host, port, local_hostname='localhost', timeout=timeout_sec, context=context)
                server.ehlo()
                checks['connection_successful'] = {'passed': True, 'detail': f'Connected over implicit TLS to {host}:{port}'}
                checks['tls_negotiation_successful'] = {'passed': True, 'detail': 'Implicit SSL/TLS session established'}
            else:
                server = smtplib.SMTP(host, port, local_hostname='localhost', timeout=timeout_sec)
                stage = 'ehlo_pre_tls'
                code_ehlo, _ = server.ehlo()
                checks['connection_successful'] = {'passed': True, 'detail': f'SMTP greeting & EHLO succeeded (HTTP/SMTP {code_ehlo})'}

                if settings['use_tls']:
                    stage = 'starttls'
                    code_tls, _ = server.starttls(context=context)
                    stage = 'ehlo_post_tls'
                    server.ehlo()
                    checks['tls_negotiation_successful'] = {
                        'passed': True,
                        'detail': f'STARTTLS negotiated successfully (code {code_tls})',
                    }
                else:
                    checks['tls_negotiation_successful'] = {
                        'passed': True,
                        'detail': 'STARTTLS disabled by configuration',
                    }

            if settings['username'] and settings['password']:
                stage = 'auth'
                code_auth, _ = server.login(settings['username'], settings['password'])
                checks['authentication_successful'] = {
                    'passed': True,
                    'detail': f'SMTP authentication accepted (code {code_auth})',
                }
            else:
                checks['authentication_successful'] = {
                    'passed': True,
                    'detail': 'No SMTP authentication configured',
                }

            if send_test_email:
                stage = 'send_message'
                target_recipient = (recipient_email or settings['sender_email']).strip()
                test_msg = EmailMessage()
                test_msg['Subject'] = 'Jeevan Setu — SMTP Diagnostic Verification'
                test_msg['From'] = formataddr((settings['sender_name'], settings['sender_email']))
                test_msg['To'] = target_recipient
                now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                test_msg.set_content(
                    "Jeevan Setu SMTP Diagnostic Verification\n\n"
                    f"Timestamp: {now_str}\n"
                    f"SMTP Host: {host}:{port}\n"
                    f"Transport Security: {'STARTTLS' if settings['use_tls'] else ('SSL' if settings['use_ssl'] else 'Plain')}\n\n"
                    "Outbound email delivery for password resets is operational."
                )
                refused = server.send_message(test_msg)
                if refused:
                    raise smtplib.SMTPRecipientsRefused(refused)
                checks['test_email_accepted'] = {
                    'passed': True,
                    'detail': f'Test email accepted by SMTP server for {mask_email(target_recipient)}',
                }
                logger.info(
                    'SMTP diagnostic test email accepted: host=%s port=%s recipient=%s',
                    host,
                    port,
                    mask_email(target_recipient),
                )

            return {
                'overall_success': True,
                'error_category': None,
                'message': (
                    'All SMTP diagnostic checks passed and test email was accepted by the SMTP server.'
                    if send_test_email
                    else 'All SMTP connection, STARTTLS, and authentication checks passed.'
                ),
                'config': config_summary,
                'checks': checks,
            }
        except Exception as exc:
            err_mode, safe_summary = EmailService._classify_smtp_error(stage, exc)
            safe_detail = EmailService._scrub_secrets(str(exc), settings)
            if stage in ('connect', 'ehlo_pre_tls'):
                checks['connection_successful'] = {'passed': False, 'detail': safe_detail}
            elif stage in ('starttls', 'ehlo_post_tls'):
                checks['tls_negotiation_successful'] = {'passed': False, 'detail': safe_detail}
            elif stage == 'auth':
                checks['authentication_successful'] = {'passed': False, 'detail': safe_detail}
            elif stage == 'send_message':
                checks['test_email_accepted'] = {'passed': False, 'detail': safe_detail}

            EmailService._log_smtp_error(
                f"SMTP diagnostic failure [stage={stage}] host={host} port={port} ({type(exc).__name__}: {safe_detail})",
                exc,
                settings,
            )
            return {
                'overall_success': False,
                'error_category': err_mode,
                'failed_stage': stage,
                'message': safe_summary,
                'config': config_summary,
                'checks': checks,
            }
        finally:
            if server is not None:
                try:
                    server.quit()
                except Exception:
                    try:
                        server.close()
                    except Exception:
                        pass
