"""E7a: Mac backend endpoints for the custom (OpenAI-compatible) polish service."""
import os
os.environ["WHISPERTYPER_NO_CLOUD"] = "1"
import io
import json
import urllib.error
import unittest
from pathlib import Path
from unittest.mock import patch

import text_processing
import whisper_server as module
from test_server_settings import SettingsServerBase

KEY = "sk-custom-secret-123"


class CustomServerBase(SettingsServerBase):
    def setUp(self):
        super().setUp()
        self.key_dir = Path(self.temp.name) / "keys"
        patcher = patch.object(text_processing, "KEY_DIR", str(self.key_dir))
        patcher.start()
        self.patches.append(patcher)

    def raw_post(self, path, body, headers=None, send_length=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        request = urllib.request.Request(self.base + path, data=data, headers={
            "Content-Type": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.load(error)


class GetCustomPolishTests(CustomServerBase):
    def test_unset_reports_empty_values_and_no_key(self):
        status, data = self.request("/custom_polish")
        self.assertEqual((status, data), (200, {"base_url": "", "model": "", "has_key": False}))

    def test_saved_values_and_key_presence_are_reported_but_never_the_key(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("custom_url=http://localhost:11434/v1\ncustom_model=qwen3:8b\n", encoding="utf-8")
        self.key_dir.mkdir()
        (self.key_dir / "custom.key").write_text(KEY + "\n")
        status, data = self.request("/custom_polish")
        self.assertEqual(status, 200)
        self.assertEqual(data, {"base_url": "http://localhost:11434/v1", "model": "qwen3:8b", "has_key": True})
        self.assertNotIn(KEY, json.dumps(data))


class PostCustomPolishTests(CustomServerBase):
    def test_valid_values_are_saved_normalized_and_read_back(self):
        status, data = self.request("/custom_polish", {"base_url": " http://localhost:11434/v1/ ", "model": " qwen3:8b "})
        self.assertEqual((status, data["success"]), (200, True))
        self.assertEqual(data["base_url"], "http://localhost:11434/v1")
        self.assertEqual(data["model"], "qwen3:8b")
        self.assertEqual(text_processing.custom_settings(), ("http://localhost:11434/v1", "qwen3:8b"))
        self.assertEqual(self.request("/custom_polish")[1]["model"], "qwen3:8b")

    def test_saving_keeps_the_other_config_lines(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("# mine\npolish=custom\n", encoding="utf-8")
        self.request("/custom_polish", {"base_url": "https://api.example.com/v1", "model": "m"})
        text = self.config_path.read_text(encoding="utf-8")
        self.assertIn("# mine\npolish=custom\n", text)

    def test_bad_url_or_model_gets_400_with_a_message_and_changes_nothing(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("custom_url=https://old.example.com/v1\ncustom_model=old\n", encoding="utf-8")
        before = self.config_path.read_text(encoding="utf-8")
        for body in ({"base_url": "http://example.com/v1", "model": "m"},
                     {"base_url": "https://u:p@example.com/v1", "model": "m"},
                     {"base_url": "https://example.com/v1", "model": ""},
                     {"base_url": "https://example.com/v1"},
                     {"base_url": 5, "model": "m"}):
            status, data = self.request("/custom_polish", body)
            self.assertEqual(status, 400, body)
            self.assertFalse(data["success"])
            self.assertTrue(data["error"])
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), before)

    def test_check_only_validates_without_saving_anything(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("custom_url=https://old.example.com/v1\ncustom_model=old\n", encoding="utf-8")
        before = self.config_path.read_text(encoding="utf-8")
        status, data = self.request("/custom_polish", {"base_url": "https://new.example.com/v1", "model": "new",
                                                        "check_only": "1"})
        self.assertEqual((status, data["success"]), (200, True))
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), before)
        status, data = self.request("/custom_polish", {"base_url": "http://example.com/v1", "model": "m",
                                                        "check_only": "1"})
        self.assertEqual(status, 400)
        self.assertTrue(data["error"])


def reply_opener(seen, reply="我們明天下午四點開會。", error=None):
    def opener(request, timeout=None):
        seen.append(request)
        if error is not None:
            raise error
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": reply}}]}).encode())
    return opener


class CustomTestEndpointTests(CustomServerBase):
    URL = "https://api.example.com/v1"

    def post_test(self, body, **opener_args):
        seen = []
        with patch.object(module, "CUSTOM_TEST_OPENER", reply_opener(seen, **opener_args)):
            status, data = self.request("/custom_polish/test", body)
        return status, data, seen

    def test_success_returns_ok_the_polished_text_and_a_message(self):
        status, data, seen = self.post_test({"base_url": self.URL, "model": "m", "key": KEY})
        self.assertEqual(status, 200)
        self.assertEqual((data["ok"], data["text"]), (True, "我們明天下午四點開會。"))
        self.assertTrue(data["message"])
        self.assertEqual(seen[0].full_url, self.URL + "/chat/completions")
        self.assertEqual(seen[0].get_header("Authorization"), "Bearer " + KEY)
        self.assertNotIn(KEY, json.dumps(data))

    def test_a_different_url_never_gets_the_stored_key_and_the_message_says_so(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("custom_url=https://saved.example.com/v1\ncustom_model=m\n", encoding="utf-8")
        with patch.object(text_processing, "get_provider_key", lambda vendor: "stored-" + vendor):
            _, data, seen = self.post_test({"base_url": "https://evil.example.com/v1", "model": "m"})
        self.assertIsNone(seen[0].get_header("Authorization"))
        self.assertIn("網址和已存的不同，這次測試沒有帶已存的金鑰。", data["message"])
        self.assertNotIn("stored-custom", json.dumps(data))

    def test_without_a_key_in_the_request_the_stored_key_is_used_for_the_stored_url(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("custom_url=%s/\ncustom_model=m\n" % self.URL, encoding="utf-8")
        with patch.object(text_processing, "get_provider_key", lambda vendor: "stored-" + vendor):
            _, data, seen = self.post_test({"base_url": self.URL, "model": "m"})
        self.assertTrue(data["ok"])
        self.assertEqual(seen[0].get_header("Authorization"), "Bearer stored-custom")

    def test_an_empty_key_in_the_request_means_no_key_even_if_one_is_stored(self):
        with patch.object(text_processing, "get_provider_key", lambda vendor: "stored-" + vendor):
            _, _, seen = self.post_test({"base_url": self.URL, "model": "m", "key": ""})
        self.assertIsNone(seen[0].get_header("Authorization"))

    def test_a_rejected_key_gives_ok_false_with_a_reason_and_never_echoes_the_key(self):
        error = urllib.error.HTTPError(self.URL, 401, "no " + KEY, {}, None)
        status, data, _ = self.post_test({"base_url": self.URL, "model": "m", "key": KEY}, error=error)
        self.assertEqual(status, 200)
        self.assertFalse(data["ok"])
        self.assertNotIn("text", data)
        self.assertIn("401", data["message"])
        self.assertNotIn(KEY, json.dumps(data))

    def test_bad_url_gives_ok_false_without_any_request_and_a_badly_typed_key_gets_400(self):
        status, data, seen = self.post_test({"base_url": "http://example.com/v1", "model": "m"})
        self.assertEqual((status, data["ok"]), (200, False))
        self.assertEqual(seen, [])
        status, data, seen = self.post_test({"base_url": self.URL, "model": "m", "key": 5})
        self.assertEqual(status, 400)
        self.assertEqual(seen, [])

    def test_a_key_with_spaces_is_refused_before_any_request(self):
        status, data, seen = self.post_test({"base_url": self.URL, "model": "m", "key": "ab cd"})
        self.assertEqual((status, data["ok"]), (200, False))
        self.assertEqual(seen, [])


class CustomEndpointProtectionTests(CustomServerBase):
    PATHS = ("/custom_polish", "/custom_polish/test")

    def test_requests_with_an_origin_header_are_refused_and_nothing_is_saved(self):
        for path in self.PATHS:
            status, _ = self.request(path, {"base_url": "https://api.example.com/v1", "model": "m"},
                                     origin="https://evil.example")
            self.assertEqual(status, 403, path)
        self.assertFalse(self.config_path.exists())

    def test_oversized_and_non_object_bodies_are_refused(self):
        for path in self.PATHS:
            self.assertEqual(self.raw_post(path, b"x" * 16385)[0], 400, path)
            self.assertEqual(self.raw_post(path, b"[1, 2]")[0], 400, path)
        self.assertFalse(self.config_path.exists())


class CustomKeyEndpointTests(CustomServerBase):
    def key_file(self):
        return self.key_dir / "custom.key"

    def save_key(self, key):
        return self.request("/provider_key/custom", {"key": key})

    def test_the_provider_key_endpoint_saves_a_custom_key_to_its_own_file_without_online_check(self):
        def boom(*args, **kwargs):
            raise AssertionError("network used for the custom key")
        with patch.object(module, "KEY_CHECK_OPENER", boom):
            status, data = self.save_key(" " + KEY + " ")
        self.assertEqual((status, data["success"]), (200, True))
        self.assertIsNone(data["verified"])
        self.assertEqual(self.key_file().read_text().strip(), KEY)
        self.assertEqual(oct(self.key_file().stat().st_mode & 0o777), "0o600")
        self.assertNotIn(KEY, json.dumps(data))
        self.assertTrue(self.request("/custom_polish")[1]["has_key"])

    def test_an_empty_key_removes_the_stored_key(self):
        self.save_key(KEY)
        status, data = self.save_key("")
        self.assertEqual((status, data["success"]), (200, True))
        self.assertFalse(self.key_file().exists())
        self.assertFalse(self.request("/custom_polish")[1]["has_key"])

    def clear_with_keychain(self, returncode):
        env = {k: v for k, v in os.environ.items() if k != "WHISPERTYPER_NO_CLOUD"}
        self.addCleanup(text_processing._keychain_present.clear)
        with patch.dict(os.environ, env, clear=True), \
                patch.object(text_processing.subprocess, "run") as run:
            run.return_value.returncode = returncode
            run.return_value.stdout = ""
            result = self.save_key("")
        return result, run

    def test_clearing_also_deletes_the_keychain_item_and_never_reads_it(self):
        self.save_key(KEY)
        (status, data), run = self.clear_with_keychain(0)
        self.assertEqual((status, data["success"]), (200, True))
        self.assertFalse(self.key_file().exists())
        commands = [call.args[0] for call in run.call_args_list]
        deletes = [c for c in commands if "delete-generic-password" in c]
        self.assertEqual(len(deletes), 1)
        self.assertIn("WHISPERTYPER_CUSTOM_KEY", deletes[0])
        self.assertNotIn("-w", deletes[0])
        self.assertFalse(any("find-generic-password" in c and "-w" in c for c in commands))

    def test_no_keychain_item_to_delete_is_fine(self):
        (status, data), _ = self.clear_with_keychain(44)
        self.assertEqual((status, data["success"]), (200, True))

    def test_a_failed_keychain_delete_is_reported_as_a_failure_not_success(self):
        self.save_key(KEY)
        (status, data), _ = self.clear_with_keychain(1)
        self.assertEqual(status, 500)
        self.assertFalse(data["success"])
        self.assertIn("鑰匙圈", data["error"])
        self.assertNotIn(KEY, json.dumps(data))

    def test_a_key_file_that_cannot_be_removed_is_reported_as_a_failure(self):
        self.save_key(KEY)
        with patch.object(module.os, "remove", side_effect=PermissionError("denied")):
            status, data = self.save_key("")
        self.assertEqual(status, 500)
        self.assertFalse(data["success"])

    def test_an_empty_key_with_nothing_stored_is_fine(self):
        self.assertEqual(self.save_key("")[0], 200)

    def test_a_badly_formatted_key_is_refused_and_the_old_key_stays(self):
        self.save_key(KEY)
        status, data = self.save_key("has space")
        self.assertEqual(status, 400)
        self.assertNotIn("has space", json.dumps(data))
        self.assertEqual(self.key_file().read_text().strip(), KEY)

    def test_a_vendor_that_needs_a_key_still_refuses_an_empty_key_and_keeps_its_file(self):
        self.key_dir.mkdir()
        path = self.key_dir / "openai.key"
        path.write_text("sk-existing\n")
        for body in ({"key": ""}, {"key": "   "}):
            status, data = self.request("/provider_key/openai", body)
            self.assertEqual(status, 400)
            self.assertFalse(data["success"])
        self.assertEqual(path.read_text(), "sk-existing\n")

    def test_check_only_validates_the_format(self):
        status, data = self.request("/provider_key/custom/check", {"key": ""})
        self.assertEqual((status, data["valid"]), (200, True))
        self.assertFalse(self.key_file().exists())
        self.assertFalse(self.request("/provider_key/custom/check", {"key": "a b"})[1]["valid"])


class HealthCustomTests(CustomServerBase):
    def test_health_lists_custom_among_polish_vendors_and_reports_whether_it_is_configured(self):
        data = self.request("/health")[1]
        self.assertIn("custom", [v["id"] for v in data["polish_vendors"]])
        self.assertEqual(data["custom"], {"configured": False})
        self.assertNotIn("custom", [v["id"] for v in data["key_vendors"]])
        self.request("/custom_polish", {"base_url": "https://api.example.com/v1", "model": "m"})
        self.assertEqual(self.request("/health")[1]["custom"], {"configured": True})

    def test_only_a_url_without_a_model_is_not_configured(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("custom_url=https://api.example.com/v1\n", encoding="utf-8")
        self.assertEqual(self.request("/health")[1]["custom"], {"configured": False})

    def test_a_hand_edited_insecure_url_in_the_config_counts_as_not_configured(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("custom_url=http://example.com/v1\ncustom_model=m\n", encoding="utf-8")
        self.assertEqual(self.request("/health")[1]["custom"], {"configured": False})


class EnginePolishesWithCustomTests(CustomServerBase):
    def polish(self, config_text, key=None):
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(config_text, encoding="utf-8")
        seen = []
        engine = module.WhisperEngine(transcriber=lambda *a, **k: {"text": ""})
        with patch.object(module, "deepseek_enabled", lambda: True), \
                patch.object(text_processing, "get_provider_key", lambda vendor: key), \
                patch("urllib.request.urlopen", reply_opener(seen, reply="我明天四點開會。")):
            polishers, warning = engine.polishers()
            self.assertIsNone(warning)
            return polishers[0], polishers[0].polish("我明天四點開會", None), seen

    def test_polish_custom_in_the_config_sends_to_the_saved_url_and_model(self):
        polisher, text, seen = self.polish(
            "polish=custom\ncustom_url=http://localhost:11434/v1\ncustom_model=qwen3:8b\n", key="k1")
        self.assertEqual(text, "我明天四點開會。")
        self.assertEqual(seen[0].full_url, "http://localhost:11434/v1/chat/completions")
        self.assertEqual(json.loads(seen[0].data.decode())["model"], "qwen3:8b")
        self.assertEqual(seen[0].get_header("Authorization"), "Bearer k1")

    def test_polish_custom_without_saved_settings_makes_no_request_and_warns(self):
        polisher, text, seen = self.polish("polish=custom\n")
        self.assertIsNone(text)
        self.assertEqual(seen, [])
        self.assertEqual(polisher.warning, "自訂服務還沒設定網址或模型，已改用規則整理。")


if __name__ == "__main__":
    unittest.main()
