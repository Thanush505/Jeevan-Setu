/**
 * simulator_engine.js — Concurrency-Safe ICU Multi-Patient Simulation Engine.
 * 
 * Manages:
 * - Independent simulation loops per patient (strict patient data isolation)
 * - Safe async scheduling (NO overlapping in-flight requests, NO memory leaks)
 * - Real-time latency tracking (min, max, avg response times)
 * - Resilient error backoff & auto-pause on repeated connection drops
 * - Native integration with the existing Jeevan Setu vital submission API
 * - NEVER calculates EWS or risk locally. Relies strictly on backend response.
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
      this.samplingInterval = options.samplingInterval || 5000; // ms
      this.apiBase = options.apiBase || '/api/v1/vitals';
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

      // Rate calculation interval
      this._rpmTimer = null;
      this._startRpmTracker();
    }

    _startRpmTracker() {
      if (this._rpmTimer) clearInterval(this._rpmTimer);
      let lastSentCount = 0;
      this._rpmTimer = setInterval(() => {
        const delta = this.globalMetrics.totalReadingsSent - lastSentCount;
        lastSentCount = this.globalMetrics.totalReadingsSent;
        // Every 5 seconds, extrapolate to readings per minute: delta * (60 / 5)
        this.globalMetrics.readingsPerMinute = delta * 12;
        if (this.onMetricsUpdate) this.onMetricsUpdate(this.getGlobalMetrics());
      }, 5000);
    }

    getAuthHeaders() {
      const token = localStorage.getItem('jeevan_setu_token') || sessionStorage.getItem('jeevan_setu_token') || localStorage.getItem('token') || '';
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
          scenarioEngine: ScenarioManager.createPatientState(defaultScenario || 'STABLE'),
          isRunning: false,
          isRequestInFlight: false,
          isTransitioning: false,
          transitionEpoch: 0,
          _transitionQueue: Promise.resolve(),
          _inFlightPromise: null,
          timerId: null,
          lastReading: initReading,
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
        // Update patient metadata
        const existing = this.patients.get(pid);
        existing.patient = Object.assign(existing.patient, patientData);
      }
      return this.patients.get(pid);
    }

    getPatient(patientId) {
      return this.patients.get(parseInt(patientId, 10));
    }

    setPatientScenario(patientId, scenarioName, manualValues) {
      const p = this.getPatient(patientId);
      if (!p) return;
      let scen = (scenarioName || 'STABLE').toUpperCase();
      if (scen === 'GRADUAL_DETERIORATION' || scen === 'DETERIORATION') {
        scen = 'MODERATE';
      }
      p.transitionEpoch = (p.transitionEpoch || 0) + 1;
      p.scenario = scen;
      if (p.scenario === 'MANUAL' && manualValues) {
        p.scenarioEngine.setManualValues(manualValues);
      } else {
        p.scenarioEngine.setScenario(p.scenario, true, manualValues);
      }
      p.readBackVerification = null;
      p.ewsVerification = null;
      if (this.onPatientUpdate) this.onPatientUpdate(p.patientId, p);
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

        // Mark in-flight transition to disable conflicting controls
        p.isTransitioning = true;
        p.lastTransitionError = null;
        p.lastTransitionStatus = { state: 'transitioning', message: `Transitioning to ${scen}...` };
        if (this.onPatientUpdate) this.onPatientUpdate(p.patientId, p);

        try {
          const url = `/api/v1/telemetry-simulator/patients/${patientId}/transition`;
          const res = await fetch(url, {
            method: 'POST',
            headers: this.getAuthHeaders(),
            credentials: 'same-origin',
            body: JSON.stringify({
              target_scenario: scen,
              reason: reason || 'Interactive test scenario transition'
            })
          });

          const json = await res.json();
          if (!res.ok || !json.success) {
            throw new Error(json.error || `HTTP ${res.status}: Failed to transition scenario`);
          }

          const data = json.data;
          const authoritativeScenario = (data.current_scenario || scen).toUpperCase();

          // Invalidate any stale pre-transition in-flight tick and reset pending timer
          p.transitionEpoch = (p.transitionEpoch || 0) + 1;
          if (p.timerId) {
            clearTimeout(p.timerId);
            p.timerId = null;
          }

          // Authoritative update: update scenario state and start gradual progression (unless immediate === true)
          const immediate = options.immediate === true;
          p.scenario = authoritativeScenario;
          if (authoritativeScenario === 'MANUAL' && options.manualValues) {
            if (immediate) {
              p.scenarioEngine.setManualValues(options.manualValues);
            } else {
              p.scenarioEngine.setScenario('MANUAL', false, options.manualValues);
            }
          } else {
            p.scenarioEngine.setScenario(authoritativeScenario, immediate, options.manualValues);
          }
          p.lastTransition = data;
          p.lastTransitionError = null;
          p.readBackVerification = null;
          p.ewsVerification = null;
          p.lastTransitionStatus = {
            state: 'success',
            message: immediate ? `✓ Starting baseline: ${authoritativeScenario}` : `✓ Transitioning → ${authoritativeScenario}`,
            timestamp: data.timestamp || new Date().toLocaleTimeString()
          };

          if (this.onPatientUpdate) this.onPatientUpdate(p.patientId, p);

          // Wait for any stale in-flight request to settle before submitting immediate reading
          if (p._inFlightPromise) {
            try {
              await Promise.race([
                p._inFlightPromise.catch(() => { }),
                new Promise(resolve => setTimeout(resolve, 3000))
              ]);
            } catch (_) { }
          }

          // Immediately submit first progression reading for the new scenario so vitals, Backend EWS,
          // recommendation, and DB reflect initial movement toward target without an abrupt jump.
          let syncResult = null;
          if (options.submitImmediate !== false) {
            syncResult = await this.sendSingleReading(
              patientId,
              (immediate && authoritativeScenario === 'MANUAL') ? options.manualValues : null
            );
            if (!syncResult.success && syncResult.error) {
              p.lastTransitionStatus = {
                state: 'warning',
                message: `Scenario: ${authoritativeScenario} (EWS sync error: ${syncResult.error})`,
                timestamp: new Date().toLocaleTimeString()
              };
            }
          }

          // Reschedule continuous simulation cycle cleanly after immediate sync
          if (p.isRunning && !options.skipReschedule) {
            this._scheduleNextCycle(p, this.samplingInterval);
          }

          return { success: true, data: data, syncResult: syncResult };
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

    async loadAuthoritativeScenarios() {
      try {
        const url = '/api/v1/telemetry-simulator/scenarios';
        const res = await fetch(url, {
          headers: this.getAuthHeaders(),
          credentials: 'same-origin'
        });
        if (!res.ok) return null;
        const json = await res.json();
        if (!json.success || !json.data) return null;

        const patientStates = json.data.patient_states || {};
        Object.keys(patientStates).forEach(pidStr => {
          const pid = parseInt(pidStr, 10);
          const p = this.getPatient(pid);
          if (p) {
            let serverScen = (patientStates[pidStr].current_scenario || 'STABLE').toUpperCase();
            if (serverScen === 'GRADUAL_DETERIORATION' || serverScen === 'DETERIORATION') {
              serverScen = 'MODERATE';
            }
            p.scenario = serverScen;
            p.scenarioEngine.setScenario(serverScen, true);
            if (p.lastReading) {
              p.scenarioEngine.syncVitals(p.lastReading);
            }
            p.authoritativeState = patientStates[pidStr];
            p.lastTransitionStatus = {
              state: 'success',
              message: `✓ Authoritative: ${serverScen}`
            };
            if (this.onPatientUpdate) this.onPatientUpdate(p.patientId, p);
          }
        });

        return json.data;
      } catch (e) {
        console.warn('Failed to load authoritative simulator scenarios:', e);
        return null;
      }
    }

    setInterval(ms) {
      this.samplingInterval = Math.max(1000, parseInt(ms, 10) || 5000);
    }

    startPatient(patientId) {
      const p = this.getPatient(patientId);
      if (!p) return false;
      if (p.isRunning) return true; // Prevent duplicate loops

      p.isRunning = true;
      p.errorStreak = 0;

      if (!this.globalMetrics.startTime) {
        this.globalMetrics.startTime = new Date();
      }

      // Trigger immediate first cycle
      this._scheduleNextCycle(p, 0);

      if (this.onPatientUpdate) this.onPatientUpdate(p.patientId, p);
      if (this.onMetricsUpdate) this.onMetricsUpdate(this.getGlobalMetrics());
      return true;
    }

    stopPatient(patientId) {
      const p = this.getPatient(patientId);
      if (!p) return false;

      p.isRunning = false;
      if (p.timerId) {
        clearTimeout(p.timerId);
        p.timerId = null;
      }
      if (this.onPatientUpdate) this.onPatientUpdate(p.patientId, p);
      if (this.onMetricsUpdate) this.onMetricsUpdate(this.getGlobalMetrics());
      return true;
    }

    startSelected(patientIds) {
      let started = 0;
      patientIds.forEach(pid => {
        if (this.startPatient(pid)) started++;
      });
      return started;
    }

    stopAll() {
      this.patients.forEach(p => {
        this.stopPatient(p.patientId);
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

    _scheduleNextCycle(patientState, delayMs) {
      if (!patientState.isRunning) return;
      if (patientState.timerId) clearTimeout(patientState.timerId);

      patientState.timerId = setTimeout(async () => {
        patientState.timerId = null;
        if (!patientState.isRunning) return;

        await this._executeCycle(patientState);

        // Schedule next execution strictly AFTER previous request finished + samplingInterval
        if (patientState.isRunning) {
          this._scheduleNextCycle(patientState, this.samplingInterval);
        }
      }, delayMs);
    }

    async _executeCycle(patientState) {
      if (patientState.isRequestInFlight || patientState.isTransitioning) {
        // Concurrency guard: Do not trigger another request during an active request or transition
        return;
      }

      // Generate raw vitals from patient's independent scenario engine
      const reading = patientState.scenarioEngine.next();
      reading.timestamp = new Date().toISOString();
      reading.deviceId = this.deviceId;
      reading.transitionEpoch = patientState.transitionEpoch || 0;
      patientState.lastReading = reading;

      // Transmit to backend
      await this.transmitReading(patientState, reading);
    }

    async sendSingleReading(patientId, optionalManual) {
      const p = this.getPatient(patientId);
      if (!p) throw new Error('Patient not registered in simulator.');

      if (p._inFlightPromise) {
        try {
          await Promise.race([
            p._inFlightPromise.catch(() => { }),
            new Promise(resolve => setTimeout(resolve, 3000))
          ]);
        } catch (_) { }
      }

      let reading;
      if (optionalManual) {
        reading = {
          heart_rate: parseFloat(optionalManual.heart_rate),
          respiratory_rate: parseFloat(optionalManual.respiratory_rate),
          systolic_bp: parseFloat(optionalManual.systolic_bp),
          temperature: parseFloat(optionalManual.temperature),
          scenario: 'MANUAL',
          timestamp: new Date().toISOString(),
          deviceId: this.deviceId,
          transitionEpoch: p.transitionEpoch || 0
        };
      } else {
        reading = p.scenarioEngine.next();
        reading.timestamp = new Date().toISOString();
        reading.deviceId = this.deviceId;
        reading.transitionEpoch = p.transitionEpoch || 0;
      }

      p.lastReading = reading;
      return await this.transmitReading(p, reading);
    }

    async sendSingleReadingToSelected(patientIds) {
      const promises = patientIds.map(pid => this.sendSingleReading(pid));
      return await Promise.allSettled(promises);
    }

    async transmitReading(patientState, reading) {
      const requestEpoch = reading.transitionEpoch !== undefined ? reading.transitionEpoch : (patientState.transitionEpoch || 0);
      patientState.isRequestInFlight = true;
      patientState.lastSentTime = new Date().toLocaleTimeString();
      patientState.readBackVerification = null;
      patientState.ewsVerification = null;
      patientState.metrics.sent++;
      this.globalMetrics.totalReadingsSent++;
      this.globalMetrics.requestsInProgress++;

      if (this.onMetricsUpdate) this.onMetricsUpdate(this.getGlobalMetrics());
      if (this.onPatientUpdate) this.onPatientUpdate(patientState.patientId, patientState);

      const endpoint = `${this.apiBase}/patient/${patientState.patientId}/submit`;
      const payload = {
        heart_rate: reading.heart_rate,
        respiratory_rate: reading.respiratory_rate,
        systolic_bp: reading.systolic_bp,
        temperature: reading.temperature,
        source: 'SIMULATOR',
        device_id: this.deviceId
      };

      const startTime = performance.now();
      let responseOk = false;
      let responseData = null;
      let errorMsg = null;

      const doFetch = (async () => {
        try {
          const response = await fetch(endpoint, {
            method: 'POST',
            headers: this.getAuthHeaders(),
            credentials: 'same-origin',
            body: JSON.stringify(payload)
          });

          const elapsedMs = Math.round(performance.now() - startTime);
          const isStaleEpoch = (patientState.transitionEpoch || 0) !== requestEpoch;

          if (response.ok) {
            const json = await response.json();
            if (json.success) {
              responseOk = true;
              responseData = json.data;
              if (!isStaleEpoch) {
                this._recordSuccess(patientState, elapsedMs, responseData);
              }
            } else {
              errorMsg = json.error || 'Server rejected vitals';
              if (!isStaleEpoch) {
                this._recordFailure(patientState, elapsedMs, errorMsg);
              }
            }
          } else if (response.status === 401) {
            errorMsg = 'HTTP 401: Unauthorized';
            if (!isStaleEpoch) {
              this._recordFailure(patientState, elapsedMs, errorMsg);
              this.stopPatient(patientState.patientId);
              if (this.onAlert) this.onAlert('Session expired or unauthorized. Please log in.');
            }
          } else if (response.status === 403) {
            errorMsg = 'HTTP 403: Forbidden - Requires Administrator/Staff role';
            if (!isStaleEpoch) {
              this._recordFailure(patientState, elapsedMs, errorMsg);
              this.stopPatient(patientState.patientId);
            }
          } else {
            let errText = `HTTP ${response.status}`;
            try {
              const errJson = await response.json();
              if (errJson.error) errText += `: ${errJson.error}`;
            } catch (_) { }
            errorMsg = errText;
            if (!isStaleEpoch) {
              this._recordFailure(patientState, elapsedMs, errText);
            }
          }
        } catch (networkErr) {
          const elapsedMs = Math.round(performance.now() - startTime);
          errorMsg = networkErr.message || 'Network connection failed';
          if ((patientState.transitionEpoch || 0) === requestEpoch) {
            this._recordFailure(patientState, elapsedMs, errorMsg);
          }
        } finally {
          patientState.isRequestInFlight = false;
          patientState._inFlightPromise = null;
          this.globalMetrics.requestsInProgress = Math.max(0, this.globalMetrics.requestsInProgress - 1);
          if (this.onMetricsUpdate) this.onMetricsUpdate(this.getGlobalMetrics());
          if (this.onPatientUpdate) this.onPatientUpdate(patientState.patientId, patientState);
        }

        return {
          success: responseOk,
          stale: (patientState.transitionEpoch || 0) !== requestEpoch,
          data: responseData,
          error: errorMsg
        };
      })();

      patientState._inFlightPromise = doFetch;
      return await doFetch;
    }

    _recordSuccess(patientState, latencyMs, responseData) {
      patientState.metrics.success++;
      patientState.errorStreak = 0;
      patientState.lastResponse = {
        success: true,
        vital_id: responseData.vital_id,
        ews_id: responseData.ews_id,
        total_score: responseData.total_score,
        condition: responseData.condition,
        recommendation: responseData.recommendation,
        scores: responseData.scores,
        risk_level: responseData.risk_level,
        recorded_at: responseData.recorded_at || null,
        timestamp: new Date().toLocaleTimeString(),
        fromDb: false
      };

      // Keep cached patient summary aligned with newly calculated backend EWS
      if (patientState.patient) {
        patientState.patient.ews_score = responseData.total_score;
        patientState.patient.condition = responseData.condition;
        patientState.patient.recommendation = responseData.recommendation;
      }

      // Add to latencies
      patientState.metrics.latencies.push(latencyMs);
      if (patientState.metrics.latencies.length > 50) patientState.metrics.latencies.shift();
      patientState.metrics.avgLatency = Math.round(patientState.metrics.latencies.reduce((a, b) => a + b, 0) / patientState.metrics.latencies.length);

      this.globalMetrics.successfulRequests++;
      this.globalMetrics.lastSuccessfulTime = new Date().toLocaleTimeString();
      this.globalMetrics.latencies.push(latencyMs);
      if (this.globalMetrics.latencies.length > 200) this.globalMetrics.latencies.shift();

      this._updateLatencyStats();
    }

    _recordFailure(patientState, latencyMs, errorMessage) {
      patientState.metrics.failed++;
      patientState.metrics.lastError = errorMessage;
      patientState.errorStreak++;
      patientState.lastResponse = {
        success: false,
        error: errorMessage,
        timestamp: new Date().toLocaleTimeString()
      };

      this.globalMetrics.failedRequests++;
      this.globalMetrics.lastFailedTime = new Date().toLocaleTimeString();

      // Repeated error safety: auto-pause after 3 consecutive connection drops
      if (patientState.errorStreak >= 3 && patientState.isRunning) {
        this.stopPatient(patientState.patientId);
        if (this.onAlert) {
          this.onAlert(`Simulation paused for ${patientState.patient.name} due to repeated backend errors (${errorMessage}).`);
        }
      }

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

    /**
     * Read-back Verification:
     * Queries authoritative backend GET /api/v1/vitals/patient/<id>/latest-status
     * Validates persisted DB vitals + EWS + vital_id against the patient and simulator observation.
     */
    async verifyReadBack(patientId) {
      const p = this.getPatient(patientId);
      if (!p) throw new Error('Patient not found');

      const url = `${this.apiBase}/patient/${patientId}/latest-status`;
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

    /**
     * EWS Accuracy & Relationship Verification:
     * Queries GET /api/v1/vitals/<patientId>/latest
     * Verifies patient_id integrity, ews.vital_id == vitals.vital_id,
     * parameter breakdown sum, vitals.ews_score == ews.total_score, and UI alignment.
     */
    async verifyEwsRelationship(patientId) {
      const p = this.getPatient(patientId);
      if (!p) throw new Error('Patient not found');

      const url = `${this.apiBase}/${patientId}/latest`;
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
      this.stopAll();
      if (this._rpmTimer) clearInterval(this._rpmTimer);
    }
  }

  return SimulatorEngine;
});
