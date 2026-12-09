"""E7b: the Windows custom page's save/select flow, through ProvidersAdapter (no Tk)."""
import unittest

from tests import test_app_save_verify as save_verify

KEY = 'sk-custom-secret-123'
URL = 'https://api.example.com/v1'


class CustomPageAdapterTests(unittest.TestCase):
    def setUp(self):
        fixture = save_verify.SaveAndVerifyTests('test_valid_groq_key_is_stored_then_verified_in_background')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture, self.app, self.ring = fixture, fixture.app, fixture.ring
        self.adapter = self.app.providers_adapter

    def test_window_state_says_whether_custom_is_configured_and_its_model(self):
        self.assertEqual(self.adapter.state()['custom'],
                         {'base_url': '', 'model': '', 'has_key': False, 'configured': False})
        self.adapter.save_custom(URL, 'llama3')
        custom = self.adapter.state()['custom']
        self.assertTrue(custom['configured'])
        self.assertEqual(custom['model'], 'llama3')

    def test_a_successful_save_stores_the_address_and_selects_custom_as_polish(self):
        self.adapter.select_polish('groq')
        self.assertEqual(self.adapter.save_custom_page(URL, 'llama3', '', False), (True, ''))
        self.assertEqual(self.adapter.state()['polish'], 'custom')
        self.assertEqual(self.adapter.state()['custom']['base_url'], URL)

    def test_a_refused_address_keeps_the_page_open_with_the_backend_message_and_the_old_polish(self):
        self.adapter.select_polish('deepseek')
        ok, message = self.adapter.save_custom_page('http://example.com/v1', 'm', KEY, False)
        self.assertFalse(ok)
        self.assertIn('https://', message)
        self.assertEqual(self.adapter.state()['polish'], 'deepseek')
        self.assertEqual(self.ring.stored, {})

    def test_the_key_is_kept_set_or_cleared_according_to_the_page(self):
        self.adapter.save_custom_page(URL, 'm', KEY, False)
        self.assertTrue(self.adapter.custom_settings()['has_key'])
        self.adapter.save_custom_page(URL, 'm2', '', False)        # untouched field keeps it
        self.assertTrue(self.adapter.custom_settings()['has_key'])
        self.adapter.save_custom_page(URL, 'm2', '', True)         # 清除金鑰 then 儲存
        self.assertFalse(self.adapter.custom_settings()['has_key'])

    def test_a_malformed_key_refuses_the_whole_save_without_echoing_it(self):
        self.adapter.select_polish('groq')
        ok, message = self.adapter.save_custom_page(URL, 'm', 'has space', False)
        self.assertFalse(ok)
        self.assertNotIn('has space', message)
        self.assertEqual(self.adapter.custom_settings()['base_url'], '')
        self.assertEqual(self.adapter.state()['polish'], 'groq')

    def test_a_key_write_failure_changes_nothing_else(self):
        self.adapter.save_custom_page(URL, 'old', KEY, False)
        self.adapter.select_polish('deepseek')
        self.ring.set_password = lambda service, user, value: (_ for _ in ()).throw(OSError('locked'))
        ok, message = self.adapter.save_custom_page('https://other.example.com/v1', 'new', 'sk-other', False)
        self.assertFalse(ok)
        self.assertTrue(message)
        self.assertNotIn('sk-other', message)
        settings = self.adapter.custom_settings()
        self.assertEqual((settings['base_url'], settings['model']), (URL, 'old'))
        self.assertEqual(self.adapter.state()['polish'], 'deepseek')

    def test_a_refused_address_leaves_the_stored_key_alone_even_when_clearing(self):
        self.adapter.save_custom_page(URL, 'm', KEY, False)
        ok, _ = self.adapter.save_custom_page('http://example.com/v1', 'm', '', True)
        self.assertFalse(ok)
        self.assertTrue(self.adapter.custom_settings()['has_key'])
        ok, _ = self.adapter.save_custom_page(URL, ' ', '', True)
        self.assertFalse(ok)
        self.assertTrue(self.adapter.custom_settings()['has_key'])

    def test_a_config_write_failure_is_a_message_not_an_exception_and_leaks_no_path_or_key(self):
        from unittest import mock
        from whispertyper_win import config
        error = OSError(13, 'denied', r'C:\Users\secret-name\config.txt')
        with mock.patch.object(config, 'set_custom', side_effect=error):
            ok, message = self.adapter.save_custom(URL, 'm')
            self.assertEqual((ok, message), (False, '自訂設定寫入失敗，請確認設定資料夾可以寫入。'))
            self.adapter.select_polish('deepseek')
            ok, message = self.adapter.save_custom_page(URL, 'm', KEY, False)
        self.assertFalse(ok)
        self.assertNotIn('secret-name', message)
        self.assertNotIn(KEY, message)
        self.assertEqual(self.adapter.state()['polish'], 'deepseek')


if __name__ == '__main__':
    unittest.main()
