import os
os.environ["WHISPERTYPER_NO_CLOUD"] = "1"
import io
import json
import unittest
from unittest.mock import patch
import text_processing as tp


def fake_opener(content):
    def opener(request, timeout=None):
        body = json.loads(request.data.decode())
        assert body["model"] == "deepseek-chat" and body["temperature"] == 0.1 and timeout == 6
        assert request.headers["Authorization"].startswith("Bearer ")
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": content}}]}).encode())
    return opener


class DeepSeekTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(tp, "get_deepseek_key", return_value="sk-test")
        patcher.start(); self.addCleanup(patcher.stop)

    def test_normalize_converts_and_fixes_punctuation(self):
        self.assertEqual(tp.normalize_text("请帮我开启 VS Code,然后检查 bug.软件和网络"),
                         "請幫我開啟 VS Code，然後檢查 bug。軟體和網路")
        self.assertEqual(tp.normalize_text("版本 3.14 與 a.b 不變﹐好"), "版本 3.14 與 a.b 不變，好")

    def test_taiwan_uses_common_tai_character(self):
        self.assertEqual(tp.normalize_text("台北和台湾"), "台北和台灣")

    def test_success_returns_cleaned_text(self):
        text, warning = tp.deepseek_clean("呃我明天三點欸不是四點開會", fake_opener("我明天四點開會。"))
        self.assertEqual((text, warning), ("我明天四點開會。", None))

    def test_errors_and_timeouts_fall_back_to_input(self):
        def boom(request, timeout=None): raise TimeoutError()
        text, warning = tp.deepseek_clean("原始文字內容", boom)
        self.assertEqual(text, "原始文字內容"); self.assertIn("DeepSeek", warning)

    def test_answers_or_empty_results_are_rejected(self):
        original = "請問台北今天會下雨嗎"
        for bad in ["", "台北今天多雲時晴，降雨機率百分之二十，建議帶傘出門，因為午後可能有短暫陣雨。"]:
            text, warning = tp.deepseek_clean(original, fake_opener(bad))
            self.assertEqual(text, original); self.assertIsNotNone(warning)

    def test_missing_key_falls_back_without_network(self):
        with patch.object(tp, "get_deepseek_key", return_value=None):
            text, warning = tp.deepseek_clean("原始文字內容", lambda *a, **k: self.fail("network"))
        self.assertEqual(text, "原始文字內容"); self.assertIn("金鑰", warning)

    def test_disabled_in_config_never_touches_network(self):
        with patch.object(tp, "deepseek_enabled", return_value=False):
            text, warning = tp.deepseek_clean("原始文字內容", lambda *a, **k: self.fail("network"))
        self.assertEqual(text, "原始文字內容"); self.assertIsNotNone(warning)

    def test_config_toggle(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False) as f:
            f.write("deepseek=off\n")
        with patch.object(tp, "CONFIG_PATH", f.name), patch.dict(os.environ, {"WHISPERTYPER_NO_CLOUD": "0"}):
            self.assertFalse(tp.deepseek_enabled())
        with patch.object(tp, "CONFIG_PATH", "/nonexistent"), patch.dict(os.environ, {"WHISPERTYPER_NO_CLOUD": "0"}):
            self.assertTrue(tp.deepseek_enabled())
        os.unlink(f.name)


class DeepSeekKeyLookupTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.key_file = os.path.join(self.temp.name, "deepseek.key")
        env = {k: v for k, v in os.environ.items() if k != "DEEPSEEK_API_KEY"}
        env["WHISPERTYPER_NO_CLOUD"] = "0"
        for patcher in (patch.dict(os.environ, env, clear=True),
                        patch.object(tp, "KEY_DIR", self.temp.name),
                        patch.object(tp.subprocess, "run", side_effect=OSError("no keychain in tests"))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_key_changed_between_calls_applies_to_the_next_call(self):
        with open(self.key_file, "w") as handle:
            handle.write("sk-old\n")
        self.assertEqual(tp.get_deepseek_key(), "sk-old")
        with open(self.key_file, "w") as handle:
            handle.write("sk-new\n")
        self.assertEqual(tp.get_deepseek_key(), "sk-new")


if __name__ == "__main__":
    unittest.main()
