"""E6: OpenAI / Gemini / OpenRouter are plain table entries; the polish request follows the table."""
import io
import json
import unittest

import cloud_polish
import providers


def recording_opener(seen, reply="我明天四點開會。"):
    def opener(request, timeout=None):
        seen.append(request)
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": reply}}]}).encode())
    return opener


class PolishRequestTests(unittest.TestCase):
    def polish(self, vendor, key="k-test-key"):
        seen = []
        result = cloud_polish.chat_polish("我明天四點開會", key, providers.provider(vendor),
                                          opener=recording_opener(seen))
        self.assertEqual(result, "我明天四點開會。")
        self.assertEqual(len(seen), 1)
        return seen[0], json.loads(seen[0].data.decode())

    def test_openai_polish_request(self):
        request, body = self.polish("openai")
        self.assertEqual(request.full_url, "https://api.openai.com/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer k-test-key")
        self.assertEqual(body["model"], "gpt-6-luna")
        self.assertEqual(body["reasoning_effort"], "none")
        self.assertEqual(sorted(body), ["max_tokens", "messages", "model", "reasoning_effort",
                                        "stream", "temperature"])

    def test_gemini_polish_request_sends_no_extra_parameters(self):
        request, body = self.polish("gemini")
        self.assertEqual(request.full_url,
                         "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer k-test-key")
        self.assertEqual(body["model"], "gemini-3.5-flash-lite")
        self.assertEqual(sorted(body), ["max_tokens", "messages", "model", "stream", "temperature"])

    def test_openrouter_polish_request_turns_reasoning_off_with_its_own_field(self):
        request, body = self.polish("openrouter")
        self.assertEqual(request.full_url, "https://openrouter.ai/api/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer k-test-key")
        self.assertEqual(body["model"], "qwen/qwen3.8-27b")
        self.assertEqual(body["reasoning"], {"effort": "none"})
        self.assertEqual(sorted(body), ["max_tokens", "messages", "model", "reasoning", "stream", "temperature"])


if __name__ == "__main__":
    unittest.main()
