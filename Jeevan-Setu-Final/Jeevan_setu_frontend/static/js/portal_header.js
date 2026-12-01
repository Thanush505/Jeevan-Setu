/**
 * portal_header.js — Unified Shared Top Header & Profile Sync for Doctor & Nurse Portals
 * Jeevan Setu ICU-to-HDU Transfer DSS
 *
 * Strictly enforces left-to-right element order:
 *   1. Hamburger menu (three-dash toggle)
 *   2. Search bar (CTRL + K, role/permission-scoped API search)
 *   3. Active / Inactive toggle (preserves exact existing availability handlers & backend sync)
 *   4. Notification bell icon (unread badge + dropdown + mark-all-read)
 *   5. Live time indicator (AutoRefreshManager sync badge)
 *   6. User profile section (authoritative /api/v1/auth/me identity + dropdown)
 */
(function () {
  if (window.JeevanSetuPortalHeader && window.JeevanSetuPortalHeader.__initialized) {
    return;
  }

  const STATE = {
    portal: null, // 'doctor' | 'nurse'
    user: null,
    syncPromise: null,
    notificationsTimerAttached: false,
    keyboardBound: false,
    clickOutsideBound: false,
    latestUnreadCount: 0,
    latestNurseActiveAlertsCount: null,
    alertsCountInFlight: null,
    searchTimer: null
  };

  function detectPortal() {
    const path = (window.location.pathname || '').toLowerCase();
    if (path.includes('/doctor/') || path.includes('doctor_')) return 'doctor';
    if (path.includes('/nurse/') || path.includes('nurse_')) return 'nurse';
    return null;
  }

  function escapeHtml(str) {
    if (str === null || str === undefined) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function parseJwtPayload(token) {
    if (!token || typeof token !== 'string') return null;
    const parts = token.split('.');
    if (parts.length !== 3) return null;
    try {
      const b64 = parts[1].replace(/-/g, '+').replace(/_/g, '/');
      return JSON.parse(decodeURIComponent(atob(b64).split('').map(c => '%' + ('00' + c.charCodeAt(0).toString(16)).slice(-2)).join('')));
    } catch (_) {
      try {
        return JSON.parse(atob(parts[1]));
      } catch (e) {
        return null;
      }
    }
  }

  function isValidRoleToken(token, portal) {
    if (!token || typeof token !== 'string') return false;
    const payload = parseJwtPayload(token.trim());
    if (!payload) return false;
    if (payload.exp && payload.exp * 1000 < Date.now()) return false;
    const tokenRole = String(payload.role || '').trim().toLowerCase();
    return portal ? tokenRole === portal : Boolean(tokenRole);
  }

  function getPortalToken(portal) {
    portal = portal || STATE.portal || detectPortal();
    if (portal) {
      const scopedKeys = [`jeevan_setu_${portal}_token`];
      for (const k of scopedKeys) {
        for (const store of [sessionStorage, localStorage]) {
          const t = store.getItem(k);
          if (isValidRoleToken(t, portal)) return t.trim();
        }
      }
      const sharedCandidates = [
        sessionStorage.getItem('jeevan_setu_token'),
        localStorage.getItem('jeevan_setu_token'),
        sessionStorage.getItem('token'),
        localStorage.getItem('token')
      ];
      for (const t of sharedCandidates) {
        if (isValidRoleToken(t, portal)) return t.trim();
      }
      return '';
    }
    return (
      localStorage.getItem('jeevan_setu_token') ||
      localStorage.getItem('token') ||
      sessionStorage.getItem('jeevan_setu_token') ||
      sessionStorage.getItem('token') ||
      ''
    );
  }

  function getAuthToken() {
    return getPortalToken(STATE.portal || detectPortal());
  }

  function clearPortalSession(portal) {
    portal = portal || STATE.portal || detectPortal();
    if (portal) {
      sessionStorage.removeItem(`jeevan_setu_${portal}_token`);
      localStorage.removeItem(`jeevan_setu_${portal}_token`);
      sessionStorage.removeItem(`jeevan_setu_${portal}_user`);
      localStorage.removeItem(`jeevan_setu_${portal}_user`);
    }
    for (const store of [sessionStorage, localStorage]) {
      try {
        const tok = store.getItem('jeevan_setu_token') || store.getItem('token');
        const payload = tok ? parseJwtPayload(tok) : null;
        const tokRole = String((payload && payload.role) || store.getItem('role') || '').toLowerCase();
        if (!portal || !tokRole || tokRole === portal) {
          store.removeItem('jeevan_setu_token');
          store.removeItem('token');
          store.removeItem('jeevan_setu_user');
          store.removeItem('user');
          store.removeItem('role');
          store.removeItem('user_id');
          store.removeItem('userName');
        }
      } catch (e) { }
    }
  }

  function getAuthHeaders() {
    const token = getAuthToken();
    const headers = { Accept: 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;
    return headers;
  }

  function injectSharedAssets() {
    if (!document.getElementById('jeevan-portal-header-css')) {
      const link = document.createElement('link');
      link.id = 'jeevan-portal-header-css';
      link.rel = 'stylesheet';
      link.href = '/static/css/portal_header.css';
      document.head.appendChild(link);
    }
    if (!document.getElementById('jeevan-responsive-unified-styles')) {
      const link = document.createElement('link');
      link.id = 'jeevan-responsive-unified-styles';
      link.rel = 'stylesheet';
      link.href = '/static/css/responsive_unified.css';
      document.head.appendChild(link);
    }
    if (!document.getElementById('jeevan-auto-refresh-js') && !window.AutoRefreshManager) {
      const scr = document.createElement('script');
      scr.id = 'jeevan-auto-refresh-js';
      scr.src = '/auto_refresh_manager.js';
      scr.onload = attachLiveTimeIndicator;
      document.head.appendChild(scr);
    }
    if (!document.getElementById('jeevan-dropdown-enhancer-js')) {
      const scr = document.createElement('script');
      scr.id = 'jeevan-dropdown-enhancer-js';
      scr.src = '/static/js/dropdown_enhancer.js';
      document.head.appendChild(scr);
    }
    if (!document.getElementById('jeevan-theme-css')) {
      const tCss = document.createElement('link');
      tCss.id = 'jeevan-theme-css';
      tCss.rel = 'stylesheet';
      tCss.href = '/static/css/theme.css?v=20261125c';
      document.head.appendChild(tCss);
    }
    if (!document.getElementById('jeevan-theme-js') && !window.JeevanSetuTheme) {
      const tJs = document.createElement('script');
      tJs.id = 'jeevan-theme-js';
      tJs.src = '/static/js/theme_manager.js';
      document.head.appendChild(tJs);
    }
  }

  function formatDisplayProfile(rawUser, portal) {
    const u = rawUser && typeof rawUser === 'object' ? rawUser : null;
    const isDoctor = portal === 'doctor';
    const rawRole = ((u && u.role) || '').toLowerCase();

    // Strictly enforce portal-to-role matching: NEVER allow an Admin/cross-role user into Doctor or Nurse header
    if (!u || !rawRole || rawRole !== portal) {
      return {
        authenticated: false,
        id: null,
        name: isDoctor ? 'Signing in...' : 'Signing in...',
        rawName: '',
        username: '',
        email: '',
        subtitle: isDoctor ? 'Clinical Portal' : 'Nurse Station',
        roleBadge: isDoctor ? 'Attending Doctor' : 'Staff Nurse',
        wardBadge: '--',
        initials: isDoctor ? 'DR' : 'RN',
        avatar: isDoctor ? '' : '../nurse_avatar.jpg',
        availability: 'active'
      };
    }

    const baseName = (u.full_name || u.name || u.username || (isDoctor ? 'Doctor' : 'Staff Nurse')).trim();
    const displayName = isDoctor
      ? (/^dr\.?\s/i.test(baseName) ? baseName : `Dr. ${baseName}`)
      : baseName;

    const dd = u.doctor_details || {};
    const nd = u.nurse_details || {};

    const subtitle = isDoctor
      ? (dd.specialization || u.specialization || u.department || 'Consultant Intensivist')
      : (u.ward || nd.ward_assignment || u.department || 'ICU Station');

    const avail = (
      u.availability ||
      (isDoctor ? dd.availability : nd.availability) ||
      'active'
    ).toLowerCase() === 'inactive'
      ? 'inactive'
      : 'active';

    const cleanForInitials = baseName.replace(/^(dr\.?|nurse|sr\.?\s*nurse)\s+/i, '').trim() || baseName;
    const initials = cleanForInitials
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map(w => w[0])
      .join('')
      .toUpperCase() || (isDoctor ? 'DR' : 'RN');

    let avatar = u.avatar || '';
    if (!avatar && !isDoctor) {
      avatar = '../nurse_avatar.jpg';
    }

    return {
      authenticated: true,
      id: u.id || u.user_id || null,
      name: displayName,
      rawName: baseName,
      username: u.username || '',
      email: u.email || (u.username ? `${u.username}@jeevansetu.in` : ''),
      subtitle: subtitle,
      roleBadge: isDoctor ? 'Attending Doctor' : 'Staff Nurse',
      wardBadge: isDoctor ? (u.department || 'Critical Care') : (u.ward || nd.ward_assignment || 'ICU Ward'),
      initials: initials,
      avatar: avatar,
      availability: avail
    };
  }

  function getStoredPortalUser(portal) {
    portal = portal || STATE.portal || detectPortal();
    const token = getPortalToken(portal);
    if (!token) return null;
    const jwtPayload = parseJwtPayload(token);
    const jwtSub = jwtPayload && jwtPayload.sub !== undefined ? String(jwtPayload.sub) : null;

    const keys = portal
      ? [`jeevan_setu_${portal}_user`, 'jeevan_setu_user', 'user']
      : ['jeevan_setu_user', 'user'];
    for (const key of keys) {
      for (const store of [sessionStorage, localStorage]) {
        try {
          const raw = store.getItem(key);
          if (!raw) continue;
          const parsed = JSON.parse(raw);
          if (parsed && typeof parsed === 'object') {
            const role = (parsed.role || '').toLowerCase();
            if (role !== portal) continue;
            const uid = parsed.id !== undefined && parsed.id !== null ? String(parsed.id) : (parsed.user_id !== undefined && parsed.user_id !== null ? String(parsed.user_id) : null);
            if (jwtSub && uid && uid !== jwtSub) continue;
            return parsed;
          }
        } catch (e) { }
      }
    }
    return null;
  }

  function persistCanonicalUser(user, portal) {
    if (!user || typeof user !== 'object') return;
    portal = portal || STATE.portal || detectPortal() || (user.role || '').toLowerCase();
    try {
      const jsonStr = JSON.stringify(user);
      const token = getPortalToken(portal);
      const persistInLocal = Boolean(
        localStorage.getItem(`jeevan_setu_${portal}_token`) ||
        (localStorage.getItem('jeevan_setu_token') && isValidRoleToken(localStorage.getItem('jeevan_setu_token'), portal))
      );

      if (portal) {
        sessionStorage.setItem(`jeevan_setu_${portal}_user`, jsonStr);
        if (token) sessionStorage.setItem(`jeevan_setu_${portal}_token`, token);
        if (persistInLocal) {
          localStorage.setItem(`jeevan_setu_${portal}_user`, jsonStr);
          if (token) localStorage.setItem(`jeevan_setu_${portal}_token`, token);
        }
      }

      // Update shared keys only if absent or currently belonging to the same portal role
      const sharedTok = localStorage.getItem('jeevan_setu_token') || sessionStorage.getItem('jeevan_setu_token');
      const sharedRole = sharedTok ? String((parseJwtPayload(sharedTok) || {}).role || '').toLowerCase() : '';
      if (!sharedRole || sharedRole === portal) {
        sessionStorage.setItem('jeevan_setu_user', jsonStr);
        sessionStorage.setItem('user', jsonStr);
        if (persistInLocal) {
          localStorage.setItem('jeevan_setu_user', jsonStr);
          localStorage.setItem('user', jsonStr);
          localStorage.setItem('userName', user.full_name || user.username || '');
          if (user.id != null) localStorage.setItem('user_id', String(user.id));
          if (user.role) localStorage.setItem('role', String(user.role));
        }
      }
    } catch (e) { }
  }

  function renderProfileAvatarHtml(profile) {
    if (profile.avatar) {
      return `
        <img id="portal-avatar-img" src="${escapeHtml(profile.avatar)}" alt="${escapeHtml(profile.name)}"
          class="portal-avatar-img"
          onerror="this.style.display='none'; var sib=this.nextElementSibling; if(sib){sib.style.display='flex';}" />
        <div id="portal-avatar-initials" class="portal-avatar-initials" style="display:none;">${escapeHtml(profile.initials)}</div>
      `;
    }
    return `
      <div id="portal-avatar-initials" class="portal-avatar-initials">${escapeHtml(profile.initials)}</div>
    `;
  }

  function applyPortalProfileToDOM(rawUser) {
    const portal = STATE.portal || detectPortal();
    if (!portal) return;
    const profile = formatDisplayProfile(rawUser || getStoredPortalUser(portal), portal);

    const setText = (selector, value) => {
      document.querySelectorAll(selector).forEach(el => {
        if (el) el.textContent = value;
      });
    };

    // Common header profile nodes
    setText('#portal-profile-name', profile.name);
    setText('#portal-profile-subtitle', profile.subtitle);
    setText('#portal-dropdown-name', profile.name);
    setText('#portal-dropdown-email', profile.email || `${profile.roleBadge} Account`);
    setText('#portal-dropdown-role-badge', profile.roleBadge);
    setText('#portal-dropdown-sub-badge', profile.wardBadge);

    // Compatibility selectors across existing pages / sidebars (prevents stale placeholders)
    if (portal === 'doctor') {
      setText('#header-doctor-name, #top-doctor-name, .doctor-profile-name, #sidebar-doctor-name, #sidebar-clinician-name', profile.name);
      setText('#header-doctor-dept, #top-doctor-role, .doctor-profile-dept, #sidebar-doctor-dept', profile.subtitle);
      setText('#header-avatar-circle, .doctor-profile-avatar, #header-avatar-initials, #sidebar-clinician-avatar, #sidebar-doctor-initials', profile.initials);
    } else {
      setText('#header-nurse-name, #topbar-nurse-name, .nurse-profile-name, #sidebar-nurse-name', profile.name);
      setText('#header-nurse-ward, #topbar-nurse-ward, .nurse-profile-ward, #sidebar-nurse-ward', profile.subtitle);
      setText('#nurse-row3-name-ward', `${profile.name} • ${profile.subtitle}`);
    }

    // Update avatar slot if user photo loaded or changed
    const avatarShell = document.getElementById('portal-avatar-shell');
    if (avatarShell) {
      const isActive = profile.availability === 'active';
      avatarShell.innerHTML = `
        ${renderProfileAvatarHtml(profile)}
        <span id="portal-avatar-online-dot" class="portal-avatar-online-dot ${isActive ? 'bg-emerald-500' : 'bg-rose-500'}"></span>
      `;
    }

    const statusDot = document.getElementById('portal-online-dot');
    const statusLabel = document.getElementById('portal-online-label');
    const isActive = profile.availability === 'active';
    if (statusDot) {
      statusDot.className = `portal-profile-status-dot ${isActive ? 'bg-emerald-400' : 'bg-rose-400'}`;
    }
    if (statusLabel) {
      statusLabel.textContent = isActive ? 'Online' : 'Offline';
    }
  }

  function getDropdownMenuHtml(portal, profile) {
    if (portal === 'doctor') {
      return `
        <a href="../Doctor_my_patients/Doctor_my_patients.html" class="portal-dropdown-link">
          <span class="material-symbols-outlined text-[17px] text-cyan-400">groups</span>
          <span>My Patients</span>
        </a>
        <a href="../Doctor_pending_approvals/Doctor_pending_approvals.html" class="portal-dropdown-link">
          <span class="material-symbols-outlined text-[17px] text-amber-400">pending_actions</span>
          <span>Pending Approvals</span>
        </a>
        <a href="../Doctor_transfer_recommendations/Doctor_transfer_recommendations.html" class="portal-dropdown-link">
          <span class="material-symbols-outlined text-[17px] text-emerald-400">swap_horiz</span>
          <span>Transfer Recommendations</span>
        </a>
        <a href="../Doctor_settings_jeevan/Doctor_settings_jeevan.html" class="portal-dropdown-link">
          <span class="material-symbols-outlined text-[17px] text-slate-400">settings</span>
          <span>Account Settings</span>
        </a>
      `;
    }
    return `
      <a href="../nurse_patient_monitoring/nurse_patient_monitoring.html" class="portal-dropdown-link">
        <span class="material-symbols-outlined text-[17px] text-cyan-400">monitor_heart</span>
        <span>Patient Monitoring</span>
      </a>
      <a href="../Nurse_enter_vitals/Nurse_enter_vitals.html" class="portal-dropdown-link">
        <span class="material-symbols-outlined text-[17px] text-emerald-400">vital_signs</span>
        <span>Enter Vitals</span>
      </a>
      <a href="../Nurse_alerts/Nurse_alerts.html" class="portal-dropdown-link">
        <span class="material-symbols-outlined text-[17px] text-amber-400">notifications</span>
        <span>Alerts &amp; Tasks</span>
      </a>
      <a href="../Nurse_settings/Nurse_settings.html" class="portal-dropdown-link">
        <span class="material-symbols-outlined text-[17px] text-slate-400">settings</span>
        <span>Account Settings</span>
      </a>
    `;
  }

  function buildAvailabilityHtml(portal, isActive) {
    const isDoctor = portal === 'doctor';
    const wrapperId = isDoctor ? 'doctor-availability-wrapper' : 'nurse-availability-wrapper';
    const containerId = isDoctor ? 'doctor-availability-container' : 'nurse-availability-container';
    const activeBtnId = isDoctor ? 'doc-btn-active' : 'nurse-btn-active';
    const inactiveBtnId = isDoctor ? 'doc-btn-inactive' : 'nurse-btn-inactive';
    const clickFn = isDoctor ? 'window.changeDoctorAvailability' : 'window.changeNurseAvailability';

    const activeCls = isActive
      ? 'flex items-center gap-1.5 px-2 sm:px-2.5 py-1 text-xs font-semibold rounded-md transition-all duration-200 cursor-pointer shadow-xs bg-emerald-600 text-white border border-emerald-600 focus:outline-none'
      : 'flex items-center gap-1.5 px-2 sm:px-2.5 py-1 text-xs font-medium rounded-md transition-all duration-200 cursor-pointer text-slate-400 hover:text-white hover:bg-white/10 border border-transparent focus:outline-none';
    const inactiveCls = !isActive
      ? 'flex items-center gap-1.5 px-2 sm:px-2.5 py-1 text-xs font-semibold rounded-md transition-all duration-200 cursor-pointer shadow-xs bg-rose-600 text-white border border-rose-600 focus:outline-none'
      : 'flex items-center gap-1.5 px-2 sm:px-2.5 py-1 text-xs font-medium rounded-md transition-all duration-200 cursor-pointer text-slate-400 hover:text-white hover:bg-white/10 border border-transparent focus:outline-none';

    return `
      <div id="${wrapperId}" class="flex items-center flex-shrink-0">
        <div id="${containerId}" class="flex items-center select-none" data-availability="${isActive ? 'active' : 'inactive'}">
          <button id="${activeBtnId}" type="button" onclick="${clickFn}('active')"
            class="${activeCls}" title="Set working availability to Active">
            <span class="w-2 h-2 rounded-full ${isActive ? 'bg-white animate-pulse' : 'bg-emerald-500 hidden'}"></span>
            <span>Active</span>
          </button>
          <button id="${inactiveBtnId}" type="button" onclick="${clickFn}('inactive')"
            class="${inactiveCls}" title="Set working availability to Inactive">
            <span class="w-2 h-2 rounded-full ${!isActive ? 'bg-white animate-pulse' : 'bg-rose-500 hidden'}"></span>
            <span>Inactive</span>
          </button>
        </div>
      </div>
    `;
  }

  function findOrMountHeader(portal) {
    let header = document.querySelector(
      portal === 'doctor'
        ? 'header.doctor-top-header, header[data-purpose="doctor-header"], header'
        : 'header.nurse-top-header, header[data-purpose="nurse-header"], header'
    );

    if (!header) {
      const targetContainer = document.querySelector('.pl-64, .md\\:pl-64, .lg\\:pl-64, .ml-64, .lg\\:ml-64, main');
      header = document.createElement('header');
      if (targetContainer && targetContainer.tagName.toLowerCase() !== 'main') {
        targetContainer.insertBefore(header, targetContainer.firstChild);
      } else if (document.querySelector('aside') && targetContainer && targetContainer.tagName.toLowerCase() === 'main') {
        document.body.insertBefore(header, targetContainer);
      } else {
        document.body.insertBefore(header, document.body.firstChild);
      }
    }

    // Apply offset if header sits directly inside body beside a fixed <aside>
    const parent = header.parentElement;
    const aside = document.querySelector('aside[data-purpose="sidebar"], aside');
    const parentHasOffset =
      parent &&
      parent !== document.body &&
      /\b(pl-64|md:pl-64|lg:pl-64|ml-64|lg:ml-64|flex-1)\b/.test(parent.className || '');
    const needsOffset = Boolean(aside && !parentHasOffset);

    header.className = [
      'portal-common-header',
      'portal-header',
      portal === 'doctor' ? 'doctor-top-header' : 'nurse-top-header',
      needsOffset ? 'portal-header-with-sidebar-offset' : ''
    ]
      .filter(Boolean)
      .join(' ');
    header.setAttribute('data-purpose', portal === 'doctor' ? 'doctor-header' : 'nurse-header');
    header.setAttribute('data-portal-common-header', portal);

    // Prevent doubled top spacing on pages originally styled for a fixed header
    const nextMain = header.nextElementSibling;
    if (nextMain && nextMain.tagName && nextMain.tagName.toLowerCase() === 'main') {
      if (/\bpt-(16|20|24)\b/.test(nextMain.className || '')) {
        nextMain.classList.add('portal-main-after-sticky-header');
      }
    }

    return header;
  }

  function renderCommonHeader(portal) {
    portal = portal || STATE.portal || detectPortal();
    if (!portal) return null;
    STATE.portal = portal;

    injectSharedAssets();

    const header = findOrMountHeader(portal);
    const rawUser = STATE.user || getStoredPortalUser(portal);
    const profile = formatDisplayProfile(rawUser, portal);
    const isActive = profile.availability === 'active';
    const alertsHref =
      portal === 'doctor'
        ? '../Doctor_alerts_notifications/Doctor_alerts_notifications.html'
        : '../Nurse_alerts/Nurse_alerts.html';
    const syncAliasId = portal === 'doctor' ? 'doctor-sync-indicator-wrap' : 'nurse-sync-indicator-wrap';
    const legacySyncId = portal === 'doctor' ? 'doctor-sync-indicator' : 'nurse-sync-indicator';
    const legacySyncTextId = portal === 'doctor' ? 'doctor-sync-text' : 'nurse-sync-text';

    header.innerHTML = `
      <div class="portal-hdr-inner">
        <div class="portal-hdr-left">
          <!-- 1. Hamburger / Sidebar Toggle -->
          <button id="portal-sidebar-toggle" type="button" class="portal-hamburger-btn" aria-label="Toggle navigation sidebar" title="Toggle Sidebar">
            <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
              <path d="M4 6h16M4 12h16M4 18h16" stroke-linecap="round" stroke-linejoin="round" stroke-width="2"></path>
            </svg>
          </button>

          <!-- 2. Search Bar -->
          <div id="portal-search-container">
            <div class="portal-search-box">
              <svg class="portal-search-icon" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"></path>
              </svg>
              <input
                id="portal-global-search-input"
                type="text"
                placeholder="Search patients..."
                autocomplete="off"
                spellcheck="false"
                aria-label="Search assigned patients"
              />
              <kbd id="portal-ctrl-k-badge" class="portal-ctrl-k-badge">CTRL + K</kbd>
            </div>
            <div id="portal-search-results-dropdown" class="portal-search-dropdown hidden">
              <div id="portal-search-results-content"></div>
            </div>
          </div>
        </div>

        <div class="portal-mobile-row-break" aria-hidden="true"></div>

        <div class="portal-hdr-right">
          <!-- 3. Active / Inactive Toggle (Preserved existing controls & handlers) -->
          ${buildAvailabilityHtml(portal, isActive)}

          <!-- 4. Notification Bell -->
          <div id="portal-notifications-container">
            <button id="portal-notifications-btn" type="button" class="portal-bell-btn" aria-label="Notifications" title="Notifications">
              <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M15 17h5l-1.405-1.405A2.032 2.032 0 0118 14.158V11a6.002 6.002 0 00-4-5.659V5a2 2 0 10-4 0v.341C7.67 6.165 6 8.388 6 11v3.159c0 .538-.214 1.055-.595 1.436L4 17h5m6 0v1a3 3 0 11-6 0v-1m6 0H9" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"></path>
              </svg>
              <span id="portal-notif-badge" class="portal-notif-badge" style="display: none;">0</span>
            </button>

            <div id="portal-notifications-dropdown" class="portal-notif-dropdown hidden">
              <div class="px-3.5 py-3 bg-slate-950/70 border-b border-slate-800 flex items-center justify-between">
                <div class="flex items-center gap-2">
                  <span class="text-xs font-bold text-white">Notifications</span>
                  <span id="portal-notif-count-pill" class="text-[10px] bg-teal-500/15 text-teal-300 font-semibold px-2 py-0.5 rounded-full border border-teal-500/30">Live</span>
                </div>
                <button id="portal-mark-read-btn" type="button" class="text-[11px] text-cyan-400 hover:text-cyan-300 font-semibold cursor-pointer">Mark all as read</button>
              </div>
              <div id="portal-notifications-list" class="max-h-72 overflow-y-auto divide-y divide-slate-800/80">
                <div class="py-6 px-4 text-center text-xs text-slate-400">Loading notifications...</div>
              </div>
              <div class="p-2 bg-slate-950/70 border-t border-slate-800 text-center">
                <a href="${alertsHref}" class="text-xs text-cyan-400 hover:text-cyan-300 font-semibold block py-1">View All Alerts &rarr;</a>
              </div>
            </div>
          </div>

          <!-- 4b. Theme Toggle (Icon-only Sun / Moon) -->
          <button id="portal-theme-toggle" type="button" class="portal-bell-btn portal-theme-btn" data-theme-toggle aria-label="Switch to Light Mode" title="Switch to Light Mode">
            <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 3v1m0 16v1m8.66-10h-1M4.34 12h-1m15.02 6.36l-.71-.71M6.34 6.34l-.71-.71m12.73 0l-.71.71M6.34 17.66l-.71.71M16 12a4 4 0 11-8 0 4 4 0 018 0z"></path>
            </svg>
          </button>

          <!-- 5. Live Time Indicator -->
          <div id="portal-sync-indicator-wrap" class="flex items-center">
            <div id="${syncAliasId}" class="flex items-center">
              <div id="${legacySyncId}" class="js-sync-indicator inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-emerald-500/10 border border-emerald-500/25 text-emerald-400 cursor-pointer select-none transition-all shadow-xs hover:bg-emerald-500/20" title="Data automatically refreshing every 5s • Click to sync now">
                <span data-sync-dot class="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
                <span data-sync-text id="${legacySyncTextId}">Live</span>
              </div>
            </div>
          </div>

          <!-- 6. User Profile Section -->
          <div id="portal-profile-container">
            <div id="portal-profile-trigger" class="portal-profile-trigger" role="button" tabindex="0" aria-haspopup="true" aria-expanded="false" title="${escapeHtml(profile.name)}">
              <div class="portal-profile-meta">
                <p id="portal-profile-name" class="portal-profile-name-text ${portal === 'doctor' ? 'doctor-profile-name' : 'nurse-profile-name'}">${escapeHtml(profile.name)}</p>
                <p id="portal-profile-subtitle" class="portal-profile-sub-text ${portal === 'doctor' ? 'doctor-profile-dept' : 'nurse-profile-ward'}">${escapeHtml(profile.subtitle)}</p>
                <div class="portal-profile-status-row">
                  <span id="portal-online-dot" class="portal-profile-status-dot ${isActive ? 'bg-emerald-400' : 'bg-rose-400'}"></span>
                  <span id="portal-online-label" class="portal-profile-status-label">${isActive ? 'Online' : 'Offline'}</span>
                </div>
              </div>
              <div id="portal-avatar-shell" class="portal-avatar-shell">
                ${renderProfileAvatarHtml(profile)}
                <span id="portal-avatar-online-dot" class="portal-avatar-online-dot ${isActive ? 'bg-emerald-500' : 'bg-rose-500'}"></span>
              </div>
              <svg id="portal-profile-chevron" class="w-4 h-4 text-slate-400 transition-transform duration-200 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M19 9l-7 7-7-7" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"></path>
              </svg>
            </div>

            <div id="portal-profile-dropdown" class="portal-profile-dropdown hidden">
              <div class="px-3 py-2.5 border-b border-slate-800 mb-1.5">
                <p id="portal-dropdown-name" class="text-xs font-bold text-white truncate">${escapeHtml(profile.name)}</p>
                <p id="portal-dropdown-email" class="text-[11px] text-slate-400 truncate mt-0.5">${escapeHtml(profile.email || profile.roleBadge)}</p>
                <div class="mt-2 flex flex-wrap items-center gap-1.5">
                  <span id="portal-dropdown-role-badge" class="inline-block text-[10px] bg-teal-500/15 text-teal-300 font-semibold px-2 py-0.5 rounded-full border border-teal-500/30">${escapeHtml(profile.roleBadge)}</span>
                  <span id="portal-dropdown-sub-badge" class="inline-block text-[10px] bg-blue-500/15 text-blue-300 font-semibold px-2 py-0.5 rounded-full border border-blue-500/30">${escapeHtml(profile.wardBadge)}</span>
                </div>
              </div>
              ${getDropdownMenuHtml(portal, profile)}
              <div class="border-t border-slate-800 my-1.5"></div>
              <button id="portal-signout-btn" type="button" class="portal-dropdown-logout">
                <span class="material-symbols-outlined text-[17px]">logout</span>
                <span>Sign Out</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    `;

    bindHeaderInteractions(portal);
    if (window.JeevanSetuTheme && typeof window.JeevanSetuTheme.updateToggleButtons === 'function') {
      window.JeevanSetuTheme.updateToggleButtons();
    }
    attachLiveTimeIndicator();
    fetchLiveNotifications();
    return header;
  }

  function handleSidebarToggle(event) {
    if (event) event.preventDefault();
    const portal = STATE.portal || detectPortal();
    if (portal === 'doctor' && typeof window.toggleMobileDoctorSidebar === 'function') {
      window.toggleMobileDoctorSidebar(event);
      return;
    }
    if (portal === 'nurse' && typeof window.toggleMobileNurseSidebar === 'function') {
      window.toggleMobileNurseSidebar(event);
      return;
    }
    // Generic safe fallback
    if (window.innerWidth > 1024) {
      document.body.classList.toggle(portal === 'doctor' ? 'doctor-sidebar-collapsed' : 'nurse-sidebar-collapsed');
    } else {
      document.body.classList.toggle('sidebar-mobile-open');
    }
  }

  function closeAllDropdowns() {
    const searchDd = document.getElementById('portal-search-results-dropdown');
    const notifDd = document.getElementById('portal-notifications-dropdown');
    const profDd = document.getElementById('portal-profile-dropdown');
    const chevron = document.getElementById('portal-profile-chevron');
    const trigger = document.getElementById('portal-profile-trigger');
    if (searchDd) searchDd.classList.add('hidden');
    if (notifDd) notifDd.classList.add('hidden');
    if (profDd) profDd.classList.add('hidden');
    if (chevron) chevron.classList.remove('rotate-180');
    if (trigger) trigger.setAttribute('aria-expanded', 'false');
  }

  function renderSearchSuggestions(portal) {
    const content = document.getElementById('portal-search-results-content');
    if (!content) return;

    const links =
      portal === 'doctor'
        ? [
          { label: 'My Patients', href: '../Doctor_my_patients/Doctor_my_patients.html', badge: 'P', cls: 'bg-teal-500/20 text-teal-300' },
          { label: 'Transfer DSS', href: '../Doctor_transfer_recommendations/Doctor_transfer_recommendations.html', badge: 'T', cls: 'bg-blue-500/20 text-blue-300' },
          { label: 'Pending Approvals', href: '../Doctor_pending_approvals/Doctor_pending_approvals.html', badge: 'A', cls: 'bg-amber-500/20 text-amber-300' },
          { label: 'EWS Trends', href: '../Doctor_ews_trends/Doctor_ews_trends.html', badge: 'E', cls: 'bg-purple-500/20 text-purple-300' }
        ]
        : [
          { label: 'Patient Monitoring', href: '../nurse_patient_monitoring/nurse_patient_monitoring.html', badge: 'M', cls: 'bg-teal-500/20 text-teal-300' },
          { label: 'Enter Vitals', href: '../Nurse_enter_vitals/Nurse_enter_vitals.html', badge: 'V', cls: 'bg-blue-500/20 text-blue-300' },
          { label: 'Nursing Notes', href: '../Nurse_nursing_notes/Nurse_nursing_notes.html', badge: 'N', cls: 'bg-emerald-500/20 text-emerald-300' },
          { label: 'Alerts & Tasks', href: '../Nurse_alerts/Nurse_alerts.html', badge: 'A', cls: 'bg-amber-500/20 text-amber-300' }
        ];

    content.innerHTML = `
      <div class="p-1.5">
        <p class="text-[10px] font-bold text-slate-400 uppercase tracking-wider mb-2 px-1.5">Quick Navigation</p>
        <div class="grid grid-cols-2 gap-1.5">
          ${links
        .map(
          item => `
              <a href="${item.href}" class="portal-search-item-row flex items-center gap-2 bg-slate-900/80 border border-slate-800 rounded-lg">
                <span class="w-6 h-6 rounded-md ${item.cls} flex items-center justify-center font-bold text-xs flex-shrink-0">${item.badge}</span>
                <span class="text-xs font-medium text-slate-200 truncate">${item.label}</span>
              </a>`
        )
        .join('')}
        </div>
      </div>
      <div class="pt-2 border-t border-slate-800 mt-1.5 flex items-center justify-between text-[10px] text-slate-400 px-2 pb-0.5">
        <span>Type patient name, UHID, ward or bed</span>
        <span>Esc to close</span>
      </div>
    `;
  }

  async function performPatientSearch(query, portal) {
    const content = document.getElementById('portal-search-results-content');
    if (!content) return;

    if (!query) {
      renderSearchSuggestions(portal);
      return;
    }

    content.innerHTML = `
      <div class="py-5 text-center text-slate-400 text-xs">
        Searching authorized patients...
      </div>
    `;

    try {
      const endpoint =
        portal === 'doctor'
          ? `/patients/search?q=${encodeURIComponent(query)}`
          : `/patients/nurse-search?q=${encodeURIComponent(query)}`;

      const res = await fetch(endpoint, {
        headers: getAuthHeaders(),
        credentials: 'include',
        cache: 'no-store'
      });

      if (res.status === 401 || res.status === 403) {
        content.innerHTML = `<div class="py-4 text-center text-xs text-rose-400">Session expired or unauthorized.</div>`;
        return;
      }

      const data = await res.json().catch(() => ({}));
      const rows = Array.isArray(data.data) ? data.data : [];

      if (!data.success || rows.length === 0) {
        content.innerHTML = `
          <div class="py-5 px-3 text-center text-slate-400">
            <p class="text-xs font-semibold text-slate-200">No matching patients found</p>
            <p class="text-[11px] text-slate-500 mt-0.5">No authorized patient matches "${escapeHtml(query)}"</p>
          </div>
        `;
        return;
      }

      const limited = rows.slice(0, 8);
      const listHtml = limited
        .map(p => {
          const score = p.ews_score ?? p.latest_ews ?? 0;
          const risk = String(p.risk_level || '').toLowerCase();
          const riskBadge =
            risk === 'critical' || risk === 'high' || score >= 5
              ? 'bg-rose-500/15 text-rose-300 border-rose-500/35'
              : risk === 'medium' || risk === 'moderate' || score >= 3
                ? 'bg-amber-500/15 text-amber-300 border-amber-500/35'
                : 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35';

          const targetUrl =
            portal === 'doctor'
              ? `../Doctor_patient_summary_ai/Doctor_patient_summary_ai.html?patient_id=${encodeURIComponent(p.patient_id)}`
              : `../nurse_patient_monitoring/nurse_patient_monitoring.html?patient_id=${encodeURIComponent(p.patient_id)}&patient=${encodeURIComponent(p.name || '')}`;

          const wardLabel = p.ward_name || p.ward_type || 'ICU';
          const bedLabel = p.bed_number || 'Unassigned';

          return `
            <a href="${targetUrl}" class="portal-search-item-row">
              <div class="flex items-center justify-between gap-2">
                <div class="flex items-center gap-2.5 min-w-0">
                  <div class="w-8 h-8 rounded-full bg-teal-500/20 text-teal-300 border border-teal-500/30 flex items-center justify-center font-bold text-xs flex-shrink-0">
                    ${escapeHtml((p.name || 'P').substring(0, 1).toUpperCase())}
                  </div>
                  <div class="min-w-0">
                    <p class="text-xs font-bold text-white truncate">${escapeHtml(p.name)} <span class="text-[10px] text-slate-400 font-mono font-normal">(${escapeHtml(p.patient_code || '')})</span></p>
                    <p class="text-[11px] text-slate-400 truncate mt-0.5">${escapeHtml(p.diagnosis || 'Clinical Observation')}</p>
                  </div>
                </div>
                <div class="text-right flex-shrink-0 space-y-1">
                  <span class="inline-block text-[10px] bg-slate-800 text-slate-200 font-medium px-2 py-0.5 rounded border border-slate-700">${escapeHtml(wardLabel)} • ${escapeHtml(bedLabel)}</span>
                  <span class="block text-[9px] font-bold px-1.5 py-0.5 rounded border uppercase text-center ${riskBadge}">EWS ${escapeHtml(score)}</span>
                </div>
              </div>
            </a>
          `;
        })
        .join('');

      content.innerHTML = `
        <div class="px-2 py-1 flex items-center justify-between">
          <span class="text-[10px] font-bold text-teal-300 uppercase tracking-wider">Authorized Patients (${limited.length})</span>
        </div>
        <div class="space-y-1">${listHtml}</div>
        <div class="pt-2 border-t border-slate-800 mt-1.5 flex items-center justify-between text-[10px] text-slate-400 px-2">
          <span>${limited.length} match(es)</span>
          <span>&uarr;&darr; navigate &middot; &crarr; open</span>
        </div>
      `;
    } catch (err) {
      console.warn('[Portal Header] Search error:', err);
      content.innerHTML = `<div class="py-4 text-center text-xs text-rose-400">Failed to load search results.</div>`;
    }
  }

  function openSearchDropdown(portal) {
    const searchDd = document.getElementById('portal-search-results-dropdown');
    const searchInput = document.getElementById('portal-global-search-input');
    if (!searchDd) return;
    searchDd.classList.remove('hidden');
    const q = searchInput ? searchInput.value.trim() : '';
    if (!q) {
      renderSearchSuggestions(portal);
    } else {
      performPatientSearch(q, portal);
    }
  }

  function formatTimeAgo(dateStr) {
    if (!dateStr) return 'Just now';
    try {
      const date = new Date(dateStr);
      const diffMs = Date.now() - date.getTime();
      const mins = Math.floor(diffMs / 60000);
      if (mins < 1) return 'Just now';
      if (mins < 60) return `${mins}m ago`;
      const hrs = Math.floor(mins / 60);
      if (hrs < 24) return `${hrs}h ago`;
      return `${Math.floor(hrs / 24)}d ago`;
    } catch (e) {
      return 'Recent';
    }
  }

  async function fetchLiveNotifications() {
    const token = getAuthToken();
    if (!token) return;

    try {
      const res = await fetch('/api/v1/notifications?limit=6', {
        headers: getAuthHeaders(),
        credentials: 'include',
        cache: 'no-store'
      });
      if (!res.ok) return;
      const data = await res.json().catch(() => ({}));
      if (!data.success) return;

      const unreadCount = typeof data.unread_count === 'number' ? data.unread_count : 0;
      STATE.latestUnreadCount = unreadCount;

      const badge = document.getElementById('portal-notif-badge');
      const countPill = document.getElementById('portal-notif-count-pill');
      const list = document.getElementById('portal-notifications-list');

      if (badge) {
        if (unreadCount > 0) {
          badge.textContent = unreadCount > 99 ? '99+' : String(unreadCount);
          badge.style.display = 'flex';
        } else {
          badge.style.display = 'none';
        }
      }

      if (countPill) {
        countPill.textContent = unreadCount > 0 ? `${unreadCount} Unread` : 'All caught up';
      }

      // Doctor sidebar uses notification badge; Nurse sidebar Alerts badge strictly reflects active clinical alerts
      const currentPortal = STATE.portal || detectPortal();
      if (currentPortal === 'doctor') {
        const docSideBadge = document.getElementById('sidebar-alerts-count');
        if (docSideBadge) {
          docSideBadge.textContent = unreadCount > 99 ? '99+' : String(unreadCount);
          docSideBadge.style.display = unreadCount > 0 ? 'inline-block' : 'none';
        }
      } else if (currentPortal === 'nurse' && !window.__nurseAlertsPageOwnsBadgeSync) {
        syncNurseSidebarAlertBadge();
      }

      if (!list) return;
      const notifs = Array.isArray(data.data) ? data.data : [];
      if (!notifs.length) {
        list.innerHTML = `
          <div class="py-7 px-4 text-center text-slate-400">
            <p class="text-xs font-semibold text-slate-200">No Notifications</p>
            <p class="text-[11px] text-slate-500 mt-0.5">All patient alerts and clinical updates are clear.</p>
          </div>
        `;
        return;
      }

      list.innerHTML = notifs
        .map(n => {
          const unread = !n.is_read;
          return `
            <div class="p-3 hover:bg-slate-800/70 transition-colors flex items-start gap-2.5 ${unread ? 'bg-teal-500/5' : ''}">
              ${unread ? '<span class="w-2 h-2 rounded-full bg-teal-400 flex-shrink-0 mt-1.5"></span>' : '<span class="w-2 h-2 flex-shrink-0"></span>'}
              <div class="flex-1 min-w-0">
                <p class="text-xs font-semibold text-white leading-tight">${escapeHtml(n.title || n.subject || 'Clinical Alert')}</p>
                <p class="text-[11px] text-slate-300 mt-0.5 leading-snug">${escapeHtml(n.message || n.body || '')}</p>
                <span class="text-[10px] text-slate-500 mt-1 block font-medium">${escapeHtml(formatTimeAgo(n.created_at))}</span>
              </div>
            </div>
          `;
        })
        .join('');
    } catch (e) { }
  }

  function updateNurseSidebarAlertBadge(activeCount) {
    if (typeof activeCount !== 'number' || Number.isNaN(activeCount) || activeCount < 0) return;
    STATE.latestNurseActiveAlertsCount = activeCount;
    const badgeEl = document.getElementById('nurse-sidebar-alerts-badge');
    if (!badgeEl) return;
    if (activeCount > 0) {
      badgeEl.textContent = activeCount > 99 ? '99+' : String(activeCount);
      badgeEl.style.display = 'inline-block';
    } else {
      badgeEl.textContent = '0';
      badgeEl.style.display = 'none';
    }
  }

  async function syncNurseSidebarAlertBadge(force = false) {
    const portal = STATE.portal || detectPortal();
    if (portal !== 'nurse') return null;
    const token = getPortalToken('nurse');
    if (!token) return null;
    if (STATE.alertsCountInFlight && !force) return STATE.alertsCountInFlight;

    STATE.alertsCountInFlight = (async () => {
      try {
        const res = await fetch('/alerts/api/count', {
          headers: { Accept: 'application/json', Authorization: `Bearer ${token}` },
          credentials: 'include',
          cache: 'no-store'
        });
        if (!res.ok) return null;
        const json = await res.json().catch(() => ({}));
        if (!json.success) return null;
        const activeCount = typeof json.total_active === 'number'
          ? json.total_active
          : (typeof json.count === 'number' ? json.count : 0);
        updateNurseSidebarAlertBadge(activeCount);
        return activeCount;
      } catch (e) {
        return null;
      } finally {
        STATE.alertsCountInFlight = null;
      }
    })();

    return STATE.alertsCountInFlight;
  }

  async function markAllNotificationsRead() {
    try {
      await fetch('/api/v1/notifications/read-all', {
        method: 'POST',
        headers: getAuthHeaders(),
        credentials: 'include'
      });
      await fetchLiveNotifications();
    } catch (e) { }
  }

  function attachLiveTimeIndicator() {
    if (!window.AutoRefreshManager) return;
    const target = document.getElementById('portal-sync-indicator-wrap');
    if (target) {
      window.AutoRefreshManager.attachIndicator(target);
    }
    if (!STATE.notificationsTimerAttached) {
      STATE.notificationsTimerAttached = true;
      window.AutoRefreshManager.start('portal_header_notifications', fetchLiveNotifications, 5000);
    }
  }

  function bindHeaderInteractions(portal) {
    const toggleBtn = document.getElementById('portal-sidebar-toggle');
    if (toggleBtn) {
      toggleBtn.addEventListener('click', handleSidebarToggle);
    }

    const searchInput = document.getElementById('portal-global-search-input');
    const searchDd = document.getElementById('portal-search-results-dropdown');
    if (searchInput) {
      searchInput.addEventListener('focus', () => openSearchDropdown(portal));
      searchInput.addEventListener('input', e => {
        const q = e.target.value.trim();
        window.dispatchEvent(new CustomEvent('jeevanSetuHeaderSearch', { detail: { query: q, portal } }));
        clearTimeout(STATE.searchTimer);
        STATE.searchTimer = setTimeout(() => {
          performPatientSearch(q, portal);
        }, 200);
      });
      searchInput.addEventListener('keydown', e => {
        const items = searchDd ? searchDd.querySelectorAll('.portal-search-item-row') : [];
        if (!items.length) return;
        let idx = Array.from(items).findIndex(el => el.classList.contains('portal-search-active'));
        if (e.key === 'ArrowDown') {
          e.preventDefault();
          if (idx >= 0) items[idx].classList.remove('portal-search-active');
          idx = (idx + 1) % items.length;
          items[idx].classList.add('portal-search-active');
          items[idx].scrollIntoView({ block: 'nearest' });
        } else if (e.key === 'ArrowUp') {
          e.preventDefault();
          if (idx >= 0) items[idx].classList.remove('portal-search-active');
          idx = (idx - 1 + items.length) % items.length;
          items[idx].classList.add('portal-search-active');
          items[idx].scrollIntoView({ block: 'nearest' });
        } else if (e.key === 'Enter' && idx >= 0 && items[idx]) {
          e.preventDefault();
          items[idx].click();
        }
      });
    }

    const notifBtn = document.getElementById('portal-notifications-btn');
    const notifDd = document.getElementById('portal-notifications-dropdown');
    if (notifBtn && notifDd) {
      notifBtn.addEventListener('click', e => {
        e.stopPropagation();
        const isHidden = notifDd.classList.contains('hidden');
        closeAllDropdowns();
        if (isHidden) {
          notifDd.classList.remove('hidden');
          fetchLiveNotifications();
        }
      });
    }

    const markReadBtn = document.getElementById('portal-mark-read-btn');
    if (markReadBtn) {
      markReadBtn.addEventListener('click', e => {
        e.stopPropagation();
        markAllNotificationsRead();
      });
    }

    const profileTrigger = document.getElementById('portal-profile-trigger');
    const profileDd = document.getElementById('portal-profile-dropdown');
    const chevron = document.getElementById('portal-profile-chevron');
    if (profileTrigger && profileDd) {
      const toggleProfileMenu = e => {
        if (e) e.stopPropagation();
        const isHidden = profileDd.classList.contains('hidden');
        closeAllDropdowns();
        if (isHidden) {
          profileDd.classList.remove('hidden');
          if (chevron) chevron.classList.add('rotate-180');
          profileTrigger.setAttribute('aria-expanded', 'true');
        }
      };
      profileTrigger.addEventListener('click', toggleProfileMenu);
      profileTrigger.addEventListener('keydown', e => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          toggleProfileMenu(e);
        }
      });
    }

    const signoutBtn = document.getElementById('portal-signout-btn');
    if (signoutBtn) {
      signoutBtn.addEventListener('click', e => {
        if (portal === 'doctor' && typeof window.handleDoctorLogout === 'function') {
          window.handleDoctorLogout(e);
        } else if (portal === 'nurse' && typeof window.logoutNurse === 'function') {
          window.logoutNurse(e);
        } else {
          localStorage.clear();
          sessionStorage.clear();
          window.location.href = '../../Login/Login.html';
        }
      });
    }

    if (!STATE.keyboardBound) {
      STATE.keyboardBound = true;
      document.addEventListener('keydown', e => {
        if ((e.ctrlKey || e.metaKey) && (e.key === 'k' || e.key === 'K')) {
          e.preventDefault();
          const input = document.getElementById('portal-global-search-input');
          if (input) {
            input.focus();
            input.select();
            openSearchDropdown(STATE.portal || detectPortal());
          }
        } else if (e.key === 'Escape') {
          closeAllDropdowns();
        }
      });
    }

    if (!STATE.clickOutsideBound) {
      STATE.clickOutsideBound = true;
      document.addEventListener('click', e => {
        const sc = document.getElementById('portal-search-container');
        const nc = document.getElementById('portal-notifications-container');
        const pc = document.getElementById('portal-profile-container');
        if (!sc?.contains(e.target) && !nc?.contains(e.target) && !pc?.contains(e.target)) {
          closeAllDropdowns();
        }
      });
    }
  }

  async function syncLivePortalProfile(force = false) {
    const portal = STATE.portal || detectPortal();
    if (!portal) return null;

    if (STATE.syncPromise && !force) {
      return STATE.syncPromise;
    }

    const token = getPortalToken(portal);
    if (!token) {
      clearPortalSession(portal);
      if (!(window.location.pathname || '').toLowerCase().includes('login')) {
        window.location.href = '../../Login/Login.html';
      }
      return null;
    }

    STATE.syncPromise = (async () => {
      try {
        const res = await fetch('/api/v1/auth/me', {
          headers: { Accept: 'application/json', Authorization: `Bearer ${token}` },
          credentials: 'same-origin',
          cache: 'no-store'
        });
        if (res.status === 401 || res.status === 403) {
          clearPortalSession(portal);
          if (!(window.location.pathname || '').toLowerCase().includes('login')) {
            window.location.href = '../../Login/Login.html';
          }
          return null;
        }
        if (!res.ok) return null;
        const json = await res.json().catch(() => ({}));
        if (!json.success || !json.data) return null;

        const user = json.data;
        const userRole = (user.role || '').toLowerCase();
        // Strictly reject cross-role identities (never accept 'admin' as Doctor header)
        if (userRole !== portal) {
          clearPortalSession(portal);
          if (!(window.location.pathname || '').toLowerCase().includes('login')) {
            window.location.href = '../../Login/Login.html';
          }
          return null;
        }

        STATE.user = user;
        persistCanonicalUser(user, portal);
        applyPortalProfileToDOM(user);
        window.dispatchEvent(new CustomEvent('jeevanSetuProfileSynced', { detail: { user, portal } }));
        return user;
      } catch (e) {
        console.warn('[Portal Header] Profile sync warning:', e);
        return null;
      } finally {
        STATE.syncPromise = null;
      }
    })();

    return STATE.syncPromise;
  }

  window.addEventListener('load', () => {
    // Re-apply canonical profile after all page-level DOMContentLoaded handlers finish
    if (STATE.user) {
      applyPortalProfileToDOM(STATE.user);
    } else {
      syncLivePortalProfile();
    }
  });

  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') {
      syncLivePortalProfile(true);
    }
  });

  window.addEventListener('jeevanSetuProfileUpdated', () => {
    syncLivePortalProfile(true);
  });

  window.addEventListener('jeevanSetuAlertsUpdated', (ev) => {
    const detail = (ev && ev.detail) || {};
    if (typeof detail.activeCount === 'number') {
      updateNurseSidebarAlertBadge(detail.activeCount);
    } else if ((STATE.portal || detectPortal()) === 'nurse' && !window.__nurseAlertsPageOwnsBadgeSync) {
      syncNurseSidebarAlertBadge(true);
    }
  });

  window.JeevanSetuPortalHeader = {
    __initialized: true,
    detectPortal,
    getPortalToken,
    clearPortalSession,
    parseJwtPayload,
    renderCommonHeader,
    persistCanonicalUser,
    applyPortalProfileToDOM,
    syncLivePortalProfile,
    fetchLiveNotifications,
    updateNurseSidebarAlertBadge,
    syncNurseSidebarAlertBadge,
    getLatestNurseActiveAlertsCount: () => STATE.latestNurseActiveAlertsCount,
    attachLiveTimeIndicator,
    getStoredPortalUser
  };
})();
