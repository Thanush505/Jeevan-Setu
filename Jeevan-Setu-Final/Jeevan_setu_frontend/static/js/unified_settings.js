/**
 * unified_settings.js — Shared Settings Controller for Doctor & Nurse Portals
 * Uses live MySQL-backed APIs:
 *   GET  /api/v1/auth/me
 *   PUT  /api/v1/auth/profile
 *   GET/PUT /api/v1/auth/preferences
 *   POST /api/v1/auth/change-password
 *   POST /api/v1/auth/revoke-sessions
 */
(function () {
  'use strict';

  function getAuthToken(role) {
    const keys = role === 'nurse'
      ? ['jeevan_setu_nurse_token', 'jeevan_setu_token', 'auth_token', 'token']
      : ['jeevan_setu_doctor_token', 'jeevan_setu_token', 'auth_token', 'token'];
    for (const k of keys) {
      const v = localStorage.getItem(k) || sessionStorage.getItem(k);
      if (v) return v;
    }
    return '';
  }

  function getAuthHeaders(role) {
    const token = getAuthToken(role);
    const headers = { 'Content-Type': 'application/json', 'Accept': 'application/json' };
    if (token) headers['Authorization'] = 'Bearer ' + token;
    return headers;
  }

  function computeInitials(name, fallback) {
    const clean = String(name || '').replace(/^(Dr\.|Sr\.|Nurse)\s+/i, '').trim();
    if (!clean) return fallback;
    const parts = clean.split(/\s+/).filter(Boolean);
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
  }

  function evaluatePasswordStrength(pwd) {
    const checks = {
      len: pwd.length >= 8,
      upper: /[A-Z]/.test(pwd),
      lower: /[a-z]/.test(pwd),
      num: /[0-9]/.test(pwd),
      sym: /[^A-Za-z0-9]/.test(pwd),
    };
    let score = 0;
    if (checks.len) score++;
    if (checks.upper && checks.lower) score++;
    if (checks.num) score++;
    if (checks.sym) score++;
    const labels = ['Enter a password', 'Weak', 'Fair', 'Good', 'Strong'];
    const colors = ['#64748b', '#ef4444', '#f59e0b', '#0ea5e9', '#10b981'];
    return { score, label: labels[score], color: colors[score], checks };
  }

  function showToast(msg, type) {
    const container = document.getElementById('settings-toast-container');
    if (!container) return;
    const el = document.createElement('div');
    const bg = type === 'error'
      ? 'bg-rose-600 text-white'
      : (type === 'info' ? 'bg-slate-800 text-white' : 'bg-emerald-600 text-white');
    el.className = `pointer-events-auto px-4 py-3 rounded-xl shadow-lg text-xs font-semibold flex items-center gap-2 ${bg} transition-all`;
    const icon = type === 'error' ? 'error' : (type === 'info' ? 'info' : 'check_circle');
    el.innerHTML = `<span class="material-symbols-outlined text-[18px]">${icon}</span><span></span>`;
    el.querySelector('span:last-child').textContent = msg;
    container.appendChild(el);
    setTimeout(() => {
      el.style.opacity = '0';
      setTimeout(() => el.remove(), 220);
    }, 3500);
  }

  function init(config) {
    const role = (config && config.role) || 'doctor';
    const isNurse = role === 'nurse';
    let lastSavedSnapshot = null;
    let isSaving = false;

    const $ = (id) => document.getElementById(id);

    function setDirty(dirty) {
      const pill = $('unsaved-changes-pill');
      if (pill) pill.classList.toggle('hidden', !dirty);
    }

    function setStatusBanner(msg, type) {
      const box = $('settings-status-banner');
      if (!box) return;
      if (!msg) {
        box.classList.add('hidden');
        return;
      }
      box.className = 'p-3.5 rounded-xl text-xs font-semibold flex items-center gap-2 ' + (
        type === 'error'
          ? 'bg-rose-500/12 text-rose-500 border border-rose-500/30'
          : 'bg-emerald-500/12 text-emerald-500 border border-emerald-500/30'
      );
      box.innerHTML = `<span class="material-symbols-outlined text-[18px]">${type === 'error' ? 'error' : 'check_circle'}</span><span></span>`;
      box.querySelector('span:last-child').textContent = msg;
      box.classList.remove('hidden');
    }

    function selectThemeUI(themeVal) {
      const val = (themeVal || 'light').toLowerCase();
      const hidden = $('pref-theme');
      if (hidden) hidden.value = val;
      document.querySelectorAll('[data-theme-choice]').forEach(btn => {
        btn.classList.toggle('is-selected', btn.dataset.themeChoice === val);
      });
    }

    function readCurrentFormSnapshot() {
      return {
        full_name: ($('full-name')?.value || '').trim(),
        specialization: ($('specialization')?.value || '').trim(),
        qualification: ($('qualification')?.value || '').trim(),
        email: ($('email')?.value || '').trim(),
        phone_number: ($('phone-number')?.value || '').trim(),
        ward_assignment: ($('ward-assignment')?.value || '').trim(),
        shift: ($('nurse-shift')?.value || '').trim(),
        theme: ($('pref-theme')?.value || 'light').toLowerCase(),
        in_app_notifications: Boolean($('pref-in-app')?.checked),
        critical_patient_alerts: Boolean($('pref-critical-alerts')?.checked),
        ews_alerts: Boolean($('pref-ews-alerts')?.checked),
        task_notifications: Boolean($('pref-task-alerts')?.checked),
        sound_alerts: Boolean($('pref-sound-alerts')?.checked),
        default_ward_view: $('pref-default-ward')?.value || 'ICU - General Ward',
        patient_list_density: $('pref-list-density')?.value || 'Compact (High Data)',
        auto_refresh: Boolean($('pref-auto-refresh')?.checked),
      };
    }

    function updateProfileSummaryCard(snap, meta) {
      const name = snap.full_name || (isNurse ? 'Duty Nurse' : 'Attending Doctor');
      if ($('profile-avatar-initials')) {
        $('profile-avatar-initials').textContent = computeInitials(name, isNurse ? 'NR' : 'DR');
      }
      if ($('profile-header-name')) $('profile-header-name').textContent = name;
      if ($('profile-header-meta')) {
        const subParts = [];
        if (snap.specialization) subParts.push(snap.specialization);
        if (isNurse && snap.ward_assignment) subParts.push(`Ward: ${snap.ward_assignment}`);
        if (isNurse && snap.shift) subParts.push(`${snap.shift} Shift`);
        if (meta && meta.license_number) subParts.push(`License: ${meta.license_number}`);
        $('profile-header-meta').textContent = subParts.join(' • ') || (isNurse ? 'Clinical Nursing Staff' : 'Medical Staff');
      }
      if ($('profile-username-badge') && meta && meta.username) {
        $('profile-username-badge').textContent = '@' + meta.username;
      }
      if ($('profile-license-val') && meta) {
        $('profile-license-val').value = meta.license_number || 'Not registered';
      }
    }

    function applySnapshotToUI(snap, meta) {
      if (!snap) return;
      if ($('full-name')) $('full-name').value = snap.full_name || '';
      if ($('specialization')) $('specialization').value = snap.specialization || '';
      if ($('qualification')) $('qualification').value = snap.qualification || '';
      if ($('email')) $('email').value = snap.email || '';
      if ($('phone-number')) $('phone-number').value = snap.phone_number || '';
      if ($('ward-assignment')) $('ward-assignment').value = snap.ward_assignment || '';
      if ($('nurse-shift') && snap.shift) $('nurse-shift').value = snap.shift;

      selectThemeUI(snap.theme || 'light');
      if ($('pref-in-app')) $('pref-in-app').checked = Boolean(snap.in_app_notifications);
      if ($('pref-critical-alerts')) $('pref-critical-alerts').checked = Boolean(snap.critical_patient_alerts);
      if ($('pref-ews-alerts')) $('pref-ews-alerts').checked = Boolean(snap.ews_alerts);
      if ($('pref-task-alerts')) $('pref-task-alerts').checked = Boolean(snap.task_notifications);
      if ($('pref-sound-alerts')) $('pref-sound-alerts').checked = Boolean(snap.sound_alerts);
      if ($('pref-default-ward') && snap.default_ward_view) $('pref-default-ward').value = snap.default_ward_view;
      if ($('pref-list-density') && snap.patient_list_density) $('pref-list-density').value = snap.patient_list_density;
      if ($('pref-auto-refresh')) $('pref-auto-refresh').checked = Boolean(snap.auto_refresh);

      updateProfileSummaryCard(snap, meta || window._usAccountMeta);
      setDirty(false);
    }

    async function loadSettings() {
      setStatusBanner('');
      try {
        const res = await fetch('/api/v1/auth/me', {
          headers: getAuthHeaders(role),
          credentials: 'same-origin',
        });
        if (res.status === 401) {
          window.location.href = '../../Login/Login.html';
          return;
        }
        const json = await res.json();
        if (!res.ok || !json.success || !json.data) {
          throw new Error(json.error || 'Unable to load your profile settings.');
        }
        const u = json.data;
        const details = isNurse ? (u.nurse_details || {}) : (u.doctor_details || {});
        const prefs = u.preferences || {};

        window._usAccountMeta = {
          username: u.username,
          license_number: details.license_number || '',
          role: u.role,
          user_id: u.user_id || u.id,
        };

        const currentTheme = prefs.theme || (window.JeevanSetuTheme?.getTheme ? window.JeevanSetuTheme.getTheme() : 'light');
        lastSavedSnapshot = {
          full_name: u.full_name || '',
          specialization: details.specialization || u.specialization || u.department || '',
          qualification: details.qualification || '',
          email: u.email || '',
          phone_number: details.phone_number || u.phone_number || u.contact_number || '',
          ward_assignment: details.ward_assignment || '',
          shift: details.shift || 'Day',
          theme: currentTheme,
          in_app_notifications: prefs.in_app_notifications !== undefined ? Boolean(prefs.in_app_notifications) : true,
          critical_patient_alerts: prefs.critical_patient_alerts !== undefined ? Boolean(prefs.critical_patient_alerts) : true,
          ews_alerts: prefs.ews_alerts !== undefined ? Boolean(prefs.ews_alerts) : true,
          task_notifications: prefs.task_notifications !== undefined ? Boolean(prefs.task_notifications) : true,
          sound_alerts: prefs.sound_alerts !== undefined ? Boolean(prefs.sound_alerts) : true,
          default_ward_view: prefs.default_ward_view || 'ICU - General Ward',
          patient_list_density: prefs.patient_list_density || 'Compact (High Data)',
          auto_refresh: prefs.auto_refresh !== undefined ? Boolean(prefs.auto_refresh) : true,
        };

        applySnapshotToUI(lastSavedSnapshot, window._usAccountMeta);
      } catch (err) {
        setStatusBanner(err.message || 'Failed to load settings from server.', 'error');
      }
    }

    async function handleSave() {
      if (isSaving) return;
      const snap = readCurrentFormSnapshot();

      if (!snap.full_name || snap.full_name.length < 2) {
        setStatusBanner('Full name must be at least 2 characters.', 'error');
        $('full-name')?.focus();
        return;
      }
      if (snap.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(snap.email)) {
        setStatusBanner('Please enter a valid email address.', 'error');
        $('email')?.focus();
        return;
      }

      isSaving = true;
      const saveBtn = $('btn-save-settings');
      const origHtml = saveBtn ? saveBtn.innerHTML : '';
      if (saveBtn) {
        saveBtn.disabled = true;
        saveBtn.innerHTML = '<span class="material-symbols-outlined animate-spin text-[16px]">progress_activity</span> Saving...';
      }
      setStatusBanner('');

      try {
        const profilePayload = {
          full_name: snap.full_name,
          specialization: snap.specialization,
          qualification: snap.qualification,
          email: snap.email,
          phone_number: snap.phone_number,
        };
        if (isNurse) {
          profilePayload.ward_assignment = snap.ward_assignment;
          profilePayload.shift = snap.shift;
        }

        const profRes = await fetch('/api/v1/auth/profile', {
          method: 'PUT',
          headers: getAuthHeaders(role),
          credentials: 'same-origin',
          body: JSON.stringify(profilePayload),
        });
        const profJson = await profRes.json().catch(() => ({}));
        if (!profRes.ok || !profJson.success) {
          throw new Error(profJson.error || `Failed to save profile (HTTP ${profRes.status}).`);
        }

        const prefPayload = {
          theme: snap.theme,
          in_app_notifications: snap.in_app_notifications,
          critical_patient_alerts: snap.critical_patient_alerts,
          ews_alerts: snap.ews_alerts,
          task_notifications: snap.task_notifications,
          sound_alerts: snap.sound_alerts,
          default_ward_view: snap.default_ward_view,
          patient_list_density: snap.patient_list_density,
          auto_refresh: snap.auto_refresh,
        };

        const prefRes = await fetch('/api/v1/auth/preferences', {
          method: 'PUT',
          headers: getAuthHeaders(role),
          credentials: 'same-origin',
          body: JSON.stringify(prefPayload),
        });
        const prefJson = await prefRes.json().catch(() => ({}));
        if (!prefRes.ok || !prefJson.success) {
          throw new Error(prefJson.error || `Failed to save preferences (HTTP ${prefRes.status}).`);
        }

        lastSavedSnapshot = { ...snap };
        updateProfileSummaryCard(lastSavedSnapshot, window._usAccountMeta);
        setDirty(false);

        // Apply theme immediately across the application
        if (window.JeevanSetuTheme && typeof window.JeevanSetuTheme.setTheme === 'function') {
          const targetTheme = snap.theme === 'system'
            ? (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')
            : snap.theme;
          window.JeevanSetuTheme.setTheme(targetTheme);
        }

        // Reflect updated profile across portal header & sidebar immediately
        if (profJson.data && window.JeevanSetuPortalHeader) {
          if (typeof window.JeevanSetuPortalHeader.persistCanonicalUser === 'function') {
            window.JeevanSetuPortalHeader.persistCanonicalUser(profJson.data);
          }
          if (typeof window.JeevanSetuPortalHeader.applyPortalProfileToDOM === 'function') {
            window.JeevanSetuPortalHeader.applyPortalProfileToDOM(profJson.data);
          }
        }

        setStatusBanner('All settings saved and synced across Jeevan Setu.', 'success');
        showToast('Settings saved successfully.', 'success');
      } catch (err) {
        setStatusBanner(err.message || 'Network or server error while saving settings. Your existing saved data was not overwritten.', 'error');
        showToast(err.message || 'Failed to save settings.', 'error');
      } finally {
        isSaving = false;
        if (saveBtn) {
          saveBtn.disabled = false;
          saveBtn.innerHTML = origHtml;
        }
      }
    }

    function handleCancel() {
      if (lastSavedSnapshot) {
        applySnapshotToUI(lastSavedSnapshot);
        setStatusBanner('');
        showToast('Unsaved changes discarded.', 'info');
      }
    }

    function handleResetPreferences() {
      if (!confirm('Reset App, Clinical, and Notification preferences to hospital defaults? Click Save Changes to persist.')) return;
      selectThemeUI('light');
      if ($('pref-in-app')) $('pref-in-app').checked = true;
      if ($('pref-critical-alerts')) $('pref-critical-alerts').checked = true;
      if ($('pref-ews-alerts')) $('pref-ews-alerts').checked = true;
      if ($('pref-task-alerts')) $('pref-task-alerts').checked = true;
      if ($('pref-sound-alerts')) $('pref-sound-alerts').checked = true;
      if ($('pref-default-ward')) $('pref-default-ward').value = 'ICU - General Ward';
      if ($('pref-list-density')) $('pref-list-density').value = 'Compact (High Data)';
      if ($('pref-auto-refresh')) $('pref-auto-refresh').checked = true;
      setDirty(true);
      showToast('Preferences reset to defaults. Click Save Changes to apply.', 'info');
    }

    // Tab switching
    function activateTab(tabName) {
      document.querySelectorAll('[data-settings-tab]').forEach(btn => {
        btn.classList.toggle('is-active', btn.dataset.settingsTab === tabName);
      });
      document.querySelectorAll('[data-settings-panel]').forEach(panel => {
        panel.classList.toggle('hidden', panel.dataset.settingsPanel !== tabName);
      });
    }

    document.querySelectorAll('[data-settings-tab]').forEach(btn => {
      btn.addEventListener('click', () => activateTab(btn.dataset.settingsTab));
    });

    // Theme option buttons
    document.querySelectorAll('[data-theme-choice]').forEach(btn => {
      btn.addEventListener('click', () => {
        const chosen = btn.dataset.themeChoice;
        selectThemeUI(chosen);
        setDirty(true);
        if (window.JeevanSetuTheme && typeof window.JeevanSetuTheme.setTheme === 'function') {
          const targetTheme = chosen === 'system'
            ? (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')
            : chosen;
          window.JeevanSetuTheme.setTheme(targetTheme);
        }
      });
    });

    // Track unsaved edits on any form control
    document.querySelectorAll('[data-settings-field]').forEach(el => {
      el.addEventListener('input', () => setDirty(true));
      el.addEventListener('change', () => setDirty(true));
    });

    $('btn-save-settings')?.addEventListener('click', handleSave);
    $('btn-cancel-settings')?.addEventListener('click', handleCancel);
    $('btn-reset-preferences')?.addEventListener('click', handleResetPreferences);

    // Password strength live feedback
    $('new-password')?.addEventListener('input', (e) => {
      const res = evaluatePasswordStrength(e.target.value || '');
      const segs = document.querySelectorAll('[data-strength-seg]');
      segs.forEach((seg, idx) => {
        seg.style.backgroundColor = idx < res.score ? res.color : '';
      });
      const lbl = $('password-strength-label');
      if (lbl) {
        lbl.textContent = res.label;
        lbl.style.color = res.color;
      }
    });

    // Password visibility toggles
    document.querySelectorAll('[data-toggle-pwd]').forEach(btn => {
      btn.addEventListener('click', () => {
        const inp = $(btn.dataset.togglePwd);
        if (!inp) return;
        const isPwd = inp.type === 'password';
        inp.type = isPwd ? 'text' : 'password';
        const icon = btn.querySelector('.material-symbols-outlined');
        if (icon) icon.textContent = isPwd ? 'visibility_off' : 'visibility';
      });
    });

    // Change Password submit
    $('change-password-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const cur = $('current-password')?.value || '';
      const nxt = $('new-password')?.value || '';
      const conf = $('confirm-password')?.value || '';
      const fb = $('password-feedback');

      const showPwdFb = (msg, isErr) => {
        if (!fb) return;
        fb.textContent = msg;
        fb.className = 'p-3 rounded-xl text-xs font-semibold ' + (
          isErr ? 'bg-rose-500/12 text-rose-500 border border-rose-500/30' : 'bg-emerald-500/12 text-emerald-500 border border-emerald-500/30'
        );
        fb.classList.remove('hidden');
      };

      if (!cur || !nxt || !conf) {
        showPwdFb('Please fill in all password fields.', true);
        return;
      }
      if (nxt.length < 8) {
        showPwdFb('New password must be at least 8 characters long.', true);
        return;
      }
      if (nxt !== conf) {
        showPwdFb('New password and confirmation do not match.', true);
        return;
      }

      const btn = $('btn-submit-password');
      if (btn) btn.disabled = true;
      try {
        const res = await fetch('/api/v1/auth/change-password', {
          method: 'POST',
          headers: getAuthHeaders(role),
          credentials: 'same-origin',
          body: JSON.stringify({ current_password: cur, new_password: nxt, confirm_password: conf }),
        });
        const json = await res.json().catch(() => ({}));
        if (!res.ok || !json.success) {
          throw new Error(json.error || 'Unable to change password.');
        }
        showPwdFb('Password updated successfully. Redirecting to login...', false);
        showToast('Password updated. Please sign in with your new password.', 'success');
        $('change-password-form').reset();
        setTimeout(() => { window.location.href = '../../Login/Login.html'; }, 1600);
      } catch (err) {
        showPwdFb(err.message || 'Password update failed.', true);
      } finally {
        if (btn) btn.disabled = false;
      }
    });

    // Sign Out All Devices (revoke active JWT tokens)
    $('btn-revoke-sessions')?.addEventListener('click', async () => {
      if (!confirm('Sign out from all active devices and sessions? You will need to sign in again.')) return;
      try {
        const res = await fetch('/api/v1/auth/revoke-sessions', {
          method: 'POST',
          headers: getAuthHeaders(role),
          credentials: 'same-origin',
        });
        const json = await res.json().catch(() => ({}));
        if (!res.ok || !json.success) throw new Error(json.error || 'Unable to revoke sessions.');
        localStorage.clear();
        sessionStorage.clear();
        window.location.href = '../../Login/Login.html';
      } catch (err) {
        showToast(err.message || 'Failed to sign out all sessions.', 'error');
      }
    });

    // Expose cancel & save helpers
    window.handleCancel = handleCancel;
    window.applySnapshotToUI = applySnapshotToUI;
    activateTab('profile');
    loadSettings();
  }

  window.JeevanSetuUnifiedSettings = { init };
})();
