"""
routes/attendant_routes.py - Permanent Patient QR Access Management & Attendant Portal APIs.
"""

import os
import re
import uuid
import secrets
from datetime import datetime, timezone, timedelta
import jwt
from flask import Blueprint, request, render_template, jsonify, redirect, url_for, g, make_response
from config import get_config
from database.db import db
from models.patient_model import Patient
from models.vitals_model import Vitals
from models.qr_token_model import PatientQRToken
from models.audit_log_model import AuditLog
from utils.decorators import permission_required, role_required, get_current_authenticated_user

attendant_bp = Blueprint('attendant', __name__)


def get_base_url():
    """
    Extract full base URL (scheme + host) for QR generation and redirection.
    Dynamically resolves active LAN IP (e.g. 172.20.10.2) or client request host.
    """
    if request:
        host = request.headers.get('Host', '')
        if host and not host.startswith(('localhost', '127.0.0.1', '::1', '0.0.0.0')):
            scheme = request.scheme or 'http'
            return f"{scheme}://{host}".rstrip('/')
            
    from config import get_config, get_lan_ip
    config = get_config()
    external_base = getattr(config, 'EXTERNAL_BASE_URL', None) or os.getenv('EXTERNAL_BASE_URL')
    if external_base and not '192.168.1.3' in external_base and not '127.0.0.1' in external_base:
        return external_base.rstrip('/')
        
    lan_ip = getattr(config, 'LAN_IP', None) or get_lan_ip()
    port = getattr(config, 'PORT', 5000)
    return f"http://{lan_ip}:{port}".rstrip('/')


def generate_attendant_session_token(patient_id, attendant_name, token_hash, expires_hours=8):
    """Generate a signed JWT token representing a temporary attendant access session."""
    config = get_config()
    now = datetime.now(timezone.utc)
    jti = uuid.uuid4().hex
    payload = {
        'sub': f"attendant-{patient_id}",
        'role': 'attendant',
        'patient_id': patient_id,
        'attendant_name': attendant_name,
        'token_hash': token_hash,
        'jti': jti,
        'iat': now,
        'exp': now + timedelta(hours=expires_hours)
    }
    encoded_token = jwt.encode(payload, config.JWT_SECRET_KEY, algorithm=config.JWT_ALGORITHM)
    return {
        'access_token': encoded_token,
        'token_type': 'Bearer',
        'expires_in_hours': expires_hours,
        'expires_at': (now + timedelta(hours=expires_hours)).isoformat(),
        'attendant_name': attendant_name,
        'patient_id': patient_id
    }


def get_current_attendant_session():
    """Retrieve and decode attendant session from Authorization header, session param, cookies, or QR token."""
    auth_header = request.headers.get('Authorization', '')
    token = None
    if auth_header.startswith('Bearer '):
        token = auth_header.split(' ', 1)[1].strip()
    elif request.args.get('session_token'):
        token = request.args.get('session_token')
    elif request.args.get('token'):
        token = request.args.get('token')
    elif request.args.get('qr_token'):
        token = request.args.get('qr_token')
    elif request.cookies.get('jeevan_setu_token'):
        token = request.cookies.get('jeevan_setu_token')

    if not token:
        return None

    if token.startswith('JS-QR-'):
        try:
            val = PatientQRToken.validate_token(token)
            if val.get('valid') and val.get('patient_id'):
                return {
                    'role': 'attendant',
                    'patient_id': val['patient_id'],
                    'attendant_name': 'Family Attendant',
                    'qr_token': token
                }
        except Exception:
            pass
        return None

    config = get_config()
    try:
        payload = jwt.decode(token, config.JWT_SECRET_KEY, algorithms=[config.JWT_ALGORITHM])
        if payload.get('role') == 'attendant' and payload.get('patient_id'):
            token_hash = payload.get('token_hash')
            if token_hash and token_hash not in ('manual-login', 'qr-scan'):
                rows = db.execute_query(
                    """SELECT t.is_active, t.patient_id, t.expires_at, p.status AS patient_status
                       FROM patient_qr_tokens t
                       JOIN patients p ON t.patient_id = p.patient_id
                       WHERE t.token_hash = %s
                       LIMIT 1""",
                    (token_hash,), fetch=True
                )
                if not rows:
                    return None
                rec = rows[0]
                if not rec.get('is_active') or int(rec['patient_id']) != int(payload['patient_id']):
                    return None
                if rec.get('patient_status') != 'admitted':
                    return None
                exp = rec.get('expires_at')
                if exp and isinstance(exp, datetime) and exp < datetime.now():
                    return None
            return payload
    except Exception:
        pass
    return None


# =============================================================
# 1. ADMIN APIS: PATIENT QR MANAGEMENT
# =============================================================

@attendant_bp.route('/patients', methods=['GET'])
@role_required('admin')
def admin_get_patients_qr_status():
    """
    Admin: Fetch all admitted patients with their permanent QR status.
    """
    base_url = get_base_url()
    patients = PatientQRToken.get_all_patients_qr_status(base_url=base_url)
    
    total = len(patients)
    active = sum(1 for p in patients if p.get('qr_status') == 'active')
    not_gen = sum(1 for p in patients if p.get('qr_status') == 'not_generated')
    revoked = sum(1 for p in patients if p.get('qr_status') == 'revoked')

    return jsonify({
        'success': True,
        'summary': {
            'total_patients': total,
            'active_qrs': active,
            'pending_generation': not_gen,
            'revoked_qrs': revoked
        },
        'count': total,
        'data': patients
    }), 200


