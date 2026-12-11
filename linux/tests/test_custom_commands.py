"""E7a: daemon commands and polish wiring for the custom (OpenAI-compatible) service on Linux."""
import io
import json
import os
import socket
import threading
import time
import unittest

import zh_ui  # noqa: F401  (fixes the UI language to Chinese for the wording pinned here)
import urllib.error
from unittest.mock import patch

from test_status_asr import SocketBase, vt

KEY = "sk-custom-secret-123"
URL = "https://api.example.com/v1"


def reply_opener(seen, reply="我們明天下午四點開會。", error=None):
    def opener(request, timeout=None):
        seen.append(request)
        if error is not None:
            raise error
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": reply}}]}).encode())
    return opener


class CustomBase(SocketBase):
    def setUp(self):
        super().setUp()
        self.key_path = os.path.join(os.path.dirname(self.keyfile), "custom.key")

    def command(self, name, body=None):
        text = name if body is None else name + " " + json.dumps(body, ensure_ascii=False)
        return json.loads(self.daemon.handle(text))


class CustomGetSetTests(CustomBase):
    def test_unset_reports_empty_values_and_no_key(self):
        self.assertEqual(self.command("custom-get"), {"base_url": "", "model": "", "has_key": False})

    def test_set_validates_normalizes_saves_and_keeps_other_config(self):
        vt.write_conf({"mode": "raw"})
        reply = self.command("custom-set", {"base_url": " http://localhost:11434/v1/ ", "model": " qwen3:8b "})
        self.assertTrue(reply["ok"])
        self.assertEqual(vt.read_conf(), {"mode": "raw", "custom_url": "http://localhost:11434/v1",
                                          "custom_model": "qwen3:8b"})
        self.assertEqual(self.command("custom-get")["model"], "qwen3:8b")

    def test_bad_values_are_refused_with_a_message_and_change_nothing(self):
        vt.write_conf({"custom_url": URL, "custom_model": "old"})
        for body in ({"base_url": "http://example.com/v1", "model": "m"},
                     {"base_url": URL, "model": " "}, {"base_url": URL}, {"base_url": 5, "model": "m"}):
            reply = self.command("custom-set", body)
            self.assertFalse(reply["ok"], body)
            self.assertTrue(reply["message"])
        self.assertEqual(vt.read_conf(), {"custom_url": URL, "custom_model": "old"})

    def test_malformed_json_is_refused_not_crashed(self):
        reply = json.loads(self.daemon.handle("custom-set {not json"))
        self.assertFalse(reply["ok"])
        self.assertFalse(json.loads(self.daemon.handle("custom-set [1]"))["ok"])

    def test_has_key_follows_the_custom_key_file_and_the_key_is_never_returned(self):
        with open(self.key_path, "w") as handle:
            handle.write(KEY + "\n")
        reply = self.daemon.handle("custom-get")
        self.assertTrue(json.loads(reply)["has_key"])
        self.assertNotIn(KEY, reply)


class CustomTestCommandTests(CustomBase):
    def run_test(self, body, **opener_args):
        seen = []
        with patch.object(vt, "CUSTOM_TEST_OPENER", reply_opener(seen, **opener_args)):
            reply = self.command("custom-test", body)
        return reply, seen

    def test_success_returns_the_polished_sentence_and_sends_the_given_key(self):
        reply, seen = self.run_test({"base_url": URL, "model": "m", "key": KEY})
        self.assertEqual(reply, {"ok": True, "message": "我們明天下午四點開會。"})
        self.assertEqual(seen[0].full_url, URL + "/chat/completions")
        self.assertEqual(seen[0].get_header("Authorization"), "Bearer " + KEY)

    def test_without_a_key_field_the_stored_key_is_used_and_an_empty_one_means_none(self):
        with open(self.key_path, "w") as handle:
            handle.write("stored-key\n")
        vt.write_conf({"custom_url": URL, "custom_model": "m"})
        _, seen = self.run_test({"base_url": URL, "model": "m"})
        self.assertEqual(seen[0].get_header("Authorization"), "Bearer stored-key")
        _, seen = self.run_test({"base_url": URL, "model": "m", "key": ""})
        self.assertIsNone(seen[0].get_header("Authorization"))

    def test_a_different_url_never_gets_the_stored_key_and_the_message_says_so(self):
        with open(self.key_path, "w") as handle:
            handle.write("stored-key\n")
        vt.write_conf({"custom_url": URL, "custom_model": "m"})
        reply, seen = self.run_test({"base_url": "https://evil.example.com/v1", "model": "m"})
        self.assertIsNone(seen[0].get_header("Authorization"))
        self.assertIn("網址和已存的不同，這次測試沒有帶已存的金鑰。", reply["message"])

    def test_a_rejected_key_is_reported_without_echoing_it(self):
        error = urllib.error.HTTPError(URL, 401, "no " + KEY, {}, None)
        raw_seen = []
        with patch.object(vt, "CUSTOM_TEST_OPENER", reply_opener(raw_seen, error=error)):
            raw = self.daemon.handle("custom-test " + json.dumps({"base_url": URL, "model": "m", "key": KEY}))
        reply = json.loads(raw)
        self.assertFalse(reply["ok"])
        self.assertIn("401", reply["message"])
        self.assertNotIn(KEY, raw)

    def test_bad_input_makes_no_request(self):
        for body in ({"base_url": "http://example.com/v1", "model": "m"},
                     {"base_url": URL, "model": "m", "key": "has space"},
                     {"base_url": URL, "model": "m", "key": 5}):
            reply, seen = self.run_test(body)
            self.assertFalse(reply["ok"], body)
            self.assertEqual(seen, [])


