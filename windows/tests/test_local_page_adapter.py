"""E8b: the Windows local-model page's save/select flow, through ProvidersAdapter (no Tk)."""
import unittest
from unittest import mock

from tests import test_app_save_verify as save_verify


class LocalPageAdapterTests(unittest.TestCase):
    def setUp(self):
        fixture = save_verify.SaveAndVerifyTests('test_valid_groq_key_is_stored_then_verified_in_background')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.adapter = fixture.app.providers_adapter

    def test_a_successful_save_stores_the_model_and_selects_the_vendor_as_polish(self):
        self.adapter.select_polish('groq')
        self.assertEqual(self.adapter.save_local_page('ollama', 'llama3'), (True, ''))
        self.assertEqual(self.adapter.state()['polish'], 'ollama')
        self.assertEqual(self.adapter.state()['ollama'], {'configured': True, 'model': 'llama3'})

    def test_a_refused_model_keeps_the_page_open_with_the_message_and_the_old_polish(self):
        self.adapter.select_polish('deepseek')
        ok, message = self.adapter.save_local_page('lmstudio', '  ')
        self.assertFalse(ok)
        self.assertTrue(message)
        self.assertEqual(self.adapter.state()['polish'], 'deepseek')
        self.assertFalse(self.adapter.state()['lmstudio']['configured'])

    def test_a_config_write_failure_is_a_message_and_the_old_polish_stays(self):
        from whispertyper_win import config
        self.adapter.select_polish('deepseek')
        with mock.patch.object(config, 'set_local_model', side_effect=OSError(13, 'denied', r'C:\Users\secret-name\c')):
            ok, message = self.adapter.save_local_page('ollama', 'llama3')
        self.assertFalse(ok)
        self.assertNotIn('secret-name', message)
        self.assertEqual(self.adapter.state()['polish'], 'deepseek')


if __name__ == '__main__':
    unittest.main()