@attendant_bp.route('/qr/generate', methods=['POST'])
@role_required('admin')
def admin_generate_patient_qr():
    """Admin: Generate permanent QR for a patient."""
    data = request.get_json(silent=True) or request.form.to_dict() or {}
    patient_id = data.get('patient_id')
    force = bool(data.get('force', False))

    if not patient_id:
        return jsonify({'success': False, 'error': 'patient_id is required'}), 400

    try:
        patient_id = int(patient_id)
    except (ValueError, TypeError):
        return jsonify({'success': False, 'error': 'patient_id must be an integer'}), 400

    patient = Patient.get_by_id(patient_id)
    if not patient:
        return jsonify({'success': False, 'error': f'Patient #{patient_id} not found'}), 404

    user = get_current_authenticated_user()
    user_id = user.id if user else None
    base_url = get_base_url()

    existing = PatientQRToken.get_active_by_patient(patient_id, base_url=base_url)
    if existing and not force:
        return jsonify({
            'success': True,
            'message': f"Retrieved existing active permanent QR for Patient #{patient_id}",
            'already_active': True,
            'data': existing
        }), 200

    qr_info = PatientQRToken.generate_token(
        patient_id=patient_id,
        created_by=user_id,
        base_url=base_url,
        deactivate_previous=True,
        force=True
    )

    return jsonify({
        'success': True,
        'message': f"Permanent QR generated for Patient #{patient_id}",
        'already_active': False,
        'data': qr_info
    }), 201


@attendant_bp.route('/qr/regenerate', methods=['POST'])
@permission_required('edit_patients')
def admin_regenerate_patient_qr():
    """Admin: Explicitly regenerate QR token for a patient."""
    data = request.get_json(silent=True) or request.form.to_dict() or {}
    patient_id = data.get('patient_id')

    if not patient_id:
        return jsonify({'success': False, 'error': 'patient_id is required'}), 400

    try:
        patient_id = int(patient_id)
    except (ValueError, TypeError):
        return jsonify({'success': False, 'error': 'patient_id must be an integer'}), 400

    patient = Patient.get_by_id(patient_id)
    if not patient:
        return jsonify({'success': False, 'error': f'Patient #{patient_id} not found'}), 404

    user = get_current_authenticated_user()
    user_id = user.id if user else None
    base_url = get_base_url()

    qr_info = PatientQRToken.regenerate_token(
        patient_id=patient_id,
        created_by=user_id,
        base_url=base_url
    )

    return jsonify({
        'success': True,
        'message': f"Permanent QR regenerated for Patient #{patient_id}. Old QR has been invalidated.",
        'data': qr_info
    }), 200


@attendant_bp.route('/qr/revoke', methods=['POST'])
@role_required('admin')
def admin_revoke_patient_qr():
    """Admin: Revoke an active permanent QR token."""
    data = request.get_json(silent=True) or request.form.to_dict() or {}
    token_id = data.get('token_id')
    patient_id = data.get('patient_id')

    if not token_id and not patient_id:
        return jsonify({'success': False, 'error': 'Either token_id or patient_id is required'}), 400

    user = get_current_authenticated_user()
    user_id = user.id if user else None

    success = PatientQRToken.revoke_token(token_id=token_id, patient_id=patient_id, revoked_by=user_id)
    if not success:
        return jsonify({'success': False, 'error': 'QR token not found or already inactive'}), 404

    return jsonify({
        'success': True,
        'message': 'Patient QR token successfully revoked. Scans will no longer grant access.'
    }), 200


@attendant_bp.route('/qr/patient/<int:patient_id>', methods=['GET'])
@role_required('admin')
def admin_get_single_patient_qr(patient_id):
    """Admin: Fetch active QR details for a specific patient."""
    patient = Patient.get_by_id(patient_id)
    if not patient:
        return jsonify({'success': False, 'error': f'Patient #{patient_id} not found'}), 404

    base_url = get_base_url()
    token = PatientQRToken.get_active_by_patient(patient_id, base_url=base_url)
    if not token:
        return jsonify({
            'success': False,
            'qr_status': 'not_generated',
            'error': f'No active QR token found for Patient #{patient_id}'
        }), 404

    return jsonify({
        'success': True,
        'qr_status': 'active',
        'data': token
    }), 200


# =============================================================
# 2. PUBLIC ATTENDANT ACCESS & QR GATE FLOW
# =============================================================

def render_qr_error(title, message, icon='error', status_code=400):
    """Render a clean, mobile-friendly error screen when an invalid, expired, or revoked QR is scanned."""
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title} — Jeevan Setu</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@500;600;700;800&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
  <style>body {{ font-family: 'Inter', sans-serif; }}</style>
</head>
<body class="bg-slate-950 text-slate-100 min-h-screen flex items-center justify-center p-4 antialiased">
  <div class="bg-slate-900 border border-slate-800 rounded-3xl p-6 sm:p-8 max-w-sm w-full text-center shadow-2xl space-y-4">
    <div class="w-16 h-16 rounded-2xl bg-red-500/10 border border-red-500/20 text-red-400 flex items-center justify-center mx-auto text-3xl">
      ⚠️
    </div>
    <div>
      <h2 class="text-lg font-bold text-white font-headline tracking-tight">{title}</h2>
      <p class="text-xs text-slate-400 leading-relaxed mt-1.5">{message}</p>
    </div>
    <div class="pt-3">
      <a href="/Attendant/attendant_access.html" class="inline-flex items-center justify-center w-full py-3 px-4 bg-blue-600 hover:bg-blue-700 active:scale-95 text-white font-bold text-xs rounded-xl shadow-lg transition-all">
        Open Attendant Sign-In
      </a>
    </div>
    <p class="text-[11px] text-slate-500 font-medium">Jeevan Setu Attendant Safety Portal</p>
  </div>
