import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("voicetyper", Path(__file__).resolve().parents[1] / "voicetyper.py")
vt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vt)


class DaemonNormalizeTests(unittest.TestCase):
    """Linux converts exactly like Mac/Windows: shared text_processing.to_traditional + fix_punct."""

    def setUp(self):
        self.daemon = object.__new__(vt.Daemon)  # no model, no self.cc

    def test_same_conversions_as_the_shared_module(self):
        for simplified, expected in (("权限", "權限"), ("全局", "全局"), ("软件和网络", "軟體和網路"),
                                     ("设置", "設定"), ("台湾", "台灣")):
            self.assertEqual(self.daemon.normalize(simplified), expected)

    def test_punctuation_is_still_fixed_and_empty_text_passes_through(self):
        self.assertEqual(self.daemon.normalize("好,的"), "好，的")
        self.assertEqual(self.daemon.normalize(""), "")


if __name__ == "__main__":
    unittest.main()
