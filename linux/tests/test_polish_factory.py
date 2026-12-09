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

FAKE = {"id": "fake", "label": "Fake", "asr": False, "polish": True, "needs_key": True,
        "key_file": "fake.key", "env_var": "FAKE_KEY", "keychain_service": "FAKE_KEY",
        "polish_api": "openai_chat", "base_url": "https://fake.test/v1",
        "polish_model": "fake-1", "polish_extra": {}, "asr_prompt": False}


class Recorder:
    """Fake opener: records the request, answers with a chat completion."""

    def __init__(self, content):
        self.content = content
        self.request = None

    def __call__(self, request, timeout=None):
        self.request = request
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": self.content}}]}).encode())


class LinuxPolisherSelectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        (self.dir / "groq.key").write_text("gsk_test\n")
        self.conf = {}
        for p in (patch.object(vt, "GROQ_KEYFILE", str(self.dir / "groq.key")),
                  patch.object(vt, "read_conf", lambda: self.conf),
                  patch.object(vt.providers, "PROVIDERS", vt.providers.PROVIDERS + [FAKE])):
            p.start()
            self.addCleanup(p.stop)

    def test_unknown_polish_setting_falls_back_to_groq(self):
        self.conf["polish"] = "nonsense"
        with patch.object(vt.cloud_polish, "groq_polish", return_value="潤飾結果") as groq:
            self.assertEqual(vt.process_text("嗯，今天要開會", "ai", str.strip), ("潤飾結果", None))
        groq.assert_called_once()

    def test_table_vendor_is_selectable_and_reads_its_key_file_beside_groq_key(self):
        (self.dir / "fake.key").write_text("fk_test\n")
        self.conf["polish"] = "fake"
        rec = Recorder("今天要開會。")
        with patch("urllib.request.urlopen", rec):
            result = vt.process_text("嗯，今天要開會", "ai", str.strip)
        self.assertEqual(result, ("今天要開會。", None))
        self.assertEqual(rec.request.full_url, "https://fake.test/v1/chat/completions")
        self.assertEqual(json.loads(rec.request.data.decode())["model"], "fake-1")
        self.assertEqual(rec.request.get_header("Authorization"), "Bearer fk_test")

    def test_table_vendor_without_key_file_falls_back_with_label_warning(self):
        self.conf["polish"] = "fake"
        with patch("urllib.request.urlopen", side_effect=AssertionError("network must not be touched")):
            self.assertEqual(vt.process_text("嗯，今天要開會", "ai", str.strip),
                             ("今天要開會", "找不到 Fake 金鑰，已改用規則整理。"))
