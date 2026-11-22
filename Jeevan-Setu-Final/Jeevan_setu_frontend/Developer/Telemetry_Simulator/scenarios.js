/**
 * scenarios.js — Raw Physiological Vital Sign Simulation Scenarios.
 * 
 * IMPORTANT ARCHITECTURAL RULE:
 * This module generates RAW VITAL READINGS ONLY (HR, RR, SBP, Temp).
 * It DOES NOT calculate EWS.
 * It DOES NOT assess clinical risk.
 * It DOES NOT make transfer or admission decisions.
 * The existing Jeevan Setu backend is the SOLE authority for all clinical scoring.
 */

(function (root, factory) {
  if (typeof define === 'function' && define.amd) {
    define([], factory);
  } else if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.ScenarioManager = factory();
  }
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  function clamp(val, min, max) {
    return Math.max(min, Math.min(max, val));
  }

  function randomBetween(min, max) {
    return min + Math.random() * (max - min);
  }

  function drift(current, target, maxStep, noise) {
    const diff = target - current;
    const step = Math.min(Math.abs(diff), maxStep);
    const direction = diff >= 0 ? 1.0 : -1.0;
    const jitter = (Math.random() * 2 - 1) * (noise || 0);
    return current + direction * step + jitter;
  }

  /**
   * Represents an isolated physiological state for a single patient.
   */
  class PatientScenarioState {
    constructor(scenarioName, manualValues) {
      this.scenarioName = (scenarioName || 'STABLE').toUpperCase();
      this.manualValues = manualValues || null;
      this.tick = 0;

      // Initialize base values
      this.hr = 75.0;
      this.rr = 16.0;
      this.sbp = 120.0;
      this.temp = 36.8;

      // Gradual transition state
      this._transitionActive = false;
      this._transitionFromScenario = this.scenarioName;
      this._transitionStart = null;
      this._transitionTarget = null;
      this._transitionStep = 0;
      this._transitionTotalSteps = 5;

      this.reset(this.scenarioName, this.manualValues);
    }

    _getTargetProfileForScenario(scen, manualValues) {
      if (scen === 'STABLE') {
        return {
          hr: randomBetween(72, 77),
          rr: randomBetween(15, 17),
          sbp: randomBetween(117, 123),
          temp: randomBetween(36.7, 36.9)
        };
      }
      if (scen === 'MODERATE') {
        return {
          hr: randomBetween(97, 103),
          rr: randomBetween(21.6, 23.0),
          sbp: randomBetween(107, 114),
          temp: randomBetween(37.7, 38.4)
        };
      }
      if (scen === 'CRITICAL') {
        return {
          hr: randomBetween(141, 149),
          rr: randomBetween(30, 35),
          sbp: randomBetween(56, 64),
          temp: randomBetween(39.5, 40.0)
        };
      }
      if (scen === 'RECOVERY') {
        return {
          hr: randomBetween(93, 99),
          rr: randomBetween(20.5, 22.0),
          sbp: randomBetween(107, 113),
          temp: randomBetween(37.4, 37.8)
        };
      }
      if (scen === 'MANUAL' && manualValues) {
        return {
          hr: parseFloat(manualValues.heart_rate) || 75.0,
          rr: parseFloat(manualValues.respiratory_rate) || 16.0,
          sbp: parseFloat(manualValues.systolic_bp) || 120.0,
          temp: parseFloat(manualValues.temperature) || 36.8
        };
      }
      return { hr: 75.0, rr: 16.0, sbp: 120.0, temp: 36.8 };
    }

    syncVitals(vitals) {
      if (!vitals) return;
      if (vitals.heart_rate !== undefined && !isNaN(parseFloat(vitals.heart_rate))) {
        this.hr = parseFloat(vitals.heart_rate);
      }
      if (vitals.respiratory_rate !== undefined && !isNaN(parseFloat(vitals.respiratory_rate))) {
        this.rr = parseFloat(vitals.respiratory_rate);
      }
      if (vitals.systolic_bp !== undefined && !isNaN(parseFloat(vitals.systolic_bp))) {
        this.sbp = parseFloat(vitals.systolic_bp);
      }
      if (vitals.temperature !== undefined && !isNaN(parseFloat(vitals.temperature))) {
        this.temp = parseFloat(vitals.temperature);
      }
    }

    getTransitionProgress() {
      return {
        active: !!this._transitionActive,
        step: this._transitionStep,
        totalSteps: this._transitionTotalSteps,
        fromScenario: this._transitionFromScenario,
        toScenario: this.scenarioName
      };
    }

    _applyBaselineForScenario(scen, manualValues) {
      if (scen === 'STABLE') {
        this.hr = randomBetween(70, 78);
        this.rr = randomBetween(14, 18);
        this.sbp = randomBetween(115, 125);
        this.temp = randomBetween(36.6, 37.0);
      } else if (scen === 'MODERATE') {
        // Moderate clinical deviation (authoritative EWS 3-4: HR +1, RR +2, SBP 0, Temp 0 or +1)
        this.hr = randomBetween(95, 105);
        this.rr = randomBetween(21.2, 23.4);
        this.sbp = randomBetween(106, 116);
        this.temp = randomBetween(37.4, 38.5);
      } else if (scen === 'CRITICAL') {
        // Severe physiological distress (authoritative EWS >= 7)
        this.hr = randomBetween(138, 152);
        this.rr = randomBetween(28, 36);
        this.sbp = randomBetween(54, 66);
        this.temp = randomBetween(39.4, 40.2);
      } else if (scen === 'RECOVERY') {
        // Mild/moderate stabilizing state transitioning monotonically toward normal
        this.hr = randomBetween(94, 102);
        this.rr = randomBetween(21.2, 22.8);
        this.sbp = randomBetween(106, 114);
        this.temp = randomBetween(37.4, 37.9);
      } else if (scen === 'MANUAL' && manualValues) {
        this.hr = parseFloat(manualValues.heart_rate) || 75.0;
        this.rr = parseFloat(manualValues.respiratory_rate) || 16.0;
        this.sbp = parseFloat(manualValues.systolic_bp) || 120.0;
        this.temp = parseFloat(manualValues.temperature) || 36.8;
      }
    }

    reset(scenarioName, manualValues) {
      let scen = (scenarioName || 'STABLE').toUpperCase();
      if (scen === 'GRADUAL_DETERIORATION' || scen === 'DETERIORATION') {
        scen = 'MODERATE';
      }
      this.scenarioName = scen;
      this.manualValues = scen === 'MANUAL' ? (manualValues || this.manualValues || null) : null;
      this.tick = 0;
      this._transitionActive = false;
      this._transitionFromScenario = scen;
      this._transitionStart = null;
      this._transitionTarget = null;
      this._transitionStep = 0;
      this._applyBaselineForScenario(this.scenarioName, this.manualValues);
    }

    setScenario(scenarioName, immediate, manualValues) {
      const prevScenario = this.scenarioName;
      let scen = (scenarioName || 'STABLE').toUpperCase();
      if (scen === 'GRADUAL_DETERIORATION' || scen === 'DETERIORATION') {
        scen = 'MODERATE';
      }
      this.scenarioName = scen;
      this.manualValues = scen === 'MANUAL' ? (manualValues || this.manualValues || null) : null;
      this.tick = 0;

      if (immediate === false) {
        // Gradual progression from current vitals toward target scenario profile
        this._transitionFromScenario = prevScenario;
        this._transitionStart = {
          hr: this.hr,
          rr: this.rr,
          sbp: this.sbp,
          temp: this.temp
        };
        this._transitionTarget = this._getTargetProfileForScenario(scen, this.manualValues);
        this._transitionStep = 0;
        this._transitionTotalSteps = 5;
        this._transitionActive = true;
      } else {
        // Immediate baseline alignment (used on initial load / explicit From-state alignment)
        this._transitionActive = false;
        this._transitionFromScenario = scen;
        this._transitionStart = null;
        this._transitionTarget = null;
        this._transitionStep = 0;
        this._applyBaselineForScenario(scen, this.manualValues);
      }
    }

    setManualValues(values) {
      this.manualValues = values;
      this.scenarioName = 'MANUAL';
      this._transitionActive = false;
      if (values) {
        if (values.heart_rate !== undefined) this.hr = parseFloat(values.heart_rate);
        if (values.respiratory_rate !== undefined) this.rr = parseFloat(values.respiratory_rate);
        if (values.systolic_bp !== undefined) this.sbp = parseFloat(values.systolic_bp);
        if (values.temperature !== undefined) this.temp = parseFloat(values.temperature);
      }
    }

    next() {
      this.tick++;

      if (this._transitionActive && this._transitionStart && this._transitionTarget) {
        this._transitionStep++;
        const progress = Math.min(1.0, this._transitionStep / this._transitionTotalSteps);
        const isFinal = this._transitionStep >= this._transitionTotalSteps;

        const jHr = isFinal ? 0 : (Math.random() * 2 - 1) * 0.4;
        const jRr = isFinal ? 0 : (Math.random() * 2 - 1) * 0.15;
        const jSbp = isFinal ? 0 : (Math.random() * 2 - 1) * 0.6;
        const jTemp = isFinal ? 0 : (Math.random() * 2 - 1) * 0.03;

        this.hr = clamp(this._transitionStart.hr + (this._transitionTarget.hr - this._transitionStart.hr) * progress + jHr, 35, 200);
        this.rr = clamp(this._transitionStart.rr + (this._transitionTarget.rr - this._transitionStart.rr) * progress + jRr, 6, 55);
        this.sbp = clamp(this._transitionStart.sbp + (this._transitionTarget.sbp - this._transitionStart.sbp) * progress + jSbp, 40, 220);
        this.temp = clamp(this._transitionStart.temp + (this._transitionTarget.temp - this._transitionStart.temp) * progress + jTemp, 34.0, 42.0);

        if (isFinal) {
          this._transitionActive = false;
        }
        return this._snapshot();
      }

      switch (this.scenarioName) {
        case 'MANUAL':
          return this._manualNext();
        case 'STABLE':
          return this._stableNext();
        case 'MODERATE':
        case 'GRADUAL_DETERIORATION':
          return this._moderateNext();
        case 'CRITICAL':
          return this._criticalNext();
        case 'RECOVERY':
          return this._recoveryNext();
        default:
          return this._stableNext();
      }
    }

    _snapshot() {
      return {
        heart_rate: Math.round(this.hr * 10) / 10,
        respiratory_rate: Math.round(this.rr * 10) / 10,
        systolic_bp: Math.round(this.sbp * 10) / 10,
        temperature: Math.round(this.temp * 10) / 10,
        scenario: this.scenarioName,
        tick: this.tick,
        transition_active: !!this._transitionActive,
        transition_step: this._transitionStep,
        transition_total_steps: this._transitionTotalSteps
      };
    }

    _manualNext() {
      if (this.manualValues) {
        this.hr = parseFloat(this.manualValues.heart_rate) || this.hr;
        this.rr = parseFloat(this.manualValues.respiratory_rate) || this.rr;
        this.sbp = parseFloat(this.manualValues.systolic_bp) || this.sbp;
        this.temp = parseFloat(this.manualValues.temperature) || this.temp;
      }
      return this._snapshot();
    }

    _stableNext() {
      // Gentle random walk around healthy baseline (authoritative EWS 0)
      this.hr = clamp(drift(this.hr, 75, 1.0, 0.6), 60, 88);
      this.rr = clamp(drift(this.rr, 16, 0.5, 0.3), 12, 20);
      this.sbp = clamp(drift(this.sbp, 120, 1.5, 1.0), 104, 136);
      this.temp = clamp(drift(this.temp, 36.8, 0.05, 0.02), 36.3, 37.4);
      return this._snapshot();
    }

    _moderateNext() {
      // Moderate clinical deviation staying reliably in Moderate Risk range (EWS 3-4)
      this.hr = clamp(drift(this.hr, 100, 1.2, 0.7), 92, 108);
      this.rr = clamp(drift(this.rr, 22.4, 0.5, 0.3), 21.1, 23.9);
      this.sbp = clamp(drift(this.sbp, 110, 1.2, 0.8), 102, 120);
      this.temp = clamp(drift(this.temp, 38.2, 0.05, 0.02), 37.3, 38.6);
      return this._snapshot();
    }

    _deteriorationNext() {
      return this._moderateNext();
    }

    _criticalNext() {
      const t = this.tick;
      if (t <= 4) {
        // Immediate high-acuity distress without regressing into normal/moderate ranges
        this.hr = clamp(drift(this.hr, 144, 3.0, 1.8), 132, 160);
        this.rr = clamp(drift(this.rr, 32, 1.5, 0.8), 26, 38);
        this.sbp = clamp(drift(this.sbp, 62, 2.5, 1.5), 48, 69);
        this.temp = clamp(drift(this.temp, 39.7, 0.15, 0.05), 39.2, 40.4);
      } else {
        // Sustained critical with realistic ICU fluctuation (EWS >= 9)
        this.hr = clamp(drift(this.hr, 148, 3.0, 2.2), 132, 172);
        this.rr = clamp(drift(this.rr, 36, 1.4, 1.0), 28, 44);
        this.sbp = clamp(drift(this.sbp, 58, 2.5, 2.0), 44, 68);
        this.temp = clamp(drift(this.temp, 40.0, 0.1, 0.06), 39.2, 41.0);
      }
      return this._snapshot();
    }

    _recoveryNext() {
      const t = this.tick;
      if (t <= 6) {
        // Initial mild-moderate convalescent stabilization (EWS ~2-4)
        this.hr = clamp(drift(this.hr, 94, 1.8, 0.7), 86, 106);
        this.rr = clamp(drift(this.rr, 20.0, 0.6, 0.3), 18, 23.5);
        this.sbp = clamp(drift(this.sbp, 110, 1.4, 0.8), 102, 122);
        this.temp = clamp(drift(this.temp, 37.5, 0.08, 0.03), 37.0, 38.0);
      } else if (t <= 14) {
        // Intermediate improvement toward baseline (EWS 0-2)
        this.hr = clamp(drift(this.hr, 82, 1.5, 0.6), 72, 92);
        this.rr = clamp(drift(this.rr, 17.5, 0.5, 0.3), 14, 20);
        this.sbp = clamp(drift(this.sbp, 116, 1.2, 0.8), 105, 128);
        this.temp = clamp(drift(this.temp, 37.0, 0.06, 0.02), 36.6, 37.5);
      } else {
        // Near-normal recovery stabilization (EWS 0)
        this.hr = clamp(drift(this.hr, 75, 1.0, 0.5), 64, 88);
        this.rr = clamp(drift(this.rr, 16, 0.4, 0.3), 12, 19);
        this.sbp = clamp(drift(this.sbp, 118, 1.0, 0.7), 106, 132);
        this.temp = clamp(drift(this.temp, 36.8, 0.04, 0.02), 36.4, 37.3);
      }
      return this._snapshot();
    }
  }

  // Factory/Manager
  return {
    SCENARIO_LIST: ['STABLE', 'MODERATE', 'CRITICAL', 'RECOVERY', 'MANUAL'],
    createPatientState: function (scenarioName, manualValues) {
      return new PatientScenarioState(scenarioName, manualValues);
    }
  };
});
