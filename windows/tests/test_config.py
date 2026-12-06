import os
import tempfile
import unittest
from unittest import mock

import whispertyper_win  # noqa: F401
from whispertyper_win import config


class ConfigDirTests(unittest.TestCase):
    def test_home_env_overrides_config_dir(self):
        with mock.patch.dict(os.environ, {'WHISPERTYPER_HOME': r'C:\x\home'}):
            self.assertEqual(config.config_dir(), r'C:\x\home')

    def test_default_config_dir_is_appdata_whispertyper(self):
        env = {'APPDATA': r'C:\x\Roaming'}
        with mock.patch.dict(os.environ, env):
            os.environ.pop('WHISPERTYPER_HOME', None)
            self.assertEqual(config.config_dir(), os.path.join(r'C:\x\Roaming', 'WhisperTyper'))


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


class DeepseekSettingTests(HomeTestCase):
    def test_deepseek_defaults_to_on_without_config_file(self):
        self.assertTrue(config.deepseek_enabled())

    def test_deepseek_off(self):
        self.write_config('deepseek=off\n')
        self.assertFalse(config.deepseek_enabled())

    def test_deepseek_accepts_on_1_true_yes(self):
        for value in ('on', '1', 'true', 'YES'):
            self.write_config('deepseek=%s\n' % value)
            self.assertTrue(config.deepseek_enabled(), value)

    def test_comments_and_blank_lines_ignored(self):
        self.write_config('# deepseek=off\n\ndeepseek=on  # yes cloud\nmode=raw # x\n')
        self.assertTrue(config.deepseek_enabled())
        self.assertEqual(config.get_mode(), 'raw')


class ModeSettingTests(HomeTestCase):
    def test_mode_defaults_to_ai(self):
        self.assertEqual(config.get_mode(), 'ai')

    def test_mode_reads_raw_and_clean(self):
        for value in ('raw', 'clean', 'ai'):
            self.write_config('mode=%s\n' % value)
            self.assertEqual(config.get_mode(), value)

    def test_invalid_mode_falls_back_to_ai(self):
        self.write_config('mode=banana\n')
        self.assertEqual(config.get_mode(), 'ai')


class SetterTests(HomeTestCase):
    def test_set_mode_persists_and_keeps_other_keys(self):
        self.write_config('deepseek=off\n')
        config.set_mode('clean')
        self.assertEqual(config.get_mode(), 'clean')
        self.assertFalse(config.deepseek_enabled())

    def test_set_deepseek_persists_and_keeps_other_keys(self):
        config.set_mode('raw')
        config.set_deepseek(False)
        self.assertFalse(config.deepseek_enabled())
        self.assertEqual(config.get_mode(), 'raw')
        config.set_deepseek(True)
        self.assertTrue(config.deepseek_enabled())

    def test_set_mode_invalid_raises_and_writes_nothing(self):
        with self.assertRaises(ValueError):
            config.set_mode('banana')
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, 'config')))
        config.set_mode('raw')
        with self.assertRaises(ValueError):
            config.set_mode('banana')
        self.assertEqual(config.get_mode(), 'raw')

    def test_setter_creates_missing_config_dir(self):
        sub = os.path.join(self.tmp.name, 'nested')
        with mock.patch.dict(os.environ, {'WHISPERTYPER_HOME': sub}):
            config.set_mode('raw')
            self.assertEqual(config.get_mode(), 'raw')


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


class KeyLookupTests(HomeTestCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ('DEEPSEEK_API_KEY', 'WHISPERTYPER_NO_CLOUD'):
            os.environ.pop(name, None)

    def write_key_file(self, text):
        with open(os.path.join(self.tmp.name, 'deepseek.key'), 'w', encoding='utf-8') as f:
            f.write(text)

    def test_no_key_anywhere_returns_none(self):
        self.assertIsNone(config.get_key(keyring_backend=FakeKeyring()))

    def test_env_var_is_used(self):
        os.environ['DEEPSEEK_API_KEY'] = 'env-key'
        self.assertEqual(config.get_key(keyring_backend=FakeKeyring()), 'env-key')

    def test_env_key_is_stripped(self):
        os.environ['DEEPSEEK_API_KEY'] = '  env-key\n'
        self.assertEqual(config.get_key(keyring_backend=FakeKeyring()), 'env-key')

    def test_whitespace_only_key_file_falls_through_to_keyring(self):
        self.write_key_file('  \r\n')
        ring = FakeKeyring({('WhisperTyper', 'DEEPSEEK_API_KEY'): 'ring-key'})
        self.assertEqual(config.get_key(keyring_backend=ring), 'ring-key')

    def test_key_file_is_used_and_stripped(self):
        self.write_key_file('  file-key \r\n')
        self.assertEqual(config.get_key(keyring_backend=FakeKeyring()), 'file-key')

    def test_env_beats_file_beats_keyring(self):
        ring = FakeKeyring({('WhisperTyper', 'DEEPSEEK_API_KEY'): 'ring-key'})
        self.write_key_file('file-key')
        os.environ['DEEPSEEK_API_KEY'] = 'env-key'
        self.assertEqual(config.get_key(keyring_backend=ring), 'env-key')
        del os.environ['DEEPSEEK_API_KEY']
        self.assertEqual(config.get_key(keyring_backend=ring), 'file-key')

    def test_keyring_used_when_env_and_file_missing(self):
        ring = FakeKeyring({('WhisperTyper', 'DEEPSEEK_API_KEY'): 'ring-key'})
        self.assertEqual(config.get_key(keyring_backend=ring), 'ring-key')

    def test_keyring_exception_is_treated_as_missing(self):
        ring = FakeKeyring(error=RuntimeError('no backend'))
        self.assertIsNone(config.get_key(keyring_backend=ring))

    def test_no_cloud_env_always_returns_none(self):
        os.environ['WHISPERTYPER_NO_CLOUD'] = '1'
        os.environ['DEEPSEEK_API_KEY'] = 'env-key'
        self.write_key_file('file-key')
        ring = FakeKeyring({('WhisperTyper', 'DEEPSEEK_API_KEY'): 'ring-key'})
        self.assertIsNone(config.get_key(keyring_backend=ring))


class SaveKeyTests(HomeTestCase):
    def test_save_key_stores_in_keyring_under_whispertyper_service(self):
        ring = FakeKeyring()
        config.save_key('sk-secret', keyring_backend=ring)
        self.assertEqual(ring.stored[('WhisperTyper', 'DEEPSEEK_API_KEY')], 'sk-secret')

    def test_save_key_strips_whitespace(self):
        ring = FakeKeyring()
        config.save_key('  sk-secret\n', keyring_backend=ring)
        self.assertEqual(ring.stored[('WhisperTyper', 'DEEPSEEK_API_KEY')], 'sk-secret')

    def test_empty_key_rejected_and_nothing_stored(self):
        ring = FakeKeyring()
        for bad in ('', '   \n'):
            with self.assertRaises(ValueError):
                config.save_key(bad, keyring_backend=ring)
        self.assertEqual(ring.stored, {})

    def test_backend_failure_message_does_not_contain_key(self):
        ring = FakeKeyring(error=RuntimeError('boom sk-secret-123'))
        with self.assertRaises(Exception) as ctx:
            config.save_key('sk-secret-123', keyring_backend=ring)
        self.assertNotIn('sk-secret-123', str(ctx.exception))
        self.assertNotIn('sk-secret-123', repr(ctx.exception))
        self.assertIsNone(ctx.exception.__cause__)
        self.assertTrue(ctx.exception.__suppress_context__)


if __name__ == '__main__':
    unittest.main()
