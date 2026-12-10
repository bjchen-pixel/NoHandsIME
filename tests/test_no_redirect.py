"""E7a R1: requests that carry a key never follow HTTP redirects (urllib would resend Authorization)."""
import json
import threading
import unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cloud_asr
import cloud_polish
import providers

KEY = "sk-redirect-secret-1"


class Target(BaseHTTPRequestHandler):
    def _any(self):
        self.server.seen.append((self.path, self.headers.get("Authorization")))
        reply = ({"text": "我們明天下午四點開會。"} if self.path.startswith("/asr")
                 else {"choices": [{"message": {"content": "我們明天下午四點開會。"}}]})
        body = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    do_GET = do_POST = _any

    def log_message(self, *args):
        pass


class Redirector(BaseHTTPRequestHandler):
    def _any(self):
        length = int(self.headers.get("Content-Length", 0))
        self.rfile.read(length)
        self.server.seen.append((self.path, self.headers.get("Authorization")))
        self.send_response(self.server.code)
        self.send_header("Location", "http://127.0.0.1:%d/stolen" % self.server.target_port)
        self.send_header("Content-Length", "0")
        self.end_headers()
    do_GET = do_POST = _any

    def log_message(self, *args):
        pass


class RedirectingServers(unittest.TestCase):
    def setUp(self):
        self.target = ThreadingHTTPServer(("127.0.0.1", 0), Target)
        self.hop = ThreadingHTTPServer(("127.0.0.1", 0), Redirector)
        self.target.seen, self.hop.seen = [], []
        self.hop.target_port = self.target.server_port
        self.hop.code = 302
        for server in (self.target, self.hop):
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
        self.url = "http://127.0.0.1:%d/v1" % self.hop.server_port

    def test_polish_does_not_follow_a_redirect_and_the_key_goes_nowhere_else(self):
        for code in (301, 302, 303, 307, 308):
            self.hop.code = code
            entry = {**providers.provider("custom"), "base_url": self.url, "polish_model": "m"}
            self.assertIsNone(cloud_polish.chat_polish("我明天四點開會", KEY, entry))
        self.assertEqual(self.target.seen, [])
        self.assertEqual(len(self.hop.seen), 5)

    def test_the_test_action_says_it_refused_to_follow(self):
        ok, message = cloud_polish.test_custom(self.url, KEY, "m")
        self.assertFalse(ok)
        self.assertIn("服務要求轉址，為了保護金鑰沒有跟過去（HTTP 302）", message)
        self.assertNotIn(KEY, message)
        self.assertEqual(self.target.seen, [])

    def test_a_key_check_does_not_follow_a_redirect_and_stays_unknown(self):
        check = providers._bearer_get_check(self.url + "/models", "X")
        verified, _ = check(KEY)
        self.assertIsNone(verified)
        self.assertEqual(self.target.seen, [])

    def test_without_a_redirect_the_default_opener_still_works(self):
        entry = {**providers.provider("custom"), "base_url": "http://127.0.0.1:%d/v1" % self.target.server_port,
                 "polish_model": "m"}
        self.assertEqual(cloud_polish.chat_polish("我明天四點開會", KEY, entry), "我們明天下午四點開會。")
        self.assertEqual(self.target.seen[0][1], "Bearer " + KEY)

    def test_groq_transcribe_does_not_follow_a_redirect_and_the_key_goes_nowhere_else(self):
        for code in (301, 302, 303, 307, 308):
            self.hop.code = code
            with mock.patch.object(cloud_asr, "GROQ_URL", self.url + "/audio"):
                self.assertIsNone(cloud_asr.groq_transcribe("unused.wav", KEY, wav_bytes=b"RIFFtiny"))
        self.assertEqual(self.target.seen, [])
        self.assertEqual(len(self.hop.seen), 5)

    def test_groq_transcribe_without_a_redirect_works_through_the_default_opener(self):
        url = "http://127.0.0.1:%d/asr" % self.target.server_port
        with mock.patch.object(cloud_asr, "GROQ_URL", url):
            result = cloud_asr.groq_transcribe("unused.wav", KEY, wav_bytes=b"RIFFtiny")
        self.assertEqual(result["text"], "我們明天下午四點開會。")
        self.assertEqual(self.target.seen[0][1], "Bearer " + KEY)


if __name__ == "__main__":
    unittest.main()
