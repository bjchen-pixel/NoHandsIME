"""The key file name of a vendor comes from the table's key_file, even when it is not "<id>.key"."""
import tempfile
import unittest

import zh_ui  # noqa: F401  (fixes the UI language to Chinese for the wording pinned here)
from pathlib import Path
from unittest.mock import patch

import providers
from test_tray_refresh import tray
from test_table_vendor_keys import vt

ACME = {"id": "acme", "label": "Acme", "asr": False, "polish": True, "needs_key": True,
        "key_file": "acme-token.txt", "env_var": "ACME_KEY", "keychain_service": "ACME_KEY",
        "polish_api": "openai_chat", "base_url": "https://acme.test/v1",
        "polish_model": "acme-1", "polish_extra": {}, "asr_prompt": False}


class TrayKeyPathTests(unittest.TestCase):
    def test_the_tray_saves_a_vendors_key_to_the_tables_file_name(self):
        with patch.object(providers, "PROVIDERS", providers.PROVIDERS + [ACME]), \
             patch.object(tray, "CONFIG_DIR", Path("/cfg")):
            self.assertEqual(tray.vendor_key_path("acme"), "/cfg/acme-token.txt")
            self.assertEqual(tray.vendor_key_path("openrouter"), "/cfg/openrouter.key")


class DaemonKeyFileTests(unittest.TestCase):
    def test_the_daemon_reads_and_reports_the_key_from_the_tables_file_name(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(vt, "GROQ_KEYFILE", str(Path(tmp) / "groq.key")), \
             patch.object(vt, "KEYFILE", str(Path(tmp) / "deepseek.key")), \
             patch.object(vt, "KEY_NOTIFIED_MTIME", {}), \
             patch.object(providers, "PROVIDERS", providers.PROVIDERS + [ACME]):
            (Path(tmp) / "acme-token.txt").write_text("acme-secret\n")
            self.assertEqual(vt.vendor_key("acme"), "acme-secret")
            self.assertTrue(vt.key_status()[0]["acme"]["present"])
            self.assertFalse((Path(tmp) / "acme.key").exists())


if __name__ == "__main__":
    unittest.main()
