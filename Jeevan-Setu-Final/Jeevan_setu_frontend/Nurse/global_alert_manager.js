/**
 * Jeevan Setu — Global Alert & Transfer Monitoring System
 * 
 * Provides universal, role-aware, real-time emergency critical alert popups
 * and prolonged ready-to-transfer approval notifications across all Doctor
 * and Nurse pages without requiring navigation back to the dashboard.
 * 
 * Role Access Rules:
 * - Nurse: Review, View, Acknowledge/Dismiss ONLY. Never render or attach 'Approve Transfer' controls.
 * - Doctor/Admin: Review, View, Acknowledge/Dismiss, and Approve Transfer.
 * 
 * Includes fully self-contained, isolated CSS styling to ensure flawless rendering
 * on any page regardless of whether Tailwind CDN or other stylesheets are present.
 */

(function () {
    'use strict';

    // Centralized 5-second refresh configuration
    const POLL_INTERVAL_MS = (typeof window !== 'undefined' && window.AUTO_REFRESH_INTERVAL) ? window.AUTO_REFRESH_INTERVAL : 5000; // 5 seconds
    const DISMISSED_SESSION_KEY = 'jeevan_setu_dismissed_alerts';
    let isPollingActive = false;
    let pollTimer = null;
    let activeModals = new Map(); // alert_id -> DOM element
    let isFetchingFeed = false;
    const handledTransferEvents = new Set();
    const inFlightTransferKeys = new Set();

    function getTransferAlertKey(t) {
        if (!t) return '';
        if (t.event_key) return `trans_${t.event_key}`;
        if (t.transfer_id) return `trans_transfer_${t.transfer_id}`;
        return `trans_rec_${t.recommendation_id}_${t.patient_id}`;
    }

    // Self-contained CSS injection matching exact Jeevan Setu UI
    function injectGlobalAlertStyles() {
        if (document.getElementById('js-global-alert-styles')) return;

        const style = document.createElement('style');
        style.id = 'js-global-alert-styles';
        style.textContent = `
            #jeevan-setu-global-overlay-root {
                position: fixed;
                top: 20px;
                right: 20px;
                z-index: 9999999;
                display: flex;
                flex-direction: column;
                gap: 16px;
                max-width: 480px;
                width: calc(100vw - 40px);
                pointer-events: none;
                font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            }

            .js-alert-card {
                pointer-events: auto;
                background: #18181b;
                color: #f4f4f5;
                border-radius: 16px;
                box-shadow: 0 20px 40px -5px rgba(0, 0, 0, 0.7), 0 0 0 1px rgba(255, 255, 255, 0.08);
                overflow: hidden;
                transition: all 0.3s cubic-bezier(0.16, 1, 0.3, 1);
                animation: jsAlertSlideIn 0.35s cubic-bezier(0.16, 1, 0.3, 1) forwards;
                box-sizing: border-box;
            }

            @keyframes jsAlertSlideIn {
                from {
                    opacity: 0;
                    transform: translateY(-20px) scale(0.96);
                }
                to {
                    opacity: 1;
                    transform: translateY(0) scale(1);
                }
            }

            @keyframes jsSpin {
                from { transform: rotate(0deg); }
                to { transform: rotate(360deg); }
            }

            .js-alert-card-critical {
                border: 2px solid #ef4444;
                box-shadow: 0 20px 40px -8px rgba(239, 68, 68, 0.5), 0 0 0 1px rgba(239, 68, 68, 0.3);
            }

            .js-alert-card-transfer {
                border: 2px solid #b45309;
                box-shadow: 0 20px 40px -8px rgba(245, 158, 11, 0.4), 0 0 0 1px rgba(245, 158, 11, 0.25);
            }

            .js-alert-header {
                padding: 14px 18px;
                display: flex;
                align-items: center;
                justify-content: space-between;
                color: #ffffff;
            }

            .js-alert-header-critical {
                background: linear-gradient(135deg, #dc2626 0%, #b91c1c 100%);
            }

            .js-alert-header-transfer {
                background: linear-gradient(135deg, #b45309 0%, #92400e 100%);
            }

            .js-alert-header-left {
                display: flex;
                align-items: center;
                gap: 12px;
            }

            .js-alert-icon-box {
                width: 36px;
                height: 36px;
                border-radius: 10px;
                background: rgba(255, 255, 255, 0.2);
                display: flex;
                align-items: center;
                justify-content: center;
                font-size: 20px;
            }

            .js-alert-title-main {
                font-weight: 700;
                font-size: 14px;
                letter-spacing: 0.03em;
                margin: 0;
                line-height: 1.2;
                display: flex;
                align-items: center;
                gap: 8px;
                color: #ffffff;
                text-transform: uppercase;
            }

            .js-alert-subtitle {
                font-size: 12px;
                color: rgba(255, 255, 255, 0.9);
                margin: 3px 0 0 0;
                font-weight: 500;
            }

            .js-alert-btn-close {
                background: transparent;
                border: none;
                color: rgba(255, 255, 255, 0.8);
                cursor: pointer;
                padding: 4px;
                border-radius: 6px;
                display: flex;
                align-items: center;
                justify-content: center;
                font-size: 18px;
                line-height: 1;
                transition: all 0.2s;
            }
            .js-alert-btn-close:hover {
                background: rgba(255, 255, 255, 0.2);
                color: #ffffff;
            }

            .js-alert-body {
                padding: 16px 18px;
                display: flex;
                flex-direction: column;
                gap: 12px;
                background: #18181b;
            }

            .js-alert-patient-box {
                display: flex;
                align-items: center;
                justify-content: space-between;
                padding: 12px 14px;
                border-radius: 12px;
                background: #2a1b1b;
                border: 1px solid #4a2323;
            }

            .js-alert-patient-box-transfer {
                background: #221808;
                border: 1px solid #452b0d;
            }

            .js-alert-patient-name {
                font-weight: 700;
                font-size: 16px;
                color: #ffffff;
                margin: 0 0 3px 0;
            }

            .js-alert-patient-sub {
                font-size: 12px;
                color: #a1a1aa;
                margin: 0;
                font-family: inherit;
            }

            .js-alert-score-badge {
                display: inline-flex;
                flex-direction: column;
                align-items: center;
                justify-content: center;
                background: #ef4444;
                color: #ffffff;
                font-weight: 800;
                font-size: 16px;
                padding: 4px 12px;
                border-radius: 8px;
                min-width: 45px;
            }

            .js-alert-score-label {
                font-size: 9px;
                text-transform: uppercase;
                letter-spacing: 0.05em;
                margin-top: 1px;
            }

            .js-alert-notice-box {
                padding: 12px 14px;
                border-radius: 10px;
                background: #27272a;
                border: 1px solid #3f3f46;
                font-size: 13px;
                color: #e4e4e7;
                line-height: 1.45;
            }

            .js-alert-actions {
                display: flex;
                align-items: center;
                justify-content: flex-end;
                gap: 8px;
                padding-top: 4px;
            }

            .js-btn {
                padding: 8px 16px;
                border-radius: 10px;
                font-size: 12px;
                font-weight: 600;
                cursor: pointer;
                display: inline-flex;
                align-items: center;
                gap: 6px;
                text-decoration: none;
                transition: all 0.2s;
                border: none;
                box-sizing: border-box;
            }

            .js-btn-outline {
                background: transparent;
                border: 1px solid #3f3f46;
                color: #e4e4e7;
            }
            .js-btn-outline:hover {
                background: #27272a;
                border-color: #71717a;
                color: #ffffff;
            }

            .js-btn-critical {
                background: #dc2626;
                color: #ffffff;
                box-shadow: 0 4px 10px rgba(220, 38, 38, 0.4);
            }
            .js-btn-critical:hover {
                background: #b91c1c;
            }

            .js-btn-approve {
                background: #059669;
                color: #ffffff;
                border: 1px solid #10b981;
                box-shadow: 0 4px 12px rgba(5, 150, 105, 0.35);
            }
            .js-btn-approve:hover {
                background: #047857;
            }
            .js-alert-card-approved {
                border-left: 4px solid #10b981;
            }
            .js-alert-header-approved {
                background: linear-gradient(135deg, #065f46 0%, #047857 100%);
                padding: 14px 18px;
                display: flex;
                align-items: center;
                justify-content: space-between;
                border-bottom: 1px solid #059669;
            }
            .js-alert-patient-box-approved {
                background: #064e3b22;
                border: 1px solid #05966944;
            }
            @media (max-width: 640px) {
                #jeevan-setu-global-overlay-root {
                    top: 10px;
                    right: 10px;
                    left: 10px;
                    width: calc(100vw - 20px);
                    max-width: calc(100vw - 20px);
                    max-height: calc(100dvh - 20px);
                    overflow-y: auto;
                    gap: 10px;
                }
                .js-alert-header {
                    padding: 10px 12px;
                }
                .js-alert-body {
                    padding: 12px;
                    gap: 10px;
                }
                .js-alert-patient-box {
                    padding: 10px 12px;
                    flex-wrap: wrap;
                    gap: 8px;
                }
                .js-alert-actions {
                    flex-wrap: wrap;
                    justify-content: stretch;
                }
                .js-alert-actions .js-btn {
                    flex: 1 1 auto;
                    justify-content: center;
                    padding: 8px 10px;
                }
            }

        
        `;
        document.head.appendChild(style);
    }


    // Render Doctor Approved Transfer Modal Popup for Nurses & Staff
    function renderApprovedTransferPopup(item, itemKey, isDoctor, isNurse) {
        injectGlobalAlertStyles();
        const root = getOverlayContainer();

        const modal = document.createElement('div');
        modal.id = `modal-${itemKey}`;
        modal.className = 'js-alert-card js-alert-card-approved';

        const patientName = item.patient_name || 'Patient';
        const uhid = item.patient_code || `P${item.patient_id}`;
        const ward = item.ward_type || 'HDU';
        const bed = item.bed_number || 'Assigned';
        const patientId = item.patient_id;
        const notifId = item.notification_id;

        const pathLower = (window.location.pathname || '').toLowerCase();
        const isNursePortal = pathLower.includes('/nurse') || pathLower.includes('nurse_');
        const isDoctorPortal = pathLower.includes('/doctor') || pathLower.includes('doctor_');

        let targetPatientUrl = '#';
        if (isNursePortal) {
            targetPatientUrl = `../nurse_patient_monitoring/nurse_patient_monitoring.html?patient_id=${patientId}`;
        } else if (isDoctorPortal) {
            targetPatientUrl = `../Doctor_my_patients/Doctor_my_patients.html?patient_id=${patientId}`;
        } else {
            targetPatientUrl = isNurse ? `/Nurse/nurse_patient_monitoring/nurse_patient_monitoring.html?patient_id=${patientId}` : `/Doctor/Doctor_my_patients/Doctor_my_patients.html?patient_id=${patientId}`;
        }

        modal.innerHTML = `
            <div class="js-alert-header js-alert-header-approved">
                <div class="js-alert-header-left">
                    <div class="js-alert-icon-box">✅</div>
                    <div>
                        <h3 class="js-alert-title-main">TRANSFER APPROVED</h3>
                        <p class="js-alert-subtitle">ICU → HDU • Ready for Step-Down Transfer</p>
                    </div>
                </div>
                <button type="button" class="js-alert-btn-close btn-dismiss-approved" title="Dismiss">✕</button>
            </div>

            <div class="js-alert-body">
                <div class="js-alert-patient-box js-alert-patient-box-approved">
                    <div>
                        <h4 class="js-alert-patient-name">${patientName}</h4>
                        <p class="js-alert-patient-sub">UHID: ${uhid} • Destination: <strong>${ward}</strong> (Bed: <strong>${bed}</strong>)</p>
                    </div>
                    <div style="text-align: right;">
                        <span style="display: inline-block; padding: 4px 10px; background: #059669; color: #fff; border-radius: 6px; font-weight: 700; font-size: 11px; text-transform: uppercase;">
                            APPROVED
                        </span>
                    </div>
                </div>

                <div class="js-alert-notice-box" style="border-color: #05966944; background: #064e3b18;">
                    <strong>Transfer Notice:</strong> ${item.message || 'Doctor approval completed. Patient is approved for transfer to HDU.'}
                </div>

                <div class="js-alert-actions">
                    <button type="button" class="js-btn js-btn-outline btn-dismiss-approved">Dismiss</button>
                    <a href="${targetPatientUrl}" class="js-btn js-btn-approve">
                        👁️ Review Patient
                    </a>
                </div>
            </div>
        `;

        root.appendChild(modal);
        activeModals.set(itemKey, modal);
        playAlertChime(false);

        const dismissAction = async (e) => {
            if (e && e.preventDefault && e.target && e.target.tagName !== 'A') {
                e.preventDefault();
            }

            // 1. Optimistic dismissal & session tracking
            markAlertDismissedInSession(itemKey);
            removeModalWithAnimation(itemKey);

            // 2. Persist dismissal in database
            if (notifId) {
                try {
                    const headers = getAuthHeaders();
                    await fetch(`/api/v1/notifications/${notifId}/dismiss`, {
                        method: 'POST',
                        headers: headers
                    }).catch(() => {
                        return fetch(`/api/v1/notifications/${notifId}/read`, {
                            method: 'POST',
                            headers: headers
                        });
                    }).catch(() => {
                        return fetch(`/notifications/${notifId}/read`, {
                            method: 'POST',
                            headers: headers
                        });
                    });
                } catch (err) {
                    console.warn('[ALERT MANAGER] Failed to persist notification dismissal:', err);
                }
            }

            // 3. Re-poll after persistence
            setTimeout(fetchGlobalAlertFeed, 300);
        };

        modal.querySelectorAll('.btn-dismiss-approved').forEach(btn => {
            btn.addEventListener('click', dismissAction);
        });

        const reviewBtn = modal.querySelector('.js-btn-approve');
        if (reviewBtn) {
            reviewBtn.addEventListener('click', () => {
                markAlertDismissedInSession(itemKey);
                if (notifId) {
                    try {
                        const headers = getAuthHeaders();
                        fetch(`/api/v1/notifications/${notifId}/dismiss`, {
                            method: 'POST',
                            headers: headers,
                            keepalive: true
                        }).catch(() => { });
                    } catch (e) { }
                }
            });
        }
    }

    // Helpers for session dismissed tracking
    function getDismissedAlertIds() {
        try {
            const raw = sessionStorage.getItem(DISMISSED_SESSION_KEY);
            return raw ? JSON.parse(raw) : [];
        } catch (e) {
            return [];
        }
    }

    function markAlertDismissedInSession(alertId) {
        try {
            const list = getDismissedAlertIds();
            if (!list.includes(alertId)) {
                list.push(alertId);
                sessionStorage.setItem(DISMISSED_SESSION_KEY, JSON.stringify(list));
            }
        } catch (e) { }
    }

    // Audio Chime
    function playAlertChime(isCritical = true) {
        try {
            const AudioContext = window.AudioContext || window.webkitAudioContext;
            if (!AudioContext) return;
            const ctx = new AudioContext();
            const now = ctx.currentTime;
            const osc = ctx.createOscillator();
            const gain = ctx.createGain();

            osc.type = isCritical ? 'sawtooth' : 'sine';

            if (isCritical) {
                osc.frequency.setValueAtTime(880, now);
                osc.frequency.setValueAtTime(660, now + 0.15);
                osc.frequency.setValueAtTime(880, now + 0.3);
                gain.gain.setValueAtTime(0.1, now);
                gain.gain.exponentialRampToValueAtTime(0.001, now + 0.55);
            } else {
                osc.frequency.setValueAtTime(523.25, now);
                osc.frequency.setValueAtTime(659.25, now + 0.15);
                gain.gain.setValueAtTime(0.06, now);
                gain.gain.exponentialRampToValueAtTime(0.001, now + 0.4);
            }

            osc.connect(gain);
            gain.connect(ctx.destination);
            osc.start(now);
            osc.stop(now + 0.6);
        } catch (e) { }
    }

    function getOverlayContainer() {
        let container = document.getElementById('jeevan-setu-global-overlay-root');
        if (!container) {
            container = document.createElement('div');
            container.id = 'jeevan-setu-global-overlay-root';
            document.body.appendChild(container);
        }
        return container;
    }

    function resolvePortalRoleFromPath() {
        const path = (window.location.pathname || '').toLowerCase();
        if (path.includes('/nurse')) return 'nurse';
        if (path.includes('/doctor')) return 'doctor';
        if (path.includes('/admin')) return 'admin';
        if (path.includes('/attendant')) return 'attendant';
        return '';
    }

    function getPortalScopedToken() {
        const expectedRole = resolvePortalRoleFromPath();
        if (window.JeevanSetuPortalHeader && expectedRole && typeof window.JeevanSetuPortalHeader.getPortalToken === 'function') {
            return window.JeevanSetuPortalHeader.getPortalToken(expectedRole);
        }
        const isValid = (tok) => {
            if (!tok || typeof tok !== 'string' || tok.split('.').length !== 3) return false;
            try {
                const payload = JSON.parse(atob(tok.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')));
                if (payload.exp && Date.now() >= payload.exp * 1000) return false;
                if (expectedRole && String(payload.role || '').toLowerCase() !== expectedRole) return false;
                return true;
            } catch (e) { return false; }
        };
        const keys = expectedRole
            ? [`jeevan_setu_${expectedRole}_token`, 'jeevan_setu_token', 'token']
            : ['jeevan_setu_token', 'token'];
        for (const store of [localStorage, sessionStorage]) {
            for (const key of keys) {
                const candidate = store.getItem(key);
                if (isValid(candidate)) return candidate;
            }
        }
        return '';
    }

    function getAuthHeaders() {
        const token = getPortalScopedToken();
        const headers = { 'Accept': 'application/json' };
        if (token) {
            headers['Authorization'] = `Bearer ${token}`;
        }
        return headers;
    }

    async function ensureUserAuth(force = false) {
        // Never auto-login hardcoded demo or System Administrator accounts in background polling.
        return getPortalScopedToken() || null;
    }

    // Poll the backend global feed
    async function fetchGlobalAlertFeed() {
        if (isFetchingFeed) return;
        isFetchingFeed = true;
        try {
            const response = await fetch('/api/v1/alerts/global-feed', {
                method: 'GET',
                headers: getAuthHeaders(),
                cache: 'no-store'
            });

            if (response.status === 401 || response.status === 403) return;
            if (!response.ok) return;

            const data = await response.json();
            if (!data.success) return;

            const dismissed = getDismissedAlertIds();

            // 1. Determine Portal Context
            const pathLower = (window.location.pathname || '').toLowerCase();
            const isNursePortal = pathLower.includes('/nurse') || pathLower.includes('nurse_');
            const isDoctorPortal = pathLower.includes('/doctor') || pathLower.includes('doctor_');
            const isAdminPortal = pathLower.includes('/admin') || pathLower.includes('admin_');

            // 2. Extract Authenticated User Role from Token, LocalStorage, and API Feed
            let storedRole = '';
            try {
                const userObj = JSON.parse(localStorage.getItem('jeevan_setu_user') || sessionStorage.getItem('jeevan_setu_user') || '{}');
                storedRole = (userObj.role || '').toLowerCase();
            } catch (e) { }

            let jwtRole = '';
            try {
                const token = localStorage.getItem('jeevan_setu_token');
                if (token && token.includes('.')) {
                    const payload = JSON.parse(atob(token.split('.')[1]));
                    jwtRole = (payload.role || '').toLowerCase();
                }
            } catch (e) { }

            const apiRole = (data.role || '').toLowerCase();
            const canApproveTransfersApi = data.can_approve_transfers === true;

            // 3. Strict Role-Aware Flag Assignment
            // - Within Nurse Portal: Always strictly Nurse (Review/Dismiss only, NO Approve button).
            // - Within Doctor/Admin Portal or for authorized Doctor: Doctor (Approve button enabled).
            let isNurse = false;
            let isDoctor = false;

            if (isNursePortal) {
                isNurse = true;
                isDoctor = false;
            } else if (isDoctorPortal || isAdminPortal) {
                isDoctor = true;
                isNurse = false;
            } else {
                if (apiRole === 'nurse' || jwtRole === 'nurse' || storedRole === 'nurse') {
                    isNurse = true;
                    isDoctor = false;
                } else if (canApproveTransfersApi || apiRole === 'doctor' || apiRole === 'admin' || jwtRole === 'doctor' || jwtRole === 'admin' || storedRole === 'doctor' || storedRole === 'admin') {
                    isDoctor = true;
                    isNurse = false;
                }
            }

            // 4. Process CRITICAL Emergency Alerts (Top 1 active modal & remove stale server-resolved popups)
            const rawEmergencies = Array.isArray(data.emergency_alerts) ? data.emergency_alerts : [];
            const pendingCrit = rawEmergencies.filter(a => !dismissed.includes(`crit_${a.alert_id}`));
            const pendingCritSet = new Set(pendingCrit.map(a => `crit_${a.alert_id}`));
            for (let [k, modalEl] of activeModals.entries()) {
                if (k.startsWith('crit_') && !pendingCritSet.has(k)) {
                    removeModalWithAnimation(k);
                }
            }
            if (pendingCrit.length > 0) {
                const topAlert = pendingCrit[0];
                const alertKey = `crit_${topAlert.alert_id}`;
                if (!activeModals.has(alertKey)) {
                    for (let [k, modalEl] of activeModals.entries()) {
                        if (k.startsWith('crit_')) {
                            removeModalWithAnimation(k);
                        }
                    }
                    renderCriticalEmergencyPopup(topAlert, alertKey, isDoctor, isNurse, pendingCrit.length - 1);
                }
            }

            // 4b. Process Approved Transfer Notifications (Nurse portal only - remove stale server-resolved popups)
            const rawApproved = (isNurse && Array.isArray(data.approved_transfers)) ? data.approved_transfers : [];
            const pendingApproved = rawApproved.filter(a => !dismissed.includes(`apprv_${a.notification_id}`));
            const pendingApprovedSet = new Set(pendingApproved.map(a => `apprv_${a.notification_id}`));
            for (let [k, modalEl] of activeModals.entries()) {
                if (k.startsWith('apprv_') && !pendingApprovedSet.has(k)) {
                    removeModalWithAnimation(k);
                }
            }
            if (isNurse && pendingApproved.length > 0) {
                const topApprv = pendingApproved[0];
                const apprvKey = `apprv_${topApprv.notification_id}`;
                if (!activeModals.has(apprvKey)) {
                    for (let [k, modalEl] of activeModals.entries()) {
                        if (k.startsWith('apprv_')) {
                            removeModalWithAnimation(k);
                        }
                    }
                    renderApprovedTransferPopup(topApprv, apprvKey, isDoctor, isNurse);
                }
            }

            // 5. Process Prolonged Ready-to-Transfer Alerts (Top 1 active modal)
            const rawTransfers = Array.isArray(data.transfer_alerts) ? data.transfer_alerts : [];
            const pendingTrans = rawTransfers.filter(t => {
                const k = getTransferAlertKey(t);
                const legacyKey = `trans_${t.recommendation_id}_${t.patient_id}`;
                return !dismissed.includes(k)
                    && !dismissed.includes(legacyKey)
                    && !handledTransferEvents.has(k)
                    && !handledTransferEvents.has(`pat_${t.patient_id}_${t.to_ward || 'HDU'}`);
            });

            // Remove any stale Ready-to-Transfer modal that is no longer pending in backend feed
            const pendingKeySet = new Set(pendingTrans.map(t => getTransferAlertKey(t)));
            for (let [k, modalEl] of activeModals.entries()) {
                if (k.startsWith('trans_') && !inFlightTransferKeys.has(k) && !pendingKeySet.has(k)) {
                    removeModalWithAnimation(k);
                }
            }

            if (pendingTrans.length > 0) {
                const topTrans = pendingTrans[0];
                const transKey = getTransferAlertKey(topTrans);
                if (!activeModals.has(transKey) && !inFlightTransferKeys.has(transKey)) {
                    for (let [k, modalEl] of activeModals.entries()) {
                        if (k.startsWith('trans_') && !inFlightTransferKeys.has(k)) {
                            removeModalWithAnimation(k);
                        }
                    }
                    renderTransferAlertPopup(topTrans, transKey, isDoctor, isNurse, pendingTrans.length - 1);
                }
            }

            // Update badge counters
            updatePageNotificationBadges(data.unread_count);

        } catch (err) { } finally {
            isFetchingFeed = false;
        }
    }

    // Render CRITICAL Emergency Modal Popup
    function renderCriticalEmergencyPopup(alert, alertKey, isDoctor, isNurse, remainingCount = 0) {
        injectGlobalAlertStyles();
        const root = getOverlayContainer();

        const modal = document.createElement('div');
        modal.id = `modal-${alertKey}`;
        modal.className = 'js-alert-card js-alert-card-critical';

        const patientName = alert.patient_name || 'Patient';
        const uhid = alert.patient_code || `P${alert.patient_id}`;
        const ward = alert.ward_type || 'ICU';
        const bed = alert.bed_number || '--';
        let rawScore = alert.ews_score ?? alert.total_ews_score ?? alert.score ?? alert.latest_ews_score ?? alert.total_score;
        if ((rawScore === undefined || rawScore === null) && (alert.parameter === 'ews_total' || !alert.parameter)) {
            rawScore = alert.value;
        }
        const score = (rawScore !== undefined && rawScore !== null && rawScore !== '') ? Math.round(Number(rawScore)) : '--';
        const param = alert.parameter ? alert.parameter.toUpperCase() : 'VITAL SIGN';
        const patientId = alert.patient_id;

        const pathLower = (window.location.pathname || '').toLowerCase();
        const isNursePortal = pathLower.includes('/nurse') || pathLower.includes('nurse_');
        const isDoctorPortal = pathLower.includes('/doctor') || pathLower.includes('doctor_');

        let targetPatientUrl = '#';
        if (isDoctorPortal) {
            targetPatientUrl = `../Doctor_my_patients/Doctor_my_patients.html?patient_id=${patientId}`;
        } else if (isNursePortal) {
            targetPatientUrl = `../nurse_patient_monitoring/nurse_patient_monitoring.html?patient_id=${patientId}`;
        } else {
            targetPatientUrl = isDoctor ? `/Doctor/Doctor_my_patients/Doctor_my_patients.html?patient_id=${patientId}` : `/Nurse/nurse_patient_monitoring/nurse_patient_monitoring.html?patient_id=${patientId}`;
        }

        modal.innerHTML = `
            <div class="js-alert-header js-alert-header-critical">
                <div class="js-alert-header-left">
                    <div class="js-alert-icon-box">🚨</div>
                    <div>
                        <h3 class="js-alert-title-main">CRITICAL EMERGENCY ALERT</h3>
                        <p class="js-alert-subtitle">${ward} (Bed ${bed}) • ${param} DETERIORATION</p>
                    </div>
                </div>
                <button type="button" class="js-alert-btn-close btn-dismiss-alert" title="Dismiss">✕</button>
            </div>

            <div class="js-alert-body">
                <div class="js-alert-patient-box">
                    <div>
                        <div style="font-size: 10px; font-weight: 700; color: #ef4444; text-transform: uppercase;">PATIENT DETAILS</div>
                        <h4 class="js-alert-patient-name">${patientName}</h4>
                        <p class="js-alert-patient-sub">UHID: ${uhid} • ${ward} (Bed ${bed})</p>
                    </div>
                    <div style="text-align: right;">
                        <div class="js-alert-score-badge">
                            ${score}
                            <span class="js-alert-score-label">EWS</span>
                        </div>
                    </div>
                </div>

                <div class="js-alert-notice-box">
                    <strong>Clinical Notice:</strong> ${alert.message || 'Critical condition detected. Immediate clinical review required.'}
                </div>

                <div class="js-alert-actions">
                    <button type="button" class="js-btn js-btn-outline btn-acknowledge-alert">
                        ✓ Acknowledge
                    </button>
                    <a href="${targetPatientUrl}" class="js-btn js-btn-critical">
                        👁️ View Patient
                    </a>
                </div>
            </div>
        `;

        root.appendChild(modal);
        activeModals.set(alertKey, modal);
        playAlertChime(true);

        modal.querySelector('.btn-acknowledge-alert')?.addEventListener('click', async () => {
            try {
                const res = await fetch(`/api/v1/alerts/emergency/acknowledge/${alert.alert_id}`, {
                    method: 'POST',
                    headers: getAuthHeaders()
                });
                const json = await res.json().catch(() => ({}));
                if (res.ok && json.success) {
                    markAlertDismissedInSession(alertKey);
                    removeModalWithAnimation(alertKey);
                    const nextActive = json.summary && typeof json.summary.active_count === 'number'
                        ? json.summary.active_count
                        : undefined;
                    try {
                        window.dispatchEvent(new CustomEvent('jeevanSetuAlertsUpdated', {
                            detail: { alert_id: alert.alert_id, activeCount: nextActive }
                        }));
                    } catch (_) { }
                    setTimeout(fetchGlobalAlertFeed, 400);
                }
            } catch (e) { }
        });

        modal.querySelector('.btn-dismiss-alert')?.addEventListener('click', () => {
            markAlertDismissedInSession(alertKey);
            removeModalWithAnimation(alertKey);
            setTimeout(fetchGlobalAlertFeed, 400);
        });
    }

    // Render Ready-to-Transfer Modal Popup with role-aware actions
    function renderTransferAlertPopup(transfer, transferKey, isDoctor, isNurse, remainingCount = 0) {
        injectGlobalAlertStyles();
        const root = getOverlayContainer();

        const modal = document.createElement('div');
        modal.id = `modal-${transferKey}`;
        modal.className = 'js-alert-card js-alert-card-transfer';

        const patientName = transfer.patient_name || 'Patient';
        const uhid = transfer.patient_code || `P${transfer.patient_id}`;
        const fromWard = transfer.from_ward || 'ICU';
        const toWard = transfer.to_ward || 'HDU';
        const waitingTime = transfer.waiting_formatted || `${transfer.minutes_waiting || 0} mins`;
        const patientId = transfer.patient_id;
        const recId = transfer.recommendation_id;
        const transferId = transfer.transfer_id;

        const pathLower = (window.location.pathname || '').toLowerCase();
        const isNursePortal = pathLower.includes('/nurse') || pathLower.includes('nurse_');
        const isDoctorPortal = pathLower.includes('/doctor') || pathLower.includes('doctor_');

        let targetPatientUrl = '#';
        if (isDoctorPortal) {
            targetPatientUrl = `../Doctor_transfer_recommendations/Doctor_transfer_recommendations.html?patient_id=${patientId}`;
        } else if (isNursePortal) {
            targetPatientUrl = `../nurse_patient_monitoring/nurse_patient_monitoring.html?patient_id=${patientId}`;
        } else {
            targetPatientUrl = isDoctor ? `/Doctor/Doctor_transfer_recommendations/Doctor_transfer_recommendations.html?patient_id=${patientId}` : `/Nurse/nurse_patient_monitoring/nurse_patient_monitoring.html?patient_id=${patientId}`;
        }

        let actionButtonsHtml = '';
        if (isDoctor && !isNurse) {
            // Doctor View: Dismiss, Review, and Approve Transfer
            actionButtonsHtml = `
                <button type="button" class="js-btn js-btn-outline btn-dismiss-transfer">Dismiss</button>
                <a href="${targetPatientUrl}" class="js-btn js-btn-outline">Review</a>
                <button type="button" class="js-btn js-btn-approve btn-approve-transfer">
                    ✓ Approve Transfer
                </button>
            `;
        } else {
            // Nurse View: Review & Dismiss ONLY. Strictly NO approval button rendered.
            actionButtonsHtml = `
                <button type="button" class="js-btn js-btn-outline btn-dismiss-transfer">Dismiss</button>
                <a href="${targetPatientUrl}" class="js-btn js-btn-outline">Review</a>
            `;
        }

        modal.innerHTML = `
            <div class="js-alert-header js-alert-header-transfer">
                <div class="js-alert-header-left">
                    <div class="js-alert-icon-box">📋</div>
                    <div>
                        <h3 class="js-alert-title-main">READY TO TRANSFER</h3>
                        <p class="js-alert-subtitle">${fromWard} → ${toWard} (${waitingTime} waiting)</p>
                    </div>
                </div>
                <button type="button" class="js-alert-btn-close btn-close-modal" title="Close">✕</button>
            </div>

            <div class="js-alert-body">
                <div class="js-alert-patient-box js-alert-patient-box-transfer">
                    <div>
                        <div style="font-size: 10px; font-weight: 700; color: #f59e0b; text-transform: uppercase;">PATIENT</div>
                        <h4 class="js-alert-patient-name">${patientName}</h4>
                        <p class="js-alert-patient-sub">UHID: ${uhid} • Current: ${fromWard}</p>
                    </div>
                    <div style="text-align: right;">
                        <div style="font-size: 11px; font-weight: 700; color: #f59e0b;">TARGET</div>
                        <div style="font-size: 16px; font-weight: 800; color: #38bdf8;">${toWard}</div>
                    </div>
                </div>

                <div class="js-alert-notice-box">
                    <strong>Recommendation:</strong> ${transfer.message || ('Patient ' + patientName + ' is Ready to Transfer (' + waitingTime + ' waiting). Doctor approval is required to proceed.')}
                </div>

                <div class="js-transfer-feedback" style="display:none; padding: 8px 12px; border-radius: 8px; font-size: 12px; font-weight: 600; margin-bottom: 12px;"></div>

                <div class="js-alert-actions">
                    ${actionButtonsHtml}
                </div>
            </div>
        `;

        root.appendChild(modal);
        activeModals.set(transferKey, modal);
        playAlertChime(false);

        const feedbackBox = modal.querySelector('.js-transfer-feedback');
        function showTransferFeedback(message, type) {
            if (!feedbackBox) return;
            feedbackBox.style.display = 'block';
            if (type === 'success') {
                feedbackBox.style.background = 'rgba(16, 185, 129, 0.16)';
                feedbackBox.style.border = '1px solid rgba(16, 185, 129, 0.45)';
                feedbackBox.style.color = '#6ee7b7';
            } else {
                feedbackBox.style.background = 'rgba(239, 68, 68, 0.16)';
                feedbackBox.style.border = '1px solid rgba(239, 68, 68, 0.45)';
                feedbackBox.style.color = '#fca5a5';
            }
            feedbackBox.textContent = message;
        }

        const handleDismissTransfer = async (btnEl) => {
            if (inFlightTransferKeys.has(transferKey)) return;
            inFlightTransferKeys.add(transferKey);
            if (btnEl) btnEl.disabled = true;

            const legacyKey = `trans_${recId}_${patientId}`;
            const patKey = `pat_${patientId}_${toWard}`;
            try {
                await fetch('/api/v1/alerts/transfer/dismiss', {
                    method: 'POST',
                    headers: {
                        ...getAuthHeaders(),
                        'Content-Type': 'application/json'
                    },
                    credentials: 'same-origin',
                    body: JSON.stringify({
                        patient_id: patientId,
                        recommendation_id: recId,
                        transfer_id: transferId,
                        event_key: transfer.event_key || transferKey
                    }),
                    keepalive: true
                }).catch(() => { });
            } finally {
                handledTransferEvents.add(transferKey);
                handledTransferEvents.add(legacyKey);
                handledTransferEvents.add(patKey);
                markAlertDismissedInSession(transferKey);
                markAlertDismissedInSession(legacyKey);
                inFlightTransferKeys.delete(transferKey);
                removeModalWithAnimation(transferKey);
                setTimeout(fetchGlobalAlertFeed, 400);
            }
        };

        modal.querySelector('.btn-dismiss-transfer')?.addEventListener('click', (e) => {
            handleDismissTransfer(e.currentTarget);
        });
        modal.querySelector('.btn-close-modal')?.addEventListener('click', (e) => {
            handleDismissTransfer(e.currentTarget);
        });

        // Doctor only: Attach transfer approval action handler
        if (isDoctor && !isNurse) {
            const approveBtn = modal.querySelector('.btn-approve-transfer');
            if (approveBtn) {
                approveBtn.addEventListener('click', async (e) => {
                    const btn = e.currentTarget;
                    if (inFlightTransferKeys.has(transferKey) || btn.disabled) return;

                    inFlightTransferKeys.add(transferKey);
                    btn.disabled = true;
                    const dismissBtn = modal.querySelector('.btn-dismiss-transfer');
                    if (dismissBtn) dismissBtn.disabled = true;
                    if (feedbackBox) feedbackBox.style.display = 'none';

                    btn.innerHTML = `
                        <svg viewBox="0 0 24 24" width="14" height="14" stroke="currentColor" fill="none" stroke-width="2" style="animation: jsSpin 0.8s linear infinite;">
                            <circle cx="12" cy="12" r="10" stroke-opacity="0.25"></circle>
                            <path d="M12 2a10 10 0 0 1 10 10"></path>
                        </svg> Approving...`;

                    try {
                        let approveUrl = transferId ? `/api/v1/transfers/${transferId}/approve` : (recId ? `/api/v1/decision/approve/${recId}` : `/api/v1/transfers`);
                        let reqMethod = 'POST';
                        let reqBody = { remarks: 'Approved via Doctor Global Alert Layer' };

                        if (!transferId && !recId) {
                            reqBody = {
                                patient_id: patientId,
                                to_ward: toWard,
                                reason: 'Approved step-down to HDU'
                            };
                        }

                        const hasToken = !!(localStorage.getItem('jeevan_setu_token') || sessionStorage.getItem('jeevan_setu_token') || localStorage.getItem('token'));
                        if (!hasToken) {
                            await ensureUserAuth();
                        }

                        let res = await fetch(approveUrl, {
                            method: reqMethod,
                            headers: {
                                ...getAuthHeaders(),
                                'Content-Type': 'application/json'
                            },
                            credentials: 'same-origin',
                            body: JSON.stringify(reqBody)
                        });

                        const json = await res.json().catch(() => ({}));
                        const errLower = String(json.error || '').toLowerCase();
                        const alreadyHandled = (res.status === 409) && (
                            errLower.includes('already been approved') ||
                            errLower.includes('already approved') ||
                            errLower.includes('no longer pending approval')
                        );
                        const isSuccess = (res.ok && json.success) || alreadyHandled;

                        if (isSuccess) {
                            const legacyKey = `trans_${recId}_${patientId}`;
                            const patKey = `pat_${patientId}_${toWard}`;
                            handledTransferEvents.add(transferKey);
                            handledTransferEvents.add(legacyKey);
                            handledTransferEvents.add(patKey);
                            markAlertDismissedInSession(transferKey);
                            markAlertDismissedInSession(legacyKey);

                            btn.innerHTML = '✓ Approved!';
                            btn.style.background = '#047857';
                            showTransferFeedback(
                                json.message || (alreadyHandled ? 'This transfer has already been approved.' : 'Transfer approved and persisted successfully.'),
                                'success'
                            );

                            try {
                                window.dispatchEvent(new CustomEvent('jeevanSetuTransferUpdated', { detail: json }));
                            } catch (_) { }

                            setTimeout(() => {
                                inFlightTransferKeys.delete(transferKey);
                                removeModalWithAnimation(transferKey);
                                setTimeout(fetchGlobalAlertFeed, 350);
                            }, 800);
                        } else {
                            inFlightTransferKeys.delete(transferKey);
                            showTransferFeedback(json.error || `Failed to approve transfer (HTTP ${res.status}).`, 'error');
                            btn.disabled = false;
                            if (dismissBtn) dismissBtn.disabled = false;
                            btn.innerHTML = '✓ Approve Transfer';
                        }
                    } catch (err) {
                        inFlightTransferKeys.delete(transferKey);
                        showTransferFeedback('Network or server error while approving transfer.', 'error');
                        btn.disabled = false;
                        if (dismissBtn) dismissBtn.disabled = false;
                        btn.innerHTML = '✓ Approve Transfer';
                    }
                });
            }
        }
    }

    function removeModalWithAnimation(key) {
        const el = activeModals.get(key);
        if (el) {
            el.style.opacity = '0';
            el.style.transform = 'translateY(-15px) scale(0.95)';
            setTimeout(() => {
                if (el.parentNode) el.parentNode.removeChild(el);
                activeModals.delete(key);
            }, 250);
        }
    }

    function updatePageNotificationBadges(unreadCount) {
        const count = Number(unreadCount) || 0;
        const badgeContainers = document.querySelectorAll('[data-alert-badge], .badge-notification-count');
        badgeContainers.forEach(el => {
            if (count > 0) {
                el.innerText = count > 99 ? '99+' : String(count);
                el.style.display = '';
            } else {
                el.innerText = '0';
                el.style.display = 'none';
            }
        });
    }

    function stopGlobalAlertPolling() {
        isPollingActive = false;
        if (pollTimer) {
            clearInterval(pollTimer);
            pollTimer = null;
        }
        if (window.AutoRefreshManager && typeof window.AutoRefreshManager.stop === 'function') {
            window.AutoRefreshManager.stop('global_alert_feed');
        }
    }

    async function initGlobalAlertManager() {
        if (isPollingActive) return;
        isPollingActive = true;
        injectGlobalAlertStyles();
        await ensureUserAuth();

        if (window.AutoRefreshManager && typeof window.AutoRefreshManager.start === 'function') {
            window.AutoRefreshManager.start('global_alert_feed', fetchGlobalAlertFeed, POLL_INTERVAL_MS);
        } else {
            fetchGlobalAlertFeed();
            pollTimer = setInterval(() => {
                if (window.AutoRefreshManager && typeof window.AutoRefreshManager.start === 'function') {
                    clearInterval(pollTimer);
                    pollTimer = null;
                    window.AutoRefreshManager.start('global_alert_feed', fetchGlobalAlertFeed, POLL_INTERVAL_MS);
                    return;
                }
                if (!document.hidden) {
                    fetchGlobalAlertFeed();
                }
            }, POLL_INTERVAL_MS);
            document.addEventListener('visibilitychange', () => {
                if (document.visibilityState === 'visible') {
                    fetchGlobalAlertFeed();
                }
            });
            window.addEventListener('beforeunload', stopGlobalAlertPolling);
            window.addEventListener('pagehide', stopGlobalAlertPolling);
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initGlobalAlertManager);
    } else {
        initGlobalAlertManager();
    }
})();
