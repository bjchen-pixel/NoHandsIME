import os
import unittest
from unittest import mock

import whispertyper_win  # noqa: F401
from whispertyper_win import config
from tests.test_groq_config import FakeKeyring, HomeTestCase

ABSENT = {'present': False, 'from_env': False}


class KeyStatusTests(HomeTestCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ('GROQ_API_KEY', 'DEEPSEEK_API_KEY', 'WHISPERTYPER_NO_CLOUD'):
            os.environ.pop(name, None)

    def write_file(self, name, text):
        with open(os.path.join(self.tmp.name, name), 'w', encoding='utf-8') as f:
            f.write(text)

    def test_nothing_stored_means_both_absent(self):
        self.assertEqual(config.key_status(keyring_backend=FakeKeyring()),
                         {'groq': ABSENT, 'deepseek': ABSENT})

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
                         {'groq': ABSENT, 'deepseek': ABSENT})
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
        self.assertEqual(config.key_status(keyring_backend=ring), {'groq': ABSENT, 'deepseek': ABSENT})

    def test_keyring_failure_is_absent_and_status_never_holds_key_text(self):
        self.assertEqual(config.key_status(keyring_backend=FakeKeyring(error=RuntimeError('locked'))),
                         {'groq': ABSENT, 'deepseek': ABSENT})
        os.environ['GROQ_API_KEY'] = 'env-gsk-secret'
        status = config.key_status(keyring_backend=FakeKeyring())
        self.assertNotIn('secret', repr(status))
        for value in status['groq'].values():
            self.assertIsInstance(value, bool)


if __name__ == '__main__':
    unittest.main()
