import os
import unittest
from unittest import mock

import whispertyper_win  # noqa: F401
from whispertyper_win import config
import providers
from tests.test_groq_config import FAKE_VENDOR, FakeKeyring, HomeTestCase

ABSENT = {'present': False, 'from_env': False}
ALL_ABSENT = {name: ABSENT for name in ('groq', 'deepseek', 'openai', 'gemini', 'openrouter')}


class KeyStatusTests(HomeTestCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ('GROQ_API_KEY', 'DEEPSEEK_API_KEY', 'OPENAI_API_KEY', 'GEMINI_API_KEY',
                     'OPENROUTER_API_KEY', 'WHISPERTYPER_NO_CLOUD'):
            os.environ.pop(name, None)

    def write_file(self, name, text):
        with open(os.path.join(self.tmp.name, name), 'w', encoding='utf-8') as f:
            f.write(text)

    def test_nothing_stored_means_both_absent(self):
        self.assertEqual(config.key_status(keyring_backend=FakeKeyring()),
                         ALL_ABSENT)

    def test_env_file_and_credential_manager_all_count_as_present_but_only_env_is_from_env(self):
        os.environ['GROQ_API_KEY'] = 'env-gsk'
        self.write_file('deepseek.key', 'file-sk\n')
        status = config.key_status(keyring_backend=FakeKeyring())
        self.assertEqual(status['groq'], {'present': True, 'from_env': True})
        self.assertEqual(status['deepseek'], {'present': True, 'from_env': False})
        del os.environ['GROQ_API_KEY']
        ring = FakeKeyring({('WhisperTyper', 'GROQ_API_KEY'): 'ring-gsk'})
        status = config.key_status(keyring_backend=ring)
        self.assertEqual(status['groq'], {'present': True, 'from_env': False})

    def test_blank_values_are_absent_and_env_wins_the_from_env_flag(self):
        os.environ['DEEPSEEK_API_KEY'] = '   '
        self.write_file('groq.key', '  \n')
        self.assertEqual(config.key_status(keyring_backend=FakeKeyring()),
                         ALL_ABSENT)
        os.environ['DEEPSEEK_API_KEY'] = 'env-sk'
        self.write_file('deepseek.key', 'file-sk')
        self.assertEqual(config.key_status(keyring_backend=FakeKeyring())['deepseek'],
                         {'present': True, 'from_env': True})

    def test_whitespace_env_with_a_stored_key_is_not_from_env(self):
        os.environ['GROQ_API_KEY'] = '  \t '
        self.write_file('groq.key', 'file-gsk')
        ring = FakeKeyring({('WhisperTyper', 'DEEPSEEK_API_KEY'): 'ring-sk'})
        os.environ['DEEPSEEK_API_KEY'] = ' \n'
        status = config.key_status(keyring_backend=ring)
        self.assertEqual(status['groq'], {'present': True, 'from_env': False})
        self.assertEqual(status['deepseek'], {'present': True, 'from_env': False})

    def test_no_cloud_makes_everything_absent(self):
        os.environ['WHISPERTYPER_NO_CLOUD'] = '1'
        os.environ['GROQ_API_KEY'] = 'env-gsk'
        self.write_file('deepseek.key', 'file-sk')
        ring = FakeKeyring({('WhisperTyper', 'GROQ_API_KEY'): 'ring-gsk'})
        self.assertEqual(config.key_status(keyring_backend=ring), ALL_ABSENT)

    def test_keyring_failure_is_absent_and_status_never_holds_key_text(self):
        self.assertEqual(config.key_status(keyring_backend=FakeKeyring(error=RuntimeError('locked'))),
                         ALL_ABSENT)
        os.environ['GROQ_API_KEY'] = 'env-gsk-secret'
        status = config.key_status(keyring_backend=FakeKeyring())
        self.assertNotIn('secret', repr(status))
        for value in status['groq'].values():
            self.assertIsInstance(value, bool)


class TableVendorKeyTests(HomeTestCase):
    """A vendor added to the PROVIDERS table gets a key status and a save path with no code change."""

    def setUp(self):
        super().setUp()
        for patcher in (mock.patch.dict(os.environ),
                        mock.patch.object(providers, 'PROVIDERS', providers.PROVIDERS + [FAKE_VENDOR])):
            patcher.start()
            self.addCleanup(patcher.stop)
        for name in ('GROQ_API_KEY', 'DEEPSEEK_API_KEY', 'FAKE_KEY', 'WHISPERTYPER_NO_CLOUD'):
            os.environ.pop(name, None)

    def test_status_lists_the_new_vendor_using_its_table_names(self):
        status = config.key_status(keyring_backend=FakeKeyring())
        self.assertEqual(status['fake'], ABSENT)
        os.environ['FAKE_KEY'] = 'env-fake'
        self.assertEqual(config.key_status(keyring_backend=FakeKeyring())['fake'],
                         {'present': True, 'from_env': True})
        del os.environ['FAKE_KEY']
        ring = FakeKeyring({('WhisperTyper', 'FAKE_KEY'): 'ring-fake'})
        self.assertEqual(config.key_status(keyring_backend=ring)['fake'],
                         {'present': True, 'from_env': False})

    def test_save_provider_key_writes_the_credential_the_table_names(self):
        ring = FakeKeyring()
        config.save_provider_key('fake', 'fake-secret', keyring_backend=ring)
        self.assertEqual(ring.stored, {('WhisperTyper', 'FAKE_KEY'): 'fake-secret'})

    def test_save_provider_key_keeps_groq_and_deepseek_where_they_always_were(self):
        ring = FakeKeyring()
        config.save_provider_key('groq', 'gsk', keyring_backend=ring)
        config.save_provider_key('deepseek', 'sk', keyring_backend=ring)
        self.assertEqual(ring.stored, {('WhisperTyper', 'GROQ_API_KEY'): 'gsk',
                                       ('WhisperTyper', 'DEEPSEEK_API_KEY'): 'sk'})

    def test_save_provider_key_refuses_an_unknown_or_keyless_vendor(self):
        for vendor in ('nope', 'local'):
            with self.assertRaises(ValueError):
                config.save_provider_key(vendor, 'x', keyring_backend=FakeKeyring())


if __name__ == '__main__':
    unittest.main()
