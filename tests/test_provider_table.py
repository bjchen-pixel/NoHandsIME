import unittest
from unittest import mock
import providers


def by_id():
    return {p["id"]: p for p in providers.PROVIDERS}


class PolishCapabilityTests(unittest.TestCase):
    def test_groq_and_deepseek_polish_over_openai_chat_and_local_has_none(self):
        table = by_id()
        self.assertEqual(table["groq"]["polish_api"], "openai_chat")
        self.assertEqual(table["deepseek"]["polish_api"], "openai_chat")
        self.assertIsNone(table["local"]["polish_api"])

    def test_base_urls(self):
        table = by_id()
        self.assertEqual(table["groq"]["base_url"], "https://api.groq.com/openai/v1")
        self.assertEqual(table["deepseek"]["base_url"], "https://api.deepseek.com")
        self.assertIsNone(table["local"]["base_url"])

    def test_polish_models_match_the_constants_the_polishers_use(self):
        import cloud_polish
        import text_processing
        table = by_id()
        self.assertEqual(table["groq"]["polish_model"], cloud_polish.POLISH_MODEL)
        self.assertEqual(table["deepseek"]["polish_model"], text_processing.DEEPSEEK_MODEL)
        self.assertIsNone(table["local"]["polish_model"])

    def test_base_url_plus_chat_completions_is_the_url_each_polisher_calls(self):
        import cloud_polish
        import text_processing
        table = by_id()
        self.assertEqual(table["groq"]["base_url"] + "/chat/completions", cloud_polish.GROQ_CHAT_URL)
        self.assertEqual(table["deepseek"]["base_url"] + "/chat/completions", text_processing.DEEPSEEK_URL)

    def test_extra_body_fields_per_vendor(self):
        table = by_id()
        self.assertEqual(table["groq"]["polish_extra"], {"reasoning_effort": "none"})
        self.assertEqual(table["deepseek"]["polish_extra"], {})
        self.assertEqual(table["local"]["polish_extra"], {})

    def test_only_groq_accepts_an_asr_vocabulary_prompt(self):
        table = by_id()
        self.assertIs(table["groq"]["asr_prompt"], True)
        self.assertIs(table["local"]["asr_prompt"], False)


class AsrPromptFlagTests(unittest.TestCase):
    def test_deepseek_does_not_take_an_asr_prompt(self):
        self.assertIs(by_id()["deepseek"]["asr_prompt"], False)

    def test_every_vendor_declares_asr_prompt_as_a_bool(self):
        for entry in providers.PROVIDERS:
            self.assertIn("asr_prompt", entry, entry["id"])
            self.assertIsInstance(entry["asr_prompt"], bool, entry["id"])


class ProviderLookupTests(unittest.TestCase):
    def test_provider_returns_the_entry_for_a_known_id(self):
        self.assertEqual(providers.provider("deepseek")["label"], "DeepSeek")

    def test_provider_returns_none_for_unknown_ids(self):
        self.assertIsNone(providers.provider("nope"))
        self.assertIsNone(providers.provider(None))

    def test_provider_returns_a_copy_so_callers_cannot_change_the_table(self):
        entry = providers.provider("groq")
        entry["label"] = "changed"
        self.assertEqual(providers.provider("groq")["label"], "Groq")

    def test_mutating_nested_values_of_a_returned_entry_leaves_the_table_unchanged(self):
        entry = providers.provider("groq")
        entry["polish_extra"]["reasoning_effort"] = "high"
        self.assertEqual(providers.provider("groq")["polish_extra"], {"reasoning_effort": "none"})


class VendorListTests(unittest.TestCase):
    def test_polish_vendors_in_table_order(self):
        self.assertEqual(providers.polish_vendors(), ["groq", "deepseek", "openai", "gemini", "openrouter", "ollama", "lmstudio", "custom"])

    def test_asr_vendors_in_table_order(self):
        self.assertEqual(providers.asr_vendors(), ["groq", "local"])


class ValidityTests(unittest.TestCase):
    def test_valid_polish_values_are_exact_polish_vendor_ids(self):
        self.assertTrue(providers.is_valid_polish("groq"))
        self.assertTrue(providers.is_valid_polish("deepseek"))
        self.assertFalse(providers.is_valid_polish("local"))
        self.assertFalse(providers.is_valid_polish("Groq"))
        self.assertFalse(providers.is_valid_polish("unknown"))
        self.assertFalse(providers.is_valid_polish(""))
        self.assertFalse(providers.is_valid_polish(None))

    def test_valid_asr_values_are_exact_asr_vendor_ids(self):
        self.assertTrue(providers.is_valid_asr("groq"))
        self.assertTrue(providers.is_valid_asr("local"))
        self.assertFalse(providers.is_valid_asr("deepseek"))
        self.assertFalse(providers.is_valid_asr("LOCAL"))
        self.assertFalse(providers.is_valid_asr(""))
        self.assertFalse(providers.is_valid_asr(None))

    def test_surrounding_whitespace_is_not_trimmed(self):
        self.assertFalse(providers.is_valid_polish(" groq "))
        self.assertFalse(providers.is_valid_asr(" local "))


