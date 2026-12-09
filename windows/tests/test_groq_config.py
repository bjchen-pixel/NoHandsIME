import os
import tempfile
import unittest
from unittest import mock

import whispertyper_win  # noqa: F401
import providers
from whispertyper_win import config


FAKE_VENDOR = {'id': 'fake', 'label': 'Fake', 'asr': False, 'polish': True, 'needs_key': True,
               'key_file': 'fake.key', 'env_var': 'FAKE_KEY', 'keychain_service': 'FAKE_KEY',
               'polish_api': 'openai_chat', 'base_url': 'https://fake.test/v1',
               'polish_model': 'fake-1', 'polish_extra': {}, 'asr_prompt': False}


class FakeKeyring:
    def __init__(self, stored=None, error=None):
        self.stored = dict(stored or {})
        self.error = error

    def get_password(self, service, username):
        if self.error:
            raise self.error
        return self.stored.get((service, username))

    def set_password(self, service, username, password):
        if self.error:
            raise self.error
        self.stored[(service, username)] = password

    def delete_password(self, service, username):
        if self.error:
            raise self.error
        del self.stored[(service, username)]  # KeyError when absent, like keyring's PasswordDeleteError


class HomeTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {'WHISPERTYPER_HOME': self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_config(self, text):
        with open(os.path.join(self.tmp.name, 'config'), 'w', encoding='utf-8') as f:
            f.write(text)


class AsrAndPolishSettingTests(HomeTestCase):
    def test_asr_defaults_to_groq(self):
        self.assertEqual(config.get_asr(), 'groq')

    def test_asr_reads_groq_and_local_case_insensitively(self):
        for raw, expected in (('groq', 'groq'), ('LOCAL', 'local'), ('Groq', 'groq')):
            self.write_config('asr=%s\n' % raw)
            self.assertEqual(config.get_asr(), expected)

    def test_invalid_asr_falls_back_to_groq(self):
        self.write_config('asr=whisperx\n')
        self.assertEqual(config.get_asr(), 'groq')

    def test_set_asr_persists_and_preserves_other_settings(self):
        self.write_config('mode=clean\n')
        config.set_asr('local')
        self.assertEqual(config.get_asr(), 'local')
        self.assertEqual(config.get_mode(), 'clean')
        config.set_asr('groq')
        self.assertEqual(config.get_asr(), 'groq')

    def test_set_asr_rejects_invalid_value(self):
        with self.assertRaises(ValueError):
            config.set_asr('banana')

    def test_polish_defaults_to_groq(self):
        self.assertEqual(config.get_polish(), 'groq')

    def test_polish_reads_groq_and_deepseek_case_insensitively(self):
        for raw, expected in (('groq', 'groq'), ('DEEPSEEK', 'deepseek'), ('DeepSeek', 'deepseek')):
            self.write_config('polish=%s\n' % raw)
            self.assertEqual(config.get_polish(), expected)

    def test_invalid_polish_falls_back_to_groq(self):
        self.write_config('polish=gpt4\n')
        self.assertEqual(config.get_polish(), 'groq')

    def test_set_polish_persists_and_preserves_other_settings(self):
        self.write_config('deepseek=off\n')
        config.set_polish('deepseek')
        self.assertEqual(config.get_polish(), 'deepseek')
        self.assertFalse(config.deepseek_enabled())
        config.set_polish('groq')
        self.assertEqual(config.get_polish(), 'groq')

    def test_set_polish_rejects_invalid_value(self):
        with self.assertRaises(ValueError):
            config.set_polish('banana')

    def test_table_polish_vendor_can_be_set_and_read_back_case_insensitively(self):
        with mock.patch.object(providers, 'PROVIDERS', providers.PROVIDERS + [FAKE_VENDOR]):
            config.set_polish('fake')
            self.assertEqual(config.get_polish(), 'fake')
            self.write_config('polish=FAKE\n')
            self.assertEqual(config.get_polish(), 'fake')
        self.assertEqual(config.get_polish(), 'groq')  # vendor left the table

