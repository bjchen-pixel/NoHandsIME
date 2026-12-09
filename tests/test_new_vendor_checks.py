"""E6: online key checks for OpenAI / Gemini / OpenRouter (check(key, opener) -> (True/False/None, message))."""
import io
import unittest
import urllib.error

import providers

URLS = {
    "openai": "https://api.openai.com/v1/models",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/models",
    "openrouter": "https://openrouter.ai/api/v1/key",
}
SECRET = "sk-secret-value-1234567890"


def answering(seen, code=200):
    def opener(request, timeout=None):
        seen.append((request, timeout))
        if code != 200:
            raise urllib.error.HTTPError(request.full_url, code, "x", {}, io.BytesIO(b""))
        return io.BytesIO(b"{}")
    return opener


class OnlineCheckTests(unittest.TestCase):
    def test_a_good_key_is_verified_with_one_bearer_get(self):
        for vendor, url in URLS.items():
            seen = []
            self.assertEqual(providers.check_key(vendor, SECRET, opener=answering(seen)), (True, "金鑰可用 ✓"))
            (request, timeout), = seen
            self.assertEqual((request.full_url, request.get_method()), (url, "GET"))
            self.assertEqual(request.get_header("Authorization"), "Bearer " + SECRET)
            self.assertEqual(request.get_header("User-agent"), "WhisperTyper")
            self.assertIsNone(request.data)
            self.assertEqual(timeout, 8)

    def test_rejected_keys_say_so_and_name_the_vendors_console(self):
        for vendor, label in (("openai", "OpenAI"), ("gemini", "Gemini"), ("openrouter", "OpenRouter")):
            for code in (401, 403):
                self.assertEqual(providers.check_key(vendor, SECRET, opener=answering([], code)),
                                 (False, "金鑰被拒絕，請到 %s 後台重新產生" % label))

    def test_server_errors_and_network_trouble_mean_unknown_not_rejected(self):
        def timing_out(request, timeout=None):
            raise TimeoutError()

        def unreachable(request, timeout=None):
            raise urllib.error.URLError("no route")
        for vendor, label in (("openai", "OpenAI"), ("gemini", "Gemini"), ("openrouter", "OpenRouter")):
            expected = (None, "無法連線到 %s，金鑰已存但尚未驗證" % label)
            for code in (500, 502, 404):
                self.assertEqual(providers.check_key(vendor, SECRET, opener=answering([], code)), expected)
            self.assertEqual(providers.check_key(vendor, SECRET, opener=timing_out), expected)
            self.assertEqual(providers.check_key(vendor, SECRET, opener=unreachable), expected)

    def test_messages_never_contain_the_key(self):
        for vendor in URLS:
            for opener in (answering([], 200), answering([], 401), answering([], 500)):
                self.assertNotIn(SECRET, providers.check_key(vendor, SECRET, opener=opener)[1])


if __name__ == "__main__":
    unittest.main()
