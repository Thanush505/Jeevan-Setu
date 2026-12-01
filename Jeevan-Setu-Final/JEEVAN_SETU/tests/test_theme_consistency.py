import unittest
from pathlib import Path


class ThemeConsistencyTests(unittest.TestCase):
    FRONTEND_ROOT = Path(__file__).resolve().parent.parent.parent / 'Jeevan_setu_frontend'

    def test_theme_css_has_centralized_tokens_and_all_light_mode_overrides(self):
        theme_css = (self.FRONTEND_ROOT / 'static' / 'css' / 'theme.css').read_text(encoding='utf-8')

        # Centralized CSS tokens
        for token in (
            '--js-bg-app:',
            '--js-bg-secondary:',
            '--js-bg-surface:',
            '--js-bg-card:',
            '--js-bg-elevated:',
            '--js-bg-sidebar:',
            '--js-bg-header:',
            '--js-text-primary:',
            '--js-text-secondary:',
            '--js-text-muted:',
            '--js-border-subtle:',
            '--js-input-bg:',
            '--js-modal-bg:',
        ):
            self.assertIn(token, theme_css)

        # Every dark hex prefix used across portals must have an html.light override
        for hex_prefix in (
            'bg-[#02', 'bg-[#07', 'bg-[#08', 'bg-[#09', 'bg-[#0a', 'bg-[#0b',
            'bg-[#0c', 'bg-[#0d', 'bg-[#0e', 'bg-[#0f', 'bg-[#11', 'bg-[#13',
        ):
            self.assertIn(hex_prefix, theme_css, f'Missing light-mode override for {hex_prefix}')

        # Clinical Assistant & Simulator & Vitals specific light-mode selectors
        for selector in (
            '#right-chatbot-column',
            '#chat-messages',
            '#quick-actions-bar',
            '#split-panel-divider',
            '.chat-bubble-doctor',
            '#welcome-patient-picks-box',
            '#chat-input',
            '#patient-dropdown-menu',
            '.vital-input-card',
            '.navy-surface',
            '.navy-subsurface',
            '.telemetry-tile',
            '.audit-surface',
            '.audit-subcard',
            '.console-surface',
            '.console-subcard',
            '.kpi-tile',
            'bg-slate-850',
            'from-[#0f',
            '.sim-patient-card',
        ):
            self.assertIn(selector, theme_css)

        # Tinted dark badge overrides
        for badge in ('bg-blue-900', 'bg-blue-950', 'bg-indigo-950', 'bg-cyan-950', 'bg-emerald-950', 'bg-amber-950', 'bg-rose-950', 'bg-purple-950'):
            self.assertIn(badge, theme_css)

    def test_theme_manager_and_portal_header_load_cache_busted_theme_css(self):
        tm = (self.FRONTEND_ROOT / 'static' / 'js' / 'theme_manager.js').read_text(encoding='utf-8')
        ph = (self.FRONTEND_ROOT / 'static' / 'js' / 'portal_header.js').read_text(encoding='utf-8')
        self.assertIn('/static/css/theme.css?v=20261125c', tm)
        self.assertIn('/static/css/theme.css?v=20261125c', ph)
        self.assertIn('window.JeevanSetuTheme', tm)
        self.assertIn("localStorage.getItem(STORAGE_KEY)", tm)


if __name__ == '__main__':
    unittest.main()
