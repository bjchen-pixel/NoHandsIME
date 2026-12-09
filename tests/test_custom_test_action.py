"""E7a: the 「測試」 action: one fixed sentence through the real polish path, with a plain reason on failure."""
import io
import json
import socket
import unittest
import urllib.error

import cloud_polish

URL, MODEL, KEY = "https://api.example.com/v1", "m-1", "sk-secret-key-123"
GOOD = "呃我們明天下午三點不對四點開會"


def opener_returning(reply, seen=None):
    def opener(request, timeout=None):
        if seen is not None:
            seen.append((request, timeout))
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": reply}}]}).encode())
    return opener


def opener_raising(error):
    def opener(request, timeout=None):
        raise error
    return opener


class TestCustomTests(unittest.TestCase):
    def test_success_returns_the_polished_sentence_from_one_request_with_the_given_settings(self):
        seen = []
        ok, message = cloud_polish.test_custom(URL, KEY, MODEL, opener=opener_returning("我們明天下午四點開會。", seen))
        self.assertTrue(ok)
        self.assertEqual(message, "我們明天下午四點開會。")
        self.assertEqual(len(seen), 1)
        request = seen[0][0]
        self.assertEqual(request.full_url, URL + "/chat/completions")
        body = json.loads(request.data.decode())
        self.assertEqual(body["model"], MODEL)
        self.assertEqual(body["messages"][-1]["content"], cloud_polish.TEST_SENTENCE)
        self.assertEqual(request.get_header("Authorization"), "Bearer " + KEY)

    def test_without_a_key_no_authorization_header_is_sent(self):
        seen = []
        cloud_polish.test_custom("http://localhost:11434/v1", "", MODEL,
                                 opener=opener_returning("我們明天下午四點開會。", seen))
        self.assertIsNone(seen[0][0].get_header("Authorization"))

    def test_a_bad_url_or_model_is_reported_without_any_request(self):
        seen = []
        opener = opener_returning("x", seen)
        ok, message = cloud_polish.test_custom("http://example.com/v1", KEY, MODEL, opener=opener)
        self.assertFalse(ok)
        self.assertIn("https://", message)
        ok, message = cloud_polish.test_custom(URL, KEY, "  ", opener=opener)
        self.assertFalse(ok)
        self.assertIn("模型", message)
        self.assertEqual(seen, [])

    def test_401_and_403_say_the_key_was_refused_and_never_echo_the_key(self):
        for code in (401, 403):
            ok, message = cloud_polish.test_custom(
                URL, KEY, MODEL, opener=opener_raising(urllib.error.HTTPError(URL, code, "no " + KEY, {}, None)))
            self.assertFalse(ok)
            self.assertIn("金鑰被拒（%d）" % code, message)
            self.assertNotIn(KEY, message)

    def test_a_rejected_key_in_a_test_does_not_leak_into_the_pipeline_rejection_flag(self):
        import key_rejection
        key_rejection.clear()
        cloud_polish.test_custom(URL, KEY, MODEL, opener=opener_raising(urllib.error.HTTPError(URL, 401, "no", {}, None)))
        self.assertFalse(key_rejection.take())

    def assert_failure(self, opener, expected):
        ok, message = cloud_polish.test_custom(URL, KEY, MODEL, opener=opener)
        self.assertFalse(ok)
        self.assertIn(expected, message)
        self.assertNotIn(KEY, message)

    def test_timeout_is_reported_as_timeout(self):
        self.assert_failure(opener_raising(socket.timeout("timed out")), "逾時")
        self.assert_failure(opener_raising(urllib.error.URLError(socket.timeout("timed out"))), "逾時")

    def test_a_service_that_is_down_is_reported_as_unreachable(self):
        self.assert_failure(opener_raising(urllib.error.URLError(ConnectionRefusedError(KEY))), "連不上")

    def test_another_http_error_names_the_code(self):
        self.assert_failure(opener_raising(urllib.error.HTTPError(URL, 404, "nf", {}, None)), "404")

    def test_a_reply_that_is_not_openai_chat_json_is_reported_as_wrong_format(self):
        self.assert_failure(lambda request, timeout=None: io.BytesIO(b"<html>hello</html>"), "回應格式不對")
        self.assert_failure(lambda request, timeout=None: io.BytesIO(b'{"choices": []}'), "回應格式不對")

    def test_a_reply_the_safety_check_refuses_is_reported_as_such(self):
        self.assert_failure(opener_returning(""), "安全檢查退回")
        self.assert_failure(opener_returning("這是一段完全無關而且長得多的回答" * 5), "安全檢查退回")


if __name__ == "__main__":
    unittest.main()
