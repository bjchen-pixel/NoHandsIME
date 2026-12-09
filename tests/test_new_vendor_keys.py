"""E6: key format checks for OpenAI / Gemini / OpenRouter (validate(raw) -> (key or None, message))."""
import unittest

import providers

OR_KEY = "sk-or-v1-" + "0123456789abcdef" * 4  # 9 + 64 = 73 chars


class OpenRouterFormatTests(unittest.TestCase):
    def test_official_format_is_accepted(self):
        self.assertEqual(len(OR_KEY), 73)
        key, message = providers.validate_key("openrouter", OR_KEY)
        self.assertEqual(key, OR_KEY)
        self.assertEqual(message, "已輸入 73 字元 ✓ 格式正確")

    def test_empty_input_asks_for_a_key(self):
        for raw in ("", "   ", None):
            self.assertEqual(providers.validate_key("openrouter", raw), (None, "尚未輸入"))

    def test_groq_or_openai_style_keys_are_rejected_by_prefix(self):
        self.assertEqual(providers.validate_key("openrouter", "gsk_" + "a" * 52),
                         (None, "開頭應為 sk-or-v1-"))

    def test_wrong_length_is_reported_with_the_typed_length(self):
        self.assertEqual(providers.validate_key("openrouter", OR_KEY[:-1]),
                         (None, "已輸入 72 字元，OpenRouter 金鑰應為 73 字元"))

    def test_surrounding_whitespace_is_trimmed_but_inner_whitespace_is_rejected(self):
        self.assertEqual(providers.validate_key("openrouter", "  " + OR_KEY + "\n")[0], OR_KEY)
        key, message = providers.validate_key("openrouter", OR_KEY[:20] + " " + OR_KEY[20:])
        self.assertIsNone(key)
        self.assertEqual(message, "金鑰中間不該有空格或換行，請重新貼上")

    def test_non_ascii_is_rejected(self):
        key, message = providers.validate_key("openrouter", OR_KEY[:-1] + "０")
        self.assertIsNone(key)
        self.assertEqual(message, "金鑰只會有英數字與符號，看起來貼到了其他文字")

    def test_body_must_be_64_lowercase_hex(self):
        for bad in (OR_KEY[:-1] + "g", OR_KEY[:-1] + "A"):
            self.assertEqual(providers.validate_key("openrouter", bad),
                             (None, "sk-or-v1- 後面應為 64 個小寫英數字（0-9、a-f）"))

    def test_pasted_twice_is_fixed_to_one_copy(self):
        key, message = providers.validate_key("openrouter", OR_KEY + OR_KEY)
        self.assertEqual(key, OR_KEY)
        self.assertEqual(message, "已輸入 146 字元，看起來貼了兩次，已自動改成一份 ✓")


class LooseFormatTests(unittest.TestCase):
    """OpenAI and Gemini have no verified official key format: only obvious mistakes are rejected."""
    VENDORS = ("openai", "gemini")
    PLAUSIBLE = "sk-proj-" + "Ab1_-" * 10  # 58 chars

    def test_a_plausible_key_is_accepted_whatever_its_prefix(self):
        for vendor in self.VENDORS:
            for raw in (self.PLAUSIBLE, "AIza" + "x" * 35):
                key, message = providers.validate_key(vendor, " " + raw + "\n")
                self.assertEqual(key, raw)
                self.assertEqual(message, "已輸入 %d 字元 ✓" % len(raw))

    def test_empty_input_asks_for_a_key(self):
        for vendor in self.VENDORS:
            self.assertEqual(providers.validate_key(vendor, " "), (None, "尚未輸入"))

    def test_other_vendors_keys_are_named_and_rejected(self):
        for vendor in self.VENDORS:
            self.assertEqual(providers.validate_key(vendor, "gsk_" + "a" * 52),
                             (None, "這是 Groq 的金鑰（gsk_ 開頭），請改貼到 Groq"))
            self.assertEqual(providers.validate_key(vendor, "sk-or-v1-" + "a" * 64),
                             (None, "這是 OpenRouter 的金鑰（sk-or- 開頭），請改貼到 OpenRouter"))

    def test_implausible_lengths_are_rejected(self):
        for vendor in self.VENDORS:
            self.assertEqual(providers.validate_key(vendor, "a" * 19),
                             (None, "已輸入 19 字元，太短，金鑰至少約 20 字元"))
            self.assertEqual(providers.validate_key(vendor, "a" * 301),
                             (None, "已輸入 301 字元，太長，請確認只貼了金鑰"))
            self.assertEqual(providers.validate_key(vendor, "a" * 19 + "b")[0], "a" * 19 + "b")
            self.assertEqual(providers.validate_key(vendor, "a" * 299 + "b")[0], "a" * 299 + "b")

    def test_inner_whitespace_non_ascii_and_double_paste(self):
        for vendor in self.VENDORS:
            self.assertEqual(providers.validate_key(vendor, self.PLAUSIBLE[:20] + " " + self.PLAUSIBLE[20:]),
                             (None, "金鑰中間不該有空格或換行，請重新貼上"))
            self.assertEqual(providers.validate_key(vendor, self.PLAUSIBLE + "０")[0], None)
            self.assertEqual(providers.validate_key(vendor, self.PLAUSIBLE * 2),
                             (self.PLAUSIBLE, "已輸入 116 字元，看起來貼了兩次，已自動改成一份 ✓"))


if __name__ == "__main__":
    unittest.main()
