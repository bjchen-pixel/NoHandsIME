"""E7a: the "custom" (OpenAI-compatible) vendor entry and its key format rule."""
import unittest

import providers


class CustomEntryTests(unittest.TestCase):
    def test_custom_is_a_keyless_optional_key_polish_only_entry_with_no_url_or_model(self):
        entry = providers.provider("custom")
        self.assertEqual(entry["label"], "自訂（OpenAI 相容）…")
        self.assertEqual((entry["polish"], entry["asr"]), (True, False))
        self.assertEqual(entry["polish_api"], "openai_chat")
        self.assertFalse(entry["needs_key"])
        self.assertEqual(entry["key_file"], "custom.key")
        self.assertIsNone(entry["env_var"])
        self.assertEqual(entry["keychain_service"], "WHISPERTYPER_CUSTOM_KEY")
        self.assertIsNone(entry["base_url"])
        self.assertIsNone(entry["polish_model"])
        self.assertEqual(entry["polish_extra"], {})
        self.assertIsNone(entry.get("check"))

    def test_custom_is_the_last_polish_vendor(self):
        self.assertEqual(providers.polish_vendors()[-1], "custom")
        self.assertTrue(providers.is_valid_polish("custom"))
        self.assertFalse(providers.is_valid_asr("custom"))


class CustomKeyFormatTests(unittest.TestCase):
    def test_empty_key_is_allowed_and_means_no_key(self):
        key, message = providers.validate_key("custom", "   ")
        self.assertEqual(key, "")
        self.assertTrue(message)

    def test_a_plain_key_is_trimmed_and_accepted_without_echoing_it(self):
        key, message = providers.validate_key("custom", "  lm-studio-abc  ")
        self.assertEqual(key, "lm-studio-abc")
        self.assertNotIn("lm-studio-abc", message)

    def test_short_keys_are_fine_there_is_no_vendor_format(self):
        self.assertEqual(providers.validate_key("custom", "x")[0], "x")

    def test_inner_whitespace_non_ascii_and_over_500_chars_are_rejected(self):
        for bad in ("ab cd", "ab\ncd", "金鑰abc", "k" * 501):
            key, message = providers.validate_key("custom", bad)
            self.assertIsNone(key, bad[:10])
            self.assertTrue(message)

    def test_exactly_500_chars_is_accepted(self):
        self.assertEqual(providers.validate_key("custom", "k" * 500)[0], "k" * 500)


if __name__ == "__main__":
    unittest.main()
