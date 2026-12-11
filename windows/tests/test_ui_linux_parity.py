"""S12 U4: the Windows and Linux apps word the same Chinese text the same way in English, so one product reads alike.
Reads linux/linux_text.py's EN table with ast (no gi, no import of the Linux modules)."""
import ast
import pathlib
import unittest

import whispertyper_win  # noqa: F401
from whispertyper_win import text_en

ROOT = pathlib.Path(whispertyper_win.__file__).resolve().parent.parent.parent
LINUX_TEXT = ROOT / "linux/linux_text.py"

# Same Chinese, English intentionally different (key -> why).
DIFFERENT_ON_PURPOSE = {
    "本機（不送雲端）": "Windows says 'PC', the Mac says 'Mac', Linux says 'computer' (platform word)",
    "⚠ 尚未設定金鑰，會改用本機辨識": "same platform word as above",
}


def linux_en():
    tree = ast.parse(LINUX_TEXT.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "EN" for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError("no EN table in linux_text.py")


class LinuxParityTests(unittest.TestCase):
    def test_texts_both_apps_have_read_the_same_in_english(self):
        linux = linux_en()
        common = [zh for zh in text_en.EN if zh in linux]
        differing = {zh: (text_en.EN[zh], linux[zh]) for zh in common
                     if text_en.EN[zh] != linux[zh] and zh not in DIFFERENT_ON_PURPOSE}
        self.assertEqual(differing, {})
        self.assertGreater(len(common), 30)

    def test_every_listed_exception_still_differs(self):
        linux = linux_en()
        for zh in DIFFERENT_ON_PURPOSE:
            self.assertIn(zh, linux, zh)
            self.assertNotEqual(text_en.EN[zh], linux[zh], "%s no longer differs: drop it from the list" % zh)


if __name__ == "__main__":
    unittest.main()
