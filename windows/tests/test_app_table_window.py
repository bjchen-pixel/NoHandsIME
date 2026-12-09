"""The 「服務與金鑰…」 window and tray take their vendor rows and names from the PROVIDERS table."""
import unittest
from unittest import mock

import providers
from tests import test_app_save_verify as save_verify
from tests.test_groq_config import FAKE_VENDOR

FAKE = dict(FAKE_VENDOR, validate=lambda raw: (raw.strip() or None, 'ok'),
            check=lambda key, opener=None: (True, 'fine'))


class TableWindowTests(save_verify.SaveAndVerifyTests):
    """Reuses the save/verify fixture (temp home, fake Credential Manager); the inherited tests
    run again unchanged, which also shows Groq/DeepSeek behave the same with an extra vendor."""

    def setUp(self):
        patcher = mock.patch.object(providers, 'PROVIDERS', providers.PROVIDERS + [FAKE])
        patcher.start()
        self.addCleanup(patcher.stop)
        super().setUp()

    def test_state_carries_the_option_rows_in_table_order(self):
        state = self.app.providers_adapter.state()
        self.assertEqual([o['id'] for o in state['polish_options']], ['groq', 'deepseek', 'openai', 'gemini', 'openrouter', 'ollama', 'lmstudio', 'custom', 'fake'])
        self.assertEqual([o['label'] for o in state['polish_options']], ['Groq Qwen', 'DeepSeek', 'OpenAI', 'Gemini', 'OpenRouter', 'Ollama（本機）', 'LM Studio（本機）', '自訂（OpenAI 相容）…', 'Fake'])
        self.assertEqual([o['id'] for o in state['key_options']], ['groq', 'deepseek', 'openai', 'gemini', 'openrouter', 'fake'])
        self.assertIn('fake', state['keys'])

    def test_a_new_vendors_key_goes_to_the_credential_the_table_names(self):
        self.app.save_and_verify_key('fake', 'fake-secret', self.done)
        self.assertEqual(self.stored('FAKE_KEY'), 'fake-secret')
        self.assertEqual(self.results[0][0], True)

    def test_notification_names_the_vendor_by_its_table_label(self):
        self.app.providers_adapter.save_and_verify_key('fake', 'fake-secret', self.done)
        self.assertIn('Fake', self.app.notifications[0][0])

    def test_tray_label_names_the_chosen_vendor(self):
        self.assertEqual(self.app_mod.polish_menu_label('groq'), 'AI 整理（Groq Qwen）')
        self.assertEqual(self.app_mod.polish_menu_label('deepseek'), 'AI 整理（DeepSeek）')
        self.assertEqual(self.app_mod.polish_menu_label('fake'), 'AI 整理（Fake）')


class RealTableWindowTests(unittest.TestCase):
    def test_labels_are_today_s(self):
        app_mod = save_verify._load_app_module_portable()
        self.assertEqual([(o['id'], o['label']) for o in providers.polish_options()],
                         [('groq', 'Groq Qwen'), ('deepseek', 'DeepSeek'), ('openai', 'OpenAI'),
                          ('gemini', 'Gemini'), ('openrouter', 'OpenRouter'), ('ollama', 'Ollama（本機）'), ('lmstudio', 'LM Studio（本機）'), ('custom', '自訂（OpenAI 相容）…')])
        self.assertEqual(app_mod.polish_menu_label('nope'), 'AI 整理（Groq Qwen）')


if __name__ == '__main__':
    unittest.main()