</body>
</html>"""
    return make_response(html, status_code)


def render_name_entry_screen(qr_token_val):
    """
    Renders the Attendant Name Entry Screen after QR scanning.
    Strict Security: DOES NOT EXPOSE any patient name, vitals, diagnosis, EWS, bed, or medical data.
    """
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
  <title>Attendant Access — Jeevan Setu</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@600;700;800&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
  <style>
    body {{ font-family: 'Inter', sans-serif; }}
    .font-headline {{ font-family: 'Plus Jakarta Sans', sans-serif; }}
  </style>
</head>
<body class="bg-slate-950 text-slate-100 min-h-screen flex items-center justify-center p-4 sm:p-6 antialiased">
  
  <div class="w-full max-w-sm mx-auto">
    <!-- Brand Card Container -->
    <div class="bg-slate-900/90 backdrop-blur-md border border-slate-800 rounded-3xl p-6 sm:p-8 shadow-2xl space-y-6">
      
      <!-- Hospital Logo & Heading -->
      <div class="text-center space-y-2">
        <div class="inline-flex items-center justify-center w-14 h-14 rounded-2xl bg-blue-600/10 border border-blue-500/20 mb-1">
          <img src="/assets/jeevan_setu_logo.png" onerror="this.onerror=null; this.src='/Attendant/jeevan_setu_logo.png';" alt="Jeevan Setu Logo" class="w-9 h-9 object-contain">
        </div>
        <h1 class="text-xl font-extrabold text-white font-headline tracking-tight uppercase">
          JEEVAN SETU
        </h1>
        <h2 class="text-base font-bold text-blue-400">
          Attendant Access
        </h2>
        <p class="text-xs text-slate-400 font-medium">
          Please enter your name to continue.
        </p>
      </div>

      <!-- Error Alert Box -->
      <div id="validation-error-box" class="hidden p-3 rounded-xl bg-red-500/10 border border-red-500/20 text-red-400 text-xs font-semibold flex items-center gap-2">
        <span class="text-sm">⚠️</span>
        <span id="validation-error-text">Please enter your name to continue.</span>
      </div>

      <!-- Name Entry Form -->
      <form id="attendant-name-form" onsubmit="handleNameSubmission(event)" class="space-y-4">
        <input type="hidden" id="qr-token-hidden" value="{qr_token_val}">

        <div class="space-y-1.5">
          <label for="attendant-name-input" class="block text-xs font-bold text-slate-300 uppercase tracking-wider">
            Name <span class="text-red-400">*</span>
          </label>
          <div class="relative">
            <input 
              type="text" 
              id="attendant-name-input" 
              name="attendant_name"
              required 
              placeholder="e.g. Rahul Kumar" 
              autocomplete="name"
              autofocus
              class="w-full px-4 py-3 bg-slate-950/80 text-white placeholder-slate-500 text-sm font-medium rounded-xl border border-slate-700 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition-all"
            >
          </div>
        </div>

        <!-- Submit Button -->
        <button 
          type="submit" 
          id="submit-btn" 
          class="w-full py-3.5 px-4 bg-blue-600 hover:bg-blue-500 active:scale-[0.98] text-white font-bold text-sm rounded-xl shadow-lg shadow-blue-600/30 transition-all flex items-center justify-center gap-2 cursor-pointer"
        >
          <span id="submit-btn-text">SUBMIT</span>
        </button>
      </form>

      <!-- Security / Trust Footer -->
      <div class="pt-2 border-t border-slate-800/80 text-center">
        <div class="inline-flex items-center gap-1.5 text-[11px] font-semibold text-slate-400">
          <svg class="w-3.5 h-3.5 text-emerald-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"></path>
          </svg>
          <span>Hospital QR Access Verified</span>
        </div>
      </div>

    </div>
  </div>

  <script>
    async function handleNameSubmission(e) {{
      e.preventDefault();
      
      const nameInput = document.getElementById('attendant-name-input');
      const errBox = document.getElementById('validation-error-box');
      const errText = document.getElementById('validation-error-text');
      const submitBtn = document.getElementById('submit-btn');
      const submitBtnText = document.getElementById('submit-btn-text');
      const token = document.getElementById('qr-token-hidden').value;

      errBox.classList.add('hidden');

      const nameVal = (nameInput.value || '').trim();

      // Frontend validation: reject empty or whitespace-only
      if (!nameVal) {{
        errText.textContent = 'Please enter your name to continue.';
        errBox.classList.remove('hidden');
        nameInput.focus();
        return;
      }}

      if (nameVal.length < 2) {{
        errText.textContent = 'Name must be at least 2 characters.';
        errBox.classList.remove('hidden');
        nameInput.focus();
        return;
      }}

      if (nameVal.length > 80) {{
        errText.textContent = 'Name must be under 80 characters.';
        errBox.classList.remove('hidden');
        nameInput.focus();
        return;
      }}

      // Show Loading state
      submitBtn.disabled = true;
      submitBtnText.innerHTML = `
        <svg class="animate-spin h-4 w-4 text-white inline-block mr-1.5" viewBox="0 0 24 24" fill="none">
          <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
          <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
        </svg> Verifying access...
      `;

      try {{
        const res = await fetch('/api/v1/attendant/qr-access/verify', {{
          method: 'POST',
          headers: {{ 'Content-Type': 'application/json' }},
          body: JSON.stringify({{
            token: token,
            attendant_name: nameVal
          }})
        }});

        const data = await res.json();

        if res.ok and data.success && data.access_granted:
          try {{
            ['jeevan_setu_token', 'jeevan_setu_attendant_token', 'jeevan_setu_attendant_session', 'jeevan_setu_attendant_name', 'jeevan_setu_attendant_patient_id'].forEach(k => {{
              sessionStorage.removeItem(k);
              localStorage.removeItem(k);
            }});
          }} catch (e) {{}}
          if (data.access_token) {{
            sessionStorage.setItem('jeevan_setu_token', data.access_token);
            sessionStorage.setItem('jeevan_setu_attendant_token', data.access_token);
            sessionStorage.setItem('jeevan_setu_attendant_session', JSON.stringify(data.session || {{}}));
            sessionStorage.setItem('jeevan_setu_attendant_name', data.attendant_name);
            sessionStorage.setItem('jeevan_setu_attendant_patient_id', data.patient_id);
            localStorage.setItem('jeevan_setu_token', data.access_token);
            localStorage.setItem('jeevan_setu_attendant_token', data.access_token);
          }}

          submitBtnText.textContent = 'Access Granted! Opening...';
          const redirectUrl = data.redirect_url || `/Attendant/patient_update_mobile_view_replica/patient_update_mobile_view_replica.html?patient_id=${{data.patient_id}}`;
          setTimeout(() => {{
            window.location.href = redirectUrl;
          }}, 250);
        }} else {{
          errText.textContent = data.error || 'Unable to verify access. Please try again.';
          errBox.classList.remove('hidden');
          submitBtn.disabled = false;
          submitBtnText.textContent = 'SUBMIT';
        }}
      }} catch (err) {{
        errText.textContent = 'Unable to verify access right now. Please check your connection and try again.';
        errBox.classList.remove('hidden');
        submitBtn.disabled = false;
        submitBtnText.textContent = 'SUBMIT';
      }}
    }}
  </script>
</body>
</html>"""
    resp = make_response(html, 200)
    resp.delete_cookie('jeevan_setu_token', path='/')
    resp.delete_cookie('jeevan_setu_attendant_patient_id', path='/')
    resp.delete_cookie('jeevan_setu_attendant_name', path='/')
    return resp


