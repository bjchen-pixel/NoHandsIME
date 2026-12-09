"""E7a: shared validation of the custom service URL and model name."""
import unittest

import providers


class CustomUrlTests(unittest.TestCase):
    def ok(self, raw):
        url, message = providers.validate_custom_url(raw)
        self.assertIsNotNone(url, (raw, message))
        return url

    def bad(self, raw):
        url, message = providers.validate_custom_url(raw)
        self.assertIsNone(url, raw)
        self.assertTrue(message)
        return message

    def test_https_url_is_accepted_and_trailing_slash_and_spaces_around_are_stripped(self):
        self.assertEqual(self.ok("  https://api.example.com/v1/  "), "https://api.example.com/v1")
        self.assertEqual(self.ok("https://api.example.com"), "https://api.example.com")

    def test_other_schemes_and_non_urls_are_rejected(self):
        for raw in ("ftp://example.com/v1", "example.com/v1", "", None, "https://", "https:///v1"):
            self.bad(raw)

    def test_http_is_rejected_for_remote_hosts_with_the_https_message(self):
        for raw in ("http://example.com", "http://10.0.0.5/v1", "http://localhost.evil.com/v1"):
            self.assertIn("https://", self.bad(raw))
            self.assertIn("localhost", self.bad(raw))

    def test_http_is_accepted_only_for_the_local_machine(self):
        self.assertEqual(self.ok("http://localhost:11434/v1"), "http://localhost:11434/v1")
        self.assertEqual(self.ok("http://127.0.0.1:1234/v1/"), "http://127.0.0.1:1234/v1")
        self.assertEqual(self.ok("http://[::1]:8080/v1"), "http://[::1]:8080/v1")
        self.assertEqual(self.ok("http://localhost"), "http://localhost")

    def test_userinfo_spaces_fragments_and_control_characters_are_rejected(self):
        for raw in ("https://user:pass@example.com/v1", "https://user@example.com/v1",
                    "http://user:pass@localhost:11434/v1", "https://example.com/my v1",
                    "https://exa mple.com", "https://example.com/v1#frag", "https://example.com/v1#",
                    "https://example.com/v1\nx", "https://example.com/\tv1"):
            self.bad(raw)

    def test_query_strings_are_rejected_because_the_path_is_appended(self):
        self.bad("https://example.com/v1?key=abc")

    def test_del_character_is_rejected(self):
        self.bad("https://example.com/v1\x7fx")

    def test_invalid_ports_are_rejected_and_valid_ones_accepted(self):
        for raw in ("https://example.com:abc/v1", "https://example.com:99999/v1", "http://localhost:70000/v1",
                    "https://example.com:-1/v1", "https://example.com:/v1"):
            self.bad(raw)
        self.assertEqual(self.ok("http://localhost:65535/v1"), "http://localhost:65535/v1")

    def test_url_longer_than_500_characters_is_rejected(self):
        self.ok("https://example.com/" + "a" * 480)
        self.bad("https://example.com/" + "a" * 481)


class CustomModelTests(unittest.TestCase):
    def test_a_model_name_is_trimmed_and_returned(self):
        self.assertEqual(providers.validate_custom_model("  qwen3:8b  ")[0], "qwen3:8b")
        self.assertEqual(providers.validate_custom_model("org/Model Name 2")[0], "org/Model Name 2")

    def test_empty_none_non_string_too_long_and_control_characters_are_rejected(self):
        for raw in ("", "   ", None, 5, "m" * 201, "mo\ndel", "mo\x00del", "mo\tdel"):
            model, message = providers.validate_custom_model(raw)
            self.assertIsNone(model, repr(raw))
            self.assertTrue(message)

    def test_exactly_200_characters_is_accepted(self):
        self.assertEqual(providers.validate_custom_model("m" * 200)[0], "m" * 200)



class StoredKeyChoiceTests(unittest.TestCase):
    STORED = "https://api.example.com/v1"

    def test_stored_key_is_used_only_for_the_stored_url_after_normalization(self):
        for url in ("https://api.example.com/v1", " https://api.example.com/v1/ "):
            self.assertEqual(providers.stored_key_for_test(url, self.STORED, "k"), ("k", None))

    def test_a_different_url_gets_no_key_and_a_note_when_a_key_was_withheld(self):
        for url in ("https://evil.example.com/v1", "http://localhost:11434/v1", "https://api.example.com/v2", "bad", None):
            key, note = providers.stored_key_for_test(url, self.STORED, "k")
            self.assertIsNone(key, url)
            self.assertEqual(note, "網址和已存的不同，這次測試沒有帶已存的金鑰。")

    def test_nothing_withheld_means_no_note(self):
        self.assertEqual(providers.stored_key_for_test("https://other.example.com", self.STORED, None), (None, None))
        self.assertEqual(providers.stored_key_for_test("https://other.example.com", None, "k")[0], None)


if __name__ == "__main__":
    unittest.main()
