"""Linux ai_clean: bad JSON and safety-check rejection fall back to the original text."""
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("voicetyper", Path(__file__).resolve().parents[1] / "voicetyper.py")
vt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vt)

KEY = "sk-secret-key"
TEXT = "今天天氣很好我們去公園走走吧"


class AiCleanFailureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        keyfile = os.path.join(tmp.name, "deepseek.key")
        Path(keyfile).write_text(KEY + "\n")
        self.logged = []
        for p in (patch.object(vt, "KEYFILE", keyfile), patch.object(vt, "ai_enabled", return_value=True),
                  patch.object(vt, "log", lambda *a: self.logged.append(" ".join(map(str, a))))):
            p.start()
            self.addCleanup(p.stop)

    def call(self, raw_body):
        opener = lambda request, timeout=None: io.BytesIO(raw_body)
        with patch.object(vt.urllib.request, "urlopen", opener):
            result = vt.ai_clean(TEXT)
        self.assertNotIn(KEY, "\n".join(self.logged))
        self.assertNotIn(KEY, str(result[1]))
        return result

    def test_bad_json_returns_original_text_with_unresponsive_warning(self):
        self.assertEqual(self.call(b"not json"), (TEXT, "DeepSeek 未回應，已改用規則整理。"))

    def test_reply_rejected_by_safety_check_returns_original_text_and_its_warning(self):
        body = json.dumps({"choices": [{"message": {"content": "  "}}]}).encode()
        self.assertEqual(self.call(body), (TEXT, "DeepSeek 回傳空白，已改用規則整理。"))


if __name__ == "__main__":
    unittest.main()
