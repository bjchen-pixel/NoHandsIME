import http.server
import io
import json
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest import mock

import cloud_polish
import pipeline
import providers


def timing_opener(seen):
    def opener(request, timeout=None):
        seen.append(timeout)
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": "我明天四點開會。"}}]}).encode())
    return opener


class FakeServer:
    """An opener answering by (method, path); anything unlisted is a refused connection."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, request, timeout=None):
        parts = urllib.parse.urlsplit(request.full_url)
        self.calls.append({"method": request.get_method(), "url": request.full_url, "timeout": timeout,
                           "body": json.loads(request.data) if request.data else None,
                           "headers": dict(request.header_items())})
        answer = self.routes.get((request.get_method(), parts.path), ConnectionRefusedError())
        if isinstance(answer, BaseException):
            raise answer
        if callable(answer):
            answer = answer(self.calls[-1]["body"])
        return io.BytesIO(answer if isinstance(answer, bytes) else json.dumps(answer).encode())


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


NOT_RUNNING = {"running": False, "models": []}


class RedirectTests(unittest.TestCase):
    def test_detection_through_the_default_opener_never_follows_a_redirect(self):
        server = RedirectingServer()
        self.addCleanup(server.close)
        with mock.patch.object(providers, "PROVIDERS", server.table(providers)):
            self.assertEqual(providers.detect_local_models("ollama"), NOT_RUNNING)
            self.assertEqual(providers.detect_local_models("ollama", opener=urllib.request.urlopen), NOT_RUNNING)
        self.assertEqual(server.hits, ["/v1/models", "/v1/models"])


class LocalVendorTableTest(unittest.TestCase):
    def test_ollama_and_lmstudio_are_keyless_local_polish_vendors_before_custom(self):
        ids = [p["id"] for p in providers.PROVIDERS]
        self.assertEqual(ids[ids.index("openrouter") + 1:ids.index("custom")], ["ollama", "lmstudio"])
        self.assertEqual(providers.polish_vendors()[-1], "custom")
        for vendor, label, base, config_key in (
                ("ollama", "Ollama（本機）", "http://localhost:11434/v1", "ollama_model"),
                ("lmstudio", "LM Studio（本機）", "http://localhost:1234/v1", "lmstudio_model")):
            entry = providers.provider(vendor)
            self.assertEqual(entry["label"], label)
            self.assertTrue(entry["polish"])
            self.assertFalse(entry["asr"])
            self.assertFalse(entry["needs_key"])
            for field in ("key_file", "env_var", "keychain_service"):
                self.assertIsNone(entry.get(field))
            self.assertEqual(entry["polish_api"], "openai_chat")
            self.assertEqual(entry["base_url"], base)
            self.assertIsNone(entry["polish_model"])
            self.assertEqual(entry["local_detect"], vendor)
            self.assertEqual(entry["model_key"], config_key)

    def test_local_vendors_never_appear_as_key_rows(self):
        ids = [o["id"] for o in providers.key_options()]
        self.assertNotIn("ollama", ids)
        self.assertNotIn("lmstudio", ids)
        self.assertNotIn("ollama", providers.key_details())

    def test_ollama_turns_reasoning_off_and_lmstudio_sends_nothing_extra(self):
        self.assertEqual(providers.provider("ollama")["polish_extra"], {"reasoning_effort": "none"})
        self.assertEqual(providers.provider("lmstudio")["polish_extra"], {})


class PolishTimeoutTests(unittest.TestCase):
    def timeout_used(self, vendor):
        seen = []
        entry = {**providers.provider(vendor), "base_url": "http://localhost:9/v1", "polish_model": "m"}
        cloud_polish.chat_polish("我明天四點開會", "k" * 30, entry, opener=timing_opener(seen))
        return seen

    def test_a_cold_local_model_gets_30_seconds(self):
        self.assertEqual(self.timeout_used("ollama"), [30])
        self.assertEqual(self.timeout_used("lmstudio"), [30])

    def test_cloud_vendors_keep_6_seconds(self):
        self.assertEqual(self.timeout_used("openrouter"), [6])
        self.assertEqual(self.timeout_used("custom"), [6])


class DetectionTests(unittest.TestCase):
    def test_nothing_listening_means_not_running_and_never_raises(self):
        for vendor in ("ollama", "lmstudio"):
            self.assertEqual(providers.detect_local_models(vendor, opener=FakeServer({})),
                             {"running": False, "models": []})

    def test_a_timeout_or_http_error_or_bad_json_means_not_running(self):
        v1 = ("GET", "/v1/models")
        broken = (TimeoutError("slow"), OSError("down"), b"not json", b"[]", {"data": "x"}, {"nope": 1},
                  {"data": [{"id": 5}]}, urllib.error.HTTPError("u", 500, "err", {}, io.BytesIO(b"")))
        for answer in broken:
            self.assertEqual(providers.detect_local_models("ollama", opener=FakeServer({v1: answer})),
                             {"running": False, "models": []}, answer)

    def test_an_unknown_vendor_is_not_running(self):
        self.assertEqual(providers.detect_local_models("groq", opener=FakeServer({})),
                         {"running": False, "models": []})


def ollama_server(show, listed=("qwen3.5:4b", "bge-m3:latest")):
    """show: {model id: capabilities list | exception}; /api/show answers by the requested model."""
    def answer(body):
        result = show[body["model"]]
        if isinstance(result, BaseException):
            raise result
        return {"capabilities": result}
    return FakeServer({("GET", "/v1/models"): models_list(*listed), ("POST", "/api/show"): answer})


class OllamaDetectionTests(unittest.TestCase):
    def test_embedding_only_models_are_dropped_and_the_servers_order_is_kept(self):
        server = ollama_server({"qwen3.5:4b": ["completion", "vision", "tools", "thinking"],
                                "bge-m3:latest": ["embedding"], "llama3:8b": ["completion"]},
                               listed=("qwen3.5:4b", "bge-m3:latest", "llama3:8b", "qwen3.5:4b"))
        self.assertEqual(providers.detect_local_models("ollama", opener=server),
                         {"running": True, "models": ["qwen3.5:4b", "llama3:8b"]})

    def test_a_model_whose_capabilities_cannot_be_read_is_kept(self):
        for failure in (OSError("down"), TimeoutError("slow")):
            server = ollama_server({"qwen3.5:4b": failure, "bge-m3:latest": ["embedding"]})
            self.assertEqual(providers.detect_local_models("ollama", opener=server),
                             {"running": True, "models": ["qwen3.5:4b"]})
        server = FakeServer({("GET", "/v1/models"): models_list("a", "b"),
                             ("POST", "/api/show"): b"garbage"})
        self.assertEqual(providers.detect_local_models("ollama", opener=server)["models"], ["a", "b"])
        server = FakeServer({("GET", "/v1/models"): models_list("a"), ("POST", "/api/show"): {"x": 1}})
        self.assertEqual(providers.detect_local_models("ollama", opener=server)["models"], ["a"])

    def test_every_request_uses_the_timeout_goes_to_localhost_only_and_carries_no_key(self):
        server = ollama_server({"qwen3.5:4b": ["completion"], "bge-m3:latest": ["embedding"]})
        providers.detect_local_models("ollama", opener=server, timeout=0.5)
        self.assertEqual([c["method"] for c in server.calls], ["GET", "POST", "POST"])
        self.assertEqual({c["timeout"] for c in server.calls}, {0.5})
        self.assertEqual(server.calls[0]["url"], "http://localhost:11434/v1/models")
        self.assertEqual(server.calls[1]["url"], "http://localhost:11434/api/show")
        self.assertEqual(server.calls[1]["body"], {"model": "qwen3.5:4b"})
        for call in server.calls:
            self.assertNotIn("Authorization", call["headers"])

    def test_the_default_timeout_is_one_second(self):
        server = ollama_server({"qwen3.5:4b": ["completion"], "bge-m3:latest": ["embedding"]})
        providers.detect_local_models("ollama", opener=server)
        self.assertEqual({c["timeout"] for c in server.calls}, {1.0})


class LMStudioDetectionTests(unittest.TestCase):
    V1 = ("GET", "/v1/models")
    V0 = ("GET", "/api/v0/models")

    def test_embedding_models_are_dropped_by_the_v0_type(self):
        server = FakeServer({self.V1: models_list("qwen3-4b", "nomic-embed", "vl-7b"),
                             self.V0: {"data": [{"id": "qwen3-4b", "type": "llm"},
                                                {"id": "nomic-embed", "type": "embeddings"},
                                                {"id": "vl-7b", "type": "vlm"}]}})
        self.assertEqual(providers.detect_local_models("lmstudio", opener=server),
                         {"running": True, "models": ["qwen3-4b", "vl-7b"]})
        self.assertEqual(server.calls[0]["url"], "http://localhost:1234/v1/models")
        self.assertEqual(server.calls[1]["url"], "http://localhost:1234/api/v0/models")
        self.assertEqual({c["timeout"] for c in server.calls}, {1.0})

    def test_when_v0_cannot_be_read_every_listed_model_is_kept(self):
        for failure in (ConnectionRefusedError(), TimeoutError("slow"), b"garbage", {"data": "x"}, []):
            routes = {self.V1: models_list("a", "b")}
            if not isinstance(failure, ConnectionRefusedError):
                routes[self.V0] = failure
            self.assertEqual(providers.detect_local_models("lmstudio", opener=FakeServer(routes)),
                             {"running": True, "models": ["a", "b"]}, failure)

    def test_a_v0_entry_without_a_type_makes_v0_unreadable_so_every_listed_model_is_kept(self):
        server = FakeServer({self.V1: models_list("a", "emb"),
                             self.V0: {"data": [{"id": "a"}, {"id": "emb", "type": "embeddings"}]}})
        self.assertEqual(providers.detect_local_models("lmstudio", opener=server)["models"], ["a", "emb"])

    def test_a_model_v0_does_not_mention_is_kept(self):
        server = FakeServer({self.V1: models_list("a", "b"), self.V0: {"data": [{"id": "a", "type": "embeddings"}]}})
        self.assertEqual(providers.detect_local_models("lmstudio", opener=server)["models"], ["b"])


def polish_with(vendor, model, **extra):
    seen = []

    def opener(request, timeout=None):
        seen.append((request, timeout))
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": "我明天四點開會。"}}]}).encode())
    polishers = pipeline.build_polishers(vendor, builders={}, key_for=lambda v: None, opener=opener,
                                         local_model=lambda v: model, **extra)
    return pipeline.process("我明天四點開會", "ai", polishers=polishers, normalize=lambda t: t), seen, polishers[0]


class LocalPolisherTests(unittest.TestCase):
    def test_ollama_polishes_through_its_fixed_address_with_the_chosen_model_and_reasoning_off(self):
        result, seen, _ = polish_with("ollama", "qwen3.5:4b")
        self.assertEqual((result.text, result.polish_engine), ("我明天四點開會。", "ollama:qwen3.5:4b"))
        request, timeout = seen[0]
        self.assertEqual(request.full_url, "http://localhost:11434/v1/chat/completions")
        self.assertIsNone(request.get_header("Authorization"))
        body = json.loads(request.data)
        self.assertEqual((body["model"], body["reasoning_effort"], timeout), ("qwen3.5:4b", "none", 30))

    def test_lmstudio_sends_no_reasoning_switch(self):
        result, seen, _ = polish_with("lmstudio", "qwen3-4b")
        self.assertEqual(result.polish_engine, "lmstudio:qwen3-4b")
        self.assertEqual(seen[0][0].full_url, "http://localhost:1234/v1/chat/completions")
        self.assertEqual(sorted(json.loads(seen[0][0].data)),
                         ["max_tokens", "messages", "model", "stream", "temperature"])

    def test_no_chosen_model_makes_no_request_and_falls_back_with_a_warning_naming_the_vendor(self):
        for vendor, label in (("ollama", "Ollama（本機）"), ("lmstudio", "LM Studio（本機）")):
            result, seen, polisher = polish_with(vendor, None)
            self.assertEqual(seen, [])
            self.assertEqual((result.polish_engine, polisher.name), ("rules", vendor))
            self.assertIn(label, result.warning)
            self.assertNotIn("自訂", result.warning)

    def test_the_name_follows_the_current_choice(self):
        current = {"model": "a"}
        polisher = pipeline.build_polishers("ollama", builders={}, key_for=lambda v: None,
                                            local_model=lambda v: current["model"])[0]
        self.assertEqual(polisher.name, "ollama:a")
        current["model"] = "b"
        self.assertEqual(polisher.name, "ollama:b")

    def test_without_the_hook_a_local_vendor_behaves_as_unset(self):
        polisher = pipeline.build_polishers("ollama", builders={}, key_for=lambda v: None)[0]
        self.assertEqual(polisher.name, "ollama")


class SavedModelTests(unittest.TestCase):
    def test_the_chosen_model_is_read_from_the_vendors_own_config_key(self):
        values = {"ollama_model": " qwen3.5:4b ", "lmstudio_model": "qwen3-4b"}
        self.assertEqual(providers.saved_local_model("ollama", values), "qwen3.5:4b")
        self.assertEqual(providers.saved_local_model("lmstudio", values), "qwen3-4b")

    def test_missing_or_invalid_values_read_as_unset(self):
        for bad in (None, "", "   ", "x" * 201, "a\nb"):
            self.assertIsNone(providers.saved_local_model("ollama", {"ollama_model": bad}))
        self.assertIsNone(providers.saved_local_model("ollama", {}))
        self.assertIsNone(providers.saved_local_model("custom", {"custom_model": "m"}))
        self.assertIsNone(providers.saved_local_model("nope", {}))

    def test_local_vendors_lists_the_ids_a_local_models_request_may_name(self):
        self.assertEqual(providers.local_vendors(), ["ollama", "lmstudio"])


class TestLocalActionTests(unittest.TestCase):
    def run_test(self, vendor, model, opener):
        return cloud_polish.test_local(vendor, model, opener=opener)

    def test_one_fixed_sentence_goes_to_the_table_address_with_the_chosen_model_and_no_key(self):
        seen = []

        def opener(request, timeout=None):
            seen.append((request, timeout))
            return io.BytesIO(json.dumps({"choices": [{"message": {"content": "我們明天下午四點開會。"}}]}).encode())
        self.assertEqual(self.run_test("ollama", " qwen3.5:4b ", opener), (True, "我們明天下午四點開會。"))
        request, timeout = seen[0]
        self.assertEqual(request.full_url, "http://localhost:11434/v1/chat/completions")
        self.assertIsNone(request.get_header("Authorization"))
        body = json.loads(request.data)
        self.assertEqual((body["model"], body["reasoning_effort"], timeout), ("qwen3.5:4b", "none", 30))
        self.assertEqual(body["messages"][-1]["content"], cloud_polish.TEST_SENTENCE)
        seen.clear()
        self.run_test("lmstudio", "m", opener)
        self.assertEqual(seen[0][0].full_url, "http://localhost:1234/v1/chat/completions")
        self.assertNotIn("reasoning_effort", json.loads(seen[0][0].data))

    def test_failures_use_the_same_plain_reasons_as_custom(self):
        def refuse(request, timeout=None):
            raise urllib.error.URLError(ConnectionRefusedError())
        self.assertEqual(self.run_test("ollama", "m", refuse), (False, "連不上，請確認網址與服務是否已啟動。"))

        def slow(request, timeout=None):
            raise TimeoutError()
        self.assertEqual(self.run_test("ollama", "m", slow), (False, "逾時，服務太久沒有回應。"))

    def test_a_missing_model_or_unknown_vendor_is_reported_without_a_request(self):
        seen = []

        def opener(request, timeout=None):
            seen.append(request)
        self.assertEqual(self.run_test("ollama", "  ", opener), (False, "請輸入模型名稱"))
        self.assertEqual(self.run_test("groq", "m", opener)[0], False)
        self.assertEqual(seen, [])


if __name__ == "__main__":
    unittest.main()
