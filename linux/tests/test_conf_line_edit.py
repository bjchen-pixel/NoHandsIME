import os
import stat
import unittest
from pathlib import Path
from unittest.mock import patch

from test_status_asr import SocketBase, vt  # noqa: F401  (reuses the daemon fixture)

ORIGINAL = (
    "# my notes\n"
    "mode=raw\n"
    "asr=groq   # trailing comment stays on other lines only\n"
    "\n"
    "polish=groq\n"
    "custom_key = keep me\n"
    "asr=local\n"
)


class ConfigLineEditTests(SocketBase):
    def setUp(self):
        super().setUp()
        Path(self.conf_path).write_text(ORIGINAL, encoding="utf-8")
        os.chmod(self.conf_path, 0o640)

    def lines(self):
        return Path(self.conf_path).read_text(encoding="utf-8").splitlines()

    def test_asr_write_changes_only_the_target_line_and_drops_duplicates(self):
        self.assertEqual(self.daemon.handle("asr local"), "ok")
        self.assertEqual(self.lines(), [
            "# my notes", "mode=raw", "asr=local", "", "polish=groq", "custom_key = keep me"])

    def test_write_keeps_file_mode(self):
        self.daemon.handle("asr local")
        self.assertEqual(stat.S_IMODE(os.stat(self.conf_path).st_mode), 0o640)

    def test_polish_mode_and_ai_writes_also_edit_in_place(self):
        with patch.object(vt, "notify", lambda *a, **k: None):
            self.assertEqual(self.daemon.handle("polish deepseek"), "ok")
            self.assertEqual(self.daemon.handle("mode clean"), "mode=clean")
            self.assertEqual(self.daemon.handle("ai"), "ai=off")
        self.assertEqual(self.lines(), [
            "# my notes", "mode=clean", "asr=groq   # trailing comment stays on other lines only",
            "", "polish=deepseek", "custom_key = keep me", "asr=local", "ai_cleanup=off", "deepseek=off"])
        self.assertEqual(stat.S_IMODE(os.stat(self.conf_path).st_mode), 0o640)


if __name__ == "__main__":
    unittest.main()
