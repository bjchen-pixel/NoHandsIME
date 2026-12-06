import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("voicetyper", Path(__file__).resolve().parents[1] / "voicetyper.py")
vt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vt)


def boom():
    raise AssertionError("config must not be read")


class ProcessTextConfReadTests(unittest.TestCase):
    def test_raw_clean_and_short_text_do_not_read_config(self):
        norm = lambda t: t.strip()
        with patch.object(vt, "read_conf", boom):
            self.assertEqual(vt.process_text("hello", "raw", norm), ("hello", None))
            text, warning = vt.process_text("hello", "clean", norm)
            self.assertIsNone(warning)
            self.assertEqual(vt.process_text("a", "ai", norm), ("a", None))