@attendant_bp.route('/qr-redirect/<path:token_or_code>', methods=['GET'])
@attendant_bp.route('/qr/<path:token_or_code>', methods=['GET'])
def handle_qr_redirect(token_or_code):
    """
    Direct QR Scan Route:
    Receives QR token or access code scanned by smartphone camera:
      http://<LAN-IP>:5000/qr/<token>
    1. Validates token server-side against database.
    2. Checks token exists, is active, not revoked, not expired, and patient is admitted.
    3. Serves the Attendant Name Entry Screen (NO patient medical data exposed!).
    """
    raw_token = (token_or_code or '').strip()
    if not raw_token:
        return redirect('/Attendant/attendant_access.html', code=302)

    # Cryptographic / Access token validation
    validation = PatientQRToken.validate_token(raw_token)
    if not validation['valid']:
        status = validation.get('status', 'not_found')
        safe_msg = "Invalid or expired patient access pass. Please contact hospital staff for a new pass."
        if status == 'revoked':
            return render_qr_error("Access Pass Revoked", safe_msg, "block", 403)
        elif status == 'expired':
            return render_qr_error("Access Pass Expired", safe_msg, "schedule", 403)
        elif status == 'patient_discharged':
            return render_qr_error("Access Pass Inactive", safe_msg, "check_circle", 403)
        else:
            return render_qr_error("Invalid Access Pass", safe_msg, "error", 404)

    # Valid token: Return Name Entry Screen (Patient dashboard remains completely hidden until name is submitted)
    return render_name_entry_screen(raw_token)


@attendant_bp.route('/access', methods=['GET'])
@attendant_bp.route('/access/<path:token>', methods=['GET'])
@attendant_bp.route('/dashboard', methods=['GET'])
def attendant_access_page(token=None):
    """Public entry point when navigating to attendant portal."""
    token_val = token or request.args.get('token', '').strip()
    if token_val:
        validation = PatientQRToken.validate_token(token_val)
        if validation['valid']:
            return render_name_entry_screen(token_val)
    return redirect('/Attendant/attendant_access.html', code=302)


@attendant_bp.route('/qr-access/verify', methods=['POST'])
@attendant_bp.route('/verify', methods=['POST'])
@attendant_bp.route('/access', methods=['POST'])
@attendant_bp.route('/submit-access', methods=['POST'])
def api_verify_qr_access_and_name():
    """
    Public API: Attendant submits their name after QR scan.
    1. Validates submitted name (mandatory, trimmed, 2-80 chars).
    2. Validates QR token server-side (cryptographic token from database).
    3. Resolves patient strictly from validated token.
    4. Creates temporary attendant session token.
    5. Records attendant access & audit log.
    6. Returns authorized redirect result.
    """
    data = request.get_json(silent=True) or request.form.to_dict() or {}
    token_val = (data.get('token') or data.get('qr_token') or '').strip()
    attendant_name = (data.get('attendant_name') or '').strip()

    # 1. Validate Attendant Name
    if not attendant_name:
        return jsonify({'success': False, 'access_granted': False, 'error': 'Please enter your name to continue.'}), 400

    if len(attendant_name) < 2 or len(attendant_name) > 80:
        return jsonify({'success': False, 'access_granted': False, 'error': 'Attendant name must be between 2 and 80 characters.'}), 400

    # Sanitize name
    clean_name = re.sub(r'[<>{}[\]\\]', '', attendant_name).strip()
    if not clean_name:
        return jsonify({'success': False, 'access_granted': False, 'error': 'Invalid characters in name. Please enter a valid name.'}), 400

    # 2. Validate QR Token
    if not token_val:
        return jsonify({'success': False, 'access_granted': False, 'error': 'Missing or invalid QR token.'}), 400

    validation = PatientQRToken.validate_token(token_val)
    if not validation['valid']:
        status = validation.get('status', 'invalid')
        err_msg = validation.get('error') or "Invalid QR token"
        if status == 'revoked':
            err_msg = "This QR access has been revoked."
        elif status == 'expired':
            err_msg = "This QR access has expired."
        elif status == 'patient_discharged':
            err_msg = "This patient has been discharged. QR attendant access is closed."
        return jsonify({
            'success': False,
            'access_granted': False,
            'status': status,
            'error': err_msg
        }), 403

    patient_id = validation['patient_id']
    patient_code = validation.get('patient_code', f'P{patient_id}')
    patient_name = validation.get('patient_name', 'Patient')
    token_hash = validation.get('token_data', {}).get('token_hash', 'qr-scan')

    # 3. Create Temporary Attendant Access Session
    session_data = generate_attendant_session_token(
        patient_id=patient_id,
        attendant_name=clean_name,
        token_hash=token_hash,
        expires_hours=8
    )

    # 4. Update attendant record name if exists
    try:
        db.execute_query(
            """UPDATE users u
               JOIN attendants a ON u.user_id = a.user_id
               SET u.full_name = %s
               WHERE a.patient_id = %s""",
            (clean_name, patient_id)
        )
    except Exception:
        pass

    # 5. Audit Log
    AuditLog.log(
        action='ATTENDANT_QR_ACCESS',
        entity_type='patient',
        entity_id=patient_id,
        ip_address=request.remote_addr,
        new_value={'attendant_name': clean_name, 'patient_id': patient_id},
        description=f"Attendant '{clean_name}' verified QR access for Patient #{patient_id} ({patient_name}, {patient_code})"
    )

    redirect_url = f"/Attendant/patient_update_mobile_view_replica/patient_update_mobile_view_replica.html?patient_id={patient_id}"

    resp = jsonify({
        'success': True,
        'access_granted': True,
        'message': 'Access granted',
        'session': session_data,
        'access_token': session_data['access_token'],
        'patient_id': patient_id,
        'attendant_name': clean_name,
        'patient_code': patient_code,
        'redirect_url': redirect_url
    })

    resp.set_cookie('jeevan_setu_token', session_data['access_token'], max_age=28800, samesite='Lax', path='/')
    resp.set_cookie('jeevan_setu_attendant_patient_id', str(patient_id), max_age=28800, samesite='Lax', path='/')
    resp.set_cookie('jeevan_setu_attendant_name', clean_name, max_age=28800, samesite='Lax', path='/')

    return resp, 200


