/**
 * theme_manager.js — Unified Dark / Light Theme Controller for Jeevan Setu
 *
 * - Single source of truth in localStorage ('jeevan_setu_theme': 'dark' | 'light').
 * - Keeps <link id="jeevan-theme-css"> at the end of <head> so dynamically injected
 *   portal styles (admin_navigation.js, doctor_sidebar.js, nurse_navigation.js) never
 *   override theme rules.
 * - Uses capture-phase delegated click handling so [data-theme-toggle] works reliably
 *   even inside headers with stopPropagation() handlers.
 */
(function () {
  if (window.JeevanSetuTheme && window.JeevanSetuTheme.__initialized) {
    window.JeevanSetuTheme.ensureStylesheetOrder();
    window.JeevanSetuTheme.updateToggleButtons();
    return;
  }

  var STORAGE_KEY = 'jeevan_setu_theme';

  var SUN_ICON_SVG =
    '<svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">' +
    '<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" ' +
    'd="M12 3v1m0 16v1m8.66-10h-1M4.34 12h-1m15.02 6.36l-.71-.71M6.34 6.34l-.71-.71m12.73 0l-.71.71M6.34 17.66l-.71.71M16 12a4 4 0 11-8 0 4 4 0 018 0z"></path>' +
    '</svg>';

  var MOON_ICON_SVG =
    '<svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">' +
    '<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" ' +
    'd="M21 12.79A9 9 0 1111.21 3 7 7 0 0021 12.79z"></path>' +
    '</svg>';

  var _reordering = false;

  function ensureStylesheetOrder() {
    try {
      var head = document.head || document.getElementsByTagName('head')[0];
      if (!head || _reordering) return;
      _reordering = true;
      var link = document.getElementById('jeevan-theme-css');
      if (!link) {
        link = document.createElement('link');
        link.id = 'jeevan-theme-css';
        link.rel = 'stylesheet';
        link.href = '/static/css/theme.css?v=20261125c';
        head.appendChild(link);
      } else if (head.lastElementChild !== link) {
        head.appendChild(link);
      }
    } catch (_) {
    } finally {
      _reordering = false;
    }
  }

  function getDefaultTheme() {
    var root = document.documentElement;
    if (root && root.getAttribute('data-default-theme')) {
      return root.getAttribute('data-default-theme') === 'light' ? 'light' : 'dark';
    }
    var path = (window.location.pathname || '').toLowerCase();
    if (path.indexOf('/attendant/') !== -1 && !root.classList.contains('dark')) {
      return 'light';
    }
    return 'dark';
  }

  function getSavedTheme() {
    try {
      var v = localStorage.getItem(STORAGE_KEY);
      if (v === 'light' || v === 'dark') return v;
    } catch (_) { }
    return null;
  }

  function getTheme() {
    return getSavedTheme() || getDefaultTheme();
  }

  function syncCharts(theme) {
    try {
      if (!window.Chart || !window.Chart.instances) return;
      var isLight = theme === 'light';
      var tickColor = isLight ? '#475569' : '#94a3b8';
      var gridColor = isLight ? 'rgba(148, 163, 184, 0.25)' : 'rgba(51, 65, 85, 0.45)';
      var legendColor = isLight ? '#334155' : '#cbd5e1';

      var instances = window.Chart.instances;
      var list = Array.isArray(instances)
        ? instances
        : (typeof instances.values === 'function' ? Array.from(instances.values()) : Object.values(instances));

      list.forEach(function (chart) {
        if (!chart || !chart.options) return;
        if (chart.options.scales) {
          Object.keys(chart.options.scales).forEach(function (key) {
            var sc = chart.options.scales[key];
            if (!sc) return;
            if (sc.ticks) sc.ticks.color = tickColor;
            if (sc.grid) sc.grid.color = gridColor;
          });
        }
        if (chart.options.plugins && chart.options.plugins.legend && chart.options.plugins.legend.labels) {
          chart.options.plugins.legend.labels.color = legendColor;
        }
        if (typeof chart.update === 'function') {
          chart.update('none');
        }
      });
    } catch (_) { }
  }

  function updateToggleButtons(theme) {
    var activeTheme = theme || (document.documentElement.classList.contains('light') ? 'light' : 'dark');
    var isLight = activeTheme === 'light';
    var label = isLight ? 'Switch to Dark Mode' : 'Switch to Light Mode';
    var iconHtml = isLight ? MOON_ICON_SVG : SUN_ICON_SVG;

    var buttons = document.querySelectorAll('[data-theme-toggle]');
    buttons.forEach(function (btn) {
      btn.innerHTML = iconHtml;
      btn.setAttribute('aria-label', label);
      btn.setAttribute('title', label);
      btn.setAttribute('aria-pressed', isLight ? 'true' : 'false');
      btn.setAttribute('data-active-theme', activeTheme);
    });
  }

  function applyTheme(theme, persist) {
    var resolved = theme === 'light' ? 'light' : 'dark';
    var root = document.documentElement;
    if (root) {
      root.classList.remove('dark', 'light');
      root.classList.add(resolved);
      root.setAttribute('data-theme', resolved);
      root.style.colorScheme = resolved;
    }

    if (persist) {
      try {
        localStorage.setItem(STORAGE_KEY, resolved);
      } catch (_) { }
    }

    ensureStylesheetOrder();
    updateToggleButtons(resolved);
    syncCharts(resolved);

    try {
      window.dispatchEvent(new CustomEvent('jeevan-theme-change', { detail: { theme: resolved } }));
    } catch (_) { }

    return resolved;
  }

  function toggleTheme() {
    var current = document.documentElement.classList.contains('light') ? 'light' : 'dark';
    var next = current === 'light' ? 'dark' : 'light';
    return applyTheme(next, true);
  }

  // Keep theme.css last in <head> when portal JS injects <style> blocks
  if (typeof MutationObserver !== 'undefined' && document.head) {
    var headObserver = new MutationObserver(function (mutations) {
      for (var i = 0; i < mutations.length; i++) {
        if (mutations[i].addedNodes && mutations[i].addedNodes.length > 0) {
          ensureStylesheetOrder();
          break;
        }
      }
    });
    headObserver.observe(document.head, { childList: true });
  }

  // Apply immediately on script load
  applyTheme(getTheme(), false);

  // Enable smooth transitions only after first paint to prevent load flicker
  if (typeof requestAnimationFrame === 'function') {
    requestAnimationFrame(function () {
      requestAnimationFrame(function () {
        document.documentElement.classList.add('theme-transitions-ready');
      });
    });
  } else {
    document.documentElement.classList.add('theme-transitions-ready');
  }

  // Capture-phase delegated click handler works across all portals & dynamically rendered headers
  document.addEventListener('click', function (e) {
    var btn = e.target && e.target.closest ? e.target.closest('[data-theme-toggle]') : null;
    if (!btn) return;
    e.preventDefault();
    toggleTheme();
  }, true);

  // Sync across open tabs/windows
  window.addEventListener('storage', function (e) {
    if (e.key === STORAGE_KEY && (e.newValue === 'light' || e.newValue === 'dark')) {
      applyTheme(e.newValue, false);
    }
  });

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () {
      ensureStylesheetOrder();
      updateToggleButtons();
    });
  }

  window.JeevanSetuTheme = {
    __initialized: true,
    STORAGE_KEY: STORAGE_KEY,
    getTheme: getTheme,
    setTheme: function (t) { return applyTheme(t, true); },
    toggleTheme: toggleTheme,
    updateToggleButtons: updateToggleButtons,
    ensureStylesheetOrder: ensureStylesheetOrder,
    syncCharts: syncCharts
  };
})();
