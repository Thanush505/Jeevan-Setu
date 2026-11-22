/**
 * Telemetry_Simulator.js — Frontend Coordinator for the ICU Telemetry Simulator.
 * 
 * Manages:
 * - Real database patient loading & selection
 * - Single / Multi-Patient mode rendering
 * - Scenario configuration & manual parameter inputs
 * - Start / Stop / Send One lifecycle
 * - Real-time ICU monitor displays
 * - Database Write & Read-back verification
 * - EWS relationship integrity checks
 * - Performance metrics aggregation & JSON report export
 */

(function () {
  'use strict';

  // State
  let engine = null;
  let allPatients = [];
  let selectedPatientIds = new Set();
  let currentSinglePatientId = null;
  let selectionMode = 'single'; // 'single' or 'multi'

  // DOM Elements Cache
  const el = {};

  document.addEventListener('DOMContentLoaded', init);

  async function init() {
    cacheDomElements();
    setupEngine();
    setupEventListeners();
    await verifyAccess();
    await checkDatabaseHealth();
    await loadDatabasePatients();
  }

  function cacheDomElements() {
    el.userDisplayName = document.getElementById('user-display-name');
    el.userDisplayRole = document.getElementById('user-display-role');
    el.btnLogout = document.getElementById('btn-logout');

    el.dbStatusDot = document.getElementById('db-status-dot');
    el.dbStatusText = document.getElementById('db-status-text');
    el.btnRefreshDbHealth = document.getElementById('btn-refresh-db-health');

    el.selectInterval = document.getElementById('select-sampling-interval');
    el.globalStatusDot = document.getElementById('global-status-dot');
    el.globalStatusText = document.getElementById('global-status-text');
    el.activeSimCountBadge = document.getElementById('active-sim-count-badge');

    el.labelModeSingle = document.getElementById('label-mode-single');
    el.labelModeMulti = document.getElementById('label-mode-multi');
    el.btnSelectAll = document.getElementById('btn-select-all');
    el.btnClearAll = document.getElementById('btn-clear-all');
    el.patientSearchInput = document.getElementById('patient-search-input');
    el.patientListContainer = document.getElementById('patient-list-container');
    el.selectedPatientsCounter = document.getElementById('selected-patients-counter');

    el.singleMonitorSection = document.getElementById('single-patient-monitor-section');
    el.multiMonitorSection = document.getElementById('multi-patient-monitor-section');
    el.singlePatientNameBadge = document.getElementById('single-patient-name-badge');
    el.singleLastTime = document.getElementById('single-last-time');
    el.singleResponseBadge = document.getElementById('single-response-badge');

    el.tileHrVal = document.getElementById('tile-hr-val');
    el.tileRrVal = document.getElementById('tile-rr-val');
    el.tileSbpVal = document.getElementById('tile-sbp-val');
    el.tileTempVal = document.getElementById('tile-temp-val');

    el.singleBackendEws = document.getElementById('single-backend-ews');
    el.singleBackendCondition = document.getElementById('single-backend-condition');
    el.singleBackendRecommendation = document.getElementById('single-backend-recommendation');
    el.btnSingleVerifyReadback = document.getElementById('btn-single-verify-readback');
    el.btnSingleVerifyEws = document.getElementById('btn-single-verify-ews');

    el.multiPatientTableBody = document.getElementById('multi-patient-table-body');
    el.btnVerifyAllReadback = document.getElementById('btn-verify-all-readback');
    el.btnVerifyAllEws = document.getElementById('btn-verify-all-ews');

    el.metricTotalSent = document.getElementById('metric-total-sent');
    el.metricSuccessful = document.getElementById('metric-successful');
    el.metricFailed = document.getElementById('metric-failed');
    el.metricSuccessRate = document.getElementById('metric-success-rate');
    el.metricLatencyAvg = document.getElementById('metric-latency-avg');
    el.metricLatencyRange = document.getElementById('metric-latency-range');
    el.metricRpm = document.getElementById('metric-rpm');
    el.metricInFlight = document.getElementById('metric-in-flight');

    el.vsumPatients = document.getElementById('vsum-patients');
    el.vsumReadback = document.getElementById('vsum-readback');
    el.vsumEwsMap = document.getElementById('vsum-ews-map');
    el.vsumDbPing = document.getElementById('vsum-db-ping');

    el.btnExportResults = document.getElementById('btn-export-results');
    el.presetSmall = document.getElementById('preset-small');
    el.presetNormal = document.getElementById('preset-normal');
    el.presetFull = document.getElementById('preset-full');
  }

  function setupEngine() {
    engine = new window.SimulatorEngine({
      deviceId: 'JS-ICU-SIM-001',
      samplingInterval: parseInt(el.selectInterval.value, 10),
      apiBase: '/api/v1/vitals',
      patientApi: '/api/v1/patients',
      onPatientUpdate: handlePatientUpdate,
      onMetricsUpdate: handleMetricsUpdate,
      onAlert: (msg) => alert(msg)
    });
  }

  function getAuthHeaders() {
    const token = localStorage.getItem('jeevan_setu_token') || sessionStorage.getItem('jeevan_setu_token') || localStorage.getItem('token') || '';
    const headers = { 'Content-Type': 'application/json', 'Accept': 'application/json' };
    if (token) headers['Authorization'] = 'Bearer ' + token;
    return headers;
  }

  async function verifyAccess() {
    try {
      const res = await fetch('/api/v1/developer/telemetry-simulator/verify-access', {
        headers: getAuthHeaders(),
        credentials: 'same-origin'
      });
      if (res.ok) {
        const json = await res.json();
        if (json.success && json.data) {
          if (json.data.authenticated) {
            if (el.userDisplayName) el.userDisplayName.textContent = json.data.full_name || json.data.username;
            if (el.userDisplayRole) el.userDisplayRole.textContent = `ROLE: ${(json.data.role || 'USER').toUpperCase()}`;
          } else {
            if (el.userDisplayName) el.userDisplayName.textContent = 'Developer / Guest';
            if (el.userDisplayRole) el.userDisplayRole.textContent = 'MODE: PUBLIC TESTING';
          }
        }
      }
    } catch (e) {
      console.warn('Access verification check:', e);
    }
  }

  async function checkDatabaseHealth() {
    try {
      el.dbStatusDot.className = 'w-2.5 h-2.5 rounded-full bg-amber-400 animate-ping';
      el.dbStatusText.textContent = 'DB: Pinging...';

      const res = await fetch('/api/v1/developer/telemetry-simulator/health', {
        headers: getAuthHeaders(),
        credentials: 'same-origin'
      });

      if (res.ok) {
        const json = await res.json();
        if (json.success && json.data && json.data.query_success) {
          el.dbStatusDot.className = 'w-2.5 h-2.5 rounded-full bg-emerald-400';
          el.dbStatusText.textContent = `DB: Connected (${json.data.latency_ms} ms)`;
          el.vsumDbPing.textContent = `${json.data.latency_ms} ms`;
        } else {
          el.dbStatusDot.className = 'w-2.5 h-2.5 rounded-full bg-rose-500';
          el.dbStatusText.textContent = 'DB: Query Failed';
        }
      } else {
        el.dbStatusDot.className = 'w-2.5 h-2.5 rounded-full bg-rose-500';
        el.dbStatusText.textContent = 'DB: Disconnected';
      }
    } catch (e) {
      el.dbStatusDot.className = 'w-2.5 h-2.5 rounded-full bg-rose-500';
      el.dbStatusText.textContent = 'DB: Offline';
    }
  }

  async function loadDatabasePatients() {
    try {
      el.patientListContainer.innerHTML = `
        <div class="p-6 text-center text-slate-400 text-xs flex flex-col items-center gap-2">
          <span class="material-symbols-outlined animate-spin text-[24px] text-cyan-400">autorenew</span>
          <span>Loading authorized patients from database...</span>
        </div>`;

      const res = await fetch('/api/v1/patients?status=admitted&scope=all&limit=100', {
        headers: getAuthHeaders(),
        credentials: 'same-origin'
      });

      if (res.ok) {
        const json = await res.json();
        const list = json.data || json.patients || [];
        allPatients = Array.isArray(list) ? list : [];

        el.vsumPatients.textContent = `${allPatients.length} Admitted`;

        // Register each patient in the simulator engine
        allPatients.forEach(p => {
          engine.registerPatient(p, 'STABLE');
        });

        // Load authoritative persistent scenario states from MySQL
        await engine.loadAuthoritativeScenarios();

        renderPatientList(allPatients);

        // Auto-select first patient if available
        if (allPatients.length > 0) {
          selectPatient(allPatients[0].patient_id, false);
        }
      } else if (res.status === 401) {
        el.patientListContainer.innerHTML = `
          <div class="p-5 text-center text-amber-300/90 text-xs flex flex-col items-center gap-2">
            <span class="material-symbols-outlined text-amber-400 text-[24px]">lock</span>
            <span class="font-medium">Authentication Required for Clinical Patient Data</span>
            <span class="text-slate-400 text-[11px] max-w-[220px]">To query real admitted patient records from MySQL, log in with an authorized account (Doctor, Nurse, or Admin).</span>
            <a href="/login?next=/Developer/Telemetry_Simulator/" class="mt-2 px-3 py-1.5 bg-cyan-600/30 hover:bg-cyan-600/50 border border-cyan-500/40 rounded-lg text-cyan-300 font-semibold transition-all">Log In</a>
          </div>`;
      } else {
        el.patientListContainer.innerHTML = `
          <div class="p-4 text-center text-rose-400 text-xs">
            Failed to load patients (HTTP ${res.status}). Ensure you are logged in.
          </div>`;
      }
    } catch (e) {
      console.error('Failed to fetch patients:', e);
      el.patientListContainer.innerHTML = `
        <div class="p-4 text-center text-rose-400 text-xs">
          Network error loading patients. Check backend connection.
        </div>`;
    }
  }

  function renderPatientList(patients) {
    if (!patients || patients.length === 0) {
      el.patientListContainer.innerHTML = `
        <div class="p-4 text-center text-slate-400 text-xs">
          No admitted patients found.
        </div>`;
      return;
    }

    el.patientListContainer.innerHTML = '';
    patients.forEach(p => {
      const isSelected = selectedPatientIds.has(p.patient_id);
      const row = document.createElement('div');
      row.className = `p-2.5 rounded-xl border cursor-pointer transition-all flex items-center justify-between text-xs select-none ${isSelected
        ? 'bg-cyan-950/40 border-cyan-500/60 text-white shadow-sm'
        : 'bg-slate-900/60 border-slate-800 text-slate-300 hover:border-slate-700'
        }`;
      row.dataset.patientId = p.patient_id;

      const pCode = p.patient_code || `P${String(p.patient_id).padStart(3, '0')}`;
      const bed = p.bed_number || 'ICU-Bed';
      const ward = p.ward_type || p.ward_name || 'ICU';

      row.innerHTML = `
        <div class="flex items-center gap-2.5">
          <input type="${selectionMode === 'single' ? 'radio' : 'checkbox'}" 
                 name="patientSelectGroup" 
                 value="${p.patient_id}" 
                 class="rounded border-slate-700 text-cyan-500 focus:ring-0 cursor-pointer"
                 ${isSelected ? 'checked' : ''}>
          <div>
            <div class="font-bold flex items-center gap-1.5">
              <span>${p.name}</span>
              <span class="text-[10px] text-slate-400 font-mono">(${pCode})</span>
            </div>
            <div class="text-[10px] text-slate-400 flex items-center gap-2 mt-0.5">
              <span>Bed: <strong class="text-slate-300">${bed}</strong></span>
              <span>•</span>
              <span>${ward}</span>
              <span>•</span>
              <span>${p.age || '--'} ${p.gender ? (p.gender === 'Female' ? 'F' : 'M') : ''}</span>
            </div>
          </div>
        </div>
        <div class="text-right">
          <span class="text-[10px] px-2 py-0.5 rounded font-mono font-bold ${(p.ews_score || 0) >= 7 ? 'bg-rose-950 text-rose-300 border border-rose-800/40' :
          (p.ews_score || 0) >= 5 ? 'bg-amber-950 text-amber-300 border border-amber-800/40' :
            'bg-emerald-950 text-emerald-300 border border-emerald-800/40'
        }">
            EWS: ${p.ews_score || 0}
          </span>
        </div>
      `;

      row.addEventListener('click', (e) => {
        // Prevent toggle if clicking directly on checkbox (handled naturally)
        if (e.target.tagName !== 'INPUT') {
          togglePatientSelection(p.patient_id);
        }
      });

      const input = row.querySelector('input');
      input.addEventListener('change', () => {
        togglePatientSelection(p.patient_id);
      });

      el.patientListContainer.appendChild(row);
    });

    updateSelectionCounters();
  }

  function getFilteredPatients() {
    const query = (el.patientSearchInput && el.patientSearchInput.value ? el.patientSearchInput.value : '').toLowerCase().trim();
    if (!query) return allPatients;
    return allPatients.filter(p => {
      const name = (p.name || '').toLowerCase();
      const code = (p.patient_code || '').toLowerCase();
      const bed = (p.bed_number || '').toLowerCase();
      return name.includes(query) || code.includes(query) || bed.includes(query);
    });
  }

  function syncMonitorPreviewToPatient(patientId) {
    const pid = patientId ? parseInt(patientId, 10) : null;
    const p = pid ? allPatients.find(item => item.patient_id === pid) : null;
    if (!p) {
      currentSinglePatientId = null;
      if (el.singlePatientNameBadge) el.singlePatientNameBadge.textContent = 'No Patient Selected';
      resetSingleTiles();
      return;
    }
    currentSinglePatientId = pid;
    const pCode = p.patient_code || `P${String(p.patient_id).padStart(3, '0')}`;
    const bed = p.bed_number || 'ICU-Bed';
    if (el.singlePatientNameBadge) el.singlePatientNameBadge.textContent = `${p.name} (${pCode} • ${bed})`;
    const pState = engine.getPatient(pid);
    if (pState) {
      applySingleMonitorState(pState);
    } else {
      resetSingleTiles();
    }
  }

  function togglePatientSelection(patientId) {
    patientId = parseInt(patientId, 10);
    if (selectionMode === 'single') {
      selectPatient(patientId, true);
    } else {
      if (selectedPatientIds.has(patientId)) {
        selectedPatientIds.delete(patientId);
        engine.stopPatient(patientId);
        if (currentSinglePatientId === patientId) {
          const fallbackPid = selectedPatientIds.size > 0 ? Array.from(selectedPatientIds)[0] : null;
          syncMonitorPreviewToPatient(fallbackPid);
        }
      } else {
        selectedPatientIds.add(patientId);
        syncMonitorPreviewToPatient(patientId);
      }
      renderPatientList(getFilteredPatients());
      renderMultiPatientTable();
    }
  }

  function selectPatient(patientId, notifyIfRunning) {
    patientId = parseInt(patientId, 10);
    const p = allPatients.find(item => item.patient_id === patientId);
    if (!p) return;

    if (currentSinglePatientId && currentSinglePatientId !== patientId) {
      // Patient change guard
      const prev = engine.getPatient(currentSinglePatientId);
      if (prev && prev.isRunning) {
        engine.stopPatient(currentSinglePatientId);
        if (notifyIfRunning) {
          alert(`Simulation stopped because patient changed to ${p.name}.`);
        }
      }
    }

    selectedPatientIds.clear();
    selectedPatientIds.add(patientId);
    syncMonitorPreviewToPatient(patientId);

    renderPatientList(getFilteredPatients());
    renderMultiPatientTable();
    updateSelectionCounters();
  }

  function updatePatientListEwsBadge(patientId, pState) {
    if (!pState || !pState.lastResponse || !pState.lastResponse.success) return;
    const score = pState.lastResponse.total_score !== undefined ? pState.lastResponse.total_score : 0;
    const pat = allPatients.find(item => parseInt(item.patient_id, 10) === parseInt(patientId, 10));
    if (pat) {
      pat.ews_score = score;
      pat.condition = pState.lastResponse.condition;
      pat.recommendation = pState.lastResponse.recommendation;
    }
    const row = el.patientListContainer ? el.patientListContainer.querySelector(`[data-patient-id="${patientId}"]`) : null;
    if (!row) return;
    const badge = row.querySelector('span[class*="px-2 py-0.5 rounded font-mono"]');
    if (!badge) return;
    badge.textContent = `EWS: ${score}`;
    badge.className = `text-[10px] px-2 py-0.5 rounded font-mono font-bold ${score >= 5 ? 'bg-rose-950 text-rose-300 border border-rose-800/40' :
      score >= 3 ? 'bg-amber-950 text-amber-300 border border-amber-800/40' :
        'bg-emerald-950 text-emerald-300 border border-emerald-800/40'
      }`;
  }

  function applySingleMonitorState(pState) {
    if (!pState) return;
    if (pState.lastReading) {
      updateSingleTiles(pState.lastReading);
      if (el.singleLastTime) el.singleLastTime.textContent = pState.lastSentTime || pState.lastReading.timestamp || '--';
    } else {
      resetSingleTiles();
    }

    if (pState.lastResponse) {
      if (pState.lastResponse.success) {
        if (el.singleResponseBadge) {
          el.singleResponseBadge.textContent = pState.lastResponse.fromDb ? 'DB Synced' : '✓ Transmitted';
          el.singleResponseBadge.className = pState.lastResponse.fromDb
            ? 'px-2 py-0.5 rounded bg-cyan-950 border border-cyan-500/40 text-cyan-300'
            : 'px-2 py-0.5 rounded bg-emerald-950 border border-emerald-500/40 text-emerald-300';
        }
        if (el.singleBackendEws) el.singleBackendEws.textContent = pState.lastResponse.total_score !== undefined ? pState.lastResponse.total_score : '--';
        if (el.singleBackendCondition) el.singleBackendCondition.textContent = pState.lastResponse.condition || '--';
        if (el.singleBackendRecommendation) el.singleBackendRecommendation.textContent = pState.lastResponse.recommendation || '--';
      } else {
        if (el.singleResponseBadge) {
          el.singleResponseBadge.textContent = `✕ ${pState.lastResponse.error || 'Error'}`;
          el.singleResponseBadge.className = 'px-2 py-0.5 rounded bg-rose-950 border border-rose-500/40 text-rose-300';
        }
        if (el.singleBackendEws) el.singleBackendEws.textContent = 'ERR';
        if (el.singleBackendCondition) el.singleBackendCondition.textContent = 'Sync Failed';
        if (el.singleBackendRecommendation) el.singleBackendRecommendation.textContent = pState.lastResponse.error || 'Backend Error';
      }
    } else {
      if (el.singleBackendEws) el.singleBackendEws.textContent = '--';
      if (el.singleBackendCondition) el.singleBackendCondition.textContent = '--';
      if (el.singleBackendRecommendation) el.singleBackendRecommendation.textContent = '--';
      if (el.singleResponseBadge) {
        el.singleResponseBadge.textContent = 'Ready';
        el.singleResponseBadge.className = 'px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300';
      }
    }
  }

  function updateSelectionCounters() {
    const count = selectedPatientIds.size;
    el.selectedPatientsCounter.textContent = `${count} Patient${count === 1 ? '' : 's'} Selected`;
  }

  function resetSingleTiles() {
    if (el.tileHrVal) el.tileHrVal.textContent = '--';
    if (el.tileRrVal) el.tileRrVal.textContent = '--';
    if (el.tileSbpVal) el.tileSbpVal.textContent = '--';
    if (el.tileTempVal) el.tileTempVal.textContent = '--';
    if (el.singleBackendEws) el.singleBackendEws.textContent = '--';
    if (el.singleBackendCondition) el.singleBackendCondition.textContent = '--';
    if (el.singleBackendRecommendation) el.singleBackendRecommendation.textContent = '--';
    if (el.singleLastTime) el.singleLastTime.textContent = '--';
    if (el.singleResponseBadge) {
      el.singleResponseBadge.textContent = 'Ready';
      el.singleResponseBadge.className = 'px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300';
    }
  }

  function updateSingleTiles(reading) {
    if (!reading) return;
    if (el.tileHrVal) el.tileHrVal.textContent = reading.heart_rate !== undefined ? reading.heart_rate : '--';
    if (el.tileRrVal) el.tileRrVal.textContent = reading.respiratory_rate !== undefined ? reading.respiratory_rate : '--';
    if (el.tileSbpVal) el.tileSbpVal.textContent = reading.systolic_bp !== undefined ? reading.systolic_bp : '--';
    if (el.tileTempVal) el.tileTempVal.textContent = reading.temperature !== undefined ? reading.temperature : '--';
  }

  function handlePatientUpdate(patientId, pState) {
    // Keep patient list EWS badge aligned
    updatePatientListEwsBadge(patientId, pState);

    // Keep Live Patient Multi-Parameter Monitor synced with active/previewed patient if present
    if (currentSinglePatientId === patientId) {
      applySingleMonitorState(pState);
    }

    // Always update table row (both single and multi mode)
    updateMultiTableRow(pState);
  }

  function handleMetricsUpdate(metrics) {
    el.metricTotalSent.textContent = metrics.totalReadingsSent;
    el.metricSuccessful.textContent = metrics.successfulRequests;
    el.metricFailed.textContent = metrics.failedRequests;
    el.metricSuccessRate.textContent = `${metrics.successRatePercent}%`;
    el.metricLatencyAvg.textContent = `${metrics.avgLatencyMs} ms`;
    el.metricLatencyRange.textContent = `${metrics.minLatencyMs} ms / ${metrics.maxLatencyMs} ms`;
    el.metricRpm.textContent = `${metrics.readingsPerMinute} RPM`;
    el.metricInFlight.textContent = metrics.requestsInProgress;

    el.activeSimCountBadge.textContent = `${metrics.activeRunningCount} Running`;

    if (metrics.activeRunningCount > 0) {
      el.globalStatusDot.className = 'w-3 h-3 rounded-full bg-emerald-500 pulse-active';
      el.globalStatusText.textContent = 'RUNNING';
      el.globalStatusText.className = 'font-bold text-sm text-emerald-400 uppercase tracking-wide';
    } else {
      el.globalStatusDot.className = 'w-3 h-3 rounded-full bg-slate-500';
      el.globalStatusText.textContent = 'STOPPED';
      el.globalStatusText.className = 'font-bold text-sm text-slate-300 uppercase tracking-wide';
    }
  }

  function renderMultiPatientTable() {
    el.multiPatientTableBody.innerHTML = '';
    if (selectedPatientIds.size === 0) {
      el.multiPatientTableBody.innerHTML = `
        <tr>
          <td colspan="12" class="p-6 text-center text-slate-500 text-xs">
            No patients selected. Select one or more patients from the Patient Selection panel above.
          </td>
        </tr>`;
      return;
    }

    selectedPatientIds.forEach(pid => {
      const pState = engine.getPatient(pid);
      if (!pState) return;
      const tr = createMultiTableRow(pState);
      el.multiPatientTableBody.appendChild(tr);
    });
  }

  const ALL_SCENARIOS = [
    { value: 'STABLE', label: 'Stable' },
    { value: 'MODERATE', label: 'Moderate' },
    { value: 'CRITICAL', label: 'Critical' },
    { value: 'RECOVERY', label: 'Recovery' },
    { value: 'MANUAL', label: 'Manual' }
  ];

  function normalizeScenarioName(scenario) {
    const s = (scenario || 'STABLE').toUpperCase();
    if (s === 'GRADUAL_DETERIORATION' || s === 'DETERIORATION') return 'MODERATE';
    return s;
  }

  function formatScenarioName(scenario) {
    const s = normalizeScenarioName(scenario);
    switch (s) {
      case 'STABLE': return 'Stable';
      case 'MODERATE': return 'Moderate';
      case 'CRITICAL': return 'Critical';
      case 'RECOVERY': return 'Recovery';
      case 'MANUAL': return 'Manual';
      default: return s.charAt(0) + s.slice(1).toLowerCase();
    }
  }

  function getScenarioTintClass(scenario) {
    const s = normalizeScenarioName(scenario);
    switch (s) {
      case 'STABLE': return 'scenario-tint-stable';
      case 'MODERATE': return 'scenario-tint-moderate';
      case 'CRITICAL': return 'scenario-tint-critical';
      case 'RECOVERY': return 'scenario-tint-recovery';
      case 'MANUAL': return 'scenario-tint-manual';
      default: return 'scenario-tint-stable';
    }
  }

  function getDefaultDestinationScenario(fromScenario) {
    const s = normalizeScenarioName(fromScenario);
    if (s === 'STABLE') return 'MODERATE';
    if (s === 'MODERATE') return 'CRITICAL';
    if (s === 'CRITICAL') return 'RECOVERY';
    if (s === 'RECOVERY') return 'STABLE';
    if (s === 'MANUAL') return 'STABLE';
    return 'MODERATE';
  }

  function renderAllScenarioOptions(selectedValue) {
    const sel = normalizeScenarioName(selectedValue);
    return ALL_SCENARIOS.map(opt =>
      `<option value="${opt.value}" ${opt.value === sel ? 'selected' : ''}>${opt.label}</option>`
    ).join('');
  }

  function renderTransitionFeedbackHtml(pState) {
    if (pState.isTransitioning) {
      const msg = (pState.lastTransitionStatus && pState.lastTransitionStatus.message) || 'Applying transition...';
      return `<span class="text-cyan-400 flex items-center gap-1 font-medium"><span class="material-symbols-outlined text-[13px] animate-spin">sync</span> ${escapeHtml(msg)}</span>`;
    }
    if (pState.lastTransitionError) {
      return `<span class="text-rose-400 font-semibold flex items-center gap-1"><span class="material-symbols-outlined text-[13px]">error</span> ${escapeHtml(pState.lastTransitionError)}</span>`;
    }

    const curActual = normalizeScenarioName(pState.scenario);
    const pendingFrom = pState._uiPendingFrom ? normalizeScenarioName(pState._uiPendingFrom) : curActual;
    const pendingTo = pState._uiPendingTo ? normalizeScenarioName(pState._uiPendingTo) : null;

    if (pendingTo && pendingFrom === pendingTo) {
      return `<span class="text-amber-400 font-medium flex items-center gap-1"><span class="material-symbols-outlined text-[13px]">warning</span> Select different From &amp; To scenarios</span>`;
    }
    if (pendingFrom !== curActual) {
      return `<span class="text-amber-300 font-medium flex items-center gap-1"><span class="material-symbols-outlined text-[13px]">info</span> Active: ${escapeHtml(formatScenarioName(curActual))} • Click Apply to start from ${escapeHtml(formatScenarioName(pendingFrom))}</span>`;
    }

    const prog = pState.scenarioEngine && pState.scenarioEngine.getTransitionProgress
      ? pState.scenarioEngine.getTransitionProgress()
      : null;

    if (prog && prog.active && prog.step < prog.totalSteps) {
      const fromLbl = formatScenarioName(prog.fromScenario);
      const toLbl = formatScenarioName(prog.toScenario);
      return `<span class="text-cyan-400 font-medium flex items-center gap-1"><span class="material-symbols-outlined text-[13px]">trending_flat</span> Progressing: ${escapeHtml(fromLbl)} → ${escapeHtml(toLbl)} (Step ${prog.step}/${prog.totalSteps})</span>`;
    }

    const ts = pState.lastTransitionStatus;
    if (ts && ts.state === 'warning') {
      return `<span class="text-amber-400 font-medium flex items-center gap-1"><span class="material-symbols-outlined text-[13px]">warning</span> ${escapeHtml(ts.message)}</span>`;
    }
    if (ts && ts.state === 'success') {
      return `<span class="text-emerald-400 font-medium flex items-center gap-1"><span class="material-symbols-outlined text-[13px]">check_circle</span> ${escapeHtml(ts.message)}</span>`;
    }
    return `<span class="text-slate-400">Active: ${escapeHtml(formatScenarioName(curActual))}</span>`;
  }

  function getManualValuesForTransition() {
    return {
      heart_rate: 75,
      respiratory_rate: 16,
      systolic_bp: 120,
      temperature: 36.8
    };
  }

  function escapeHtml(str) {
    return String(str === null || str === undefined ? '' : str).replace(/[&<>"']/g, ch => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[ch]));
  }

  function getEwsBadgeHtml(scoreText, ok) {
    if (!ok && scoreText === '--') {
      return '<span class="font-mono font-bold text-slate-300">--</span>';
    }
    if (!ok) {
      return `<span class="inline-flex items-center px-2 py-0.5 rounded font-mono font-bold text-rose-300 bg-rose-950/70 border border-rose-700/50">${escapeHtml(scoreText)}</span>`;
    }
    const s = Number(scoreText);
    if (isNaN(s)) {
      return '<span class="font-mono font-bold text-slate-300">--</span>';
    }
    const cls = s >= 5
      ? 'text-rose-300 bg-rose-950/70 border border-rose-700/50'
      : (s >= 3
        ? 'text-amber-300 bg-amber-950/70 border border-amber-700/50'
        : 'text-emerald-300 bg-emerald-950/70 border border-emerald-700/50');
    return `<span class="inline-flex items-center px-2 py-0.5 rounded font-mono font-bold ${cls}">${escapeHtml(scoreText)}</span>`;
  }

  function formatVerificationCell(pState) {
    const rb = pState.readBackVerification;
    const ev = pState.ewsVerification;
    if (!rb && !ev) {
      return { text: '--', cls: 'font-mono text-[10px] cell-readback text-slate-400', title: 'Not verified yet' };
    }
    const parts = [];
    let allPass = true;
    let anyFail = false;
    if (rb) {
      parts.push(`DB:${rb.result}`);
      if (rb.result !== 'PASS') { allPass = false; anyFail = true; }
    }
    if (ev) {
      const evLabel = ev.status === 'VERIFIED' ? 'PASS' : ev.status;
      parts.push(`EWS:${evLabel}`);
      if (ev.status !== 'VERIFIED') { allPass = false; anyFail = true; }
    }
    const title = [rb && rb.reason, ev && ev.message].filter(Boolean).join(' | ');
    const cls = `font-mono text-[10px] cell-readback font-bold ${anyFail ? 'text-rose-400' : (allPass ? 'text-emerald-400' : 'text-amber-400')
      }`;
    return { text: parts.join(' • '), cls, title };
  }

  async function performScenarioTransition(patientId, fromScenario, toScenario) {
    const pState = engine.getPatient(patientId);
    if (!pState) return;

    const fromVal = normalizeScenarioName(fromScenario);
    const toVal = normalizeScenarioName(toScenario);
    const curActual = normalizeScenarioName(pState.scenario);

    if (!fromVal || !toVal || fromVal === toVal) {
      pState.lastTransitionError = 'Please select different From and To scenarios.';
      updateMultiTableRow(pState);
      return { success: false, error: pState.lastTransitionError };
    }

    pState._uiPendingFrom = null;
    pState._uiPendingTo = null;
    pState.lastTransitionError = null;

    try {
      // If the user explicitly selected a starting From scenario that differs from the
      // patient's active simulation state, align the engine baseline explicitly first.
      if (fromVal !== curActual) {
        const alignRes = await engine.transitionPatientScenario(
          patientId,
          fromVal,
          `Align starting state to ${fromVal}`,
          {
            immediate: true,
            submitImmediate: false,
            skipReschedule: true,
            manualValues: fromVal === 'MANUAL' ? getManualValuesForTransition() : undefined
          }
        );
        if (!alignRes || !alignRes.success) {
          throw new Error((alignRes && alignRes.error) || `Failed to set starting state to ${fromVal}`);
        }
      }

      // Apply target transition gradually (immediate: false preserves starting vitals and progresses in steps)
      const res = await engine.transitionPatientScenario(
        patientId,
        toVal,
        `Transition: ${fromVal} → ${toVal}`,
        {
          immediate: false,
          submitImmediate: true,
          manualValues: toVal === 'MANUAL' ? getManualValuesForTransition() : undefined
        }
      );

      if (res && res.success) {
        const prog = pState.scenarioEngine && pState.scenarioEngine.getTransitionProgress
          ? pState.scenarioEngine.getTransitionProgress()
          : null;
        pState.lastTransitionError = null;
        pState.lastTransitionStatus = {
          state: 'success',
          message: prog && prog.active
            ? `Progressing: ${formatScenarioName(fromVal)} → ${formatScenarioName(toVal)} (Step ${prog.step}/${prog.totalSteps})`
            : `✓ Applied ${formatScenarioName(fromVal)} → ${formatScenarioName(toVal)}`
        };
      }
      return res;
    } catch (err) {
      pState.lastTransitionError = err.message;
      pState.lastTransitionStatus = {
        state: 'error',
        message: err.message
      };
      return { success: false, error: err.message };
    } finally {
      updateMultiTableRow(pState);
    }
  }

  function createMultiTableRow(pState) {
    const tr = document.createElement('tr');
    tr.id = `multi-row-${pState.patientId}`;
    tr.className = `transition-colors hover:bg-slate-900/50 ${pState.isRunning ? 'table-row-running' : ''} whitespace-nowrap`;

    const p = pState.patient;
    const pCode = p.patient_code || `P${String(pState.patientId).padStart(3, '0')}`;
    const bed = p.bed_number || 'ICU-Bed';
    const ward = p.ward_type || '';
    const normScen = normalizeScenarioName(pState.scenario);
    const initialFrom = pState._uiPendingFrom ? normalizeScenarioName(pState._uiPendingFrom) : normScen;
    const initialTo = pState._uiPendingTo ? normalizeScenarioName(pState._uiPendingTo) : getDefaultDestinationScenario(initialFrom);

    const verifCell = formatVerificationCell(pState);
    const hasResp = !!pState.lastResponse;
    const respOk = hasResp && pState.lastResponse.success;
    const ewsText = hasResp ? (respOk && pState.lastResponse.total_score !== undefined ? pState.lastResponse.total_score : 'ERR') : '--';
    const ewsHtml = getEwsBadgeHtml(ewsText, respOk || !hasResp);
    const recText = hasResp ? (respOk ? (pState.lastResponse.recommendation || '--') : (pState.lastResponse.error || 'Error')) : '--';

    tr.innerHTML = `
      <td class="p-3 font-bold text-white">${escapeHtml(p.name)}</td>
      <td class="p-3 text-[11px] font-mono text-slate-400">${escapeHtml(pCode)} • ${escapeHtml(bed)}${ward ? ` (${escapeHtml(ward)})` : ''}</td>
      <td class="p-3">
        <div class="scenario-transition-box" id="trans-box-${pState.patientId}">
          <div class="flex items-center gap-1.5 flex-nowrap">
            <!-- From: Selectable Starting Scenario Dropdown -->
            <div class="flex items-center gap-1">
              <span class="text-slate-400 text-[11px] font-medium select-none">From:</span>
              <div class="scenario-dropdown-wrap">
                <select class="from-scenario-select scenario-dropdown ${getScenarioTintClass(initialFrom)}"
                  data-patient-id="${pState.patientId}"
                  aria-label="From scenario for ${escapeHtml(p.name)}"
                  title="Starting scenario for ${escapeHtml(p.name)} (Current: ${formatScenarioName(normScen)})"
                  ${pState.isTransitioning ? 'disabled' : ''}>
                  ${renderAllScenarioOptions(initialFrom)}
                </select>
                <span class="scenario-dropdown-arrow material-symbols-outlined">expand_more</span>
              </div>
            </div>

            <span class="text-slate-500 font-bold text-xs select-none">→</span>

            <!-- To: Selectable Destination Scenario Dropdown -->
            <div class="flex items-center gap-1">
              <span class="text-slate-400 text-[11px] font-medium select-none">To:</span>
              <div class="scenario-dropdown-wrap">
                <select class="to-scenario-select scenario-dropdown ${getScenarioTintClass(initialTo)}"
                  data-patient-id="${pState.patientId}"
                  aria-label="To scenario for ${escapeHtml(p.name)}"
                  title="Destination scenario for ${escapeHtml(p.name)}"
                  ${pState.isTransitioning ? 'disabled' : ''}>
                  ${renderAllScenarioOptions(initialTo)}
                </select>
                <span class="scenario-dropdown-arrow material-symbols-outlined">expand_more</span>
              </div>
            </div>

            <span class="text-slate-500 font-bold text-xs select-none">→</span>

            <!-- Apply Button -->
            <button class="btn-apply-transition"
              data-patient-id="${pState.patientId}"
              title="Apply gradual transition for ${escapeHtml(p.name)}"
              ${pState.isTransitioning ? 'disabled' : ''}>
              <span>Apply</span>
            </button>
          </div>

          <!-- Feedback Status Message (compact) -->
          <div class="transition-feedback-msg text-[10.5px] min-h-[14px] flex items-center gap-1">
            ${renderTransitionFeedbackHtml(pState)}
          </div>
        </div>
      </td>
      <td class="p-3 font-mono font-bold text-emerald-400 text-sm cell-hr">${pState.lastReading ? pState.lastReading.heart_rate : '--'}</td>
      <td class="p-3 font-mono font-bold text-cyan-400 text-sm cell-rr">${pState.lastReading ? pState.lastReading.respiratory_rate : '--'}</td>
      <td class="p-3 font-mono font-bold text-amber-400 text-sm cell-sbp">${pState.lastReading ? pState.lastReading.systolic_bp : '--'}</td>
      <td class="p-3 font-mono font-bold text-pink-400 text-sm cell-temp">${pState.lastReading ? pState.lastReading.temperature : '--'}</td>
      <td class="p-3">
        <span class="cell-status text-[10px] px-2 py-0.5 rounded font-bold uppercase ${pState.isRunning
        ? 'bg-emerald-950 text-emerald-300 border border-emerald-500/40'
        : 'bg-slate-900 text-slate-400 border border-slate-700'
      }">
          ${pState.isRunning ? 'Running' : 'Stopped'}
        </span>
      </td>
      <td class="p-3 font-mono font-bold cell-ews text-slate-300">${ewsHtml}</td>
      <td class="p-3 text-[11px] cell-rec text-slate-300 truncate max-w-[160px]" title="${escapeHtml(recText)}">${escapeHtml(recText)}</td>
      <td class="${verifCell.cls}" title="${escapeHtml(verifCell.title)}">${escapeHtml(verifCell.text)}</td>
      <td class="p-3 text-right space-x-1">
        <button class="btn-row-toggle px-2 py-1 rounded text-[11px] font-bold ${pState.isRunning ? 'bg-rose-950 text-rose-300 hover:bg-rose-900 border border-rose-800/40' : 'bg-emerald-950 text-emerald-300 hover:bg-emerald-900 border border-emerald-800/40'
      }" data-patient-id="${pState.patientId}">
          ${pState.isRunning ? 'Stop' : 'Start'}
        </button>
        <button class="btn-row-sendone px-2 py-1 rounded text-[11px] bg-slate-800 text-cyan-300 hover:bg-slate-700 border border-slate-700" data-patient-id="${pState.patientId}" title="Send One Reading">
          Send
        </button>
      </td>
    `;

    // Row Event Listeners
    const fromSelect = tr.querySelector('.from-scenario-select');
    const toSelect = tr.querySelector('.to-scenario-select');
    const applyBtn = tr.querySelector('.btn-apply-transition');

    if (fromSelect && toSelect && applyBtn) {
      fromSelect.addEventListener('change', () => {
        const chosenFrom = normalizeScenarioName(fromSelect.value);
        pState._uiPendingFrom = chosenFrom;
        pState.lastTransitionError = null;
        fromSelect.className = `from-scenario-select scenario-dropdown ${getScenarioTintClass(chosenFrom)}`;
        const feedbackEl = tr.querySelector('.transition-feedback-msg');
        if (feedbackEl) feedbackEl.innerHTML = renderTransitionFeedbackHtml(pState);
      });

      toSelect.addEventListener('change', () => {
        const chosenTo = normalizeScenarioName(toSelect.value);
        pState._uiPendingTo = chosenTo;
        pState.lastTransitionError = null;
        toSelect.className = `to-scenario-select scenario-dropdown ${getScenarioTintClass(chosenTo)}`;
        const feedbackEl = tr.querySelector('.transition-feedback-msg');
        if (feedbackEl) feedbackEl.innerHTML = renderTransitionFeedbackHtml(pState);
      });

      applyBtn.addEventListener('click', async () => {
        if (pState.isTransitioning) return;
        const fromVal = normalizeScenarioName(fromSelect.value);
        const toVal = normalizeScenarioName(toSelect.value);

        if (!fromVal || !toVal || fromVal === toVal) {
          pState.lastTransitionError = 'Please select different From and To scenarios.';
          updateMultiTableRow(pState);
          return;
        }

        applyBtn.disabled = true;
        fromSelect.disabled = true;
        toSelect.disabled = true;
        applyBtn.innerHTML = '<span class="material-symbols-outlined text-[12px] animate-spin">sync</span><span>...</span>';

        await performScenarioTransition(pState.patientId, fromVal, toVal);
      });
    }

    const toggleBtn = tr.querySelector('.btn-row-toggle');
    toggleBtn.addEventListener('click', () => {
      if (pState.isRunning) {
        engine.stopPatient(pState.patientId);
      } else {
        engine.startPatient(pState.patientId);
      }
    });

    const sendOneBtn = tr.querySelector('.btn-row-sendone');
    sendOneBtn.addEventListener('click', () => {
      engine.sendSingleReading(pState.patientId);
    });

    return tr;
  }

  function updateMultiTableRow(pState) {
    const tr = document.getElementById(`multi-row-${pState.patientId}`);
    if (!tr) return;

    if (pState.isRunning) {
      tr.classList.add('table-row-running');
    } else {
      tr.classList.remove('table-row-running');
    }

    const normScen = normalizeScenarioName(pState.scenario);
    const prog = pState.scenarioEngine && pState.scenarioEngine.getTransitionProgress
      ? pState.scenarioEngine.getTransitionProgress()
      : null;

    if (prog && !prog.active && prog.step > 0 && pState.lastTransitionStatus &&
      pState.lastTransitionStatus.message && pState.lastTransitionStatus.message.startsWith('Progressing:')) {
      pState.lastTransitionStatus = {
        state: 'success',
        message: `✓ Reached ${formatScenarioName(normScen)}`
      };
    }

    // Update From dropdown (preserve pending selection if user picked one before clicking Apply)
    const fromSelect = tr.querySelector('.from-scenario-select');
    if (fromSelect) {
      const targetFrom = pState._uiPendingFrom ? normalizeScenarioName(pState._uiPendingFrom) : normScen;
      if (fromSelect.value !== targetFrom) {
        fromSelect.value = targetFrom;
      }
      fromSelect.className = `from-scenario-select scenario-dropdown ${getScenarioTintClass(targetFrom)}`;
      fromSelect.title = `Starting scenario for ${pState.patient.name} (Current: ${formatScenarioName(normScen)})`;
      fromSelect.disabled = !!pState.isTransitioning;
    }

    // Update To dropdown (preserve pending selection or pick sensible next destination when synced)
    const toSelect = tr.querySelector('.to-scenario-select');
    if (toSelect) {
      let targetTo = pState._uiPendingTo ? normalizeScenarioName(pState._uiPendingTo) : normalizeScenarioName(toSelect.value);
      if (!pState._uiPendingTo && targetTo === normScen) {
        targetTo = getDefaultDestinationScenario(normScen);
      }
      if (toSelect.value !== targetTo) {
        toSelect.value = targetTo;
      }
      toSelect.className = `to-scenario-select scenario-dropdown ${getScenarioTintClass(targetTo)}`;
      toSelect.disabled = !!pState.isTransitioning;
    }

    // Update Apply button
    const applyBtn = tr.querySelector('.btn-apply-transition');
    if (applyBtn) {
      applyBtn.disabled = !!pState.isTransitioning;
      applyBtn.innerHTML = '<span>Apply</span>';
    }

    // Update feedback status message
    const feedbackEl = tr.querySelector('.transition-feedback-msg');
    if (feedbackEl) {
      feedbackEl.innerHTML = renderTransitionFeedbackHtml(pState);
    }

    if (pState.lastReading) {
      tr.querySelector('.cell-hr').textContent = pState.lastReading.heart_rate;
      tr.querySelector('.cell-rr').textContent = pState.lastReading.respiratory_rate;
      tr.querySelector('.cell-sbp').textContent = pState.lastReading.systolic_bp;
      tr.querySelector('.cell-temp').textContent = pState.lastReading.temperature;
    }

    const statusBadge = tr.querySelector('.cell-status');
    statusBadge.textContent = pState.isRunning ? 'Running' : 'Stopped';
    statusBadge.className = `cell-status text-[10px] px-2 py-0.5 rounded font-bold uppercase ${pState.isRunning
      ? 'bg-emerald-950 text-emerald-300 border border-emerald-500/40'
      : 'bg-slate-900 text-slate-400 border border-slate-700'
      }`;

    const ewsCell = tr.querySelector('.cell-ews');
    const recCell = tr.querySelector('.cell-rec');
    if (pState.lastResponse) {
      if (pState.lastResponse.success) {
        const scoreVal = pState.lastResponse.total_score !== undefined ? pState.lastResponse.total_score : '--';
        ewsCell.innerHTML = getEwsBadgeHtml(scoreVal, true);
        const recText = pState.lastResponse.recommendation || '--';
        recCell.textContent = recText;
        recCell.title = pState.lastResponse.condition ? `${pState.lastResponse.condition} — ${recText}` : recText;
      } else {
        ewsCell.innerHTML = getEwsBadgeHtml('ERR', false);
        recCell.textContent = pState.lastResponse.error || 'Submission Error';
        recCell.title = pState.lastResponse.error || 'Submission Error';
      }
    }

    const rbCell = tr.querySelector('.cell-readback');
    if (rbCell) {
      const verifCell = formatVerificationCell(pState);
      rbCell.textContent = verifCell.text;
      rbCell.className = verifCell.cls;
      rbCell.title = verifCell.title;
    }

    const toggleBtn = tr.querySelector('.btn-row-toggle');
    toggleBtn.textContent = pState.isRunning ? 'Stop' : 'Start';
    toggleBtn.className = `btn-row-toggle px-2 py-1 rounded text-[11px] font-bold ${pState.isRunning
      ? 'bg-rose-950 text-rose-300 hover:bg-rose-900 border border-rose-800/40'
      : 'bg-emerald-950 text-emerald-300 hover:bg-emerald-900 border border-emerald-800/40'
      }`;
  }

  function setupEventListeners() {
    // Mode toggles
    document.querySelectorAll('input[name="selectionMode"]').forEach(radio => {
      radio.addEventListener('change', (e) => {
        selectionMode = e.target.value;
        if (selectionMode === 'single') {
          if (selectedPatientIds.size > 1) {
            const first = Array.from(selectedPatientIds)[0];
            selectPatient(first, false);
          } else {
            renderMultiPatientTable();
          }
        } else {
          if (!currentSinglePatientId && selectedPatientIds.size > 0) {
            syncMonitorPreviewToPatient(Array.from(selectedPatientIds)[0]);
          }
          renderMultiPatientTable();
        }
        renderPatientList(allPatients);
      });
    });

    // Select All
    el.btnSelectAll.addEventListener('click', () => {
      allPatients.forEach(p => selectedPatientIds.add(p.patient_id));
      if (selectionMode === 'single') {
        selectionMode = 'multi';
        const multiRadio = document.querySelector('input[name="selectionMode"][value="multi"]');
        if (multiRadio) multiRadio.checked = true;
      }
      if (!currentSinglePatientId && selectedPatientIds.size > 0) {
        syncMonitorPreviewToPatient(Array.from(selectedPatientIds)[0]);
      }
      renderPatientList(allPatients);
      renderMultiPatientTable();
    });

    // Clear All
    el.btnClearAll.addEventListener('click', () => {
      engine.stopAll();
      selectedPatientIds.clear();
      syncMonitorPreviewToPatient(null);
      renderPatientList(allPatients);
      renderMultiPatientTable();
    });

    // Search filter
    el.patientSearchInput.addEventListener('input', () => {
      renderPatientList(getFilteredPatients());
    });

    // Sampling Interval change
    el.selectInterval.addEventListener('change', (e) => {
      const val = parseInt(e.target.value, 10);
      if (val === 1000) {
        const ok = confirm('High request rate (1 second) selected. This will increase backend and database load. Proceed?');
        if (!ok) {
          el.selectInterval.value = '5000';
          engine.setInterval(5000);
          return;
        }
      }
      engine.setInterval(val);
    });

    // Single Verification Buttons (if present)
    if (el.btnSingleVerifyReadback) {
      el.btnSingleVerifyReadback.addEventListener('click', async () => {
        if (!currentSinglePatientId) return;
        try {
          const res = await engine.verifyReadBack(currentSinglePatientId);
          if (res.result === 'NO_DATA') {
            alert(`Read-Back Verification for Patient #${currentSinglePatientId}:\n\nResult: NO_DATA\n${res.reason}`);
            return;
          }
          const s = res.sent || {};
          const d = res.db || {};
          alert(`Read-Back Verification for Patient #${currentSinglePatientId}:\n\nResult: ${res.result}\nDetail: ${res.reason}\nSent HR: ${s.hr ?? '--'} | DB HR: ${d.hr ?? '--'}\nSent RR: ${s.rr ?? '--'} | DB RR: ${d.rr ?? '--'}\nSent SBP: ${s.sbp ?? '--'} | DB SBP: ${d.sbp ?? '--'}\nSent Temp: ${s.temp ?? '--'} | DB Temp: ${d.temp ?? '--'}\nVital ID: #${d.vital_id ?? '--'} | DB EWS: ${d.total_score ?? '--'}\nDB Recorded At: ${d.recorded_at ?? '--'}`);
        } catch (err) {
          alert(`Read-Back Verification Error: ${err.message}`);
        }
      });
    }

    if (el.btnSingleVerifyEws) {
      el.btnSingleVerifyEws.addEventListener('click', async () => {
        if (!currentSinglePatientId) return;
        try {
          const res = await engine.verifyEwsRelationship(currentSinglePatientId);
          if (res.status === 'NO_DATA') {
            alert(`EWS Relationship Verification for Patient #${currentSinglePatientId}:\n\nStatus: NO_DATA\n${res.message}`);
            return;
          }
          alert(`EWS Relationship Verification for Patient #${currentSinglePatientId}:\n\nResult: ${res.result} (${res.status})\nDetail: ${res.message}\nVital ID: ${res.vitalId} | EWS Vital ID: ${res.ewsVitalId}\nPatient Integrity: ${res.patientIdMatch ? 'PASS' : 'FAIL'}\nVital-to-EWS Match: ${res.vitalIdMatch ? 'PASS' : 'FAIL'}\nBreakdown Sum Match: ${res.breakdownMatch ? 'PASS' : 'FAIL'}\nUI Sync Match: ${res.uiSyncMatch ? 'PASS' : 'FAIL'}\nTotal Score: ${res.totalScore} (${res.riskLevel})\nRecorded At: ${res.recordedAt}`);
        } catch (err) {
          alert(`EWS Verification Error: ${err.message}`);
        }
      });
    }

    // Multi-Patient Verification Buttons
    el.btnVerifyAllReadback.addEventListener('click', async () => {
      if (selectedPatientIds.size === 0) return;
      let passed = 0;
      let mismatches = 0;
      let noData = 0;
      const details = [];
      for (const pid of selectedPatientIds) {
        const pState = engine.getPatient(pid);
        const pName = (pState && pState.patient && pState.patient.name) || `#${pid}`;
        try {
          const res = await engine.verifyReadBack(pid);
          if (res.result === 'PASS') {
            passed++;
          } else if (res.result === 'NO_DATA') {
            noData++;
            details.push(`• ${pName}: NO_DATA (${res.reason})`);
          } else {
            mismatches++;
            details.push(`• ${pName}: ${res.result} (${res.reason})`);
          }
        } catch (err) {
          mismatches++;
          details.push(`• ${pName}: ERROR (${err.message})`);
        }
      }
      const total = selectedPatientIds.size;
      el.vsumReadback.textContent = `${passed}/${total} Matched`;
      el.vsumReadback.className = `font-mono font-bold ${passed === total ? 'text-emerald-400' : (mismatches > 0 ? 'text-rose-400' : 'text-amber-400')
        }`;
      const detailBlock = details.length ? `\n\nDetails:\n${details.join('\n')}` : '';
      alert(`Multi-Patient Database Read-Back Verification Completed:\n\nTotal Checked: ${total}\nVerified Matches (PASS): ${passed}\nMismatches / Failures: ${mismatches}\nNo DB Data: ${noData}${detailBlock}`);
    });

    el.btnVerifyAllEws.addEventListener('click', async () => {
      if (selectedPatientIds.size === 0) return;
      let passed = 0;
      let errors = 0;
      let noData = 0;
      const details = [];
      for (const pid of selectedPatientIds) {
        const pState = engine.getPatient(pid);
        const pName = (pState && pState.patient && pState.patient.name) || `#${pid}`;
        try {
          const res = await engine.verifyEwsRelationship(pid);
          if (res.status === 'VERIFIED') {
            passed++;
          } else if (res.status === 'NO_DATA') {
            noData++;
            details.push(`• ${pName}: NO_DATA (${res.message})`);
          } else {
            errors++;
            details.push(`• ${pName}: FAIL (${res.message})`);
          }
        } catch (err) {
          errors++;
          details.push(`• ${pName}: ERROR (${err.message})`);
        }
      }
      const total = selectedPatientIds.size;
      el.vsumEwsMap.textContent = `${passed}/${total} Correct`;
      el.vsumEwsMap.className = `font-mono font-bold ${passed === total ? 'text-emerald-400' : (errors > 0 ? 'text-rose-400' : 'text-amber-400')
        }`;
      const detailBlock = details.length ? `\n\nDetails:\n${details.join('\n')}` : '';
      alert(`Multi-Patient EWS Relationship Verification Completed:\n\nTotal Checked: ${total}\nAuthoritative EWS Matches (PASS): ${passed}\nRelationship / Sync Failures: ${errors}\nNo DB Data: ${noData}${detailBlock}`);
    });

    // DB Ping Button
    el.btnRefreshDbHealth.addEventListener('click', checkDatabaseHealth);

    // Load Testing Presets
    el.presetSmall.addEventListener('click', () => {
      selectedPatientIds.clear();
      allPatients.slice(0, 2).forEach(p => selectedPatientIds.add(p.patient_id));
      setMultiModeAndRender();
    });

    el.presetNormal.addEventListener('click', () => {
      selectedPatientIds.clear();
      allPatients.slice(0, 5).forEach(p => selectedPatientIds.add(p.patient_id));
      setMultiModeAndRender();
    });

    el.presetFull.addEventListener('click', () => {
      selectedPatientIds.clear();
      allPatients.forEach(p => selectedPatientIds.add(p.patient_id));
      setMultiModeAndRender();
    });

    function setMultiModeAndRender() {
      selectionMode = 'multi';
      const multiRadio = document.querySelector('input[name="selectionMode"][value="multi"]');
      if (multiRadio) multiRadio.checked = true;
      if (selectedPatientIds.size > 0) {
        syncMonitorPreviewToPatient(Array.from(selectedPatientIds)[0]);
      }
      renderPatientList(allPatients);
      renderMultiPatientTable();
    }

    // Export Test Results (JSON)
    el.btnExportResults.addEventListener('click', () => {
      const metrics = engine.getGlobalMetrics();
      const patientData = [];
      engine.patients.forEach(p => {
        patientData.push({
          patient_id: p.patientId,
          name: p.patient.name,
          uhid: p.patient.patient_code,
          bed_number: p.patient.bed_number,
          scenario: p.scenario,
          status: p.isRunning ? 'Running' : 'Stopped',
          total_sent: p.metrics.sent,
          successful: p.metrics.success,
          failed: p.metrics.failed,
          avg_latency_ms: p.metrics.avgLatency,
          last_reading: p.lastReading,
          last_response: p.lastResponse,
          read_back_verification: p.readBackVerification,
          ews_verification: p.ewsVerification
        });
      });

      const report = {
        test_session_id: 'TEST-' + Date.now(),
        exported_at: new Date().toISOString(),
        device_id: engine.deviceId,
        sampling_interval_seconds: metrics.samplingIntervalSeconds,
        aggregated_metrics: metrics,
        simulated_patients: patientData
      };

      const dataStr = 'data:text/json;charset=utf-8,' + encodeURIComponent(JSON.stringify(report, null, 2));
      const downloadAnchor = document.createElement('a');
      downloadAnchor.setAttribute('href', dataStr);
      downloadAnchor.setAttribute('download', `jeevan_setu_telemetry_test_${Date.now()}.json`);
      document.body.appendChild(downloadAnchor);
      downloadAnchor.click();
      downloadAnchor.remove();
    });

    // Logout
    el.btnLogout.addEventListener('click', async () => {
      engine.stopAll();
      try {
        await fetch('/api/v1/auth/logout', {
          method: 'POST',
          headers: getAuthHeaders(),
          credentials: 'same-origin'
        });
      } catch (_) { }
      localStorage.removeItem('jeevan_setu_token');
      localStorage.removeItem('token');
      sessionStorage.clear();
      window.location.href = '/login';
    });

    // Cleanup on page unload
    window.addEventListener('beforeunload', () => {
      if (engine) engine.stopAll();
    });
  }

})();
