"""Golden-request characterization: the bytes each polish site sends must not change."""
import io
import json
import unittest
import urllib.error
from unittest.mock import patch

import cloud_polish
import text_processing as tp


class Capture:
    def __init__(self, content="結果"):
        self.content = content
        self.request = None
        self.timeout = None

    def __call__(self, request, timeout=None):
        self.request = request
        self.timeout = timeout
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": self.content}}]}).encode())


def expected_body(model, prompt, text, extra=None):
    payload = {"model": model, "temperature": 0.1, "max_tokens": 1024, "stream": False}
    payload.update(extra or {})
    payload["messages"] = [{"role": "system", "content": prompt}, {"role": "user", "content": text}]
    return json.dumps(payload).encode()


class GroqGoldenRequestTests(unittest.TestCase):
    def test_groq_polish_request_is_unchanged(self):
        cap = Capture("你好。")
        result = cloud_polish.groq_polish("嗯你好", "gsk_secret", opener=cap)
        self.assertEqual(result, "你好。")
        self.assertEqual(cap.request.full_url, "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(cap.request.get_method(), "POST")
        self.assertEqual(cap.timeout, 6)
        self.assertEqual(dict(cap.request.header_items()), {
            "Authorization": "Bearer gsk_secret", "Content-type": "application/json",
            "User-agent": "WhisperTyper"})
        self.assertEqual(cap.request.data, expected_body(
            "qwen/qwen3.8-27b", cloud_polish.build_system_prompt(None), "嗯你好",
            {"reasoning_effort": "none"}))

    def test_groq_polish_custom_timeout_and_model_are_sent(self):
        cap = Capture("你好。")
        cloud_polish.groq_polish("嗯你好", "gsk_secret", model="other/model", timeout=9, opener=cap)
        self.assertEqual(cap.timeout, 9)
        self.assertEqual(json.loads(cap.request.data)["model"], "other/model")


class DeepSeekCleanGoldenRequestTests(unittest.TestCase):
    def test_deepseek_clean_request_is_unchanged(self):
        cap = Capture("你好。")
        with patch.object(tp, "get_deepseek_key", return_value="sk-secret"), \
                patch.object(tp, "deepseek_enabled", return_value=True):
            result = tp.deepseek_clean("嗯你好", cap)
        self.assertEqual(result, ("你好。", None))
        self.assertEqual(cap.request.full_url, "https://api.deepseek.com/chat/completions")
        self.assertEqual(cap.request.get_method(), "POST")
        self.assertEqual(cap.timeout, 6)
        self.assertEqual(dict(cap.request.header_items()), {
            "Authorization": "Bearer sk-secret", "Content-type": "application/json"})
        self.assertEqual(cap.request.data, expected_body("deepseek-chat", tp.DEEPSEEK_PROMPT, "嗯你好"))


def http_error(code):
    return urllib.error.HTTPError("https://api.deepseek.com/chat/completions", code, "err", {}, io.BytesIO(b"{}"))


def raising(error):
    def opener(request, timeout=None):
        raise error
    return opener


class DeepSeekCleanFailureTests(unittest.TestCase):
    def clean(self, opener, text="嗯你好世界"):
        with patch.object(tp, "get_deepseek_key", return_value="sk-secret"), \
                patch.object(tp, "deepseek_enabled", return_value=True):
            with self.assertLogs(tp.logger, level="DEBUG") as logs:
                tp.logger.warning("sentinel")
                result = tp.deepseek_clean(text, opener)
        self.assertNotIn("sk-secret", "\n".join(logs.output))
        return result

    def test_401_and_403_return_the_rejected_warning(self):
        for code in (401, 403):
            self.assertEqual(self.clean(raising(http_error(code))),
                             ("嗯你好世界", tp.DEEPSEEK_REJECTED_WARNING))

    def test_other_http_errors_timeouts_and_bad_json_fall_back_with_unresponsive_warning(self):
        unresponsive = "DeepSeek 未回應，已改用規則整理。"
        bad_json = lambda request, timeout=None: io.BytesIO(b"not json")
        for opener in (raising(http_error(500)), raising(TimeoutError("sk-secret")), bad_json):
            self.assertEqual(self.clean(opener), ("嗯你好世界", unresponsive))

    def test_answer_like_result_is_rejected_by_the_safety_check(self):
        text, warning = self.clean(Capture(""))
        self.assertEqual(text, "嗯你好世界")
        self.assertIsNotNone(warning)


if __name__ == "__main__":
    unittest.main()