@attendant_bp.route('/validate-token', methods=['POST'])
@attendant_bp.route('/validate', methods=['POST'])
def api_validate_qr_token():
    """
    Public: Validate QR token or access code on page load.
    DOES NOT EXPOSE patient medical information.
    """
    data = request.get_json(silent=True) or {}
    token_val = (data.get('token') or data.get('qr_token') or '').strip()
    access_code = data.get('access_code', '').strip()

    if not token_val and not access_code:
        return jsonify({'success': False, 'valid': False, 'error': 'QR Token or access code is required'}), 400

    if access_code:
        validation = PatientQRToken.validate_access_code(access_code)
    else:
        validation = PatientQRToken.validate_token(token_val)

    if not validation['valid']:
        return jsonify({
            'success': False,
            'valid': False,
            'status': validation.get('status', 'invalid'),
            'error': validation['error']
        }), 401

    resp_data = {
        'success': True,
        'valid': True,
        'status': 'active',
        'patient_id': validation.get('patient_id')
    }
    if validation.get('patient_name'):
        resp_data['patient_name'] = validation['patient_name']
    if 'patient_code' in validation:
        resp_data['patient_code'] = validation['patient_code']
    if 'bed_number' in validation:
        resp_data['bed_number'] = validation['bed_number']
    if 'ward_type' in validation:
        resp_data['ward_type'] = validation['ward_type']
    return jsonify(resp_data), 200


@attendant_bp.route('/manual-login', methods=['POST'])
def api_attendant_manual_login():
    """Public: Manual Attendant Login without scanning QR."""
    data = request.get_json(silent=True) or request.form.to_dict() or {}
    attendant_name = (data.get('attendant_name') or '').strip()
    patient_query = (data.get('patient_query') or data.get('patient_name') or data.get('uhid') or data.get('patient_identifier') or (str(data.get('patient_id')) if data.get('patient_id') else '') or '').strip()
    relationship = (data.get('relationship') or 'Family').strip()

    if not attendant_name:
        return jsonify({'success': False, 'error': 'Please enter your name to continue.'}), 400

    if len(attendant_name) < 2 or len(attendant_name) > 80:
        return jsonify({'success': False, 'error': 'Attendant name must be between 2 and 80 characters.'}), 400

    clean_attendant_name = re.sub(r'[<>{}[\]\\]', '', attendant_name).strip()
    if not clean_attendant_name:
        return jsonify({'success': False, 'error': 'Invalid characters in attendant name.'}), 400

    if not patient_query:
        return jsonify({'success': False, 'error': "Please enter the patient's full name, UHID, or ID."}), 400

    clean_patient_query = re.sub(r'[<>{}[\]\\]', '', patient_query).strip()
    if len(clean_patient_query) < 1 or (not clean_patient_query.isdigit() and len(clean_patient_query) < 2):
        return jsonify({'success': False, 'error': "Patient search term must be at least 2 characters or a patient ID."}), 400

    # Fast path: Try direct index lookup on patient_code or patient_id first
    rows = []
    if clean_patient_query.upper().startswith('UHID-') or clean_patient_query.isdigit():
        pid_val = int(clean_patient_query) if clean_patient_query.isdigit() else 0
        rows = db.execute_query(
            """SELECT patient_id, name, patient_code, ward_type, bed_number, age, gender, status
               FROM patients
               WHERE patient_code = %s OR patient_id = %s LIMIT 1""",
            (clean_patient_query, pid_val),
            fetch=True
        ) or []

    if not rows:
        like_term = f"%{clean_patient_query}%"
        rows = db.execute_query(
            """
            SELECT patient_id, name, patient_code, ward_type, bed_number, age, gender, status
            FROM patients
            WHERE (
                LOWER(patient_code) = LOWER(%s)
                OR LOWER(name) = LOWER(%s)
                OR LOWER(name) LIKE LOWER(%s)
                OR CAST(patient_id AS CHAR) = %s
            )
            ORDER BY 
                CASE 
                    WHEN status = 'admitted' THEN 1 
                    ELSE 2 
                END,
                CASE 
                    WHEN LOWER(patient_code) = LOWER(%s) THEN 1
                    WHEN LOWER(name) = LOWER(%s) THEN 2
                    ELSE 3
                END,
                patient_id ASC
            """,
            (clean_patient_query, clean_patient_query, like_term, clean_patient_query,
             clean_patient_query, clean_patient_query),
            fetch=True
        ) or []

    if not rows:
        return jsonify({
            'success': False,
            'error': f"No patient records found matching '{clean_patient_query}'. Please verify the patient name or UHID with the hospital desk."
        }), 404

    admitted_matches = [p for p in rows if p.get('status') == 'admitted']

    if not admitted_matches:
        return jsonify({
            'success': False,
            'error': f"Patient '{rows[0]['name']}' ({rows[0].get('patient_code')}) has already been discharged. Active attendant access is only available for currently admitted patients."
        }), 403

    selected_patient = None
    exact_code = [p for p in admitted_matches if p.get('patient_code', '').lower() == clean_patient_query.lower()]
    exact_name = [p for p in admitted_matches if p.get('name', '').lower() == clean_patient_query.lower()]

    if exact_code:
        selected_patient = exact_code[0]
    elif len(exact_name) == 1:
        selected_patient = exact_name[0]
    elif len(admitted_matches) == 1:
        selected_patient = admitted_matches[0]
    else:
        specified_pid = data.get('patient_id')
        if specified_pid:
            for p in admitted_matches:
                if str(p['patient_id']) == str(specified_pid):
                    selected_patient = p
                    break

        if not selected_patient:
            return jsonify({
                'success': False,
                'multiple_matches': True,
                'matches': [{
                    'patient_id': p['patient_id'],
                    'name': p['name'],
                    'patient_code': p.get('patient_code'),
                    'ward_type': p.get('ward_type'),
                    'bed_number': p.get('bed_number'),
                    'age': p.get('age'),
                    'gender': p.get('gender')
                } for p in admitted_matches],
                'message': f"Found {len(admitted_matches)} admitted patients matching '{clean_patient_query}'. Please select the correct patient."
            }), 200

    patient_id = selected_patient['patient_id']
    session_data = generate_attendant_session_token(
        patient_id=patient_id,
        attendant_name=clean_attendant_name,
        token_hash='manual-login',
        expires_hours=8
    )

    AuditLog.log(
        action='ATTENDANT_MANUAL_LOGIN_GRANTED',
        entity_type='patient',
        entity_id=patient_id,
        ip_address=request.remote_addr,
        new_value={'attendant_name': clean_attendant_name, 'relationship': relationship, 'patient_id': patient_id},
        description=f"Attendant '{clean_attendant_name}' (rel: {relationship or 'Family'}) logged in manually for Patient '{selected_patient['name']}' ({selected_patient.get('patient_code')})"
    )

    redirect_url = f"/Attendant/patient_update_mobile_view_replica/patient_update_mobile_view_replica.html?patient_id={patient_id}&token={session_data['access_token']}"

    resp = jsonify({
        'success': True,
        'access_granted': True,
        'message': f"Access granted for patient {selected_patient['name']}",
        'session': session_data,
        'access_token': session_data['access_token'],
        'patient_id': patient_id,
        'patient_name': selected_patient['name'],
        'patient_code': selected_patient.get('patient_code'),
        'ward_type': selected_patient.get('ward_type'),
        'bed_number': selected_patient.get('bed_number'),
        'attendant_name': clean_attendant_name,
        'redirect_url': redirect_url
    })

    resp.set_cookie('jeevan_setu_token', session_data['access_token'], max_age=28800, samesite='Lax', path='/')
    resp.set_cookie('jeevan_setu_attendant_patient_id', str(patient_id), max_age=28800, samesite='Lax', path='/')
    resp.set_cookie('jeevan_setu_attendant_name', clean_attendant_name, max_age=28800, samesite='Lax', path='/')

    return resp, 200


