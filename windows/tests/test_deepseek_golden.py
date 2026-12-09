"""Golden-request characterization for the Windows DeepSeek call."""
import io
import json
import unittest

import whispertyper_win  # noqa: F401
from whispertyper_win import pipeline
from text_processing import DEEPSEEK_PROMPT


class DeepSeekGoldenRequestTests(unittest.TestCase):
    def test_process_ai_sends_the_unchanged_deepseek_request(self):
        seen = {}

        def opener(request, timeout=None):
            seen["request"], seen["timeout"] = request, timeout
            return io.BytesIO(json.dumps({"choices": [{"message": {"content": "你好。"}}]}).encode())

        result = pipeline.process("嗯你好", "ai", key_provider=lambda: "sk-secret",
                                  deepseek_enabled=True, opener=opener)
        self.assertEqual(result, ("你好。", None))
        request = seen["request"]
        self.assertEqual(request.full_url, "https://api.deepseek.com/chat/completions")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(seen["timeout"], 6)
        self.assertEqual(dict(request.header_items()), {
            "Authorization": "Bearer sk-secret", "Content-type": "application/json"})
        expected = {"model": "deepseek-chat", "temperature": 0.1, "max_tokens": 1024, "stream": False,
                    "messages": [{"role": "system", "content": DEEPSEEK_PROMPT},
                                 {"role": "user", "content": "嗯你好"}]}
        self.assertEqual(request.data, json.dumps(expected).encode("utf-8"))


if __name__ == "__main__":
    unittest.main()
