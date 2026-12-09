import io
import unittest
import urllib.error
import providers


class ProviderTableTests(unittest.TestCase):
    def by_id(self):
        return {p["id"]: p for p in providers.PROVIDERS}

    def test_table_lists_groq_deepseek_local_with_capabilities(self):
        table = self.by_id()
        self.assertEqual(list(table), ["groq", "deepseek", "openai", "gemini", "openrouter", "ollama", "lmstudio", "custom", "local"])
        self.assertEqual((table["groq"]["asr"], table["groq"]["polish"]), (True, True))
        self.assertEqual((table["deepseek"]["asr"], table["deepseek"]["polish"]), (False, True))
        self.assertEqual((table["local"]["asr"], table["local"]["polish"]), (True, False))

    def test_key_details_for_cloud_vendors_and_none_for_local(self):
        table = self.by_id()
        self.assertEqual((table["groq"]["needs_key"], table["groq"]["key_file"],
                          table["groq"]["env_var"], table["groq"]["keychain_service"]),
                         (True, "groq.key", "GROQ_API_KEY", "GROQ_API_KEY"))
        self.assertEqual((table["deepseek"]["needs_key"], table["deepseek"]["key_file"],
                          table["deepseek"]["env_var"], table["deepseek"]["keychain_service"]),
                         (True, "deepseek.key", "DEEPSEEK_API_KEY", "DEEPSEEK_API_KEY"))
        self.assertFalse(table["local"]["needs_key"])
        self.assertTrue(all(table["local"][k] is None for k in ("key_file", "env_var", "keychain_service")))
        self.assertTrue(all(p["label"] for p in providers.PROVIDERS))


class ValidateDeepseekKeyTests(unittest.TestCase):
    def test_empty_input_is_rejected_as_not_entered(self):
        for raw in ("", None, "  \n\t "):
            self.assertEqual(providers.validate_deepseek_key(raw), (None, "尚未輸入"))


    def test_any_format_is_accepted_after_stripping_whitespace(self):
        key, message = providers.validate_deepseek_key("  sk-abc 123\n def  ")
        self.assertEqual(key, "sk-abc123def")
        self.assertIn("12", message)
        self.assertNotIn("abc", message)


    def test_doubled_paste_is_fixed_to_one_copy_and_says_so(self):
        one = "sk-" + "a1b2c3d4" * 4
        key, message = providers.validate_deepseek_key(one + one)
        self.assertEqual(key, one)
        self.assertIn("兩次", message)
        self.assertNotIn("a1b2c3d4", message)

    def test_odd_length_or_non_repeating_keys_are_not_halved(self):
        self.assertEqual(providers.validate_deepseek_key("abcabcx")[0], "abcabcx")
        self.assertEqual(providers.validate_deepseek_key("abcdef")[0], "abcdef")
        self.assertEqual(providers.validate_deepseek_key("aa")[0], "a")  # len>=2 doubled


SECRET = "sk-SECRETKEY0123456789"


def leaks(text, key):
    """True if any 8-character window of key appears in text (sliding, not a fixed slice)."""
    return any(key[i:i + 8] in text for i in range(len(key) - 7))


class _Resp:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return b"{}"


def raising(error):
    def opener(request, timeout=None):
        raise error
    return opener


def http_error(code):
    return urllib.error.HTTPError("https://api.deepseek.com/models", code, "x", {}, io.BytesIO(b""))