@attendant_bp.route('/search-patients', methods=['GET'])
def api_attendant_search_patients():
    """Public: Live search for admitted patients."""
    q = request.args.get('q', '').strip()
    if not q or (not q.isdigit() and len(q) < 2):
        return jsonify({'success': True, 'patients': [], 'data': []}), 200

    like_term = f"%{q}%"
    rows = db.execute_query(
        """
        SELECT patient_id, name, patient_code, ward_type, bed_number
        FROM patients
        WHERE status = 'admitted'
          AND (LOWER(name) LIKE LOWER(%s) OR LOWER(patient_code) LIKE LOWER(%s) OR CAST(patient_id AS CHAR) = %s)
        ORDER BY name ASC
        LIMIT 8
        """,
        (like_term, like_term, q),
        fetch=True
    ) or []

    return jsonify({
        'success': True,
        'patients': rows,
        'data': rows
    }), 200


# =============================================================
# 3. ATTENDANT DASHBOARD DATA APIS (READ-ONLY WITH ISOLATION)
# =============================================================

@attendant_bp.route('/session', methods=['GET'])
def api_get_attendant_session():
    """Check if the attendant session token is valid."""
    session = get_current_attendant_session()
    if not session:
        return jsonify({'success': False, 'error': 'Attendant access required. Please scan the patient\'s QR code.'}), 401

    return jsonify({
        'success': True,
        'patient_id': session['patient_id'],
        'attendant_name': session['attendant_name']
    }), 200