    def test_set_polish_still_rejects_garbage_and_non_polish_vendors(self):
        with mock.patch.object(providers, 'PROVIDERS', providers.PROVIDERS + [FAKE_VENDOR]):
            for bad in ('banana', 'local', '', 'Groq', 'DeepSeek'):
                with self.assertRaises(ValueError):
                    config.set_polish(bad)

    def test_set_polish_error_names_the_table_vendors(self):
        with mock.patch.object(providers, 'PROVIDERS', providers.PROVIDERS + [FAKE_VENDOR]):
            with self.assertRaises(ValueError) as caught:
                config.set_polish('banana')
        self.assertEqual(str(caught.exception), 'polish must be one of: groq, deepseek, openai, gemini, openrouter, ollama, lmstudio, custom, fake')


class GroqKeyLookupTests(HomeTestCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ('GROQ_API_KEY', 'WHISPERTYPER_NO_CLOUD'):
            os.environ.pop(name, None)

    def write_groq_key_file(self, text):
        with open(os.path.join(self.tmp.name, 'groq.key'), 'w', encoding='utf-8') as f:
            f.write(text)

    def test_no_groq_key_anywhere_returns_none(self):
        self.assertIsNone(config.get_groq_key(keyring_backend=FakeKeyring()))

    def test_groq_env_beats_file_beats_keyring(self):
        ring = FakeKeyring({('WhisperTyper', 'GROQ_API_KEY'): 'ring-gsk'})
        self.write_groq_key_file('  file-gsk \r\n')
        os.environ['GROQ_API_KEY'] = '  env-gsk\n'
        self.assertEqual(config.get_groq_key(keyring_backend=ring), 'env-gsk')
        del os.environ['GROQ_API_KEY']
        self.assertEqual(config.get_groq_key(keyring_backend=ring), 'file-gsk')
        self.write_groq_key_file('   \n')
        self.assertEqual(config.get_groq_key(keyring_backend=ring), 'ring-gsk')

    def test_groq_keyring_exception_returns_none(self):
        ring = FakeKeyring(error=RuntimeError('locked'))
        self.assertIsNone(config.get_groq_key(keyring_backend=ring))

    def test_no_cloud_env_suppresses_groq_key_from_all_sources(self):
        os.environ['WHISPERTYPER_NO_CLOUD'] = '1'
        os.environ['GROQ_API_KEY'] = 'env-gsk'
        self.write_groq_key_file('file-gsk')
        ring = FakeKeyring({('WhisperTyper', 'GROQ_API_KEY'): 'ring-gsk'})
        self.assertIsNone(config.get_groq_key(keyring_backend=ring))

    def test_save_groq_key_stores_trimmed_in_keyring(self):
        ring = FakeKeyring()
        config.save_groq_key('  gsk_secret_value \n', keyring_backend=ring)
        self.assertEqual(ring.stored[('WhisperTyper', 'GROQ_API_KEY')], 'gsk_secret_value')

    def test_save_groq_key_rejects_empty_input(self):
        ring = FakeKeyring()
        for bad in ('', '  \r\n'):
            with self.assertRaises(ValueError):
                config.save_groq_key(bad, keyring_backend=ring)
        self.assertEqual(ring.stored, {})

    def test_save_groq_key_error_never_exposes_key(self):
        secret = 'gsk_top_secret_token_999'
        ring = FakeKeyring(error=RuntimeError('failed with ' + secret))
        with self.assertRaises(RuntimeError) as ctx:
            config.save_groq_key(secret, keyring_backend=ring)
        self.assertNotIn(secret, str(ctx.exception))
        self.assertNotIn(secret, repr(ctx.exception))
        self.assertIsNone(ctx.exception.__cause__)
        self.assertTrue(ctx.exception.__suppress_context__)


if __name__ == '__main__':
    unittest.main()
