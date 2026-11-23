/**
 * clinical_vitals_ews.js — Shared Controller for Nurse Enter Vitals & Doctor EWS Calculator
 * Uses authoritative backend APIs:
 *   - GET  /api/v1/patients?status=admitted&limit=100
 *   - GET  /api/v1/patients/<patient_id>
 *   - GET  /api/v1/vitals/patient/<patient_id>/history?limit=5
 *   - POST /api/v1/vitals/patient/<patient_id>/submit
 */
(function (window) {
  'use strict';

  const API_BASE = '/api/v1/vitals';
  const PATIENT_API = '/api/v1/patients';

  const RANGES = {
    heart_rate: { min: 20, max: 300, label: 'Heart Rate', unit: 'bpm', el: 'input-heart-rate', err: 'err-heart-rate' },
    respiratory_rate: { min: 4, max: 80, label: 'Respiratory Rate', unit: '/min', el: 'input-respiratory-rate', err: 'err-respiratory-rate' },
    systolic_bp: { min: 40, max: 300, label: 'Systolic BP', unit: 'mmHg', el: 'input-systolic-bp', err: 'err-systolic-bp' },
    temperature: { min: 25.0, max: 45.0, label: 'Temperature', unit: '°C', el: 'input-temperature', err: 'err-temperature' }
  };

  let portalRole = 'nurse';
  let authorizedPatients = [];
  let currentPatientId = null;
  let currentPatient = null;
  let latestVitalsRow = null;
  let isSubmitting = false;

  function el(id) {
    return document.getElementById(id);
  }

  function esc(str) {
    if (str === null || str === undefined) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }

  function getAuthToken() {
    if (portalRole === 'nurse' && typeof window.getNurseAuthToken === 'function') {
      return window.getNurseAuthToken() || '';
    }
    if (portalRole === 'doctor' && typeof window.getDoctorAuthToken === 'function') {
      return window.getDoctorAuthToken() || '';
    }
    const keys = portalRole === 'nurse'
      ? ['jeevan_setu_nurse_token', 'jeevan_setu_token']
      : ['jeevan_setu_doctor_token', 'jeevan_setu_token'];
    for (const k of keys) {
      const v = localStorage.getItem(k) || sessionStorage.getItem(k);
      if (v) return v;
    }
    return '';
  }

  function getAuthHeaders(extra = {}) {
    const h = { 'Content-Type': 'application/json', 'Accept': 'application/json', ...extra };
    const t = getAuthToken();
    if (t) h['Authorization'] = `Bearer ${t}`;
    return h;
  }

  function showToast(msg, type = 'info') {
    const c = el('toast-container');
    if (!c) return;
    const colors = {
      success: 'bg-emerald-600/95 border-emerald-400/30',
      error: 'bg-red-600/95 border-red-400/30',
      warning: 'bg-amber-600/95 border-amber-400/30',
      info: 'bg-cyan-600/95 border-cyan-400/30'
    };
    const icons = { success: 'check_circle', error: 'error', warning: 'warning', info: 'info' };
    const div = document.createElement('div');
    div.className = `${colors[type] || colors.info} border text-white px-4 py-3 rounded-xl shadow-xl backdrop-blur-md flex items-center gap-2 text-xs font-semibold pointer-events-auto transition-all duration-300 translate-y-2 opacity-0`;
    div.innerHTML = `<span class="material-symbols-outlined text-base">${icons[type] || 'info'}</span><span>${esc(msg)}</span>`;
    c.appendChild(div);
    requestAnimationFrame(() => div.classList.remove('translate-y-2', 'opacity-0'));
    setTimeout(() => {
      div.classList.add('opacity-0', '-translate-y-2');
      setTimeout(() => div.remove(), 300);
    }, 4000);
  }

  function ewsBadgeClass(score) {
    const s = Number(score || 0);
    if (s >= 7) return 'bg-rose-500/20 text-rose-300 border-rose-500/40';
    if (s >= 5) return 'bg-orange-500/20 text-orange-300 border-orange-500/40';
    if (s >= 3) return 'bg-amber-500/20 text-amber-300 border-amber-500/40';
    return 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30';
  }

  function clearFieldErrors() {
    Object.values(RANGES).forEach(cfg => {
      const inp = el(cfg.el);
      const err = el(cfg.err);
      const card = inp ? inp.closest('.vital-input-card') : null;
      if (card) card.classList.remove('has-error');
      if (err) {
        err.textContent = '';
        err.classList.add('hidden');
      }
    });
    const banner = el('form-error-banner');
    if (banner) {
      banner.textContent = '';
      banner.classList.add('hidden');
    }
  }

  function setFieldError(key, msg) {
    const cfg = RANGES[key];
    if (!cfg) return;
    const inp = el(cfg.el);
    const err = el(cfg.err);
    const card = inp ? inp.closest('.vital-input-card') : null;
    if (card) card.classList.add('has-error');
    if (err) {
      err.textContent = msg;
      err.classList.remove('hidden');
    }
  }

  function resetVitalsForm() {
    clearFieldErrors();
    ['input-heart-rate', 'input-respiratory-rate', 'input-systolic-bp', 'input-diastolic-bp', 'input-temperature', 'input-spo2', 'input-notes'].forEach(id => {
      const node = el(id);
      if (node) node.value = '';
    });
    const avpu = el('input-avpu');
    if (avpu) avpu.value = '';
    const prefillBadge = el('prefill-indicator');
    if (prefillBadge) prefillBadge.classList.add('hidden');
  }

  function populateFromLatestVitals() {
    if (!latestVitalsRow) {
      showToast('No previously recorded vitals available for this patient.', 'warning');
      return;
    }
    clearFieldErrors();
    if (latestVitalsRow.heart_rate != null) el('input-heart-rate').value = latestVitalsRow.heart_rate;
    if (latestVitalsRow.respiratory_rate != null) el('input-respiratory-rate').value = latestVitalsRow.respiratory_rate;
    if (latestVitalsRow.blood_pressure_sys != null) el('input-systolic-bp').value = latestVitalsRow.blood_pressure_sys;
    if (latestVitalsRow.blood_pressure_dia != null && el('input-diastolic-bp')) el('input-diastolic-bp').value = latestVitalsRow.blood_pressure_dia;
    if (latestVitalsRow.temperature != null) el('input-temperature').value = latestVitalsRow.temperature;
    if (latestVitalsRow.spo2 != null && el('input-spo2')) el('input-spo2').value = latestVitalsRow.spo2;
    const prefillBadge = el('prefill-indicator');
    if (prefillBadge) prefillBadge.classList.remove('hidden');
    showToast('Pre-filled from latest recorded observation. Verify values before submitting.', 'info');
  }

  function renderPatientDropdown(filterText = '') {
    const listEl = el('patient-dropdown-list');
    if (!listEl) return;
    const q = filterText.trim().toLowerCase();
    const matches = authorizedPatients.filter(p => {
      if (!q) return true;
      const fields = [p.name, p.patient_code, p.bed_number, p.ward_name, p.ward_type]
        .map(v => String(v || '').toLowerCase());
      return fields.some(f => f.includes(q));
    });

    if (!matches.length) {
      listEl.innerHTML = `<div class="p-4 text-center text-xs text-slate-400">No authorized patients match "${esc(filterText)}".</div>`;
      return;
    }

    listEl.innerHTML = matches.map(p => {
      const code = p.patient_code || `UHID-${String(p.patient_id).padStart(5, '0')}`;
      const bed = p.bed_number || 'Unassigned';
      const ward = p.ward_name || p.ward_type || 'Ward';
      const ews = p.ews_score ?? p.latest_vitals?.ews_score ?? 0;
      const isSel = Number(currentPatientId) === Number(p.patient_id);
      return `
        <button type="button" data-select-pid="${p.patient_id}"
          class="w-full text-left px-3.5 py-2.5 flex items-center justify-between gap-2 text-xs transition-colors border-b border-slate-800/60 last:border-b-0 ${isSel ? 'bg-cyan-500/15 text-white' : 'hover:bg-slate-800/70 text-slate-200'}">
          <div class="min-w-0">
            <p class="font-bold truncate">${esc(p.name)}</p>
            <p class="text-[11px] text-slate-400 font-mono truncate">${esc(code)} • ${esc(ward)} (${esc(bed)})</p>
          </div>
          <span class="px-2 py-0.5 rounded-full border text-[10px] font-bold flex-shrink-0 ${ewsBadgeClass(ews)}">EWS ${ews}</span>
        </button>
      `;
    }).join('');
  }

  async function loadAuthorizedPatients() {
    const listEl = el('patient-dropdown-list');
    const searchInput = el('patient-search-input');
    try {
      const res = await fetch(`${PATIENT_API}?status=admitted&limit=100`, { headers: getAuthHeaders(), cache: 'no-store' });
      if (res.status === 401) {
        window.location.href = '../../Login/Login.html';
        return;
      }
      const json = await res.json();
      if (!res.ok || !json.success) throw new Error(json.error || `HTTP ${res.status}`);
      authorizedPatients = json.patients || json.data || [];

      if (!authorizedPatients.length) {
        if (searchInput) searchInput.value = 'No assigned patients available';
        if (listEl) listEl.innerHTML = `<div class="p-4 text-center text-xs text-slate-400">No patients are currently assigned to your account.</div>`;
        return;
      }

      renderPatientDropdown('');
      const urlPid = new URLSearchParams(window.location.search).get('patient_id');
      const target = (urlPid && authorizedPatients.find(p => String(p.patient_id) === String(urlPid))) || authorizedPatients[0];
      if (target) await selectPatient(target.patient_id, false);
    } catch (err) {
      console.error('Patient list load error:', err);
      if (listEl) listEl.innerHTML = `<div class="p-4 text-center text-xs text-rose-400">Failed to load authorized patients.</div>`;
    }
  }

  async function selectPatient(patientId, resetInputs = true) {
    currentPatientId = Number(patientId);
    if (resetInputs) resetVitalsForm();
    el('ews-result-panel')?.classList.add('hidden');

    try {
      const u = new URL(window.location.href);
      u.searchParams.set('patient_id', String(currentPatientId));
      window.history.replaceState({ patient_id: currentPatientId }, '', u.toString());
    } catch (e) { }

    await Promise.all([loadPatientProfile(currentPatientId), loadRecentVitals(currentPatientId)]);
    renderPatientDropdown(el('patient-search-input')?.dataset.filtering === 'true' ? el('patient-search-input').value : '');
  }

  async function loadPatientProfile(patientId, isSilentPoll = false) {
    try {
      const res = await fetch(`${PATIENT_API}/${patientId}`, { headers: getAuthHeaders(), cache: 'no-store' });
      const json = await res.json();
      if (!res.ok || !json.success) throw new Error(json.error || `HTTP ${res.status}`);
      const p = json.data || json.patient || {};
      currentPatient = p;

      const code = p.patient_code || `UHID-${String(p.patient_id).padStart(5, '0')}`;
      const bed = p.bed_number || 'Unassigned';
      const ward = p.ward_name || p.ward_type || 'Ward';
      const ews = p.ews_score ?? p.latest_vitals?.ews_score ?? 0;

      const searchInp = el('patient-search-input');
      if (searchInp && (!isSilentPoll || (searchInp.dataset.filtering !== 'true' && document.activeElement !== searchInp))) {
        searchInp.value = `${code} — ${p.name} (${bed})`;
        searchInp.dataset.filtering = 'false';
      }
      if (el('patient-card-name')) el('patient-card-name').textContent = p.name || '--';
      if (el('patient-card-uhid')) el('patient-card-uhid').textContent = code;
      if (el('patient-card-bed')) el('patient-card-bed').textContent = `${ward} • Bed ${bed}`;
      if (el('patient-card-age-gender')) el('patient-card-age-gender').textContent = `${p.age || '--'}y / ${p.gender || '--'}`;
      if (el('patient-card-diagnosis')) el('patient-card-diagnosis').textContent = p.diagnosis || 'Not specified';
      if (el('patient-card-clinician')) {
        el('patient-card-clinician').textContent = portalRole === 'nurse'
          ? (p.doctor_name || 'Assigned Doctor')
          : (p.nurse_name || 'Assigned Nurse');
      }
      if (el('patient-card-ews')) {
        el('patient-card-ews').textContent = ews;
        el('patient-card-ews').className = `px-3 py-1 rounded-xl border text-lg font-bold font-mono ${ewsBadgeClass(ews)}`;
      }
      if (el('link-ews-trends')) {
        el('link-ews-trends').href = `../Doctor_ews_trends/Doctor_ews_trends.html?patient_id=${patientId}`;
      }
      if (el('save-vitals-btn')) el('save-vitals-btn').disabled = false;
    } catch (err) {
      console.error('Patient profile error:', err);
      showToast(err.message || 'Unable to load patient details.', 'error');
    }
  }

  async function loadRecentVitals(patientId) {
    const tbody = el('recent-vitals-tbody');
    if (!tbody) return;
    try {
      const res = await fetch(`${API_BASE}/patient/${patientId}/history?limit=5`, { headers: getAuthHeaders(), cache: 'no-store' });
      const json = await res.json();
      const rows = (json.success && Array.isArray(json.data)) ? json.data : (json.vitals || []);
      latestVitalsRow = rows.length ? rows[0] : null;

      if (el('patient-card-last-vitals')) {
        el('patient-card-last-vitals').textContent = latestVitalsRow && latestVitalsRow.recorded_at
          ? new Date(latestVitalsRow.recorded_at).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
          : 'No prior vitals';
      }

      if (!rows.length) {
        tbody.innerHTML = `<tr><td colspan="6" class="py-6 text-center text-xs text-slate-400">No recorded vital observations yet.</td></tr>`;
        return;
      }

      tbody.innerHTML = rows.map(v => {
        const ts = v.recorded_at ? new Date(v.recorded_at).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '--';
        const ews = v.ews_score ?? 0;
        return `
          <tr class="hover:bg-slate-800/40 transition-colors">
            <td class="py-2.5 px-3 font-mono text-[11px] text-slate-300">${esc(ts)}</td>
            <td class="py-2.5 px-3 font-mono text-white">${v.heart_rate ?? '--'} bpm</td>
            <td class="py-2.5 px-3 font-mono text-white">${v.respiratory_rate ?? '--'} /min</td>
            <td class="py-2.5 px-3 font-mono text-white">${v.blood_pressure_sys ?? '--'}${v.blood_pressure_dia ? '/' + v.blood_pressure_dia : ''} mmHg</td>
            <td class="py-2.5 px-3 font-mono text-white">${v.temperature ?? '--'} °C</td>
            <td class="py-2.5 px-3 text-center"><span class="px-2 py-0.5 rounded-full border text-[10px] font-bold ${ewsBadgeClass(ews)}">EWS ${ews}</span></td>
          </tr>
        `;
      }).join('');
    } catch (e) {
      tbody.innerHTML = `<tr><td colspan="6" class="py-6 text-center text-xs text-slate-400">Unable to load recent vitals history.</td></tr>`;
    }
  }

  function validateInputs() {
    clearFieldErrors();
    if (!currentPatientId) {
      showToast('Please select an authorized patient first.', 'warning');
      return null;
    }

    const payload = {};
    const errors = [];

    for (const [key, cfg] of Object.entries(RANGES)) {
      const raw = (el(cfg.el)?.value ?? '').trim();
      if (raw === '') {
        const msg = `${cfg.label} is required.`;
        setFieldError(key, msg);
        errors.push(msg);
        continue;
      }
      const num = Number(raw);
      if (!Number.isFinite(num)) {
        const msg = `${cfg.label} must be a valid number.`;
        setFieldError(key, msg);
        errors.push(msg);
        continue;
      }
      if (num < cfg.min || num > cfg.max) {
        const msg = `${cfg.label} must be between ${cfg.min} and ${cfg.max} ${cfg.unit}.`;
        setFieldError(key, msg);
        errors.push(msg);
        continue;
      }
      payload[key] = num;
    }

    // Optional fields
    const dbp = (el('input-diastolic-bp')?.value ?? '').trim();
    if (dbp !== '') payload.diastolic_bp = Number(dbp);
    const spo2 = (el('input-spo2')?.value ?? '').trim();
    if (spo2 !== '') payload.spo2 = Number(spo2);
    const avpu = (el('input-avpu')?.value ?? '').trim();
    if (avpu !== '') payload.avpu = avpu;
    const notes = (el('input-notes')?.value ?? '').trim();
    if (notes !== '') payload.notes = notes;

    if (errors.length) {
      const banner = el('form-error-banner');
      if (banner) {
        banner.textContent = errors[0];
        banner.classList.remove('hidden');
      }
      return null;
    }
    return payload;
  }

  function renderEwsResult(data) {
    const panel = el('ews-result-panel');
    if (!panel || !data) return;
    panel.classList.remove('hidden');

    const total = data.total_score ?? 0;
    const scores = data.scores || {};
    if (el('result-total-score')) {
      el('result-total-score').textContent = total;
      el('result-total-score').className = `text-4xl font-extrabold font-mono ${total >= 7 ? 'text-rose-400' : total >= 5 ? 'text-orange-400' : total >= 3 ? 'text-amber-300' : 'text-emerald-400'}`;
    }
    if (el('result-hr-score')) el('result-hr-score').textContent = `+${scores.heart_rate ?? 0}`;
    if (el('result-rr-score')) el('result-rr-score').textContent = `+${scores.respiratory_rate ?? 0}`;
    if (el('result-sbp-score')) el('result-sbp-score').textContent = `+${scores.systolic_bp ?? 0}`;
    if (el('result-temp-score')) el('result-temp-score').textContent = `+${scores.temperature ?? 0}`;

    if (el('result-condition')) {
      el('result-condition').textContent = data.condition || 'Normal';
      el('result-condition').className = `inline-flex items-center px-3 py-1 rounded-full border text-xs font-bold ${ewsBadgeClass(total)}`;
    }
    if (el('result-recommendation')) el('result-recommendation').textContent = data.recommendation || 'Continue routine monitoring.';

    const abList = el('result-abnormal-list');
    if (abList) {
      const ab = data.abnormal_parameters || [];
      abList.innerHTML = ab.length
        ? ab.map(p => `<li class="text-xs text-amber-200"><strong>${esc(p.name)}:</strong> ${esc(p.value)} ${esc(p.unit)} (Score +${esc(p.score)})</li>`).join('')
        : `<li class="text-xs text-emerald-300">All 4 core EWS parameters within normal physiological bounds.</li>`;
    }

    if (el('result-meta')) {
      const ts = new Date().toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit' });
      el('result-meta').textContent = `Computed & persisted from newly entered observations • ${ts}`;
    }

    panel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  async function executeSubmit(payload) {
    if (isSubmitting || !currentPatientId) return;
    isSubmitting = true;
    const btn = el('save-vitals-btn');
    const confirmBtn = el('btn-confirm-submit-vitals');
    if (btn) btn.disabled = true;
    if (confirmBtn) {
      confirmBtn.disabled = true;
      confirmBtn.textContent = 'Submitting...';
    }

    try {
      const res = await fetch(`${API_BASE}/patient/${currentPatientId}/submit`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify(payload)
      });
      const json = await res.json();
      if (!res.ok || !json.success) {
        throw new Error(json.error || `HTTP ${res.status}`);
      }
      el('vitals-confirm-modal')?.classList.add('hidden');
      renderEwsResult(json.data);
      showToast('Vitals recorded & authoritative EWS computed.', 'success');
      await Promise.all([loadPatientProfile(currentPatientId), loadRecentVitals(currentPatientId)]);
    } catch (err) {
      el('vitals-confirm-modal')?.classList.add('hidden');
      const banner = el('form-error-banner');
      if (banner) {
        banner.textContent = err.message || 'Submission failed.';
        banner.classList.remove('hidden');
      }
      showToast(err.message || 'Failed to record vitals.', 'error');
    } finally {
      isSubmitting = false;
      if (btn) btn.disabled = false;
      if (confirmBtn) {
        confirmBtn.disabled = false;
        confirmBtn.textContent = 'Confirm & Submit';
      }
    }
  }

  function initClinicalVitalsWorkflow(options = {}) {
    portalRole = (options.role || 'nurse').toLowerCase();
    let pendingPayload = null;

    const searchInput = el('patient-search-input');
    const dropdown = el('patient-dropdown');
    const listEl = el('patient-dropdown-list');
    const changeBtn = el('btn-change-patient');
    const pickerPanel = el('patient-picker-panel');

    if (changeBtn && pickerPanel) {
      changeBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        const isOpening = pickerPanel.classList.contains('hidden');
        pickerPanel.classList.toggle('hidden');
        if (isOpening && searchInput && dropdown) {
          searchInput.value = '';
          searchInput.dataset.filtering = 'false';
          dropdown.classList.remove('hidden');
          renderPatientDropdown('');
          searchInput.focus();
        }
      });
    }

    if (searchInput && dropdown) {
      searchInput.addEventListener('focus', () => {
        searchInput.select();
        dropdown.classList.remove('hidden');
        renderPatientDropdown('');
      });
      searchInput.addEventListener('input', () => {
        searchInput.dataset.filtering = 'true';
        dropdown.classList.remove('hidden');
        renderPatientDropdown(searchInput.value);
      });
      document.addEventListener('click', (e) => {
        if (
          !searchInput.contains(e.target) &&
          !dropdown.contains(e.target) &&
          (!changeBtn || !changeBtn.contains(e.target)) &&
          (!pickerPanel || !pickerPanel.contains(e.target))
        ) {
          dropdown.classList.add('hidden');
          if (pickerPanel) pickerPanel.classList.add('hidden');
        }
      });
    }

    if (listEl) {
      listEl.addEventListener('click', (e) => {
        const btn = e.target.closest('[data-select-pid]');
        if (!btn) return;
        dropdown?.classList.add('hidden');
        pickerPanel?.classList.add('hidden');
        selectPatient(Number(btn.getAttribute('data-select-pid')), true);
      });
    }

    el('clear-btn')?.addEventListener('click', () => {
      resetVitalsForm();
      showToast('Cleared vital inputs.', 'info');
    });
    el('btn-populate-latest')?.addEventListener('click', populateFromLatestVitals);

    el('save-vitals-btn')?.addEventListener('click', () => {
      const payload = validateInputs();
      if (!payload) return;
      pendingPayload = payload;
      const summary = el('confirm-vitals-summary');
      if (summary) {
        summary.textContent = `${currentPatient?.name || 'Patient'} — HR: ${payload.heart_rate} bpm, RR: ${payload.respiratory_rate} /min, SBP: ${payload.systolic_bp} mmHg, Temp: ${payload.temperature} °C`;
      }
      el('vitals-confirm-modal')?.classList.remove('hidden');
    });

    el('btn-cancel-submit-vitals')?.addEventListener('click', () => {
      el('vitals-confirm-modal')?.classList.add('hidden');
      pendingPayload = null;
    });

    el('btn-confirm-submit-vitals')?.addEventListener('click', () => {
      if (pendingPayload) executeSubmit(pendingPayload);
    });

    loadAuthorizedPatients();

    if (window.AutoRefreshManager) {
      window.AutoRefreshManager.start('clinical_vitals_reference_sync', async () => {
        if (!currentPatientId) return;
        const confirmModal = el('vitals-confirm-modal');
        if (confirmModal && !confirmModal.classList.contains('hidden')) return;
        // Refresh patient card/ward/EWS & recent vitals history without overwriting user's vitals input fields
        await Promise.allSettled([
          loadPatientProfile(currentPatientId, true),
          loadRecentVitals(currentPatientId)
        ]);
      }, 5000, { immediate: false });
    }
  }

  window.initClinicalVitalsWorkflow = initClinicalVitalsWorkflow;
})(window);
