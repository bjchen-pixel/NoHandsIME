"""Windows key dialog hint and key-file lookup come from the PROVIDERS table."""
import os
import unittest
from unittest import mock

import whispertyper_win  # noqa: F401
from whispertyper_win import config
import providers
from tests import test_app_save_verify as save_verify
from tests.test_groq_config import FakeKeyring, HomeTestCase

ACME = {'id': 'acme', 'label': 'Acme', 'asr': False, 'polish': True, 'needs_key': True,
        'key_file': 'acme-token.txt', 'env_var': 'ACME_KEY_FOR_TEST', 'keychain_service': 'ACME_KEY_FOR_TEST',
        'polish_api': 'openai_chat', 'base_url': 'https://acme.test/v1',
        'polish_model': 'acme-1', 'polish_extra': {}, 'asr_prompt': False}


class KeyHintTests(unittest.TestCase):
    def test_hint_is_the_tables_text_in_parentheses_or_nothing(self):
        ProvidersAdapter = save_verify._load_app_module_portable().ProvidersAdapter
        self.assertEqual(ProvidersAdapter.key_hint('groq'), '（gsk_ 開頭、56 字元）')
        self.assertEqual(ProvidersAdapter.key_hint('openrouter'), '（sk-or-v1- 開頭、73 字元）')
        self.assertEqual(ProvidersAdapter.key_hint('deepseek'), '')
        self.assertEqual(ProvidersAdapter.key_hint('nope'), '')


class KeyFileNameTests(HomeTestCase):
    def setUp(self):
        super().setUp()
        for patcher in (mock.patch.dict(os.environ),
                        mock.patch.object(providers, 'PROVIDERS', providers.PROVIDERS + [ACME])):
            patcher.start()
            self.addCleanup(patcher.stop)
        os.environ.pop('ACME_KEY_FOR_TEST', None)
        os.environ.pop('WHISPERTYPER_NO_CLOUD', None)

    def test_a_key_file_named_by_the_table_is_found_even_though_it_is_not_id_dot_key(self):
        with open(os.path.join(self.tmp.name, 'acme-token.txt'), 'w', encoding='utf-8') as f:
            f.write('acme-secret\n')
        self.assertEqual(config.get_provider_key('acme', keyring_backend=FakeKeyring()), 'acme-secret')
        self.assertTrue(config.key_status(keyring_backend=FakeKeyring())['acme']['present'])


if __name__ == '__main__':
    unittest.main()
