import os
import tempfile
import types
import unittest
from unittest import mock

import whispertyper_win  # noqa: F401
import cloud_polish
import translation
from whispertyper_win import config

from tests.test_app_groq import _load_app_module_portable

ZH = '我明天開會討論預算'
EN = 'I have a meeting tomorrow to discuss the budget.'


class _AppBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {'WHISPERTYPER_HOME': self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ('GROQ_API_KEY', 'DEEPSEEK_API_KEY', 'WHISPERTYPER_NO_CLOUD'):
            os.environ.pop(name, None)
        with open(os.path.join(self.tmp.name, 'groq.key'), 'w', encoding='utf-8') as f:
            f.write('gsk_' + 'a' * 52)
        config.set_asr('local')
        self.app_mod = _load_app_module_portable()
        app = self.app_mod.App()
        app._icon_image = lambda: 'img'
        app.notifications = []
        app.notify = lambda title, msg: app.notifications.append((title, msg))
        app.pasted = []
        app.output = lambda text, warning: app.pasted.append((text, warning))
        app.model = types.SimpleNamespace(
            transcribe=lambda *a, **kw: ([types.SimpleNamespace(
                text=ZH, avg_logprob=-0.2, compression_ratio=1.1, no_speech_prob=0.05)], None))
        app.model_ready.set()
        self.app = app

    def dictate(self, reply):
        calls = []

        def fake_polish(text, key, **kwargs):
            calls.append(kwargs)
            return reply
        with mock.patch.object(cloud_polish, 'groq_polish', fake_polish):
            self.app.session.toggle(0.0)
            self.app.session.toggle(1.0)
            self.app._work([0.1] * 16000)
        return calls


class TranslateAppTests(_AppBase):
    def test_work_reads_the_setting_for_each_sentence(self):
        config.set_translate('en')
        calls = self.dictate(EN)
        self.assertEqual(calls[0].get('translate'), 'en')
        self.assertEqual(self.app.pasted[-1], (EN, None))
        config.set_translate('off')
        calls = self.dictate('我明天開會討論預算。')
        self.assertNotIn('translate', calls[0])
        self.assertEqual(self.app.pasted[-1][0], '我明天開會討論預算。')

    def test_failed_translation_pastes_chinese_with_the_failed_warning(self):
        config.set_translate('en')
        self.dictate(None)
        self.assertEqual(self.app.pasted[-1], (ZH, translation.FAILED_WARNING))


class TranslateOutputNoticeTests(_AppBase):
    def paste(self, warning):
        app = self.app_mod.App()
        app.notifications = []
        app.notify = lambda title, msg: app.notifications.append((title, msg))
        winio = self.app_mod.winio
        with mock.patch.object(winio, 'set_clipboard', return_value=True), \
                mock.patch.object(winio, 'probe_focus', return_value=None), \
                mock.patch.object(winio, 'describe_focus', return_value=''), \
                mock.patch.object(winio, 'send_ctrl_v', return_value=True), \
                mock.patch.object(self.app_mod, 'before_paste', return_value=('paste', '')), \
                mock.patch.object(self.app_mod, 'after_paste', return_value=('paste', '')), \
                mock.patch.object(self.app_mod.time, 'sleep'):
            app.output(ZH, warning)
        return app.notifications

    def test_translation_failure_has_its_own_title(self):
        self.assertEqual(self.paste(translation.FAILED_WARNING),
                         [('已貼上中文（翻譯失敗）', translation.FAILED_WARNING)])

    def test_translation_failure_is_announced_every_time(self):
        self.assertEqual(len(self.paste(translation.FAILED_WARNING)), 1)
        app = self.app_mod.App()
        self.assertTrue(app._should_warn(translation.FAILED_WARNING))
        self.assertTrue(app._should_warn(translation.FAILED_WARNING))

    def test_failure_joined_to_the_asr_fallback_notice_still_gets_the_title(self):
        joined = 'Groq 雲端辨識未回應，已改用本機辨識。 ' + translation.FAILED_WARNING
        self.assertEqual(self.paste(joined)[0][0], '已貼上中文（翻譯失敗）')

    def test_other_warnings_keep_the_old_title(self):
        self.assertEqual(self.paste('Groq 潤飾未回應，已改用規則整理。')[0][0], '已貼上（規則整理）')


if __name__ == '__main__':
    unittest.main()