class NewVendorIsOneTableEntryTests(unittest.TestCase):
    def test_appending_one_entry_makes_the_vendor_selectable_for_polish(self):
        fake = {"id": "fakeai", "label": "Fake", "asr": False, "polish": True, "needs_key": False,
                "polish_api": "openai_chat", "base_url": "http://localhost:1/v1",
                "polish_model": "m", "polish_extra": {}, "asr_prompt": False}
        with mock.patch.object(providers, "PROVIDERS", providers.PROVIDERS + [fake]):
            self.assertIn("fakeai", providers.polish_vendors())
            self.assertTrue(providers.is_valid_polish("fakeai"))
            self.assertFalse(providers.is_valid_asr("fakeai"))
        self.assertNotIn("fakeai", providers.polish_vendors())
        self.assertFalse(providers.is_valid_polish("fakeai"))


if __name__ == "__main__":
    unittest.main()


class PolishOptionsTests(unittest.TestCase):
    """What every settings window lists under 「AI 整理用哪一家」, in table order."""

    def test_real_table_keeps_todays_labels_order_and_key_needs(self):
        self.assertEqual(providers.polish_options(), [
            {"id": "groq", "label": "Groq Qwen", "needs_key": True},
            {"id": "deepseek", "label": "DeepSeek", "needs_key": True},
            {"id": "openai", "label": "OpenAI", "needs_key": True},
            {"id": "gemini", "label": "Gemini", "needs_key": True},
            {"id": "openrouter", "label": "OpenRouter", "needs_key": True},
            {"id": "ollama", "label": "Ollama（本機）", "needs_key": False},
            {"id": "lmstudio", "label": "LM Studio（本機）", "needs_key": False},
            {"id": "custom", "label": "自訂（OpenAI 相容）…", "needs_key": False},
        ])

    def test_a_vendor_added_to_the_table_shows_up_after_the_existing_ones(self):
        fake = {"id": "acme", "label": "Acme", "asr": False, "polish": True, "needs_key": True,
                "key_file": "acme.key", "env_var": "ACME_KEY", "keychain_service": "ACME_KEY",
                "polish_api": "openai_chat", "base_url": "https://acme.test/v1",
                "polish_model": "acme-1", "polish_extra": {}, "asr_prompt": False}
        with mock.patch.object(providers, "PROVIDERS", providers.PROVIDERS + [fake]):
            options = providers.polish_options()
        self.assertEqual([o["id"] for o in options],
                         ["groq", "deepseek", "openai", "gemini", "openrouter", "ollama", "lmstudio", "custom", "acme"])
        self.assertEqual(options[-1], {"id": "acme", "label": "Acme", "needs_key": True})

    def test_a_keyless_polish_vendor_is_listed_without_needing_a_key(self):
        fake = {"id": "lan", "label": "LAN", "asr": False, "polish": True, "needs_key": False,
                "key_file": None, "env_var": None, "keychain_service": None,
                "polish_api": "openai_chat", "base_url": "http://lan.test/v1",
                "polish_model": "m", "polish_extra": {}, "asr_prompt": False}
        with mock.patch.object(providers, "PROVIDERS", providers.PROVIDERS + [fake]):
            options = providers.polish_options()
        self.assertEqual(options[-1], {"id": "lan", "label": "LAN", "needs_key": False})

    def test_vendors_that_cannot_polish_are_not_listed(self):
        self.assertNotIn("local", [o["id"] for o in providers.polish_options()])


class KeyOptionsTests(unittest.TestCase):
    """The rows under 「金鑰」: one per vendor that needs a key, labelled as in the table."""

    def test_real_table_lists_groq_then_deepseek(self):
        self.assertEqual(providers.key_options(), [
            {"id": "groq", "label": "Groq"}, {"id": "deepseek", "label": "DeepSeek"},
            {"id": "openai", "label": "OpenAI"}, {"id": "gemini", "label": "Gemini"},
            {"id": "openrouter", "label": "OpenRouter"}])

    def test_keyless_vendors_get_no_key_row_and_keyed_new_ones_do(self):
        keyless = {"id": "lan", "label": "LAN", "asr": False, "polish": True, "needs_key": False}
        keyed = {"id": "acme", "label": "Acme", "asr": False, "polish": True, "needs_key": True}
        with mock.patch.object(providers, "PROVIDERS", providers.PROVIDERS + [keyless, keyed]):
            ids = [o["id"] for o in providers.key_options()]
        self.assertEqual(ids, ["groq", "deepseek", "openai", "gemini", "openrouter", "acme"])
