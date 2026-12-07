import io
import logging
import os
import tempfile
import types
import unittest
import urllib.error
from unittest import mock

import numpy as np

import cloud_asr
import cloud_polish
import key_rejection
from tests.test_app_groq import _load_app_module_portable


def http_error(code):
    return urllib.error.HTTPError('https://example.invalid', code, 'err', {}, io.BytesIO(b'{}'))


def raiser(error):
    def opener(request, timeout=None):
        raise error
    return opener


REAL_GROQ_TRANSCRIBE = cloud_asr.groq_transcribe
REAL_GROQ_POLISH = cloud_polish.groq_polish


def speech_like(seconds=1.0):
    t = np.arange(int(16000 * seconds)) / 16000
    return (0.07 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


class AppKeyRejectedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = tmp.name
        env = mock.patch.dict(os.environ, {'WHISPERTYPER_HOME': tmp.name})
        env.start()
        self.addCleanup(env.stop)
        for name in ('GROQ_API_KEY', 'DEEPSEEK_API_KEY', 'WHISPERTYPER_NO_CLOUD'):
            os.environ.pop(name, None)
        self.secret_key = 'gsk_' + 'a' * 52
        with open(os.path.join(tmp.name, 'groq.key'), 'w', encoding='utf-8') as f:
            f.write(self.secret_key)
        self.app_mod = _load_app_module_portable()
        app = self.app_mod.App()
        app._icon_image = lambda: 'img'
        app.notifications, app.pasted = [], []
        app.notify = lambda title, msg: app.notifications.append((title, msg))
        app.output = lambda text, warning: app.pasted.append((text, warning))
        app._refresh_tray = lambda: None
        app.model = types.SimpleNamespace(
            transcribe=lambda *a, **kw: ([types.SimpleNamespace(
                text='我明天下午開會討論預算', avg_logprob=-0.2,
                compression_ratio=1.1, no_speech_prob=0.05)], None))
        app.model_ready.set()
        self.app = app
        self.records = []
        handler = logging.Handler()
        handler.emit = lambda rec: self.records.append(rec.getMessage())
        self.app_mod.log.addHandler(handler)
        self.app_mod.log.setLevel(logging.INFO)
        self.addCleanup(self.app_mod.log.removeHandler, handler)

    def work(self, asr_error=None, polish_error=None):
        """One utterance; the cloud functions are the real ones over a failing opener."""
        def groq_asr(path, key, **kwargs):
            kwargs['opener'] = raiser(asr_error or TimeoutError('slow'))
            return REAL_GROQ_TRANSCRIBE(path, key, **kwargs)

        def groq_polish(text, key, **kwargs):
            kwargs['opener'] = raiser(polish_error or TimeoutError('slow'))
            return REAL_GROQ_POLISH(text, key, **kwargs)
        with mock.patch.object(self.app_mod, 'SPEECH_DETECTOR', lambda audio: [{'start': 0, 'end': len(audio)}]), \
             mock.patch.object(cloud_asr, 'groq_transcribe', groq_asr), \
             mock.patch.object(cloud_polish, 'groq_polish', groq_polish):
            self.app.session.toggle(0.0)
            self.app.session.toggle(1.0)
            self.app._work(speech_like())

    def key_notices(self):
        return [n for n in self.app.notifications if '金鑰失效' in n[1]]

    def test_rejected_groq_asr_key_notifies_once_over_two_utterances(self):
        self.work(asr_error=http_error(401))
        self.work(asr_error=http_error(403))
        notices = self.key_notices()
        self.assertEqual(len(notices), 1)
        self.assertEqual(notices[0][1], key_rejection.message('groq', 'asr'))
        self.assertEqual(len(self.app.pasted), 2)  # local fallback still delivers

    def test_rejected_asr_is_not_described_as_no_response(self):
        self.work(asr_error=http_error(401))
        for text, warning in self.app.pasted:
            self.assertNotIn('雲端辨識未回應', warning or '')

    def test_unreachable_asr_still_says_no_response_and_has_no_key_notice(self):
        for error in (TimeoutError('slow'), urllib.error.URLError('down'), http_error(500)):
            self.work(asr_error=error)
        self.assertEqual(self.key_notices(), [])
        self.assertIn('Groq 雲端辨識未回應', self.app.pasted[-1][1])

    def test_saving_a_new_groq_key_re_arms_the_notice(self):
        self.work(asr_error=http_error(401))
        with mock.patch.object(self.app_mod.config, 'save_groq_key'):
            self.app._save_groq_key(self.secret_key)
        self.work(asr_error=http_error(401))
        self.assertEqual(len(self.key_notices()), 2)

    def test_failed_save_does_not_re_arm(self):
        self.work(asr_error=http_error(401))
        with mock.patch.object(self.app_mod.config, 'save_groq_key', side_effect=OSError('nope')):
            self.app._save_groq_key(self.secret_key)
        self.work(asr_error=http_error(401))
        self.assertEqual(len(self.key_notices()), 1)

    def test_rejected_groq_polish_notifies_once(self):
        self.work(polish_error=http_error(401))
        self.work(polish_error=http_error(401))
        notices = [n for n in self.key_notices() if '規則整理' in n[1]]
        self.assertEqual(len(notices), 1)
        self.assertEqual(notices[0][1], key_rejection.message('groq', 'polish'))

    def test_rejected_deepseek_polish_notifies_once_and_save_key_re_arms(self):
        with open(os.path.join(self.home, 'deepseek.key'), 'w', encoding='utf-8') as f:
            f.write('sk-test')
        cfg = self.app_mod.config
        with mock.patch.object(cfg, 'get_polish', lambda: 'deepseek'), \
             mock.patch.object(cfg, 'get_asr', lambda: 'local'), \
             mock.patch.object(self.app_mod.pipeline, '_call_deepseek',
                               side_effect=http_error(401)):
            self.work()
            self.work()
            self.assertEqual(len(self.key_notices()), 1)
            self.assertEqual(self.key_notices()[0][1], key_rejection.message('deepseek', 'polish'))
            with mock.patch.object(cfg, 'save_key'):
                self.app._save_key('sk-new')
            self.work()
        self.assertEqual(len(self.key_notices()), 2)

    def test_unreachable_deepseek_polish_has_no_key_notice(self):
        with open(os.path.join(self.home, 'deepseek.key'), 'w', encoding='utf-8') as f:
            f.write('sk-test')
        cfg = self.app_mod.config
        with mock.patch.object(cfg, 'get_polish', lambda: 'deepseek'), \
             mock.patch.object(cfg, 'get_asr', lambda: 'local'), \
             mock.patch.object(self.app_mod.pipeline, '_call_deepseek', side_effect=TimeoutError('slow')):
            self.work()
        self.assertEqual(self.key_notices(), [])

    def test_rejection_is_still_reported_when_the_local_fallback_then_crashes(self):
        def crash(*a, **kw):
            raise RuntimeError('decoder crashed')
        self.app.model = types.SimpleNamespace(transcribe=crash)
        self.work(asr_error=http_error(401))
        self.work(asr_error=http_error(401))
        notices = self.key_notices()
        self.assertEqual(len(notices), 1)
        self.assertEqual(notices[0][1], key_rejection.message('groq', 'asr'))

    def test_crash_without_rejection_has_no_key_notice(self):
        def crash(*a, **kw):
            raise RuntimeError('decoder crashed')
        self.app.model = types.SimpleNamespace(transcribe=crash)
        self.work(asr_error=TimeoutError('slow'))
        self.assertEqual(self.key_notices(), [])

    def test_failed_deepseek_key_save_does_not_re_arm(self):
        with open(os.path.join(self.home, 'deepseek.key'), 'w', encoding='utf-8') as f:
            f.write('sk-test')
        cfg = self.app_mod.config
        with mock.patch.object(cfg, 'get_polish', lambda: 'deepseek'), \
             mock.patch.object(cfg, 'get_asr', lambda: 'local'), \
             mock.patch.object(self.app_mod.pipeline, '_call_deepseek',
                               side_effect=http_error(401)):
            self.work()
            with mock.patch.object(cfg, 'save_key', side_effect=OSError('nope')):
                self.app._save_key('sk-new')
            self.work()
        self.assertEqual(len(self.key_notices()), 1)

    def test_log_line_has_vendor_and_stage_but_never_the_key(self):
        self.work(asr_error=http_error(401))
        self.assertIn('key rejected: groq (asr)', self.records)
        for line in self.records:
            self.assertNotIn(self.secret_key, line)


    def test_ai_polish_disabled_warning_is_shown_once_per_run(self):
        warning = 'AI 潤飾已在設定中關閉，只做規則整理。'
        self.assertTrue(self.app._should_warn(warning))
        self.assertFalse(self.app._should_warn(warning))
        self.assertTrue(self.app._should_warn('Groq 雲端辨識未回應'))
        self.assertTrue(self.app._should_warn('Groq 雲端辨識未回應'))


if __name__ == '__main__':
    unittest.main()
