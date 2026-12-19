"""
app.py — Main Flask application entry point for Jeevan Setu.
"""

import os
import logging
from flask import Flask, redirect, url_for, request, make_response
from flask_login import LoginManager, current_user

from config import get_config

# Import route blueprints
from routes.auth_routes import auth_bp
from routes.auth_api_routes import auth_api_bp
from routes.user_routes import user_mgmt_bp
from routes.patient_routes import patient_bp
from routes.vitals_routes import vitals_bp
from routes.decision_routes import decision_bp
from routes.alert_routes import alert_bp
from routes.explanation_routes import explanation_bp
from routes.chatbot_routes import chatbot_bp
from routes.ward_routes import ward_bp
from routes.bed_routes import bed_bp
from routes.transfer_routes import transfer_bp
from routes.report_routes import report_bp
from routes.attendant_routes import attendant_bp
from routes.notification_routes import notification_bp
from routes.analytics_routes import analytics_bp
from routes.developer_routes import developer_bp
from routes.assistance_request_routes import assistance_request_bp
from routes.backup_routes import backup_bp
from routes.clinical_note_routes import clinical_note_bp
from routes.medication_routes import medication_bp



def create_app():
    """Application factory — creates and configures the Flask app."""
    frontend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'Jeevan_setu_frontend'))
    app = Flask(
        __name__,
        template_folder=frontend_dir,
        static_folder=frontend_dir,
        static_url_path='/static_frontend'
    )

    # Load configuration
    from config import validate_production_config
    config = get_config()
    app.config.from_object(config)
    app.config['TEMPLATES_AUTO_RELOAD'] = True
    app.jinja_env.auto_reload = True
    validate_production_config(app.config)

    # Pre-warm database connection pool
    from database.db import db
    import threading
    threading.Thread(target=db.warm_up, daemon=True, name="db-pool-warmup").start()

    # Setup logging
    setup_logging(app)

    # Initialize Flask-Login
    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'
    login_manager.login_message = 'Please log in to access this page.'
    login_manager.login_message_category = 'warning'

    @login_manager.user_loader
    def load_user(user_id):
        from models.user_model import User
        return User.get_by_id(user_id)

    # Register blueprints
    app.register_blueprint(auth_bp, url_prefix='/auth')
    app.register_blueprint(auth_api_bp, url_prefix='/api/v1/auth')
    app.register_blueprint(user_mgmt_bp, url_prefix='/api/v1/users')
    app.register_blueprint(user_mgmt_bp, url_prefix='/api/admin/users', name='admin_users_api_alias')
    app.register_blueprint(user_mgmt_bp, url_prefix='/users', name='user_mgmt_alias')
    app.register_blueprint(patient_bp, url_prefix='/api/v1/patients', name='patient_api_alias')
    app.register_blueprint(patient_bp, url_prefix='/patients')
    app.register_blueprint(ward_bp, url_prefix='/api/v1/wards', name='ward_api_alias')
    app.register_blueprint(ward_bp, url_prefix='/wards')
    app.register_blueprint(bed_bp, url_prefix='/api/v1/beds', name='bed_api_alias')
    app.register_blueprint(bed_bp, url_prefix='/beds')
    app.register_blueprint(transfer_bp, url_prefix='/api/v1/transfers', name='transfer_api_alias')
    app.register_blueprint(transfer_bp, url_prefix='/transfers')
    app.register_blueprint(vitals_bp, url_prefix='/api/v1/vitals', name='vitals_api_alias')
    app.register_blueprint(vitals_bp, url_prefix='/vitals')
    app.register_blueprint(decision_bp, url_prefix='/api/v1/decision', name='decision_api_alias')
    app.register_blueprint(decision_bp, url_prefix='/decision')
    app.register_blueprint(alert_bp, url_prefix='/alerts')
    app.register_blueprint(alert_bp, url_prefix='/alert', name='alert_singular_alias')
    app.register_blueprint(alert_bp, url_prefix='/api/v1/alerts', name='alert_api_alias')
    app.register_blueprint(alert_bp, url_prefix='/api/v1/alert', name='alert_api_singular_alias')
    app.register_blueprint(explanation_bp, url_prefix='/api/v1/explanation', name='explanation_api_alias')
    app.register_blueprint(explanation_bp, url_prefix='/explanation')
    app.register_blueprint(chatbot_bp, url_prefix='/api/v1/chatbot', name='chatbot_api_alias')
    app.register_blueprint(chatbot_bp, url_prefix='/chatbot')
    app.register_blueprint(report_bp, url_prefix='/api/v1/reports', name='report_api_alias')
    app.register_blueprint(report_bp, url_prefix='/reports')
    app.register_blueprint(attendant_bp, url_prefix='/api/v1/attendant', name='attendant_api_alias')
    app.register_blueprint(attendant_bp, url_prefix='/attendant')
    app.register_blueprint(notification_bp, url_prefix='/api/v1/notifications', name='notification_api_alias')
    app.register_blueprint(notification_bp, url_prefix='/notifications')
    app.register_blueprint(analytics_bp, url_prefix='/api/v1/analytics', name='analytics_api_alias')
    app.register_blueprint(analytics_bp, url_prefix='/analytics')
    app.register_blueprint(developer_bp, url_prefix='/api/v1/developer')
    app.register_blueprint(developer_bp, url_prefix='/api/v1', name='developer_v1_alias')
    app.register_blueprint(assistance_request_bp)
    app.register_blueprint(backup_bp, url_prefix='/api/v1/admin/backups')
    app.register_blueprint(clinical_note_bp, url_prefix='/api/v1/nursing-notes')
    app.register_blueprint(medication_bp, url_prefix='/api/v1/medications')

    # Doctor and Nurse Working Availability Direct API Endpoints
    @app.route('/api/doctor/availability', methods=['GET', 'POST', 'PATCH', 'PUT'])
    @app.route('/api/v1/doctor/availability', methods=['GET', 'POST', 'PATCH', 'PUT'])
    def route_doctor_availability():
        from routes.auth_api_routes import api_doctor_availability
        return api_doctor_availability()

    @app.route('/api/nurse/availability', methods=['GET', 'POST', 'PATCH', 'PUT'])
    @app.route('/api/v1/nurse/availability', methods=['GET', 'POST', 'PATCH', 'PUT'])
    def route_nurse_availability():
        from routes.auth_api_routes import api_nurse_availability
        return api_nurse_availability()

    @app.route('/api/v1/audit-logs', methods=['GET'])
    @app.route('/api/v1/audit/logs', methods=['GET'])
    def route_audit_logs_alias():
        from routes.report_routes import get_audit_logs
        return get_audit_logs()

    @app.route('/api/v1/admin/system-settings', methods=['GET'])
    def route_admin_system_settings():
        from routes.user_routes import get_admin_system_settings
        return get_admin_system_settings()

    @app.route('/api/v1/admin/system-settings/clinical-thresholds', methods=['PUT'])
    def route_admin_clinical_thresholds():
        from routes.user_routes import update_admin_clinical_thresholds
        return update_admin_clinical_thresholds()

    @app.route('/api/v1/admin/system-settings/cleanup-tokens', methods=['POST'])
    def route_admin_cleanup_tokens():
        from routes.user_routes import cleanup_expired_auth_tokens
        return cleanup_expired_auth_tokens()

    # Security Middleware, CSRF Origin Check & HTTP Headers
    from utils.security import apply_security_headers, enforce_csrf_origin_check
    app.before_request(enforce_csrf_origin_check)
    app.after_request(apply_security_headers)

    @app.after_request
    def prevent_stale_html_cache(response):
        if response.mimetype == 'text/html' and 'Cache-Control' not in response.headers:
            response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
            response.headers['Pragma'] = 'no-cache'
        return response

    # Global QR Scan Redirection Route
        # Universal Asset Endpoints for Logos & Images
    @app.route('/assets/<path:filename>')
    def serve_assets(filename):
        for candidate in [
            os.path.join(frontend_dir, 'assets', filename),
            os.path.join(frontend_dir, 'images', filename),
            os.path.join(frontend_dir, filename),
            os.path.join(os.path.dirname(__file__), 'static', 'assets', filename),
            os.path.join(os.path.dirname(__file__), 'static', 'images', filename),
            os.path.join(os.path.dirname(__file__), 'static', filename)
        ]:
            if os.path.exists(candidate):
                return send_from_directory(os.path.dirname(candidate), os.path.basename(candidate))
        return {'error': 'Asset not found'}, 404

    @app.route('/images/<path:filename>')
    def serve_images(filename):
        for candidate in [
            os.path.join(frontend_dir, 'images', filename),
            os.path.join(frontend_dir, 'assets', filename),
            os.path.join(frontend_dir, filename),
            os.path.join(os.path.dirname(__file__), 'static', 'images', filename),
            os.path.join(os.path.dirname(__file__), 'static', 'assets', filename),
            os.path.join(os.path.dirname(__file__), 'static', filename)
        ]:
            if os.path.exists(candidate):
                return send_from_directory(os.path.dirname(candidate), os.path.basename(candidate))
        return {'error': 'Image not found'}, 404

    @app.route('/jeevan_setu_logo.png')
    def serve_root_logo():
        logo_path = os.path.join(frontend_dir, 'assets', 'jeevan_setu_logo.png')
        if os.path.exists(logo_path):
            return send_from_directory(os.path.dirname(logo_path), 'jeevan_setu_logo.png')
        return {'error': 'Logo not found'}, 404

    @app.route('/static/<path:filename>')
    def serve_static_files(filename):
        for candidate in [
            os.path.join(os.path.dirname(__file__), 'static', filename),
            os.path.join(frontend_dir, 'static', filename),
            os.path.join(frontend_dir, filename)
        ]:
            if os.path.exists(candidate):
                mimetype = 'application/javascript' if filename.endswith('.js') else ('text/css' if filename.endswith('.css') else None)
                return send_from_directory(os.path.dirname(candidate), os.path.basename(candidate), mimetype=mimetype)
        return {'error': 'Static file not found'}, 404

    @app.route('/auto_refresh_manager.js')
    def serve_auto_refresh_manager():
        cand = os.path.join(frontend_dir, 'Attendant', 'auto_refresh_manager.js')
        if os.path.exists(cand):
            return send_from_directory(os.path.dirname(cand), 'auto_refresh_manager.js', mimetype='application/javascript')
        return {'error': 'auto_refresh_manager.js not found'}, 404

    @app.route('/qr/<path:token_or_code>', methods=['GET'])
    def root_qr_redirect(token_or_code):
        from routes.attendant_routes import handle_qr_redirect
        return handle_qr_redirect(token_or_code)

    @app.route('/qr', methods=['GET'])
    def root_qr_base():
        return redirect('/Attendant/attendant_access.html', code=302)

    # ─────────────────────────────────────────────────────────────
    # Frontend Role Direct Routes & Universal Page Viewers
    # ─────────────────────────────────────────────────────────────
    from flask import render_template, send_from_directory

    # Build comprehensive lookup dictionary for all frontend pages and assets
    page_lookup = {
        'login': 'Login/Login.html',
        'login.html': 'Login/Login.html',
        'Login/Login.html': 'Login/Login.html',
    }
    asset_dirs = {
        'login': os.path.join(frontend_dir, 'Login')
    }

    for root, dirs, files in os.walk(frontend_dir):
        if '.git' in root:
            continue
        rel_dir = os.path.relpath(root, frontend_dir).replace('\\', '/')
        folder_name = os.path.basename(root)
        for f in files:
            if f.endswith('.html'):
                rel_file = f"{rel_dir}/{f}"
                page_lookup[folder_name] = rel_file
                page_lookup[folder_name.lower()] = rel_file
                page_lookup[rel_dir] = rel_file
                page_lookup[rel_dir.lower()] = rel_file
                page_lookup[rel_file] = rel_file
                page_lookup[rel_file.lower()] = rel_file
                page_lookup[f] = rel_file
                page_lookup[f.lower()] = rel_file
                # Also support folder_name/code.html as alias
                page_lookup[f"{rel_dir}/code.html"] = rel_file
                page_lookup[f"{folder_name}/code.html"] = rel_file

        asset_dirs[folder_name] = root
        asset_dirs[folder_name.lower()] = root
        asset_dirs[rel_dir] = root
        asset_dirs[rel_dir.lower()] = root

    def resolve_frontend_template(path_str):
        """Resolve any given path string to a valid Jeevan_setu_frontend template."""
        if not path_str:
            return None
        clean = path_str.strip('/').replace('\\', '/')

        # 1. Exact match in page_lookup
        if clean in page_lookup:
            return page_lookup[clean]
        if clean.lower() in page_lookup:
            return page_lookup[clean.lower()]

        # 2. Check stripping code.html
        if clean.endswith('/code.html'):
            alt = clean[:-10].strip('/')
            if alt in page_lookup:
                return page_lookup[alt]
            if alt.lower() in page_lookup:
                return page_lookup[alt.lower()]

        # 3. Last segment match (e.g. Doctor_all_patients.html or Doctor_all_patients)
        last_seg = clean.split('/')[-1]
        if last_seg in page_lookup:
            return page_lookup[last_seg]
        if last_seg.lower() in page_lookup:
            return page_lookup[last_seg.lower()]

        # 4. Direct template file check
        if os.path.exists(os.path.join(frontend_dir, clean)):
            return clean
        if os.path.exists(os.path.join(frontend_dir, f"{clean}.html")):
            return f"{clean}.html"

        return None

    @app.route('/')
    @app.route('/login')
    def index():
        return redirect(url_for('auth.login'))

    @app.route('/Login/Login.html')
    @app.route('/Login/code.html')
    @app.route('/code.html')
    def login_direct():
        return render_template('Login/Login.html')

    @app.route('/forgot-password')
    @app.route('/Login/Forgot_password.html')
    def forgot_password_direct():
        return render_template('Login/Forgot_password.html')

    @app.route('/reset-password')
    @app.route('/Login/Reset_password.html')
    def reset_password_direct():
        return render_template('Login/Reset_password.html')

    @app.route('/dev/mail-preview')
    def dev_mail_preview_page():
        from services.email_service import EmailService
        from utils.decorators import get_current_authenticated_user
        from utils.security import get_client_ip

        if (
            app.config.get('IS_PRODUCTION')
            or str(app.config.get('ENV', '')).lower() != 'development'
            or not app.config.get('DEV_MAIL_FALLBACK_ENABLED', False)
            or not EmailService.is_dev_fallback_allowed()
        ):
            return {'success': False, 'error': 'Resource not found'}, 404

        remote_ip = get_client_ip(request)
        is_loopback = remote_ip in ('127.0.0.1', '::1', 'localhost')
        if not is_loopback:
            return {
                'success': False,
                'error': 'Development email preview is restricted to localhost.'
            }, 403

        user = get_current_authenticated_user()
        if not user or not getattr(user, 'is_authenticated', False):
            return {
                'success': False,
                'error': 'Authentication required. Administrator login is required to access development email preview.'
            }, 401

        is_admin = (str(getattr(user, 'role', '')).lower() == 'admin' or getattr(user, 'role_id', None) == 1)
        if not is_admin:
            return {
                'success': False,
                'error': 'Administrator role required to access development email preview.'
            }, 403

        previews = EmailService.get_dev_mail_previews(limit=5, redact_sensitive=True)
        return render_template('Login/Dev_mail_preview.html', previews=previews)

    @app.route('/Developer/Telemetry_Simulator/')
    @app.route('/Developer/Telemetry_Simulator')
    @app.route('/Developer/Telemetry_Simulator/Telemetry_Simulator.html')
    @app.route('/Developer/Telemetry_Simulator/code.html')
    def developer_telemetry_simulator():
        return render_template('Developer/Telemetry_Simulator/Telemetry_Simulator.html')

    @app.route('/admin')
    def admin_home():
        return render_template('Admin/Administrator_dashboard_/Administrator_dashboard_.html')

    @app.route('/doctor')
    def doctor_home():
        return render_template('Doctor/Doctor_dashboard_/Doctor_dashboard_.html')

    @app.route('/nurse')
    def nurse_home():
        return render_template('Nurse/Nurse_dashboard/Nurse_dashboard.html')

    @app.route('/attendant-portal')
    def attendant_home():
        return redirect('/Attendant/attendant_access.html', code=302)

    @app.route('/Nurse/Nurse_my_patients/Nurse_my_patients.html')
    @app.route('/Nurse/Nurse_my_patients')
    @app.route('/Nurse_my_patients/Nurse_my_patients.html')
    @app.route('/Nurse_my_patients')
    def redirect_nurse_my_patients():
        return redirect('/Nurse/nurse_patient_monitoring/nurse_patient_monitoring.html')

    @app.route('/Nurse/Nurse_tasks/Nurse_tasks.html')
    @app.route('/Nurse_tasks/Nurse_tasks.html')
    @app.route('/Nurse_tasks')
    def redirect_nurse_tasks():
        return redirect('/Nurse/Nurse_alerts/Nurse_alerts.html?tab=tasks')

    @app.route('/Nurse/Nurse_transfers/Nurse_transfers.html')
    @app.route('/Nurse_transfers/Nurse_transfers.html')
    @app.route('/Nurse_transfers')
    def redirect_nurse_transfers():
        return redirect('/Nurse/Nurse_dashboard/Nurse_dashboard.html')

    @app.route('/Nurse/Nurse_reports/Nurse_reports.html')
    @app.route('/Nurse_reports/Nurse_reports.html')
    @app.route('/Nurse_reports')
    def redirect_nurse_reports():
        return redirect('/Nurse/Nurse_dashboard/Nurse_dashboard.html')

    @app.route('/Nurse/Nurse_patient_summary_ai')
    @app.route('/Nurse_patient_summary_ai')
    @app.route('/Nurse_patient_summary_ai/Nurse_patient_summary_ai.html')
    @app.route('/nurse/patient-summary-ai')
    @app.route('/nurse/summary')
    def nurse_patient_summary_ai_direct():
        return render_template('Nurse/Nurse_patient_summary_ai/Nurse_patient_summary_ai.html')

    # Universal 1-level route (e.g., /Doctor_all_patients/Doctor_all_patients.html, /Administrator_dashboard_/code.html)
    @app.route('/<page_name>/<filename>.html')
    def serve_single_level_page(page_name, filename):
        if page_name.lower() == 'doctor_patient_search':
            target = '/Doctor/Doctor_all_patients/Doctor_all_patients.html'
            qs = request.query_string.decode('utf-8', errors='ignore')
            return redirect(f"{target}?{qs}" if qs else target, code=302)
        tmpl = resolve_frontend_template(f"{page_name}/{filename}.html") or resolve_frontend_template(page_name)
        if tmpl:
            return render_template(tmpl)
        return {'success': False, 'error': f'Page {page_name}/{filename}.html not found'}, 404

    # Universal 2-level route (e.g., /Doctor/Doctor_all_patients/Doctor_all_patients.html, /Admin/Admin_beds_wards/Admin_beds_wards.html)
    @app.route('/<role_folder>/<page_folder>/<filename>.html')
    def serve_frontend_page(role_folder, page_folder, filename):
        if role_folder.lower() == 'doctor' and page_folder.lower() == 'doctor_patient_search':
            target = '/Doctor/Doctor_all_patients/Doctor_all_patients.html'
            qs = request.query_string.decode('utf-8', errors='ignore')
            return redirect(f"{target}?{qs}" if qs else target, code=302)
        tmpl = (
            resolve_frontend_template(f"{role_folder}/{page_folder}/{filename}.html") or
            resolve_frontend_template(f"{role_folder}/{page_folder}") or
            resolve_frontend_template(page_folder)
        )
        if tmpl:
            return render_template(tmpl)
        return {'success': False, 'error': f'Page {role_folder}/{page_folder}/{filename}.html not found'}, 404

    # Universal route for single-level assets (e.g. /Doctor_dashboard_/screen.png)
    @app.route('/<page_name>/<filename>')
    def serve_single_level_asset(page_name, filename):
        if filename.endswith('.html'):
            tmpl = resolve_frontend_template(f"{page_name}/{filename}") or resolve_frontend_template(page_name)
            if tmpl:
                return render_template(tmpl)
        target_dir = asset_dirs.get(page_name) or asset_dirs.get(page_name.lower())
        if target_dir and os.path.exists(os.path.join(target_dir, filename)):
            return send_from_directory(target_dir, filename)
        if os.path.exists(os.path.join(frontend_dir, filename)):
            return send_from_directory(frontend_dir, filename)
        return {'success': False, 'error': f'Asset {filename} not found'}, 404

    # Universal route for 2-level assets (e.g. /Doctor/Doctor_dashboard_/screen.png)
    @app.route('/<role_folder>/<page_folder>/<filename>')
    def serve_frontend_asset(role_folder, page_folder, filename):
        if filename.endswith('.html'):
            tmpl = resolve_frontend_template(f"{role_folder}/{page_folder}/{filename}") or resolve_frontend_template(page_folder)
            if tmpl:
                return render_template(tmpl)
        asset_dir = os.path.join(frontend_dir, role_folder, page_folder)
        if os.path.exists(os.path.join(asset_dir, filename)):
            return send_from_directory(asset_dir, filename)
        target_dir = asset_dirs.get(page_folder) or asset_dirs.get(page_folder.lower())
        if target_dir and os.path.exists(os.path.join(target_dir, filename)):
            return send_from_directory(target_dir, filename)
        return {'success': False, 'error': f'Asset {filename} not found'}, 404

    # Secure Error Handlers (Zero Stack Trace Leakage)
    @app.errorhandler(400)
    def bad_request(e):
        return {'success': False, 'error': getattr(e, 'description', 'Bad request')}, 400

    @app.errorhandler(401)
    def unauthorized(e):
        return {'success': False, 'error': 'Authentication required. Please provide a valid Bearer token.'}, 401

    @app.errorhandler(403)
    def forbidden(e):
        return {'success': False, 'error': 'Access forbidden: Insufficient role permissions.'}, 403

    @app.errorhandler(404)
    def not_found(e):
        return {'success': False, 'error': 'Resource not found'}, 404

    @app.errorhandler(405)
    def method_not_allowed(e):
        return {'success': False, 'error': 'Method not allowed'}, 405

    @app.errorhandler(429)
    def ratelimit_exceeded(e):
        return {'success': False, 'error': 'Too many requests. Please try again later.'}, 429

    @app.errorhandler(500)
    def internal_error(e):
        import traceback
        app.logger.error(f'Internal server error: {e}\n{traceback.format_exc()}')
        return {'success': False, 'error': 'Internal server error'}, 500

    return app