class CustomStatusAndPolishTests(CustomBase):
    def test_status_json_says_whether_custom_is_configured(self):
        self.assertEqual(self.status()["custom"], {"configured": False})
        self.command("custom-set", {"base_url": URL, "model": "m"})
        self.assertEqual(self.status()["custom"], {"configured": True})

    def polish(self, conf, key=None):
        vt.write_conf(conf)
        if key:
            with open(self.key_path, "w") as handle:
                handle.write(key + "\n")
        seen = []
        with patch("urllib.request.urlopen", reply_opener(seen, reply="我明天四點開會。")):
            result = vt.process_text("我明天四點開會", "ai", str.strip)
        return result, seen

    def test_polish_custom_goes_to_the_saved_url_and_model_with_the_stored_key(self):
        result, seen = self.polish({"polish": "custom", "custom_url": "http://localhost:11434/v1",
                                    "custom_model": "qwen3:8b"}, key="ck-1")
        self.assertEqual(result, ("我明天四點開會。", None))
        self.assertEqual(seen[0].full_url, "http://localhost:11434/v1/chat/completions")
        self.assertEqual(json.loads(seen[0].data.decode())["model"], "qwen3:8b")
        self.assertEqual(seen[0].get_header("Authorization"), "Bearer ck-1")

    def test_polish_custom_without_a_key_sends_no_authorization(self):
        _, seen = self.polish({"polish": "custom", "custom_url": URL, "custom_model": "m"})
        self.assertIsNone(seen[0].get_header("Authorization"))

    def test_polish_custom_unset_makes_no_request_and_warns(self):
        result, seen = self.polish({"polish": "custom"})
        self.assertEqual(seen, [])
        self.assertEqual(result[1], "自訂服務還沒設定網址或模型，已改用規則整理。")

    def test_polish_command_accepts_custom(self):
        self.assertEqual(self.daemon.handle("polish custom"), "ok")
        self.assertEqual(vt.read_conf()["polish"], "custom")


class HandEditedConfigTests(CustomBase):
    BAD_URLS = ("http://example.com", "https://user:pass@api.example.com/v1", "ftp://example.com/v1",
                "https://api.example.com:99999/v1")

    def test_an_unsafe_hand_edited_url_is_treated_as_unset_everywhere(self):
        for url in self.BAD_URLS:
            vt.write_conf({"polish": "custom", "custom_url": url, "custom_model": "m"})
            self.assertEqual(self.command("custom-get")["base_url"], "", url)
            self.assertEqual(self.status()["custom"], {"configured": False}, url)
            seen = []
            with patch("urllib.request.urlopen", reply_opener(seen)), \
                    patch.object(vt, "CUSTOM_TEST_OPENER", reply_opener(seen)):
                text, warning = vt.process_text("我明天四點開會", "ai", str.strip)
            self.assertEqual(seen, [], url)
            self.assertEqual(warning, "自訂服務還沒設定網址或模型，已改用規則整理。", url)


class CustomTestDoesNotBlockTests(CustomBase):
    """A slow custom service must not freeze the daemon (hotkey toggle, status) during 「測試」."""

    def slow_opener(self, started, release):
        def opener(request, timeout=None):
            started.set()
            release.wait(5)
            return io.BytesIO(json.dumps({"choices": [{"message": {"content": "我們明天下午四點開會。"}}]}).encode())
        return opener

    def test_the_daemon_lock_is_free_while_the_network_call_runs(self):
        started, release = threading.Event(), threading.Event()
        replies = []
        body = json.dumps({"base_url": URL, "model": "m", "key": ""})
        with patch.object(vt, "CUSTOM_TEST_OPENER", self.slow_opener(started, release)):
            worker = threading.Thread(target=lambda: replies.append(self.daemon.handle("custom-test " + body)))
            worker.start()
            self.assertTrue(started.wait(2))
            got = self.daemon.lock.acquire(timeout=1)
            if got:
                self.daemon.lock.release()
            release.set()
            worker.join(5)
        self.assertTrue(got, "daemon lock was held during the custom test")
        self.assertTrue(json.loads(replies[0])["ok"])

    def test_the_socket_loop_serves_another_command_while_a_test_is_in_flight(self):
        started, release = threading.Event(), threading.Event()
        slow_client, slow_server = socket.socketpair()
        fast_client, fast_server = socket.socketpair()
        self.addCleanup(lambda: [s.close() for s in (slow_client, fast_client)])
        slow_client.sendall(("custom-test " + json.dumps({"base_url": URL, "model": "m", "key": ""})).encode())
        fast_client.sendall(b"status-json")
        with patch.object(vt, "CUSTOM_TEST_OPENER", self.slow_opener(started, release)):
            began = time.monotonic()
            self.daemon.serve_connection(slow_server)  # must return without waiting for the network
            self.assertLess(time.monotonic() - began, 2, "serve_connection waited for the slow test")
            self.assertFalse(release.is_set())
            self.assertTrue(started.wait(2))
            slow_client.settimeout(0.3)
            with self.assertRaises(socket.timeout):  # the slow client must still have no reply
                slow_client.recv(65536)
            self.daemon.serve_connection(fast_server)
            fast_client.settimeout(2)
            self.assertIn("state", json.loads(fast_client.recv(65536).decode()))
            release.set()
            slow_client.settimeout(5)
            reply = json.loads(slow_client.recv(65536).decode())
        self.assertTrue(reply["ok"])


if __name__ == "__main__":
    unittest.main()