@attendant_bp.route('/patient', methods=['GET'])
@attendant_bp.route('/view', methods=['GET'])
@attendant_bp.route('/api/view', methods=['GET'])
def api_get_attendant_patient_data():
    """
    Read-only patient recovery status and vitals for the attendant dashboard.
    Strictly isolated:
    - Resolves patient_id strictly from the verified attendant session token.
    - Direct URL access without a valid session returns 401 Unauthorized with
      'Attendant access required. Please scan the patient\'s QR code.'
    - Cross-patient URL tampering (?patient_id=X) is ignored and the verified patient is returned.
    """
    session = get_current_attendant_session()
    
    # Only check staff user if explicit Authorization header is passed with a staff token
    auth_header = request.headers.get('Authorization', '')
    user = None
    if auth_header.startswith('Bearer ') and not session:
        user = get_current_authenticated_user()

    patient_id = None
    attendant_name = 'Attendant'

    if session:
        # Strict session isolation: use the authorized patient_id encoded in the signed JWT
        patient_id = int(session['patient_id'])
        attendant_name = session.get('attendant_name', 'Attendant')
        req_pid = request.args.get('patient_id') or request.args.get('id')
        if req_pid is not None and str(req_pid).strip() != '':
            try:
                if int(req_pid) != patient_id:
                    return jsonify({
                        'success': False,
                        'error': 'Access denied: this access pass is not authorized for the requested patient.'
                    }), 403
            except (ValueError, TypeError):
                return jsonify({'success': False, 'error': 'Invalid patient_id parameter'}), 400
    elif request.args.get('token') or request.args.get('qr_token'):
        raw_qr = (request.args.get('token') or request.args.get('qr_token') or '').strip()
        val = PatientQRToken.validate_token(raw_qr)
        if val.get('valid') and val.get('patient_id'):
            patient_id = val['patient_id']
            attendant_name = 'Family Attendant'
        else:
            return jsonify({
                'success': False,
                'error': val.get('error', 'Invalid or expired QR token.')
            }), 401
    elif request.args.get('code') or request.args.get('access_code'):
        code_str = (request.args.get('code') or request.args.get('access_code') or '').strip()
        val = PatientQRToken.validate_access_code(code_str)
        if val.get('valid') and val.get('patient_id'):
            patient_id = val['patient_id']
            attendant_name = 'Family Attendant'
        else:
            return jsonify({
                'success': False,
                'error': val.get('error', 'Invalid or expired access code.')
            }), 401
    elif user and getattr(user, 'role', '').lower() in ('doctor', 'nurse', 'admin'):
        # Explicit clinical staff token preview
        req_pid = request.args.get('patient_id') or request.args.get('id')
        if not req_pid:
            return jsonify({'success': False, 'error': 'Missing required patient_id parameter'}), 400
        try:
            patient_id = int(req_pid)
        except (ValueError, TypeError):
            return jsonify({'success': False, 'error': 'patient_id must be a valid integer'}), 400
        attendant_name = getattr(user, 'full_name', 'Clinical Staff')
    else:
        # Unauthenticated direct access is blocked
        return jsonify({
            'success': False,
            'error': 'Attendant access required. Please scan the patient\'s QR code.'
        }), 401

    patient = Patient.get_by_id(patient_id)
    if not patient:
        return jsonify({'success': False, 'error': f'Patient #{patient_id} not found'}), 404

    is_poll = (request.args.get('poll', '').lower() in ('1', 'true')
               or request.headers.get('X-Auto-Refresh') == '1')
    if not is_poll:
        try:
            import threading
            from models.audit_log_model import AuditLog
            threading.Thread(
                target=AuditLog.log,
                kwargs={'action': 'view_attendant_api', 'entity_type': 'patient', 'entity_id': patient_id, 'description': f'Attendant view for patient {patient_id}'},
                daemon=True
            ).start()
        except Exception:
            pass

    # Re-use already fetched latest vitals and EWS from Patient model to eliminate duplicate DB queries
    vitals = patient.get('latest_vitals')
    vitals_history = Vitals.get_history(patient_id, limit=5)

    # Format vitals summary
    vitals_summary = None
    if vitals:
        bp_sys = vitals.get('blood_pressure_sys') or vitals.get('systolic_bp')
        bp_dia = vitals.get('blood_pressure_dia') or vitals.get('diastolic_bp')
        bp_str = f"{float(bp_sys):.0f}/{float(bp_dia):.0f}" if (bp_sys is not None and bp_dia is not None) else (f"{float(bp_sys):.0f}" if bp_sys is not None else "--")

        rec_at = vitals.get('recorded_at')
        if hasattr(rec_at, 'isoformat'):
            rec_at_str = rec_at.isoformat()
        else:
            rec_at_str = str(rec_at) if rec_at else None

        vitals_summary = {
            'heart_rate': vitals.get('heart_rate'),
            'systolic_bp': bp_sys,
            'diastolic_bp': bp_dia,
            'blood_pressure': bp_str,
            'temperature': vitals.get('temperature'),
            'respiratory_rate': vitals.get('respiratory_rate'),
            'spo2': vitals.get('spo2'),
            'ews_score': vitals.get('ews_score', 0),
            'recorded_at': rec_at_str
        }

    # Latest EWS — precalculated in Patient model, no redundant SELECT
    total_score = patient.get('ews_score', 0)
    risk_level = patient.get('ews_risk_level', 'LOW')
    from services.decision_service import evaluate
    clinical_eval = evaluate(total_score)
    condition = patient.get('condition') or clinical_eval['condition']
    if total_score >= 5 and condition != 'Critical':
        condition = 'Critical'
    elif total_score >= 3 and condition == 'Stable':
        condition = 'Moderate Risk'
    recommendation = patient.get('recommendation') or clinical_eval['recommendation']

    # Assigned Nurse Contact Resolution
    assigned_nurse_obj = {
        'nurse_assigned': False,
        'has_phone': False,
        'nurse_name': None,
        'phone_number': None,
        'tel_uri': None,
        'ward': patient.get('ward_type'),
        'message': 'No nurse is currently assigned to this patient.'
    }
    assigned_nurse_user_id = patient.get('assigned_nurse')
    if assigned_nurse_user_id:
        n_rows = db.execute_query(
            """SELECT u.user_id, u.full_name as user_full_name, u.contact_number,
                      n.nurse_id, n.full_name as nurse_full_name, n.phone_number, n.ward_assignment, n.shift
               FROM users u
               LEFT JOIN nurses n ON n.user_id = u.user_id
               WHERE u.user_id = %s LIMIT 1""",
            (assigned_nurse_user_id,), fetch=True
        )
        if n_rows:
            nr = n_rows[0]
            n_name = nr.get('nurse_full_name') or nr.get('user_full_name') or f"Nurse #{assigned_nurse_user_id}"
            n_phone = (nr.get('phone_number') or nr.get('contact_number') or '').strip() or None
            clean_tel = re.sub(r'[^\+0-9]', '', n_phone) if n_phone else None
            assigned_nurse_obj = {
                'nurse_assigned': True,
                'has_phone': bool(n_phone),
                'nurse_name': n_name,
                'phone_number': n_phone,
                'tel_uri': f"tel:{clean_tel}" if clean_tel else None,
                'ward': nr.get('ward_assignment') or patient.get('ward_type'),
                'shift': nr.get('shift'),
                'message': 'Assigned nurse details available.' if n_phone else 'The assigned nurse has not registered a contact number yet.'
            }

    # Permitted latest transfer status (ward/status only; zero confidential notes)
    transfer_summary = None
    try:
        tr_rows = db.execute_query(
            """SELECT status, from_ward, to_ward, requested_at
               FROM transfers WHERE patient_id = %s
               ORDER BY transfer_id DESC LIMIT 1""",
            (patient_id,), fetch=True
        )
        if tr_rows:
            tr = tr_rows[0]
            transfer_summary = {
                'status': tr.get('status'),
                'from_ward': tr.get('from_ward'),
                'to_ward': tr.get('to_ward'),
                'requested_at': str(tr['requested_at']) if tr.get('requested_at') else None,
            }
    except Exception:
        pass

    return jsonify({
        'success': True,
        'data': {
            'patient_id': patient['patient_id'],
            'name': patient['name'],
            'patient_name': patient['name'],
            'patient_code': patient['patient_code'],
            'age': patient['age'],
            'gender': patient['gender'],
            'ward_type': patient['ward_type'],
            'bed_number': patient['bed_number'],
            'diagnosis': patient.get('diagnosis', 'Clinical Care'),
            'admission_date': str(patient['admission_date']) if patient.get('admission_date') else None,
            'status': patient['status'],
            'total_score': total_score,
            'risk_level': risk_level,
            'condition': condition,
            'recommendation': recommendation,
            'transfer_status': transfer_summary,
            'attendant_name': attendant_name,
            'assigned_nurse': assigned_nurse_obj,
            'latest_vitals': vitals_summary,
            'latest_vitals_summary': vitals_summary,
            'vitals_history': vitals_history
        }
    }), 200