def setup_logging(app):
    """Configure application logging."""
    log_dir = app.config.get('LOG_DIR', 'logs')
    os.makedirs(log_dir, exist_ok=True)

    # System log
    system_handler = logging.FileHandler(os.path.join(log_dir, 'system.log'), encoding='utf-8')
    system_handler.setLevel(logging.INFO)
    system_handler.setFormatter(logging.Formatter(
        '%(asctime)s [%(levelname)s] %(name)s: %(message)s'
    ))

    # Error log
    error_handler = logging.FileHandler(os.path.join(log_dir, 'error.log'), encoding='utf-8')
    error_handler.setLevel(logging.ERROR)
    error_handler.setFormatter(logging.Formatter(
        '%(asctime)s [%(levelname)s] %(name)s: %(message)s\n%(pathname)s:%(lineno)d'
    ))

    app.logger.addHandler(system_handler)
    app.logger.addHandler(error_handler)
    app.logger.setLevel(getattr(logging, app.config.get('LOG_LEVEL', 'INFO')))


if __name__ == '__main__':
    app = create_app()
    app.logger.info('Jeevan Setu is starting...')

    # Reconcile persisted telemetry simulator workers only in the active reloader child process (or non-debug mode)
    if (not app.debug) or os.environ.get('WERKZEUG_RUN_MAIN') == 'true':
        try:
            from services.simulator_service import simulator_service
            simulator_service.reconcile_persisted_workers()
        except Exception as _sim_err:
            app.logger.warning(f'Telemetry simulator worker reconciliation skipped: {_sim_err}')

    # Dual-protocol support: Launch HTTPS on port 5443 for mobile camera access
    cert_path = os.path.join(os.path.dirname(__file__), 'cert.pem')
    key_path = os.path.join(os.path.dirname(__file__), 'key.pem')
    if os.path.exists(cert_path) and os.path.exists(key_path):
        import subprocess, socket, sys
        sock = socket.socket()
        sock.settimeout(1)
        is_5443_busy = (sock.connect_ex(('127.0.0.1', 5443)) == 0)
        sock.close()
        
        # Only spawn once (in parent process before reloader or when not yet listening)
        if not is_5443_busy and os.environ.get('WERKZEUG_RUN_MAIN') != 'true':
            gateway_script = os.path.join(os.path.dirname(__file__), 'run_https_gateway.py')
            if os.path.exists(gateway_script):
                subprocess.Popen([sys.executable, gateway_script], creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                app.logger.info('Launched HTTPS Camera Gateway child process on port 5443')

    host = app.config.get('HOST', '0.0.0.0')
    port = int(app.config.get('PORT', 5000))
    debug_enabled = bool(app.config.get('DEBUG', False)) and not bool(app.config.get('IS_PRODUCTION', False))
    app.run(host=host, port=port, debug=debug_enabled)

