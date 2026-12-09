"""E6: per-vendor key dialog details (file name, hint, placeholder) come from the table, not from window code."""
import unittest
from unittest import mock

import providers

ACME = {"id": "acme", "label": "Acme", "asr": False, "polish": True, "needs_key": True,
        "key_file": "acme-token.txt", "env_var": "ACME_KEY", "keychain_service": "ACME_KEY"}


class KeyDetailsTests(unittest.TestCase):
    def test_existing_vendors_keep_todays_dialog_text(self):
        details = providers.key_details()
        self.assertEqual(details["groq"], {"key_file": "groq.key", "key_hint": "gsk_ 開頭、56 字元",
                                           "key_placeholder": "gsk_…"})
        self.assertEqual(details["deepseek"], {"key_file": "deepseek.key", "key_hint": "",
                                               "key_placeholder": "sk-…"})

    def test_new_vendors_hint_follows_their_format(self):
        details = providers.key_details()
        self.assertEqual(details["openrouter"]["key_hint"], "sk-or-v1- 開頭、73 字元")
        self.assertEqual(details["openrouter"]["key_placeholder"], "sk-or-v1-…")
        for vendor in ("openai", "gemini"):
            self.assertEqual(details[vendor]["key_file"], vendor + ".key")
            self.assertEqual(details[vendor]["key_placeholder"], "API Key")

    def test_only_vendors_that_need_a_key_are_listed(self):
        self.assertNotIn("local", providers.key_details())

    def test_a_table_entry_alone_gives_file_name_and_defaults(self):
        with mock.patch.object(providers, "PROVIDERS", providers.PROVIDERS + [ACME]):
            self.assertEqual(providers.key_details()["acme"],
                             {"key_file": "acme-token.txt", "key_hint": "", "key_placeholder": "API Key"})


if __name__ == "__main__":
    unittest.main()
