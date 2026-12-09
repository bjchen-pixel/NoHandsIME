"""The daemon reports key presence and rejection for every vendor in the PROVIDERS table."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
spec = importlib.util.spec_from_file_location("voicetyper_keys", REPO / "linux" / "voicetyper.py")
vt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vt)

import providers

FAKE = {"id": "fake", "label": "Fake", "asr": False, "polish": True, "needs_key": True,
        "key_file": "fake.key", "env_var": "FAKE_KEY", "keychain_service": "FAKE_KEY",
        "polish_api": "openai_chat", "base_url": "https://fake.test/v1",
        "polish_model": "fake-1", "polish_extra": {}, "asr_prompt": False}


class KeyStatusTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        for p in (patch.object(vt, "GROQ_KEYFILE", str(self.tmp / "groq.key")),
                  patch.object(vt, "KEYFILE", str(self.tmp / "deepseek.key")),
                  patch.object(vt, "KEY_NOTIFIED_MTIME", {})):
            p.start()
            self.addCleanup(p.stop)

    def test_real_table_reports_groq_and_deepseek_only(self):
        (self.tmp / "groq.key").write_text("gsk_x\n")
        keys, rejected = vt.key_status()
        self.assertEqual(keys, {"groq": {"present": True, "from_env": False},
                                "deepseek": {"present": False, "from_env": False},
                                "openai": {"present": False, "from_env": False},
                                "gemini": {"present": False, "from_env": False},
                                "openrouter": {"present": False, "from_env": False}})
        self.assertEqual(rejected, [])

    def test_a_table_vendor_is_reported_from_its_key_file(self):
        with patch.object(providers, "PROVIDERS", providers.PROVIDERS + [FAKE]):
            self.assertEqual(vt.key_status()[0]["fake"], {"present": False, "from_env": False})
            (self.tmp / "fake.key").write_text("fk-1\n")
            self.assertEqual(vt.key_status()[0]["fake"], {"present": True, "from_env": False})

    def test_a_table_vendors_rejection_is_reported_until_its_key_file_changes(self):
        (self.tmp / "fake.key").write_text("fk-1\n")
        with patch.object(providers, "PROVIDERS", providers.PROVIDERS + [FAKE]), \
                patch.object(vt, "log", lambda *a: None), patch.object(vt, "notify", lambda *a, **k: None):
            vt.notify_key_rejected("fake", "polish")
            self.assertIn("fake", vt.key_status()[1])


if __name__ == "__main__":
    unittest.main()
