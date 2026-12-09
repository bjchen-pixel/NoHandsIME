import io
import json
import unittest

import cloud_polish


class Recorder:
    """Fake opener: records the request and timeout, answers with a chat completion."""

    def __init__(self, content="  ok  "):
        self.content = content
        self.request = None
        self.timeout = None

    def __call__(self, request, timeout=None):
        self.request = request
        self.timeout = timeout
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": self.content}}]}).encode())


def chat(base_url="https://x.test/v1", opener=None, **kwargs):
    opener = opener or Recorder()
    cloud_polish.openai_chat(base_url, "k", "m", "sys", "hi", timeout=3, opener=opener, **kwargs)
    return opener


class OpenAIChatTests(unittest.TestCase):
    def test_url_has_exactly_one_chat_completions_with_or_without_trailing_slash(self):
        self.assertEqual(chat("https://x.test/v1").request.full_url, "https://x.test/v1/chat/completions")
        self.assertEqual(chat("https://x.test/v1/").request.full_url, "https://x.test/v1/chat/completions")

    def test_body_has_default_sampling_fields_and_messages_in_order(self):
        body = json.loads(chat().request.data.decode())
        self.assertEqual(body, {"model": "m", "temperature": 0.1, "max_tokens": 1024, "stream": False,
                                "messages": [{"role": "system", "content": "sys"},
                                             {"role": "user", "content": "hi"}]})
        self.assertEqual(list(body), ["model", "temperature", "max_tokens", "stream", "messages"])

    def test_headers_method_and_timeout(self):
        rec = chat()
        self.assertEqual(rec.request.get_method(), "POST")
        self.assertEqual(rec.request.get_header("Authorization"), "Bearer k")
        self.assertEqual(rec.request.get_header("Content-type"), "application/json")
        self.assertEqual(rec.timeout, 3)

    def test_extra_fields_are_merged_before_messages(self):
        body = json.loads(chat(extra={"reasoning_effort": "none"}).request.data.decode())
        self.assertEqual(body["reasoning_effort"], "none")
        self.assertEqual(list(body), ["model", "temperature", "max_tokens", "stream",
                                      "reasoning_effort", "messages"])

    def test_extra_dict_is_not_mutated(self):
        extra = {"reasoning_effort": "none"}
        chat(extra=extra)
        self.assertEqual(extra, {"reasoning_effort": "none"})

    def test_reply_is_stripped(self):
        result = cloud_polish.openai_chat("https://x.test/v1", "k", "m", "s", "u", timeout=1,
                                          opener=Recorder("\n  hello \n"))
        self.assertEqual(result, "hello")

    def test_extra_headers_are_added(self):
        rec = chat(headers={"User-Agent": "WhisperTyper"})
        self.assertEqual(rec.request.get_header("User-agent"), "WhisperTyper")
        self.assertEqual(rec.request.get_header("Authorization"), "Bearer k")


class NoKeyTests(unittest.TestCase):
    def test_empty_or_missing_key_sends_no_authorization_header(self):
        for key in ("", None):
            opener = Recorder()
            cloud_polish.openai_chat("https://x.test/v1", key, "m", "sys", "hi", timeout=3, opener=opener)
            self.assertFalse(opener.request.has_header("Authorization"))


if __name__ == "__main__":
    unittest.main()
