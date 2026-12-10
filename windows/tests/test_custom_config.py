"""E7a: custom (OpenAI-compatible) polish settings and key storage on Windows."""
import os
import unittest
from unittest import mock

import whispertyper_win  # noqa: F401
from whispertyper_win import config
from tests.test_groq_config import FakeKeyring, HomeTestCase

KEY = 'sk-custom-secret-123'


class CustomSettingsTests(HomeTestCase):
    def test_unset_means_no_url_and_no_model(self):
        self.assertEqual(config.get_custom_settings(), (None, None))

    def test_set_validates_normalizes_and_round_trips_beside_other_settings(self):
        config.set_mode('clean')
        config.set_custom(' http://localhost:11434/v1/ ', ' qwen3:8b ')
        self.assertEqual(config.get_custom_settings(), ('http://localhost:11434/v1', 'qwen3:8b'))
        self.assertEqual(config.get_mode(), 'clean')

    def test_bad_values_raise_with_a_message_and_leave_the_saved_ones(self):
        config.set_custom('https://api.example.com/v1', 'm')
        for url, model in (('http://example.com/v1', 'm'), ('https://u:p@api.example.com', 'm'),
                           ('https://api.example.com/v1', ''), ('', 'm')):
            with self.assertRaises(ValueError) as caught:
                config.set_custom(url, model)
            self.assertTrue(str(caught.exception))
        self.assertEqual(config.get_custom_settings(), ('https://api.example.com/v1', 'm'))

    def test_a_hand_edited_insecure_url_is_treated_as_unset(self):
        self.write_config('custom_url=http://example.com/v1\ncustom_model=m\n')
        self.assertEqual(config.get_custom_settings(), (None, 'm'))


class CustomKeyTests(HomeTestCase):
    def setUp(self):
        super().setUp()
        # run_tests.bat sets WHISPERTYPER_NO_CLOUD=1, which makes every key lookup return None;
        # these tests read keys back, so lift it (as GroqKeyLookupTests does).
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop('WHISPERTYPER_NO_CLOUD', None)

    def test_key_is_saved_under_the_tables_credential_name_and_read_back(self):
        ring = FakeKeyring()
        config.save_provider_key('custom', KEY, ring)
        self.assertEqual(ring.stored, {('WhisperTyper', 'WHISPERTYPER_CUSTOM_KEY'): KEY})
        self.assertEqual(config.get_provider_key('custom', ring), KEY)

    def test_clearing_removes_the_key_and_is_fine_when_there_is_none(self):
        ring = FakeKeyring()
        config.clear_provider_key('custom', ring)
        config.save_provider_key('custom', KEY, ring)
        config.clear_provider_key('custom', ring)
        self.assertIsNone(config.get_provider_key('custom', ring))

    def test_clearing_also_removes_the_custom_key_file(self):
        path = config.os.path.join(self.tmp.name, 'custom.key')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(KEY + '\n')
        ring = FakeKeyring()
        config.save_provider_key('custom', KEY, ring)
        config.clear_provider_key('custom', ring)
        self.assertFalse(config.os.path.exists(path))
        self.assertIsNone(config.get_provider_key('custom', ring))

    def test_a_credential_that_cannot_be_deleted_raises_and_does_not_pretend(self):
        class Stuck(FakeKeyring):
            def delete_password(self, service, username):
                raise OSError('locked ' + KEY)
        ring = Stuck()
        config.save_provider_key('custom', KEY, ring)
        with self.assertRaises(RuntimeError) as caught:
            config.clear_provider_key('custom', ring)
        self.assertNotIn(KEY, str(caught.exception))
        self.assertEqual(config.get_provider_key('custom', ring), KEY)

    def test_a_key_file_that_cannot_be_deleted_raises(self):
        path = config.os.path.join(self.tmp.name, 'custom.key')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(KEY + '\n')
        with mock.patch.object(config.os, 'remove', side_effect=PermissionError('denied')):
            with self.assertRaises(RuntimeError):
                config.clear_provider_key('custom', FakeKeyring())

    def test_key_file_custom_key_in_the_config_folder_is_also_found(self):
        with open(config.os.path.join(self.tmp.name, 'custom.key'), 'w', encoding='utf-8') as f:
            f.write(KEY + '\n')
        self.assertEqual(config.get_provider_key('custom', FakeKeyring()), KEY)


if __name__ == '__main__':
    unittest.main()