# =============================================================
# 4. ATTENDANT PREFERENCES API (Language & Display Settings)
# =============================================================

_ATTENDANT_PREFERENCES = {}

@attendant_bp.route('/preferences', methods=['GET', 'POST', 'PUT'])
def api_attendant_preferences():
    """
    Get or update attendant preferences (language, display) for active session.
    Persists across attendant sessions without altering the database schema.
    """
    session = get_current_attendant_session()
    patient_id = session.get('patient_id') if session else request.args.get('patient_id')
    pref_key = f"attendant_{patient_id}" if patient_id else "attendant_default"

    if request.method in ('POST', 'PUT'):
        data = request.get_json(silent=True) or request.form.to_dict() or {}
        lang = data.get('language') or data.get('lang') or 'en'
        if lang in ('en', 'kn', 'hi', 'ta', 'te', 'ml'):
            _ATTENDANT_PREFERENCES[pref_key] = {
                'language': lang,
                'updated_at': datetime.now(timezone.utc).isoformat()
            }
        saved_prefs = _ATTENDANT_PREFERENCES.get(pref_key, {'language': 'en'})
        return jsonify({
            'success': True,
            'message': 'Preferences saved successfully.',
            'language': saved_prefs.get('language', 'en'),
            'preferences': saved_prefs
        }), 200

    # GET
    prefs = _ATTENDANT_PREFERENCES.get(pref_key, {'language': 'en'})
    return jsonify({
        'success': True,
        'language': prefs.get('language', 'en'),
        'preferences': prefs
    }), 200


# =============================================================
# 5. ASSIGNED NURSE CONTACT & CALLING API (STRICTLY SESSION-ISOLATED)
# =============================================================

@attendant_bp.route('/assigned-nurse', methods=['GET'])
@attendant_bp.route('/api/v1/attendant/assigned-nurse', methods=['GET'])
def api_get_assigned_nurse():
    """
    Attendant: Dynamically determine the nurse assigned to the session's patient
    and retrieve their registered phone number for direct calling.
    Strictly isolated: An attendant cannot query or call nurses for other patients.
    Returns:
    - nurse_assigned: false (if no nurse is assigned)
    - has_phone: false (if nurse assigned but contact number not registered)
    - has_phone: true, phone_number, tel_uri (if nurse registered their contact number)
    """
    session = get_current_attendant_session()
    auth_header = request.headers.get('Authorization', '')
    user = None
    if auth_header.startswith('Bearer ') and not session:
        user = get_current_authenticated_user()

    patient_id = None
    if session:
        patient_id = session.get('patient_id')
    elif request.args.get('token') or request.args.get('qr_token'):
        raw_qr = (request.args.get('token') or request.args.get('qr_token') or '').strip()
        val = PatientQRToken.validate_token(raw_qr)
        if val.get('valid') and val.get('patient_id'):
            patient_id = val['patient_id']
    elif request.args.get('code') or request.args.get('access_code'):
        code_str = (request.args.get('code') or request.args.get('access_code') or '').strip()
        val = PatientQRToken.validate_access_code(code_str)
        if val.get('valid') and val.get('patient_id'):
            patient_id = val['patient_id']
    elif user and getattr(user, 'role', '').lower() in ('doctor', 'nurse', 'admin'):
        req_pid = request.args.get('patient_id') or request.args.get('id')
        if req_pid:
            try:
                patient_id = int(req_pid)
            except (ValueError, TypeError):
                pass

    if not patient_id:
        return jsonify({
            'success': False,
            'error': "Attendant access required. Please scan the patient's QR code."
        }), 401

    # Lightweight query for assigned nurse user_id and ward
    p_rows = db.execute_query(
        "SELECT patient_id, assigned_nurse, ward_type FROM patients WHERE patient_id = %s LIMIT 1",
        (patient_id,),
        fetch=True
    )
    if not p_rows:
        return jsonify({'success': False, 'error': f"Patient #{patient_id} not found."}), 404

    patient_rec = p_rows[0]
    assigned_nurse_user_id = patient_rec.get('assigned_nurse')
    ward_type = patient_rec.get('ward_type')
    if not assigned_nurse_user_id:
        return jsonify({
            'success': True,
            'nurse_assigned': False,
            'has_phone': False,
            'nurse_name': None,
            'phone_number': None,
            'tel_uri': None,
            'ward': ward_type,
            'message': 'No nurse is currently assigned to this patient.'
        }), 200

    # Query nurse information from database
    rows = db.execute_query(
        """SELECT u.user_id, u.full_name as user_full_name, u.contact_number,
                  n.nurse_id, n.full_name as nurse_full_name, n.phone_number, n.ward_assignment, n.shift, n.specialization
           FROM users u
           LEFT JOIN nurses n ON n.user_id = u.user_id
           WHERE u.user_id = %s LIMIT 1""",
        (assigned_nurse_user_id,), fetch=True
    )

    if not rows:
        return jsonify({
            'success': True,
            'nurse_assigned': False,
            'has_phone': False,
            'nurse_name': None,
            'phone_number': None,
            'tel_uri': None,
            'ward': ward_type,
            'message': 'No nurse is currently assigned to this patient.'
        }), 200

    r = rows[0]
    nurse_name = r.get('nurse_full_name') or r.get('user_full_name') or f"Nurse #{assigned_nurse_user_id}"
    phone = (r.get('phone_number') or r.get('contact_number') or '').strip() or None
    ward = r.get('ward_assignment') or ward_type
    shift = r.get('shift')

    if not phone:
        return jsonify({
            'success': True,
            'nurse_assigned': True,
            'has_phone': False,
            'nurse_name': nurse_name,
            'phone_number': None,
            'tel_uri': None,
            'ward': ward,
            'shift': shift,
            'message': 'The assigned nurse has not registered a contact number yet.'
        }), 200

    # Clean telephone string for native tel: URI
    clean_tel = re.sub(r'[^\+0-9]', '', phone)
    return jsonify({
        'success': True,
        'nurse_assigned': True,
        'has_phone': True,
        'nurse_name': nurse_name,
        'phone_number': phone,
        'tel_uri': f"tel:{clean_tel}",
        'ward': ward,
        'shift': shift,
        'message': 'Assigned nurse contact information retrieved successfully.'
    }), 200


