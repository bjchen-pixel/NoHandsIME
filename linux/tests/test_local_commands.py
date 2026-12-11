"""E8a: daemon commands and polish wiring for the local polish vendors (Ollama, LM Studio) on Linux."""
import http.server
import io
import json
import os
import socket
import threading
import time
import unittest

import zh_ui  # noqa: F401  (fixes the UI language to Chinese for the wording pinned here)
import urllib.error
import urllib.parse
from unittest.mock import patch

import providers
from test_status_asr import SocketBase, vt



class FakeServer:
    """An opener answering by (method, path); anything unlisted is a refused connection."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, request, timeout=None):
        self.calls.append((request.get_method(), request.full_url, timeout))
        answer = self.routes.get((request.get_method(), urllib.parse.urlsplit(request.full_url).path),
                                 ConnectionRefusedError())
        if isinstance(answer, BaseException):
            raise answer
        return io.BytesIO(json.dumps(answer).encode())


def models_list(*ids):
    return {"data": [{"id": i} for i in ids]}


class RedirectingServer:
    """A real 127.0.0.1 server: /v1/models answers 302 to /elsewhere, which would list a model if reached."""

    def __init__(self):
        outer = self
        self.hits = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                outer.hits.append(self.path)
                if self.path == "/v1/models":
                    self.send_response(302)
                    self.send_header("Location", "/elsewhere")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                else:
                    body = json.dumps({"data": [{"id": "sneaky"}]}).encode()
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

            def log_message(self, *args):
                pass
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base_url = "http://127.0.0.1:%d/v1" % self.server.server_port

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def table(self, providers):
        """providers.PROVIDERS with Ollama pointed at this server."""
        return [{**p, "base_url": self.base_url} if p["id"] == "ollama" else p for p in providers.PROVIDERS]


def ollama_with(*models):
    return FakeServer({("GET", "/v1/models"): models_list(*models),
                       ("POST", "/api/show"): {"capabilities": ["completion"]}})


def chat_opener(seen, error=None):
    def opener(request, timeout=None):
        seen.append((request, timeout))
        if error is not None:
            raise error
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": "我們明天下午四點開會。"}}]}).encode())
    return opener


class LocalBase(SocketBase):
    def command(self, text, body=None):
        return json.loads(self.daemon.handle(text if body is None else text + " " + json.dumps(body, ensure_ascii=False)))


class LocalModelsCommandTests(LocalBase):
    def models(self, vendor, opener):
        with patch.object(vt, "LOCAL_DETECT_OPENER", opener):
            return self.command("local-models " + vendor)

    def test_reports_what_is_running_and_the_saved_choice(self):
        vt.write_conf({"ollama_model": "qwen3.5:4b"})
        self.assertEqual(self.models("ollama", ollama_with("qwen3.5:4b", "llama3")),
                         {"running": True, "models": ["qwen3.5:4b", "llama3"], "model": "qwen3.5:4b"})

    def test_the_default_detection_path_never_follows_a_redirect(self):
        server = RedirectingServer()
        self.addCleanup(server.close)
        with patch.object(providers, "PROVIDERS", server.table(providers)):
            reply = self.command("local-models ollama")  # the daemon's own default opener
        self.assertEqual(reply, {"running": False, "models": [], "model": ""})
        self.assertEqual(server.hits, ["/v1/models"])

    def test_nothing_running_is_a_normal_answer(self):
        self.assertEqual(self.models("lmstudio", FakeServer({})), {"running": False, "models": [], "model": ""})

    def test_a_vendor_that_is_not_local_gets_a_not_running_answer_and_no_request(self):
        opener = FakeServer({})
        for vendor in ("groq", "custom", "nope", ""):
            self.assertEqual(self.models(vendor, opener), {"running": False, "models": [], "model": ""}, vendor)
        self.assertEqual(opener.calls, [])


class LocalSetCommandTests(LocalBase):
    def test_a_chosen_model_is_validated_saved_under_the_vendors_key_and_other_config_kept(self):
        vt.write_conf({"mode": "raw"})
        self.assertEqual(self.command("local-set ollama", {"model": " qwen3.5:4b "}), {"ok": True, "message": "已儲存"})
        self.assertEqual(self.command("local-set lmstudio", {"model": "qwen3-4b"})["ok"], True)
        self.assertEqual(vt.read_conf(), {"mode": "raw", "ollama_model": "qwen3.5:4b", "lmstudio_model": "qwen3-4b"})
        self.assertEqual(vt.local_model("ollama"), "qwen3.5:4b")

    def test_bad_input_is_refused_with_a_message_and_changes_nothing(self):
        vt.write_conf({"ollama_model": "old"})
        for text in ('local-set ollama {"model": " "}', 'local-set ollama {}', 'local-set ollama {"model": 5}',
                     "local-set ollama {not json", "local-set ollama [1]", "local-set ollama",
                     'local-set groq {"model": "m"}', 'local-set custom {"model": "m"}', 'local-set  {"model": "m"}'):
            reply = json.loads(self.daemon.handle(text))
            self.assertFalse(reply["ok"], text)
            self.assertTrue(reply["message"], text)
        self.assertEqual(vt.read_conf(), {"ollama_model": "old"})


class LocalTestCommandTests(LocalBase):
    def run_test(self, vendor, body, **opener_args):
        seen = []
        with patch.object(vt, "LOCAL_TEST_OPENER", chat_opener(seen, **opener_args)):
            reply = self.command("local-test " + vendor, body)
        return reply, seen

    def test_success_returns_the_polished_sentence_from_the_table_address_with_the_chosen_model_and_no_key(self):
        reply, seen = self.run_test("ollama", {"model": "qwen3.5:4b"})
        self.assertEqual(reply, {"ok": True, "message": "我們明天下午四點開會。"})
        request, timeout = seen[0]
        self.assertEqual(request.full_url, "http://localhost:11434/v1/chat/completions")
        self.assertIsNone(request.get_header("Authorization"))
        body = json.loads(request.data)
        self.assertEqual((body["model"], body["reasoning_effort"], timeout), ("qwen3.5:4b", "none", 30))
        self.assertEqual(vt.read_conf(), {})  # testing never saves

    def test_a_failure_is_ok_false_with_the_plain_reason(self):
        reply, _ = self.run_test("lmstudio", {"model": "m"}, error=urllib.error.URLError(ConnectionRefusedError()))
        self.assertEqual(reply, {"ok": False, "message": "連不上，請確認網址與服務是否已啟動。"})

    def test_bad_input_makes_no_request(self):
        for vendor, body in (("ollama", {}), ("ollama", {"model": " "}), ("groq", {"model": "m"}), ("custom", {"model": "m"})):
            reply, seen = self.run_test(vendor, body)
            self.assertFalse(reply["ok"], (vendor, body))
            self.assertEqual(seen, [])


class LocalStatusAndPolishTests(LocalBase):
    def test_status_json_reports_each_local_vendor_configured_and_model_next_to_custom(self):
        status = self.status()
        self.assertEqual(status["ollama"], {"configured": False, "model": ""})
        self.assertEqual(status["lmstudio"], {"configured": False, "model": ""})
        self.assertEqual(status["custom"], {"configured": False})
        self.command("local-set ollama", {"model": "qwen3.5:4b"})
        status = self.status()
        self.assertEqual(status["ollama"], {"configured": True, "model": "qwen3.5:4b"})
        self.assertEqual(status["lmstudio"], {"configured": False, "model": ""})

    def polish(self, conf):
        vt.write_conf(conf)
        seen = []
        with patch("urllib.request.urlopen", chat_opener(seen)):
            result = vt.process_text("我明天四點開會", "ai", str.strip)
        return result, seen

    def test_polish_goes_to_the_table_address_with_the_saved_model_and_no_key(self):
        info = {}
        vt.write_conf({"polish": "ollama", "ollama_model": "qwen3.5:4b"})
        seen = []
        with patch("urllib.request.urlopen", chat_opener(seen)):
            result = vt.process_text("我明天四點開會", "ai", str.strip, info=info)
        self.assertEqual(result, ("我們明天下午四點開會。", None))
        self.assertEqual(info["polish_engine"], "ollama:qwen3.5:4b")
        request, timeout = seen[0]
        self.assertEqual(request.full_url, "http://localhost:11434/v1/chat/completions")
        self.assertEqual(timeout, 30)
        self.assertIsNone(request.get_header("Authorization"))

    def test_no_saved_model_makes_no_request_and_warns_with_the_vendor_name(self):
        result, seen = self.polish({"polish": "lmstudio"})
        self.assertEqual(seen, [])
        self.assertEqual(result[1], "LM Studio（本機） 還沒選模型，已改用規則整理。")

    def test_polish_command_accepts_the_local_vendors(self):
        self.assertEqual(self.daemon.handle("polish ollama"), "ok")
        self.assertEqual(vt.read_conf()["polish"], "ollama")


class LocalCommandsDoNotBlockTests(LocalBase):
    """A slow local service must not freeze the daemon (hotkey toggle, status) during detection or 「測試」."""

    def slow_opener(self, started, release):
        def opener(request, timeout=None):
            started.set()
            release.wait(5)
            raise ConnectionRefusedError()
        return opener

    def test_the_daemon_lock_is_free_while_detection_or_a_test_waits(self):
        for text, attr in (("local-models ollama", "LOCAL_DETECT_OPENER"),
                           ('local-test ollama {"model": "m"}', "LOCAL_TEST_OPENER")):
            started, release = threading.Event(), threading.Event()
            with patch.object(vt, attr, self.slow_opener(started, release)):
                worker = threading.Thread(target=lambda: self.daemon.handle(text))
                worker.start()
                self.assertTrue(started.wait(2), text)
                got = self.daemon.lock.acquire(timeout=1)
                if got:
                    self.daemon.lock.release()
                release.set()
                worker.join(5)
            self.assertTrue(got, "daemon lock was held during " + text)

    def test_the_socket_loop_serves_another_command_while_one_is_in_flight(self):
        for text, attr in (("local-models lmstudio", "LOCAL_DETECT_OPENER"),
                           ('local-test lmstudio {"model": "m"}', "LOCAL_TEST_OPENER")):
            started, release = threading.Event(), threading.Event()
            slow_client, slow_server = socket.socketpair()
            fast_client, fast_server = socket.socketpair()
            self.addCleanup(lambda a=slow_client, b=fast_client: [x.close() for x in (a, b)])
            slow_client.sendall(text.encode())
            fast_client.sendall(b"status-json")
            with patch.object(vt, attr, self.slow_opener(started, release)):
                began = time.monotonic()
                self.daemon.serve_connection(slow_server)
                self.assertLess(time.monotonic() - began, 2, "serve_connection waited for " + text)
                self.assertTrue(started.wait(2))
                slow_client.settimeout(0.3)
                with self.assertRaises(socket.timeout):
                    slow_client.recv(65536)
                self.daemon.serve_connection(fast_server)
                fast_client.settimeout(2)
                self.assertIn("state", json.loads(fast_client.recv(65536).decode()))
                release.set()
                slow_client.settimeout(5)
                self.assertIn("ok" if "test" in text else "running", json.loads(slow_client.recv(65536).decode()))


if __name__ == "__main__":
    unittest.main()
