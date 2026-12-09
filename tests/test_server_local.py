"""E8a: Mac backend endpoints for the local polish vendors (Ollama, LM Studio)."""
import os
os.environ["WHISPERTYPER_NO_CLOUD"] = "1"
import io
import json
import unittest
import urllib.error
from unittest.mock import patch

import text_processing
import whisper_server as module
import providers
from test_local_vendors import FakeServer, RedirectingServer, models_list
from test_server_custom import CustomServerBase


def ollama_with(*models):
    return FakeServer({("GET", "/v1/models"): models_list(*models),
                       ("POST", "/api/show"): {"capabilities": ["completion"]}})


class GetLocalModelsTests(CustomServerBase):
    def get(self, vendor, opener):
        with patch.object(module, "LOCAL_DETECT_OPENER", opener):
            return self.request("/local_models/" + vendor)

    def test_reports_what_is_running_and_the_saved_choice(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("ollama_model=qwen3.5:4b\n", encoding="utf-8")
        status, data = self.get("ollama", ollama_with("qwen3.5:4b", "llama3"))
        self.assertEqual((status, data), (200, {"running": True, "models": ["qwen3.5:4b", "llama3"],
                                                "model": "qwen3.5:4b"}))

    def test_nothing_running_is_a_normal_answer_with_an_empty_choice(self):
        status, data = self.get("lmstudio", FakeServer({}))
        self.assertEqual((status, data), (200, {"running": False, "models": [], "model": ""}))

    def test_the_default_detection_path_never_follows_a_redirect(self):
        server = RedirectingServer()
        self.addCleanup(server.close)
        with patch.object(providers, "PROVIDERS", server.table(providers)):
            status, data = self.request("/local_models/ollama")  # the module's own default opener
        self.assertEqual((status, data["running"], data["models"]), (200, False, []))
        self.assertEqual(server.hits, ["/v1/models"])

    def test_unknown_or_non_local_vendors_are_404_and_no_request_is_made(self):
        opener = FakeServer({})
        for vendor in ("groq", "custom", "nope", ""):
            self.assertEqual(self.get(vendor, opener)[0], 404, vendor)
        self.assertEqual(opener.calls, [])


class PostLocalModelTests(CustomServerBase):
    def test_a_chosen_model_is_saved_under_the_vendors_own_key_and_read_back(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("# mine\npolish=ollama\n", encoding="utf-8")
        status, data = self.request("/local_models/ollama", {"model": " qwen3.5:4b "})
        self.assertEqual((status, data), (200, {"success": True, "model": "qwen3.5:4b"}))
        text = self.config_path.read_text(encoding="utf-8")
        self.assertIn("# mine\npolish=ollama\n", text)
        self.assertIn("ollama_model=qwen3.5:4b", text)
        self.assertEqual(text_processing.local_model("ollama"), "qwen3.5:4b")
        self.assertIsNone(text_processing.local_model("lmstudio"))
        self.request("/local_models/lmstudio", {"model": "qwen3-4b"})
        self.assertIn("lmstudio_model=qwen3-4b", self.config_path.read_text(encoding="utf-8"))

    def test_a_bad_model_gets_400_with_a_message_and_changes_nothing(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("ollama_model=old\n", encoding="utf-8")
        for body in ({"model": ""}, {"model": "a\nb"}, {"model": "x" * 201}, {}, {"model": 5}):
            status, data = self.request("/local_models/ollama", body)
            self.assertEqual(status, 400, body)
            self.assertFalse(data["success"])
            self.assertTrue(data["error"])
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), "ollama_model=old\n")

    def test_a_vendor_that_is_not_local_is_404_and_nothing_is_written(self):
        for vendor in ("groq", "custom", "nope"):
            self.assertEqual(self.request("/local_models/" + vendor, {"model": "m"})[0], 404, vendor)
        self.assertFalse(self.config_path.exists())

    def test_requests_with_an_origin_header_are_refused(self):
        for path in ("/local_models/ollama", "/local_models/ollama/test"):
            self.assertEqual(self.request(path, {"model": "m"}, origin="https://evil.example")[0], 403, path)
        self.assertFalse(self.config_path.exists())


def chat_opener(seen, error=None):
    def opener(request, timeout=None):
        seen.append(request)
        if error is not None:
            raise error
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": "我們明天下午四點開會。"}}]}).encode())
    return opener


class LocalTestEndpointTests(CustomServerBase):
    def post_test(self, vendor, body, **opener_args):
        seen = []
        with patch.object(module, "LOCAL_TEST_OPENER", chat_opener(seen, **opener_args)):
            status, data = self.request("/local_models/%s/test" % vendor, body)
        return status, data, seen

    def test_success_returns_ok_the_polished_text_and_a_message(self):
        status, data, seen = self.post_test("ollama", {"model": "qwen3.5:4b"})
        self.assertEqual(status, 200)
        self.assertEqual((data["ok"], data["text"]), (True, "我們明天下午四點開會。"))
        self.assertEqual(data["message"], "測試成功，整理結果：我們明天下午四點開會。")
        self.assertEqual(seen[0].full_url, "http://localhost:11434/v1/chat/completions")
        self.assertEqual(json.loads(seen[0].data)["model"], "qwen3.5:4b")
        self.assertIsNone(seen[0].get_header("Authorization"))
        self.assertFalse(self.config_path.exists())  # testing never saves

    def test_a_failure_is_ok_false_with_the_plain_reason(self):
        error = urllib.error.URLError(ConnectionRefusedError())
        status, data, _ = self.post_test("lmstudio", {"model": "m"}, error=error)
        self.assertEqual((status, data), (200, {"ok": False, "message": "連不上，請確認網址與服務是否已啟動。"}))

    def test_a_missing_model_is_ok_false_without_a_request(self):
        status, data, seen = self.post_test("ollama", {})
        self.assertEqual((status, data["ok"], seen), (200, False, []))

    def test_a_vendor_that_is_not_local_is_404(self):
        status, _, seen = self.post_test("custom", {"model": "m"})
        self.assertEqual((status, seen), (404, []))


class HealthAndPolisherTests(CustomServerBase):
    def test_health_reports_per_local_vendor_configured_and_model_next_to_custom(self):
        data = self.request("/health")[1]
        self.assertEqual(data["ollama"], {"configured": False, "model": ""})
        self.assertEqual(data["lmstudio"], {"configured": False, "model": ""})
        self.assertEqual(data["custom"], {"configured": False})
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("ollama_model=qwen3.5:4b\n", encoding="utf-8")
        data = self.request("/health")[1]
        self.assertEqual(data["ollama"], {"configured": True, "model": "qwen3.5:4b"})
        self.assertEqual(data["lmstudio"], {"configured": False, "model": ""})

    def test_the_engine_polishes_through_the_saved_model(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("polish=ollama\nollama_model=qwen3.5:4b\n", encoding="utf-8")
        engine = module.WhisperEngine(transcriber=lambda *a, **k: {"text": ""})
        with patch.object(module, "deepseek_enabled", lambda: True):
            polishers, warning = engine.polishers()
        self.assertEqual((warning, [p.name for p in polishers]), (None, ["ollama:qwen3.5:4b"]))


if __name__ == "__main__":
    unittest.main()
