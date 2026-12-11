import os
import types
import unittest
from unittest import mock

import whispertyper_win  # noqa: F401
import cloud_asr
import cloud_polish
import languages
from whispertyper_win import config

from tests import test_app_groq
from tests.test_config import HomeTestCase

FAKE = languages.Spoken('xx-YY', 'Fake', 'xx')


class SpeakConfigTests(HomeTestCase):
    def test_default_and_unknown_values_mean_traditional_chinese(self):
        self.assertEqual(config.get_speak().id, 'zh-TW')
        for text in ('speak=\n', 'speak=nonsense\n', 'mode=raw\n'):
            self.write_config(text)
            self.assertEqual(config.get_speak().whisper, 'zh', text)

    def test_known_ids_are_read_case_insensitively(self):
        with mock.patch.object(languages, 'SPOKEN', languages.SPOKEN + (FAKE,)):
            for raw in ('xx-YY', ' XX-yy '):
                self.write_config('speak=%s\n' % raw)
                self.assertEqual(config.get_speak().whisper, 'xx')


class SpeakSetterTests(HomeTestCase):
    def test_set_speak_persists_and_preserves_other_settings(self):
        self.write_config('mode=clean\n')
        config.set_speak('en')
        self.assertEqual(config.get_speak().id, 'en')
        config.set_speak('zh-TW')
        self.assertEqual(config.get_speak().id, 'zh-TW')
        self.assertEqual(config.get_mode(), 'clean')

    def test_set_speak_rejects_unknown_ids_and_changes_nothing(self):
        self.write_config('speak=en\n')
        for bad in ('fr', 'EN', '', None, 5):
            with self.assertRaises(ValueError):
                config.set_speak(bad)
        self.assertEqual(config.get_speak().id, 'en')

    def test_menu_label_and_badge_follow_the_setting(self):
        self.assertEqual(config.speak_menu_label('en'), '說話語言：English')
        self.assertEqual(config.speak_menu_label('zh-TW'), '說話語言：繁體中文')
        self.assertEqual(config.speak_menu_label('nonsense'), '說話語言：繁體中文')
        self.assertEqual(config.speak_badge('en'), 'EN')
        self.assertEqual(config.speak_badge('zh-TW'), '')


class SpeakRoutingTests(HomeTestCase):
    def setUp(self):
        super().setUp()
        for name in ('GROQ_API_KEY', 'DEEPSEEK_API_KEY', 'WHISPERTYPER_NO_CLOUD'):
            patcher = mock.patch.dict(os.environ)
            patcher.start()
            self.addCleanup(patcher.stop)
            os.environ.pop(name, None)
        self.app_mod = test_app_groq._load_app_module_portable()
        self._make_app = types.MethodType(test_app_groq.AppIntegrationTests._make_app, self)
        patcher = mock.patch.object(languages, 'SPOKEN', languages.SPOKEN + (FAKE,))
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_work(self, asr):
        seen = {}
        with open(os.path.join(self.tmp.name, 'config'), 'w', encoding='utf-8') as f:
            f.write('mode=raw\nasr=%s\nspeak=xx-YY\n' % asr)
        with open(os.path.join(self.tmp.name, 'groq.key'), 'w', encoding='utf-8') as f:
            f.write('gsk_' + 'a' * 52)
        app = self._make_app()
        def local(*a, **kw):
            seen['local'] = kw.get('language')
            return ([types.SimpleNamespace(text='好', avg_logprob=-0.2, compression_ratio=1.1,
                                           no_speech_prob=0.05)], None)
        app.model = types.SimpleNamespace(transcribe=local)
        def groq(wav, key, **kw):
            seen['groq'] = kw.get('language')
            return {'text': '好', 'segments': []}
        with mock.patch.object(cloud_asr, 'groq_transcribe', groq), \
             mock.patch.object(cloud_polish, 'groq_polish', return_value=None):
            app.session.toggle(0.0)
            app.session.toggle(1.0)
            app._work([0.1] * 16000)
        return seen

    def test_groq_gets_the_whisper_code_of_the_setting(self):
        self.assertEqual(self.run_work('groq').get('groq'), 'xx')

    def test_local_decode_gets_the_whisper_code_of_the_setting(self):
        self.assertEqual(self.run_work('local').get('local'), 'xx')
