import logging
import os
import sys
import tempfile
import threading
import types
import unittest
from unittest import mock

import whispertyper_win  # noqa: F401
import cloud_asr
import cloud_polish
from whispertyper_win import config, pipeline


def _load_app_module_portable():
    """Import whispertyper_win.app on any OS by stubbing Win32-only winio/ui/wintypes."""
    if 'whispertyper_win.app' in sys.modules:
        return sys.modules['whispertyper_win.app']

    fake_winio = types.ModuleType('whispertyper_win.winio')
    fake_winio.KeyboardHook = lambda cb: types.SimpleNamespace(run=lambda: None, stop=lambda: None)
    fake_winio.send_mask_then_release = lambda vk: None
    fake_winio.describe_focus = lambda: 'test_window'
    fake_winio.set_clipboard = lambda text: True

    fake_ui_mod = types.ModuleType('whispertyper_win.ui')

    class DummyUI:
        def __init__(self):
            self.calls = []

        def call(self, fn, *args):
            self.calls.append((fn, args))

        def show_status(self, kind):
            pass

        def show_result(self, text, reason, warning=None):
            pass

        def ask_key(self, on_key):
            pass

        def ask_groq_key(self, on_key):
            pass

        def run(self):
            pass

        def quit(self):
            pass

    fake_ui_mod.UI = DummyUI

    saved = {}
    for mod_name, mod_obj in (('whispertyper_win.winio', fake_winio),
                              ('whispertyper_win.ui', fake_ui_mod)):
        saved[mod_name] = sys.modules.get(mod_name)
        sys.modules[mod_name] = mod_obj
    try:
        # ctypes.wintypes works on Python across platforms, only WinDLL fails if called.
        import importlib
        return importlib.import_module('whispertyper_win.app')
    except Exception:
        for mod_name, prev in saved.items():
            if prev is None:
                sys.modules.pop(mod_name, None)
            else:
                sys.modules[mod_name] = prev
        raise


class FakeMenuItem:
    def __init__(self, text, action, checked=None, radio=False, enabled=True, visible=True):
        self._text = text
        self._visible = visible
        self.action = action
        self.checked = checked
        self.radio = radio
        self._enabled = enabled

    @property
    def text(self):
        return self._text(self) if callable(self._text) else self._text

    @property
    def enabled(self):
        return self._enabled(self) if callable(self._enabled) else bool(self._enabled)

    @property
    def visible(self):
        return self._visible(self) if callable(self._visible) else bool(self._visible)


class FakeMenu:
    SEPARATOR = '---'

    def __init__(self, *items):
        self.items = items


class FakePystray:
    MenuItem = FakeMenuItem
    Menu = FakeMenu

    class Icon:
        def __init__(self, name, icon, title, menu):
            self.name = name
            self.icon = icon
            self.title = title
            self.menu = menu


class DiagnosticLogFormatTests(unittest.TestCase):
    def test_format_asr_log_records_engine_and_segment_counts_without_text(self):
        secret_text = '機密對話內容不能出現在紀錄'
        res = pipeline.WinTranscribeResult(
            text=secret_text, engine='groq:whisper-large-v3', fallback=False,
            raw_segments=4, dropped_segments=1, vocab=None)
        line = pipeline.format_asr_log(3.25, res, 0.64)
        self.assertIn('3.2s audio -> %d chars in 0.6s' % len(secret_text), line)
        self.assertIn('engine=groq:whisper-large-v3', line)
        self.assertIn('segments=4', line)
        self.assertIn('dropped=1', line)
        self.assertNotIn(secret_text, line)

    def test_format_polish_log_records_polish_engine_without_text(self):
        secret_text = '整理後的私人訊息'
        line = pipeline.format_polish_log('ai', secret_text, 0.38, 'groq:qwen/qwen3.8-27b', None)
        self.assertIn('mode=ai -> %d chars in 0.4s' % len(secret_text), line)
        self.assertIn('polish=groq:qwen/qwen3.8-27b', line)
        self.assertNotIn('(fallback)', line)
        self.assertNotIn(secret_text, line)

        fb = pipeline.format_polish_log('ai', secret_text, 0.12, 'rules', 'Groq 潤飾未回應')
        self.assertIn('polish=rules (fallback)', fb)
        self.assertNotIn(secret_text, fb)

    def test_describe_active_asr_reflects_setting_and_key(self):
        self.assertEqual(
            pipeline.describe_active_asr('groq', True, 'large-v3-turbo · 顯示卡'),
            'Groq %s（雲端）' % cloud_asr.DEFAULT_MODEL)
        self.assertEqual(
            pipeline.describe_active_asr('groq', False, 'large-v3-turbo · 顯示卡'),
            'large-v3-turbo · 顯示卡')
        self.assertEqual(
            pipeline.describe_active_asr('local', True, 'large-v3-turbo · 顯示卡'),
            'large-v3-turbo · 顯示卡')


class AppIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env_patch = mock.patch.dict(os.environ, {'WHISPERTYPER_HOME': self.tmp.name})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        os.environ.pop('GROQ_API_KEY', None)
        os.environ.pop('DEEPSEEK_API_KEY', None)
        os.environ.pop('WHISPERTYPER_NO_CLOUD', None)
        self.app_mod = _load_app_module_portable()

    def _make_app(self):
        app = self.app_mod.App()
        app._icon_image = lambda: 'img'
        app.notifications = []
        app.notify = lambda title, msg: app.notifications.append((title, msg))
        app.pasted = []
        app.output = lambda text, warning: (
            app.pasted.append((text, warning)),
            app.notifications.append(('已貼上（規則整理）', warning)) if warning else None,
        )
        app.model = types.SimpleNamespace(
            transcribe=lambda *a, **kw: ([
                types.SimpleNamespace(text='万里长城', avg_logprob=-0.2,
                                      compression_ratio=1.1, no_speech_prob=0.05),
                types.SimpleNamespace(text='雜訊', avg_logprob=-1.6,
                                      compression_ratio=1.1, no_speech_prob=0.05),
            ], None))
        app.model_ready.set()
        return app

    def test_work_offline_fallback_uses_local_and_rules_and_notifies_without_leaking_key(self):
        secret_key = 'gsk_' + 'a' * 52
        with open(os.path.join(self.tmp.name, 'groq.key'), 'w', encoding='utf-8') as f:
            f.write(secret_key)
        app = self._make_app()
        records = []
        handler = logging.Handler()
        handler.emit = lambda rec: records.append(rec.getMessage())
        self.app_mod.log.addHandler(handler)
        self.app_mod.log.setLevel(logging.INFO)
        self.addCleanup(self.app_mod.log.removeHandler, handler)

        with mock.patch.object(cloud_asr, 'groq_transcribe', return_value=None), \
             mock.patch.object(cloud_polish, 'groq_polish', return_value=None):
            app.session.toggle(0.0)
            app.session.toggle(1.0)
            app._work([0.1] * 16000)

        self.assertEqual(len(app.pasted), 1)
        text, warning = app.pasted[0]
        # Single conversion: 万里长城 -> 萬里長城 (not 萬裡長城)
        self.assertEqual(text, '萬里長城')
        self.assertIsNotNone(warning)
        self.assertIn('本機辨識', warning)
        self.assertIn('規則整理', warning)
        self.assertTrue(app.notifications)
        joined_logs = '\n'.join(records)
        self.assertIn('engine=local(fallback)', joined_logs)
        self.assertIn('segments=2', joined_logs)
        self.assertIn('dropped=1', joined_logs)
        self.assertIn('polish=rules (fallback)', joined_logs)
        self.assertNotIn('萬里長城', joined_logs)
        self.assertNotIn(secret_key, joined_logs)
        for title, msg in app.notifications:
            self.assertNotIn(secret_key, title + (msg or ''))

    def test_save_groq_key_deduplicates_double_paste_and_hides_key_on_error(self):
        app = self._make_app()
        valid = 'gsk_' + 'b' * 52
        saved = {}
        with mock.patch.object(config, 'save_groq_key', side_effect=lambda k: saved.setdefault('k', k)):
            app._save_groq_key(valid + valid)
        self.assertEqual(saved['k'], valid)
        self.assertTrue(any('Groq 金鑰已儲存' in t for t, _ in app.notifications))

        app.notifications.clear()
        with mock.patch.object(config, 'save_groq_key',
                               side_effect=RuntimeError('Could not save the key to the credential store (OSError)')):
            app._save_groq_key(valid)
        for title, msg in app.notifications:
            self.assertNotIn(valid, title + (msg or ''))

    def test_tray_menu_switches_asr_and_polish_even_while_recording_or_busy(self):
        # PROVIDERS-SPEC §6: the ASR/polish radio items and key items moved into 「服務與金鑰…」.
        app = self._make_app()
        with mock.patch.dict(sys.modules, {'pystray': FakePystray}):
            icon = app._build_tray()
        by_text = {it.text: it for it in icon.menu.items if isinstance(it, FakeMenuItem)}
        settings = by_text['設定'].action  # S13: the keys window lives in the 「設定」 submenu
        by_text.update({it.text: it for it in settings.items if isinstance(it, FakeMenuItem)})
        self.assertIn('服務與金鑰…', by_text)
        for gone in ('辨識：Groq（雲端）', '辨識：本機', '潤飾：Groq', '潤飾：DeepSeek', '設定 Groq 金鑰…'):
            self.assertNotIn(gone, by_text)

        # Switching ASR & polish through the window stays allowed while recording or busy.
        adapter = app.providers_adapter
        for state in ('recording', 'busy'):
            app.session.state = state
            adapter.select_asr('local')
            self.assertEqual(config.get_asr(), 'local')
            adapter.select_polish('deepseek')
            self.assertEqual(config.get_polish(), 'deepseek')
            self.assertEqual(adapter.state()['asr'], 'local')
            self.assertEqual(adapter.state()['polish'], 'deepseek')
            adapter.select_asr('groq')
            adapter.select_polish('groq')


if __name__ == '__main__':
    unittest.main()
