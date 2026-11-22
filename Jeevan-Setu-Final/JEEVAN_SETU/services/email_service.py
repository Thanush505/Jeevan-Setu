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
from config import get_config, clean_env_str, clean_smtp_password

logger = logging.getLogger(__name__)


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
        """Resolve and sanitize SMTP configuration from environment and Config."""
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
        }

    @staticmethod
    def is_smtp_configured():
        """Return True only when required SMTP host and sender email are present."""
        settings = EmailService._get_smtp_settings()
        return bool(settings['host'] and settings['sender_email'])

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

            if settings['username'] and settings['password']:
                stage = 'auth'
                server.login(settings['username'], settings['password'])

            stage = 'send_message'
            server.send_message(msg)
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
        if settings['username'] and not settings['password']:
            logger.error('SMTP authentication credentials incomplete (missing SMTP_PASSWORD).')
            return False, 'unconfigured_auth', 'SMTP credentials are incomplete.'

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
                if (
                    stage_err.stage == 'connect'
                    and can_retry_ipv4
                    and isinstance(stage_err.exc, (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, OSError))
                    and not isinstance(stage_err.exc, ssl.SSLError)
                ):
                    logger.warning(
                        'Initial SMTP connect stage to %s:%s failed (%s); retrying via IPv4.',
                        settings['host'], settings['port'], type(stage_err.exc).__name__,
                    )
                    EmailService._send_via_smtp_once(settings, msg, context, ipv4_only=True)
                else:
                    raise

            logger.info('Password reset email dispatched via configured SMTP host=%s port=%s.', settings['host'], settings['port'])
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
        Return True strictly when running in development mode and NOT production.
        Cannot activate in production under any circumstance.
        """
        env_var = os.getenv('FLASK_ENV')
        cfg = get_config()
        resolved_env = (env_var if env_var is not None else getattr(cfg, 'ENV', 'development')).strip().lower()
        if resolved_env != 'development':
            return False

        if getattr(cfg, 'IS_PRODUCTION', False):
            return False

        if has_app_context():
            if current_app.config.get('IS_PRODUCTION') or current_app.config.get('ENV') == 'production':
                return False

        fallback_flag = os.getenv('DEV_MAIL_FALLBACK_ENABLED')
        if fallback_flag is not None:
            return fallback_flag.strip().lower() in ('1', 'true', 'yes', 'on')
        return bool(getattr(cfg, 'DEV_MAIL_FALLBACK_ENABLED', True))

    @staticmethod
    def get_dev_outbox_dir():
        """Return directory path for local development email sink previews."""
        cfg = get_config()
        override = os.getenv('DEV_MAIL_OUTBOX_DIR')
        if override:
            return override.strip()
        return getattr(cfg, 'DEV_MAIL_OUTBOX_DIR', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'dev_mail_outbox'))

    @staticmethod
    def resolve_reset_base_url(req=None):
        """
        Resolve external base URL dynamically for email links.
        Respects APP_BASE_URL override, reverse-proxy X-Forwarded-* headers,
        or the active HTTP/HTTPS request host (e.g. LAN IP http://172.20.10.4:5000
        or https://172.20.10.4:5443) rather than hardcoding localhost.
        """
        cfg = get_config()
        explicit = (os.getenv('APP_BASE_URL') or getattr(cfg, 'APP_BASE_URL', '') or '').strip().rstrip('/')
        if explicit:
            return explicit

        if req is not None:
            fwd_host = (req.headers.get('X-Forwarded-Host') or '').split(',')[0].strip()
            fwd_proto = (req.headers.get('X-Forwarded-Proto') or '').split(',')[0].strip()
            if fwd_host:
                proto = fwd_proto or req.scheme or 'http'
                return f"{proto}://{fwd_host}".rstrip('/')

            host_url = (getattr(req, 'host_url', '') or getattr(req, 'url_root', '') or '').strip().rstrip('/')
            if host_url and '0.0.0.0' not in host_url:
                return host_url

        ext = (os.getenv('EXTERNAL_BASE_URL') or getattr(cfg, 'EXTERNAL_BASE_URL', '') or '').strip().rstrip('/')
        if ext:
            return ext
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
    def _enrich_preview_record(record, outbox_dir):
        """Attach extracted reset_url and optional html_body for safe dev preview rendering."""
        import re
        enriched = dict(record or {})
        text_body = enriched.get('text_body') or ''
        m = re.search(r'(https?://[^\s]+/reset-password\?token=[A-Za-z0-9_\-]+)', text_body)
        if not enriched.get('reset_url') and m:
            enriched['reset_url'] = m.group(1)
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
    def get_dev_mail_previews(limit=5):
        """
        Return recent local development email previews newest-first.
        Hard-blocked outside development mode.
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
                    previews.append(EmailService._enrich_preview_record(json.load(f), outbox_dir))
            except Exception:
                continue

        if not previews:
            latest_meta_path = os.path.join(outbox_dir, "latest_reset_preview.json")
            if os.path.isfile(latest_meta_path):
                try:
                    with open(latest_meta_path, 'r', encoding='utf-8') as f:
                        previews.append(EmailService._enrich_preview_record(json.load(f), outbox_dir))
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
        smtp_ready = bool(settings['host'] and settings['sender_email'])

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
            if EmailService.is_dev_fallback_allowed():
                EmailService._write_dev_mail_preview(recipient_email, recipient_name, msg, plain_body, html_body)
                return True, 'dev_preview', 'Development mail preview saved to local dev_mail_outbox.'
            logger.warning(
                'SMTP is not configured (missing SMTP_HOST or SMTP_SENDER_EMAIL); '
                'password reset email could not be dispatched.'
            )
            return False, 'unconfigured', 'SMTP email delivery is not configured.'

        return EmailService._deliver_smtp_message(settings, msg)
