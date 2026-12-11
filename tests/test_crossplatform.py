"""The same delivery and offline processing cases run against both Python adapters."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "linux"))
sys.path.insert(0, str(ROOT / "windows"))
os.environ["LC_ALL"] = "zh_TW.UTF-8"  # these cases assert the Chinese UI wording
os.environ.pop("LANGUAGE", None)  # LANGUAGE would outrank LC_ALL
import voicetyper as linux
import text_processing as shared
from whispertyper_win import pipeline


class CrossPlatformTests(unittest.TestCase):
    def test_common_delivery_cases(self):
        for case in json.loads((ROOT / "shared/DELIVERY_CASES.json").read_text()):
            self.assertEqual(linux.delivery_action(case["focus"]) == "paste_verified", case["paste"], case)

    def test_ai_prompt_and_limits_are_identical(self):
        self.assertEqual(linux.SYSTEM_PROMPT, shared.DEEPSEEK_PROMPT)
        self.assertEqual(linux.AI_MODEL, shared.DEEPSEEK_MODEL)
        self.assertEqual(linux.AI_TIMEOUT, shared.DEEPSEEK_TIMEOUT)

    def test_raw_clean_and_disabled_ai_use_the_same_processing(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(linux, "CONF", folder + "/config"):
            linux.set_ai(False)
            for text in ("嗯，测试台灣API 3.14", "就是說，明天四點開會。", "Hello, Python 3.14"):
                for mode in ("raw", "clean", "ai"):
                    with self.subTest(text=text, mode=mode):
                        # Linux receives text that transcribe() already normalized; Windows still normalizes inside process()
                        actual = linux.process_text(shared.normalize_text(text), mode, shared.normalize_text)
                        expected = pipeline.process(text, mode, key_provider=lambda: None, deepseek_enabled=False)
                        self.assertEqual(actual, expected)

    def test_failed_clipboard_window_does_not_claim_success(self):
        body = linux.fallback_window_body("完整結果", "無法準備剪貼簿", copied=False)
        self.assertIn("未能複製到剪貼簿", body)
        self.assertNotIn("文字已留在剪貼簿", body)


if __name__ == "__main__":
    unittest.main()