class CheckDeepseekKeyTests(unittest.TestCase):
    def test_200_is_verified_and_request_is_authenticated_models_get(self):
        seen = {}

        def opener(request, timeout=None):
            seen["request"], seen["timeout"] = request, timeout
            return _Resp()
        verified, message = providers.check_deepseek_key(SECRET, opener=opener)
        self.assertIs(verified, True)
        self.assertEqual(seen["request"].full_url, "https://api.deepseek.com/models")
        self.assertEqual(seen["request"].get_method(), "GET")
        self.assertEqual(seen["request"].get_header("Authorization"), "Bearer " + SECRET)
        self.assertEqual(seen["timeout"], 8)
        self.assertNotIn(SECRET, message)


    def test_401_and_403_are_rejected(self):
        for code in (401, 403):
            verified, message = providers.check_deepseek_key(SECRET, opener=raising(http_error(code)))
            self.assertIs(verified, False, code)
            self.assertIn("金鑰被拒絕，請到 DeepSeek 後台重新產生", message)


    def test_402_and_429_still_count_as_a_good_key(self):
        verified, message = providers.check_deepseek_key(SECRET, opener=raising(http_error(402)))
        self.assertIs(verified, True)
        self.assertIn("餘額不足", message)
        verified, message = providers.check_deepseek_key(SECRET, opener=raising(http_error(429)))
        self.assertIs(verified, True)
        self.assertTrue(message)


    def test_other_errors_and_network_failures_are_unverified_and_never_raise(self):
        errors = [http_error(500), http_error(404), urllib.error.URLError("down " + SECRET),
                  TimeoutError(SECRET), OSError(SECRET)]
        for error in errors:
            verified, message = providers.check_deepseek_key(SECRET, opener=raising(error))
            self.assertIsNone(verified, error)
            self.assertIn("無法連線到 DeepSeek，金鑰已存但尚未驗證", message)
            self.assertNotIn(SECRET, message)


    def test_no_message_contains_any_part_of_the_key(self):
        outcomes = [providers.check_deepseek_key(SECRET, opener=lambda r, timeout=None: _Resp())]
        for code in (401, 402, 403, 429, 500):
            outcomes.append(providers.check_deepseek_key(SECRET, opener=raising(http_error(code))))
        outcomes.append(providers.check_deepseek_key(SECRET, opener=raising(OSError(SECRET))))
        for verified, message in outcomes:
            self.assertFalse(leaks(message, SECRET), message)


class ValidateMessageLeakTests(unittest.TestCase):
    def test_validation_messages_never_contain_any_part_of_the_key(self):
        one = "sk-" + "a1b2c3d4e5f6" * 3
        for raw in (one, one + one, " " + one[:10] + "\n" + one[10:] + " ", "x", "xyxy"):
            key, message = providers.validate_deepseek_key(raw)
            self.assertFalse(leaks(message, one), message)


class KeyDispatchTests(unittest.TestCase):
    GROQ = "gsk_" + "a" * 52

    def test_validate_key_dispatches_by_vendor(self):
        self.assertEqual(providers.validate_key("groq", self.GROQ)[0], self.GROQ)
        self.assertEqual(providers.validate_key("groq", "sk-abc")[0], None)
        self.assertEqual(providers.validate_key("deepseek", "sk-abc")[0], "sk-abc")

    def test_unknown_or_keyless_vendor_returns_none_pair_without_raising(self):
        for vendor in ("acme", "local", None):
            key, message = providers.validate_key(vendor, "whatever")
            self.assertIsNone(key)
            self.assertTrue(message)
            verified, message = providers.check_key(vendor, "whatever", opener=lambda *a, **k: 1 / 0)
            self.assertIsNone(verified)
            self.assertTrue(message)

    def test_check_key_dispatches_by_vendor_and_passes_opener(self):
        class Resp:
            def read(self): return b""
            def __enter__(self): return self
            def __exit__(self, *a): return False
        urls = []

        def opener(request, timeout=None):
            urls.append(request.full_url)
            return Resp()
        self.assertEqual(providers.check_key("groq", self.GROQ, opener=opener)[0], True)
        self.assertEqual(providers.check_key("deepseek", "sk-abc", opener=opener)[0], True)
        self.assertIn("groq", urls[0])
        self.assertIn("deepseek", urls[1])

    def test_new_vendor_needs_only_one_table_entry(self):
        acme = {"id": "acme", "label": "Acme", "needs_key": True,
                "validate": lambda raw: (raw.strip(), "ok"),
                "check": lambda key, opener=None: (True, "fine")}
        from unittest.mock import patch
        with patch.object(providers, "PROVIDERS", providers.PROVIDERS + [acme]):
            self.assertEqual(providers.validate_key("acme", " k "), ("k", "ok"))
            self.assertEqual(providers.check_key("acme", "k"), (True, "fine"))


if __name__ == "__main__":
    unittest.main()
