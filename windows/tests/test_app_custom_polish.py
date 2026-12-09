"""E7a: through App._work, polish "custom" uses the saved url/model and the stored key."""
import json
import os
import unittest

from tests import test_app_table_polish as table_polish


class AppCustomPolishTests(unittest.TestCase):
    def setUp(self):
        # Borrow the table-vendor fixture (temp home, fake opener, scripted utterance).
        fixture = table_polish.AppTableVendorPolishTests('test_vendor_chosen_with_set_polish_reaches_its_endpoint_with_its_own_key')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture, self.app, self.config = fixture, fixture.app, fixture.app_mod.config
        self.recorder = fixture.recorder

    def test_saved_url_and_model_are_used_and_no_authorization_without_a_key(self):
        self.config.set_polish('custom')
        self.config.set_custom('http://localhost:11434/v1', 'qwen3:8b')
        self.fixture.utterance()
        self.assertEqual(self.app.pasted, [('我明天下午開會討論預算。', None)])
        request = self.recorder.request
        self.assertEqual(request.full_url, 'http://localhost:11434/v1/chat/completions')
        self.assertEqual(json.loads(request.data.decode())['model'], 'qwen3:8b')
        self.assertIsNone(request.get_header('Authorization'))

    def test_a_key_file_in_the_config_folder_is_sent_as_bearer(self):
        self.config.set_polish('custom')
        self.config.set_custom('https://api.example.com/v1', 'm')
        with open(os.path.join(self.fixture.home, 'custom.key'), 'w', encoding='utf-8') as f:
            f.write('ck-from-file')
        self.fixture.utterance()
        self.assertEqual(self.recorder.request.get_header('Authorization'), 'Bearer ck-from-file')

    def test_unset_address_makes_no_request_and_falls_back_to_rules_with_a_warning(self):
        self.config.set_polish('custom')
        self.fixture.utterance()
        self.assertIsNone(self.recorder.request)
        self.assertEqual(self.app.pasted[0][1], '自訂服務還沒設定網址或模型，已改用規則整理。')


if __name__ == '__main__':
    unittest.main()
