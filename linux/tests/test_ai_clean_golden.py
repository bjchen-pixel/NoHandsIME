"""Golden-request characterization for the Linux DeepSeek cleanup call."""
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


class AiCleanGoldenRequestTests(unittest.TestCase):
    def test_ai_clean_request_is_unchanged(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        keyfile = os.path.join(tmp.name, "deepseek.key")
        Path(keyfile).write_text("sk-secret\n")
        seen = {}

        def fake_urlopen(request, timeout=None):
            seen["request"], seen["timeout"] = request, timeout
            return io.BytesIO(json.dumps({"choices": [{"message": {"content": "你好。"}}]}).encode())

        with patch.object(vt, "KEYFILE", keyfile), patch.object(vt, "ai_enabled", return_value=True), \
                patch.object(vt.urllib.request, "urlopen", fake_urlopen):
            result = vt.ai_clean("嗯你好")
        self.assertEqual(result, ("你好。", None))
        request = seen["request"]
        self.assertEqual(request.full_url, "https://api.deepseek.com/chat/completions")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(seen["timeout"], 6)
        self.assertEqual(dict(request.header_items()), {
            "Authorization": "Bearer sk-secret", "Content-type": "application/json"})
        expected = {"model": "deepseek-chat", "temperature": 0.1, "max_tokens": 1024, "stream": False,
                    "messages": [{"role": "system", "content": vt.SYSTEM_PROMPT},
                                 {"role": "user", "content": "嗯你好"}]}
        self.assertEqual(request.data, json.dumps(expected).encode())


if __name__ == "__main__":
    unittest.main()
