/**
 * simulator_engine.js — Frontend Coordinator Syncing with Authoritative Backend Simulator.
 *
 * Manages:
 * - Backend-authoritative simulation states (scenario, progression phase, Start/Stop)
 * - Live reconciliation polling across continuous server-side per-patient workers
 * - Single-click Start, Stop, Send One Reading, and From -> To scenario transitions
 * - Latency & throughput tracking without calculating EWS or clinical decisions locally
 * - Database Read-Back and EWS relationship integrity verification
 */

(function (root, factory) {
  if (typeof define === 'function' && define.amd) {
    define(['ScenarioManager'], factory);
  } else if (typeof module === 'object' && module.exports) {
    module.exports = factory(require('./scenarios'));
  } else {
    root.SimulatorEngine = factory(root.ScenarioManager);
  }
})(typeof self !== 'undefined' ? self : this, function (ScenarioManager) {
  'use strict';

  class SimulatorEngine {
    constructor(options) {
      options = options || {};
      this.deviceId = options.deviceId || 'JS-ICU-SIM-001';
      this.samplingInterval = options.samplingInterval || 5000;
      this.apiBase = options.apiBase || '/api/v1/vitals';
      this.simApiBase = options.simApiBase || '/api/v1/developer/telemetry-simulator';
      this.patientApi = options.patientApi || '/api/v1/patients';

      // Map: patientId (number) -> PatientSimulationState
      this.patients = new Map();

      // Global aggregated metrics
      this.globalMetrics = {
        totalReadingsSent: 0,
        successfulRequests: 0,
        failedRequests: 0,
        requestsInProgress: 0,
        startTime: null,
        latencies: [],
        avgLatencyMs: 0,
        minLatencyMs: null,
        maxLatencyMs: null,
        lastSuccessfulTime: null,
        lastFailedTime: null,
        readingsPerMinute: 0
      };

      // Callbacks
      this.onPatientUpdate = options.onPatientUpdate || null;
      this.onMetricsUpdate = options.onMetricsUpdate || null;
      this.onAlert = options.onAlert || null;

      // Background UI sync poller (only active while >=1 patient is running on backend)
      this._syncTimer = null;
      this._syncInFlight = false;
      this._rpmTimer = null;
      this._startRpmTracker();
    }

    _startRpmTracker() {
      if (this._rpmTimer) clearInterval(this._rpmTimer);
      let lastSentCount = 0;
      this._rpmTimer = setInterval(() => {
        const delta = this.globalMetrics.totalReadingsSent - lastSentCount;
        lastSentCount = this.globalMetrics.totalReadingsSent;
        this.globalMetrics.readingsPerMinute = Math.max(0, delta * 12);
        if (this.onMetricsUpdate) this.onMetricsUpdate(this.getGlobalMetrics());
      }, 5000);
    }

    getAuthHeaders() {
      const token = (
        localStorage.getItem('jeevan_setu_admin_token') ||
        sessionStorage.getItem('jeevan_setu_admin_token') ||
        localStorage.getItem('jeevan_setu_token') ||
        localStorage.getItem('auth_token') ||
        sessionStorage.getItem('jeevan_setu_token') ||
        localStorage.getItem('token') ||
        ''
      );
      const headers = {
        'Content-Type': 'application/json',
        'Accept': 'application/json'
      };
      if (token) {
        headers['Authorization'] = 'Bearer ' + token;
      }
      return headers;
    }

    registerPatient(patientData, defaultScenario) {
      const pid = parseInt(patientData.patient_id, 10);
      if (isNaN(pid)) return null;

      if (!this.patients.has(pid)) {
        const hasDbVitals = !!(patientData.latest_vitals && (patientData.vital_id || patientData.latest_vitals.heart_rate !== undefined));
        const initReading = hasDbVitals ? {
          heart_rate: patientData.latest_vitals.heart_rate,
          respiratory_rate: patientData.latest_vitals.respiratory_rate,
          systolic_bp: patientData.latest_vitals.systolic_bp,
          temperature: patientData.latest_vitals.temperature,
          timestamp: patientData.latest_vitals.recorded_at || null,
          vital_id: patientData.vital_id || null,
          fromDb: true
        } : null;
        const initResponse = hasDbVitals ? {
          success: true,
          vital_id: patientData.vital_id || null,
          total_score: patientData.ews_score !== undefined && patientData.ews_score !== null ? patientData.ews_score : 0,
          condition: patientData.condition || '--',
          recommendation: patientData.recommendation || '--',
          recorded_at: patientData.latest_vitals.recorded_at || null,
          timestamp: patientData.latest_vitals.recorded_at || '--',
          fromDb: true
        } : null;

        const state = {
          patientId: pid,
          patient: patientData,
          scenario: defaultScenario || 'STABLE',
          previousScenario: null,
          fromScenario: defaultScenario || 'STABLE',
          progressionPhase: 'STEADY',
          stepCount: 0,
          samplingIntervalMs: this.samplingInterval,
          scenarioEngine: ScenarioManager.createPatientState(defaultScenario || 'STABLE'),
          isRunning: false,
          isRequestInFlight: false,
          isTransitioning: false,
          _startStopInFlight: false,
          transitionEpoch: 0,
          _transitionQueue: Promise.resolve(),
          lastReading: initReading,
          _lastObservedVitalId: initReading ? initReading.vital_id : null,
          lastSentTime: patientData.latest_vitals && patientData.latest_vitals.recorded_at ? patientData.latest_vitals.recorded_at : null,
          lastResponse: initResponse,
          lastTransition: null,
          lastTransitionError: null,
          lastTransitionStatus: null,
          readBackVerification: null,
          ewsVerification: null,
          metrics: {
            sent: 0,
            success: 0,
            failed: 0,
            latencies: [],
            avgLatency: 0,
            minLatency: null,
            maxLatency: null,
            lastError: null
          },
          errorStreak: 0
        };
        if (initReading) {
          state.scenarioEngine.syncVitals(initReading);
        }
        this.patients.set(pid, state);
      } else {
        const existing = this.patients.get(pid);
        existing.patient = Object.assign(existing.patient, patientData);
      }
      return this.patients.get(pid);
    }

    getPatient(patientId) {
      return this.patients.get(parseInt(patientId, 10));
    }

    _applyServerPatientState(p, sData, countMetricsIfNewVital) {
      if (!p || !sData) return;

      let serverScen = (sData.current_scenario || 'STABLE').toUpperCase();
      if (serverScen === 'GRADUAL_DETERIORATION' || serverScen === 'DETERIORATION') {
        serverScen = 'MODERATE';
      }
      p.scenario = serverScen;
      p.previousScenario = sData.previous_scenario ? String(sData.previous_scenario).toUpperCase() : null;
      p.fromScenario = sData.from_scenario ? String(sData.from_scenario).toUpperCase() : (p.previousScenario || serverScen);
      p.progressionPhase = sData.progression_phase || 'STEADY';
      p.stepCount = Number(sData.step_count || 0);
      p.isRunning = Boolean(sData.is_running);
      if (sData.sampling_interval_ms) {
        p.samplingIntervalMs = Number(sData.sampling_interval_ms);
      }

      if (p.scenarioEngine) {
        p.scenarioEngine.scenarioName = serverScen;
      }

      const lat = sData.latest_vitals || sData.vitals || null;
      const vid = sData.vital_id || (lat && lat.vital_id) || null;
      const isNewVital = Boolean(vid && p._lastObservedVitalId !== vid);

      if (lat && lat.heart_rate !== undefined && lat.heart_rate !== null) {
        p.lastReading = {
          heart_rate: lat.heart_rate,
          respiratory_rate: lat.respiratory_rate,
          systolic_bp: lat.systolic_bp,
          temperature: lat.temperature,
          vital_id: vid,
          scenario: serverScen,
          timestamp: sData.recorded_at || new Date().toISOString(),
          fromDb: !countMetricsIfNewVital
        };
        if (p.scenarioEngine) {
          p.scenarioEngine.syncVitals(p.lastReading);
        }
      }

      if (sData.total_score !== undefined && sData.total_score !== null) {
        p.lastResponse = {
          success: true,
          vital_id: vid,
          ews_id: sData.ews_id || null,
          total_score: sData.total_score,
          condition: sData.condition || '--',
          recommendation: sData.recommendation || '--',
          recorded_at: sData.recorded_at || null,
          timestamp: new Date().toLocaleTimeString(),
          fromDb: !countMetricsIfNewVital
        };
        if (p.patient) {
          p.patient.ews_score = sData.total_score;
          p.patient.condition = sData.condition;
          p.patient.recommendation = sData.recommendation;
        }
      }

      if (countMetricsIfNewVital && isNewVital) {
        p.metrics.sent++;
        p.metrics.success++;
        p.lastSentTime = new Date().toLocaleTimeString();
        this.globalMetrics.totalReadingsSent++;
        this.globalMetrics.successfulRequests++;
        this.globalMetrics.lastSuccessfulTime = p.lastSentTime;
        p.readBackVerification = null;
        p.ewsVerification = null;
      }

      if (vid) {
        p._lastObservedVitalId = vid;
      }
    }

    async loadAuthoritativeScenarios() {
      return await this.syncAllStatesFromServer(false);
    }

    async syncAllStatesFromServer(countNewVitals) {
      if (this._syncInFlight) return null;
      this._syncInFlight = true;
      try {
        const url = `${this.simApiBase}/scenarios`;
        const res = await fetch(url, {
          headers: this.getAuthHeaders(),
          credentials: 'same-origin',
          cache: 'no-store'
        });
        if (!res.ok) return null;
        const json = await res.json();
        if (!json.success || !json.data) return null;

        const patientStates = json.data.patient_states || {};
        Object.keys(patientStates).forEach(pidStr => {
          const pid = parseInt(pidStr, 10);
          const p = this.getPatient(pid);
          if (p) {
            const sData = patientStates[pidStr];
            const prevVid = p._lastObservedVitalId;
            const prevRun = p.isRunning;
            const prevScen = p.scenario;
            const prevPhase = p.progressionPhase;
            const prevStep = p.stepCount;

            this._applyServerPatientState(p, sData, Boolean(countNewVitals));

            if (!countNewVitals && !p.lastTransitionStatus) {
              p.lastTransitionStatus = {
                state: 'success',
                message: p.progressionPhase === 'PROGRESSING'
                  ? `Progressing → ${p.scenario}`
                  : `Active: ${p.scenario}`
              };
            } else if (countNewVitals && (p._lastObservedVitalId !== prevVid || p.isRunning !== prevRun || p.scenario !== prevScen || p.progressionPhase !== prevPhase || p.stepCount !== prevStep)) {
              if (p.progressionPhase === 'PROGRESSING') {
                p.lastTransitionStatus = {
                  state: 'success',
                  message: `Progressing: ${p.fromScenario} → ${p.scenario} (#${p.stepCount})`
                };
              } else if (p.lastTransitionStatus && String(p.lastTransitionStatus.message || '').startsWith('Progressing')) {
                p.lastTransitionStatus = {
                  state: 'success',
                  message: `✓ Reached ${p.scenario} (running)`
                };
              }
            }

            if (this.onPatientUpdate) this.onPatientUpdate(p.patientId, p);
          }
        });

        if (this.onMetricsUpdate) this.onMetricsUpdate(this.getGlobalMetrics());

        if (this.isAnyRunning()) {
          this._ensureSyncPoller();
        } else {
          this._stopSyncPoller();
        }

        return json.data;
      } catch (e) {
        console.warn('Failed to synchronize simulator states:', e);
        return null;
      } finally {
        this._syncInFlight = false;
      }
    }

    _ensureSyncPoller() {
      if (this._syncTimer) return;
      const pollDelay = Math.max(500, Math.min(1000, Math.floor(this.samplingInterval / 2)));
      const tickPoll = async () => {
        this._syncTimer = null;
        if (!this.isAnyRunning()) return;
        await this.syncAllStatesFromServer(true);
        if (this.isAnyRunning()) {
          const nextDelay = Math.max(500, Math.min(1000, Math.floor(this.samplingInterval / 2)));
          this._syncTimer = setTimeout(tickPoll, nextDelay);
        }
      };
      this._syncTimer = setTimeout(tickPoll, pollDelay);
    }

    _stopSyncPoller() {
      if (this._syncTimer) {
        clearTimeout(this._syncTimer);
        this._syncTimer = null;
      }
    }

    async transitionPatientScenario(patientId, targetScenario, reason, options) {
      const p = this.getPatient(patientId);
      if (!p) throw new Error(`Patient ${patientId} is not registered in simulator.`);
      options = options || {};

      const runTransition = async () => {
        let scen = (targetScenario || 'STABLE').toUpperCase();
        if (scen === 'GRADUAL_DETERIORATION' || scen === 'DETERIORATION') {
          scen = 'MODERATE';
        }

        p.isTransitioning = true;
        p.lastTransitionError = null;
        p.lastTransitionStatus = { state: 'transitioning', message: `Transitioning to ${scen}...` };
        if (this.onPatientUpdate) this.onPatientUpdate(p.patientId, p);

        const t0 = performance.now();
        try {
          const body = {
            target_scenario: scen,
            reason: reason || 'Interactive scenario transition',
            submit_immediate: options.submitImmediate !== false,
            allow_source_reset: Boolean(options.allowSourceReset)
          };
          if (options.fromScenario) {
            body.from_scenario = options.fromScenario;
          }
          if (options.manualValues) {
            body.manual_values = options.manualValues;
          }

          const url = `${this.simApiBase}/patients/${patientId}/transition`;
          const res = await fetch(url, {
            method: 'POST',
            headers: this.getAuthHeaders(),
            credentials: 'same-origin',
            body: JSON.stringify(body)
          });

          const elapsedMs = Math.round(performance.now() - t0);
          const json = await res.json();
          if (!res.ok || !json.success) {
            throw new Error(json.error || `HTTP ${res.status}: Failed to transition scenario`);
          }

          const data = json.data || {};
          p.transitionEpoch = (p.transitionEpoch || 0) + 1;
          p.lastTransition = data;
          p.lastTransitionError = null;
          p.readBackVerification = null;
          p.ewsVerification = null;

          if (data.step_result) {
            this._applyServerPatientState(p, Object.assign({}, data, data.step_result), true);
            this._recordLatency(p, elapsedMs);
          } else {
            p.scenario = (data.current_scenario || scen).toUpperCase();
            p.fromScenario = (data.from_scenario || data.source_scenario || p.scenario).toUpperCase();
            p.progressionPhase = data.progression_phase || 'PROGRESSING';
            p.stepCount = Number(data.step_count || p.stepCount || 0);
          }

          p.lastTransitionStatus = {
            state: 'success',
            message: p.progressionPhase === 'PROGRESSING'
              ? `Progressing: ${p.fromScenario} → ${p.scenario} (#${p.stepCount})`
              : `✓ Active: ${p.scenario}`,
            timestamp: data.timestamp || new Date().toLocaleTimeString()
          };

          if (this.onPatientUpdate) this.onPatientUpdate(p.patientId, p);
          if (this.onMetricsUpdate) this.onMetricsUpdate(this.getGlobalMetrics());

          return { success: true, data: data };
        } catch (err) {
          p.lastTransitionError = err.message;
          p.lastTransitionStatus = {
            state: 'error',
            message: err.message,
            timestamp: new Date().toLocaleTimeString()
          };
          if (this.onPatientUpdate) this.onPatientUpdate(p.patientId, p);
          throw err;
        } finally {
          p.isTransitioning = false;
          if (this.onPatientUpdate) this.onPatientUpdate(p.patientId, p);
        }
      };

      const chained = (p._transitionQueue || Promise.resolve()).then(runTransition, runTransition);
      p._transitionQueue = chained.catch(() => { });
      return chained;
    }

    async setInterval(ms) {
      this.samplingInterval = Math.max(1000, parseInt(ms, 10) || 5000);
      const updates = [];
      this.patients.forEach(p => {
        p.samplingIntervalMs = this.samplingInterval;
        if (p.isRunning) {
          updates.push(
            fetch(`${this.simApiBase}/patients/${p.patientId}/interval`, {
              method: 'POST',
              headers: this.getAuthHeaders(),
              credentials: 'same-origin',
              body: JSON.stringify({ sampling_interval_ms: this.samplingInterval })
            }).catch(() => { })
          );
        }
      });
      if (updates.length > 0) {
        await Promise.allSettled(updates);
      }
    }

    async startPatient(patientId) {
      const p = this.getPatient(patientId);
      if (!p) return false;
      if (p._startStopInFlight) return p.isRunning;

      p._startStopInFlight = true;
      try {
        if (!this.globalMetrics.startTime) {
          this.globalMetrics.startTime = new Date();
        }
        const res = await fetch(`${this.simApiBase}/patients/${p.patientId}/start`, {
          method: 'POST',
          headers: this.getAuthHeaders(),
          credentials: 'same-origin',
          body: JSON.stringify({ sampling_interval_ms: this.samplingInterval })
        });
        const json = await res.json();
        if (!res.ok || !json.success) {
          p._lastStartError = json.error || `HTTP ${res.status}`;
          if (!res.ok) {
            if (this.onAlert) this.onAlert(json.error || `Unable to start simulation (HTTP ${res.status}).`);
          }
          return false;
        }
        p._lastStartError = null;

        if (json.data) {
          this._applyServerPatientState(p, json.data, true);
        } else {
          p.isRunning = true;
        }
        p.errorStreak = 0;
        this._ensureSyncPoller();
        if (this.onPatientUpdate) this.onPatientUpdate(p.patientId, p);
        if (this.onMetricsUpdate) this.onMetricsUpdate(this.getGlobalMetrics());
        return true;
      } catch (e) {
        p._lastStartError = e.message || 'Network error starting simulation';
        console.error('Failed to start simulation:', e);
        return false;
      } finally {
        p._startStopInFlight = false;
      }
    }

    async stopPatient(patientId) {
      const p = this.getPatient(patientId);
      if (!p) return false;
      if (p._startStopInFlight) return false;

      p._startStopInFlight = true;
      try {
        p.isRunning = false;
        const res = await fetch(`${this.simApiBase}/patients/${p.patientId}/stop`, {
          method: 'POST',
          headers: this.getAuthHeaders(),
          credentials: 'same-origin'
        });
        if (res.ok) {
          const json = await res.json();
          if (json.success && json.data) {
            this._applyServerPatientState(p, json.data, false);
          }
        }
        p.isRunning = false;
        if (!this.isAnyRunning()) {
          this._stopSyncPoller();
        }
        if (this.onPatientUpdate) this.onPatientUpdate(p.patientId, p);
        if (this.onMetricsUpdate) this.onMetricsUpdate(this.getGlobalMetrics());
        return true;
      } catch (e) {
        console.error('Failed to stop simulation:', e);
        return false;
      } finally {
        p._startStopInFlight = false;
      }
    }

    async startSelected(patientIds) {
      const results = await Promise.all(patientIds.map(pid => this.startPatient(pid)));
      return results.filter(Boolean).length;
    }

    async stopAll() {
      this._stopSyncPoller();
      this.patients.forEach(p => {
        p.isRunning = false;
      });
      try {
        await fetch(`${this.simApiBase}/stop-all`, {
          method: 'POST',
          headers: this.getAuthHeaders(),
          credentials: 'same-origin'
        });
      } catch (e) {
        console.warn('stopAll failed:', e);
      }
      this.patients.forEach(p => {
        if (this.onPatientUpdate) this.onPatientUpdate(p.patientId, p);
      });
      if (this.onMetricsUpdate) this.onMetricsUpdate(this.getGlobalMetrics());
    }

    isAnyRunning() {
      for (const p of this.patients.values()) {
        if (p.isRunning) return true;
      }
      return false;
    }

    getActiveRunningCount() {
      let count = 0;
      for (const p of this.patients.values()) {
        if (p.isRunning) count++;
      }
      return count;
    }

    async sendSingleReading(patientId, optionalManual) {
      const p = this.getPatient(patientId);
      if (!p) throw new Error('Patient not registered in simulator.');
      if (p.isRequestInFlight) return { success: false, skipped: true };

      p.isRequestInFlight = true;
      this.globalMetrics.requestsInProgress++;
      if (this.onMetricsUpdate) this.onMetricsUpdate(this.getGlobalMetrics());

      const startTime = performance.now();
      let responseOk = false;
      let responseData = null;
      let errorMsg = null;

      try {
        const res = await fetch(`${this.simApiBase}/patients/${patientId}/step`, {
          method: 'POST',
          headers: this.getAuthHeaders(),
          credentials: 'same-origin',
          body: JSON.stringify({
            device_id: this.deviceId,
            manual_values: optionalManual || undefined
          })
        });
        const elapsedMs = Math.round(performance.now() - startTime);
        const json = await res.json().catch(() => ({}));

        if (res.ok && json.success && json.data) {
          responseOk = true;
          responseData = json.data;
          this._applyServerPatientState(p, responseData, true);
          this._recordLatency(p, elapsedMs);
          if (p.progressionPhase === 'PROGRESSING') {
            p.lastTransitionStatus = {
              state: 'success',
              message: `Progressing: ${p.fromScenario} → ${p.scenario} (#${p.stepCount})`
            };
          } else if (p.lastTransitionStatus && String(p.lastTransitionStatus.message || '').startsWith('Progressing')) {
            p.lastTransitionStatus = {
              state: 'success',
              message: `✓ Reached ${p.scenario}`
            };
          }
        } else {
          errorMsg = json.error || `HTTP ${res.status}`;
          this._recordFailure(p, elapsedMs, errorMsg);
        }
      } catch (err) {
        const elapsedMs = Math.round(performance.now() - startTime);
        errorMsg = err.message || 'Network connection failed';
        this._recordFailure(p, elapsedMs, errorMsg);
      } finally {
        p.isRequestInFlight = false;
        this.globalMetrics.requestsInProgress = Math.max(0, this.globalMetrics.requestsInProgress - 1);
        if (this.onMetricsUpdate) this.onMetricsUpdate(this.getGlobalMetrics());
        if (this.onPatientUpdate) this.onPatientUpdate(p.patientId, p);
      }

      return {
        success: responseOk,
        data: responseData,
        error: errorMsg
      };
    }

    async sendSingleReadingToSelected(patientIds) {
      const promises = patientIds.map(pid => this.sendSingleReading(pid));
      return await Promise.allSettled(promises);
    }

    _recordLatency(patientState, latencyMs) {
      patientState.metrics.latencies.push(latencyMs);
      if (patientState.metrics.latencies.length > 50) patientState.metrics.latencies.shift();
      patientState.metrics.avgLatency = Math.round(
        patientState.metrics.latencies.reduce((a, b) => a + b, 0) / patientState.metrics.latencies.length
      );
      this.globalMetrics.latencies.push(latencyMs);
      if (this.globalMetrics.latencies.length > 200) this.globalMetrics.latencies.shift();
      this._updateLatencyStats();
    }

    _recordFailure(patientState, latencyMs, errorMessage) {
      patientState.metrics.sent++;
      patientState.metrics.failed++;
      patientState.metrics.lastError = errorMessage;
      patientState.errorStreak++;
      patientState.lastResponse = {
        success: false,
        error: errorMessage,
        timestamp: new Date().toLocaleTimeString()
      };

      this.globalMetrics.totalReadingsSent++;
      this.globalMetrics.failedRequests++;
      this.globalMetrics.lastFailedTime = new Date().toLocaleTimeString();
      this._updateLatencyStats();
    }

    _updateLatencyStats() {
      const arr = this.globalMetrics.latencies;
      if (arr.length > 0) {
        this.globalMetrics.minLatencyMs = Math.min(...arr);
        this.globalMetrics.maxLatencyMs = Math.max(...arr);
        this.globalMetrics.avgLatencyMs = Math.round(arr.reduce((a, b) => a + b, 0) / arr.length);
      }
    }

    getGlobalMetrics() {
      const total = this.globalMetrics.totalReadingsSent;
      const succ = this.globalMetrics.successfulRequests;
      const rate = total > 0 ? ((succ / total) * 100).toFixed(1) : '100.0';

      return {
        selectedPatientsCount: this.patients.size,
        activeRunningCount: this.getActiveRunningCount(),
        samplingIntervalSeconds: (this.samplingInterval / 1000).toFixed(0),
        totalReadingsSent: total,
        successfulRequests: succ,
        failedRequests: this.globalMetrics.failedRequests,
        requestsInProgress: this.globalMetrics.requestsInProgress,
        successRatePercent: parseFloat(rate),
        avgLatencyMs: this.globalMetrics.avgLatencyMs,
        minLatencyMs: this.globalMetrics.minLatencyMs || 0,
        maxLatencyMs: this.globalMetrics.maxLatencyMs || 0,
        readingsPerMinute: this.globalMetrics.readingsPerMinute,
        lastSuccessfulTime: this.globalMetrics.lastSuccessfulTime || '--',
        lastFailedTime: this.globalMetrics.lastFailedTime || '--'
      };
    }

    async verifyReadBack(patientId) {
      const p = this.getPatient(patientId);
      if (!p) throw new Error('Patient not found');

      const url = `${this.simApiBase}/patients/${patientId}/readback`;
      const res = await fetch(url, {
        headers: this.getAuthHeaders(),
        credentials: 'same-origin'
      });
      if (!res.ok) throw new Error(`Read-back query failed: HTTP ${res.status}`);

      const json = await res.json();
      if (!json.success) throw new Error(json.error || 'Invalid latest-status response');

      const dbData = json.data;
      if (!dbData || !dbData.latest_vitals) {
        p.readBackVerification = {
          sent: p.lastReading ? {
            hr: p.lastReading.heart_rate,
            rr: p.lastReading.respiratory_rate,
            sbp: p.lastReading.systolic_bp,
            temp: p.lastReading.temperature
          } : null,
          db: null,
          result: 'NO_DATA',
          passed: false,
          reason: json.message || 'No persisted vitals in DB yet',
          checkedAt: new Date().toLocaleTimeString()
        };
        if (this.onPatientUpdate) this.onPatientUpdate(p.patientId, p);
        return p.readBackVerification;
      }

      const dbVitals = dbData.latest_vitals;
      const patientMatch = Number(dbData.patient_id) === Number(patientId);
      const hasAllDbVitals = (
        dbVitals.heart_rate !== null && dbVitals.heart_rate !== undefined &&
        dbVitals.respiratory_rate !== null && dbVitals.respiratory_rate !== undefined &&
        dbVitals.systolic_bp !== null && dbVitals.systolic_bp !== undefined &&
        dbVitals.temperature !== null && dbVitals.temperature !== undefined &&
        dbData.total_score !== null && dbData.total_score !== undefined
      );

      const sent = p.lastReading;
      const resp = p.lastResponse && p.lastResponse.success ? p.lastResponse : null;

      let vitalsMatch = hasAllDbVitals;
      let vitalIdMatch = true;
      let ewsMatch = true;
      const reasons = [];

      if (!patientMatch) reasons.push(`Patient mismatch (DB ${dbData.patient_id} != ${patientId})`);
      if (!hasAllDbVitals) reasons.push('Incomplete vital/EWS columns in DB');

      if (!sent) {
        vitalsMatch = false;
        reasons.push('No simulator observation sent or loaded yet');
      } else {
        const hrOk = dbVitals.heart_rate != null && sent.heart_rate != null && Math.abs(Number(sent.heart_rate) - Number(dbVitals.heart_rate)) < 0.2;
        const rrOk = dbVitals.respiratory_rate != null && sent.respiratory_rate != null && Math.abs(Number(sent.respiratory_rate) - Number(dbVitals.respiratory_rate)) < 0.2;
        const sbpOk = dbVitals.systolic_bp != null && sent.systolic_bp != null && Math.abs(Number(sent.systolic_bp) - Number(dbVitals.systolic_bp)) < 0.2;
        const tempOk = dbVitals.temperature != null && sent.temperature != null && Math.abs(Number(sent.temperature) - Number(dbVitals.temperature)) < 0.2;
        vitalsMatch = hrOk && rrOk && sbpOk && tempOk;
        if (!vitalsMatch) reasons.push('Latest DB vitals differ from simulator observation');
      }

      if (resp && resp.vital_id && dbData.vital_id) {
        vitalIdMatch = Number(resp.vital_id) === Number(dbData.vital_id);
        if (!vitalIdMatch) reasons.push(`Vital ID mismatch (UI ${resp.vital_id} vs DB ${dbData.vital_id})`);
      }
      if (resp && resp.total_score !== undefined && dbData.total_score !== undefined) {
        ewsMatch = Number(resp.total_score) === Number(dbData.total_score);
        if (!ewsMatch) reasons.push(`EWS mismatch (UI ${resp.total_score} vs DB ${dbData.total_score})`);
      }
      if (dbData.vital_id && dbData.ews_vital_id && Number(dbData.vital_id) !== Number(dbData.ews_vital_id)) {
        vitalIdMatch = false;
        reasons.push(`DB EWS vital_id (${dbData.ews_vital_id}) != DB vitals.vital_id (${dbData.vital_id})`);
      }

      const passed = patientMatch && hasAllDbVitals && vitalsMatch && vitalIdMatch && ewsMatch;

      p.readBackVerification = {
        sent: sent ? {
          hr: sent.heart_rate,
          rr: sent.respiratory_rate,
          sbp: sent.systolic_bp,
          temp: sent.temperature,
          vital_id: resp ? resp.vital_id : null,
          total_score: resp ? resp.total_score : null
        } : {},
        db: {
          hr: dbVitals.heart_rate,
          rr: dbVitals.respiratory_rate,
          sbp: dbVitals.systolic_bp,
          temp: dbVitals.temperature,
          vital_id: dbData.vital_id,
          ews_id: dbData.ews_id,
          total_score: dbData.total_score,
          condition: dbData.condition,
          recommendation: dbData.recommendation,
          recorded_at: dbData.recorded_at
        },
        passed: passed,
        result: passed ? 'PASS' : 'FAIL',
        reason: passed ? 'Verified against DB latest observation' : reasons.join('; '),
        checkedAt: new Date().toLocaleTimeString()
      };

      if (this.onPatientUpdate) this.onPatientUpdate(p.patientId, p);
      return p.readBackVerification;
    }

    async verifyEwsRelationship(patientId) {
      const p = this.getPatient(patientId);
      if (!p) throw new Error('Patient not found');

      const url = `${this.simApiBase}/patients/${patientId}/ews-verify`;
      const res = await fetch(url, {
        headers: this.getAuthHeaders(),
        credentials: 'same-origin'
      });
      if (!res.ok) throw new Error(`EWS query failed: HTTP ${res.status}`);

      const json = await res.json();
      if (!json.success) throw new Error(json.error || 'Invalid EWS query response');
      if (!json.data || !json.data.vitals || !json.data.ews) {
        p.ewsVerification = {
          patientId: patientId,
          status: 'NO_DATA',
          result: 'NO_DATA',
          passed: false,
          message: (json.message || 'No vitals or EWS recorded yet'),
          checkedAt: new Date().toLocaleTimeString()
        };
        if (this.onPatientUpdate) this.onPatientUpdate(p.patientId, p);
        return p.ewsVerification;
      }

      const vitals = json.data.vitals;
      const ews = json.data.ews;

      const vitalIdMatch = Number(vitals.vital_id) === Number(ews.vital_id);
      const patientIdMatch = Number(vitals.patient_id) === Number(patientId) && Number(ews.patient_id) === Number(patientId);
      const breakdownSum = Number(ews.hr_score || 0) + Number(ews.bp_score || 0) + Number(ews.rr_score || 0) + Number(ews.temp_score || 0);
      const breakdownMatch = breakdownSum === Number(ews.total_score);
      const vitalsScoreMatch = vitals.ews_score === null || vitals.ews_score === undefined || Number(vitals.ews_score) === Number(ews.total_score);

      const resp = p.lastResponse && p.lastResponse.success ? p.lastResponse : null;
      const uiVitalMatch = !resp || !resp.vital_id || Number(resp.vital_id) === Number(vitals.vital_id);
      const uiScoreMatch = !resp || resp.total_score === undefined || Number(resp.total_score) === Number(ews.total_score);

      const reasons = [];
      if (!patientIdMatch) reasons.push('Patient ID mismatch');
      if (!vitalIdMatch) reasons.push(`Vital ID mismatch (${vitals.vital_id} vs ${ews.vital_id})`);
      if (!breakdownMatch) reasons.push(`Component sum (${breakdownSum}) != total_score (${ews.total_score})`);
      if (!vitalsScoreMatch) reasons.push(`vitals.ews_score (${vitals.ews_score}) != total_score (${ews.total_score})`);
      if (!uiVitalMatch || !uiScoreMatch) reasons.push(`Matrix EWS/Vital (${resp ? resp.total_score : '--'}/#${resp ? resp.vital_id : '--'}) out of sync with DB (${ews.total_score}/#${vitals.vital_id})`);

      const passed = vitalIdMatch && patientIdMatch && breakdownMatch && vitalsScoreMatch && uiVitalMatch && uiScoreMatch;

      p.ewsVerification = {
        patientId: patientId,
        vitalId: vitals.vital_id,
        ewsId: ews.ews_id,
        ewsVitalId: ews.vital_id,
        vitalIdMatch: vitalIdMatch,
        patientIdMatch: patientIdMatch,
        breakdownMatch: breakdownMatch,
        vitalsScoreMatch: vitalsScoreMatch,
        uiSyncMatch: uiVitalMatch && uiScoreMatch,
        totalScore: ews.total_score,
        riskLevel: ews.risk_level,
        recordedAt: vitals.recorded_at,
        passed: passed,
        result: passed ? 'PASS' : 'FAIL',
        status: passed ? 'VERIFIED' : 'FAIL',
        message: passed ? 'Authoritative DB EWS & Matrix Sync Verified' : reasons.join('; '),
        checkedAt: new Date().toLocaleTimeString()
      };

      if (this.onPatientUpdate) this.onPatientUpdate(p.patientId, p);
      return p.ewsVerification;
    }

    destroy() {
      // Only stop local frontend polling/RPM timers; persistent server workers keep running across browser refresh.
      this._stopSyncPoller();
      if (this._rpmTimer) clearInterval(this._rpmTimer);
    }
  }

  return SimulatorEngine;
});
