"""E8b: the Mac copy of the local page rules (mac/LocalPolish.swift) must compute exactly what providers.py does.
The Swift helpers are compiled with tests/LocalPolishDump.swift, which prints their output for a fixed set of
inputs; this test builds the same table from providers and compares. Button labels that only live in the
window code are checked against the comment-stripped Swift source."""
import json
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

import providers
import swift_l10n
import ui_text

ROOT = pathlib.Path(__file__).resolve().parent.parent


def python_side():
    status = []
    for vendor in ("ollama", "lmstudio"):
        status.append(providers.local_status_text(vendor, None))
        for running, models in ((True, ["a", "b"]), (True, ["a"]), (True, []), (False, [])):
            status.append(providers.local_status_text(vendor, {"running": running, "models": models}))
    items = []
    for models, saved in ((["a", "b", "c"], "b"), (["a", "b"], ""), (["a", "b"], "gone"), ([], ""), ([], "gone")):
        shown, selected = providers.local_model_items(models, saved)
        items.append({"ids": [i for i, _ in shown], "labels": [l for _, l in shown], "selected": selected})
    return {
        "side": [providers.local_side_text(c, m) for c, m in ((True, "llama3"), (False, ""), (False, "llama3"), (True, ""))],
        "status": status, "items": items,
        "titles": [providers.local_page_title(v) for v in ("ollama", "lmstudio")],
        "words": [providers.LOCAL_PICK_BUTTON, providers.LOCAL_REDETECT_BUTTON, providers.LOCAL_PRIVACY_NOTE,
                  providers.LOCAL_DETECTING_TEXT],
        "submit": [providers.local_can_submit(m) for m in ("llama3", "", None)],
        "test": [providers.local_can_test(m, t) for m, t in (("llama3", False), ("llama3", True), ("", False))],
    }


def strip_comments(source):
    return re.sub(r"^\s*///?.*$", "", re.sub(r"(?<![:\"])//.*$", "", source, flags=re.M), flags=re.M)


@unittest.skipUnless(shutil.which("xcrun"), "needs the Swift toolchain (macOS)")
class SwiftComputesWhatPythonDoesTests(unittest.TestCase):
    def test_every_decision_and_composed_string_matches_providers(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = pathlib.Path(tmp) / "dump"
            subprocess.run(["xcrun", "swiftc", "-swift-version", "5", str(ROOT / "mac" / "LocalPolish.swift"),
                            str(ROOT / "tests" / "LocalPolishDump.swift"), "-o", str(binary)],
                           check=True, capture_output=True)
            swift = json.loads(subprocess.run([str(binary)], check=True, capture_output=True, text=True).stdout)
        expected = python_side()
        for key in expected:
            self.assertEqual(swift[key], expected[key], key)


MAC_ONLY = {"自訂", "：", "辨識引擎未回應，請稍後再試。"}  # words only the Mac pages use; the backend never says them


class EnglishWordingTests(unittest.TestCase):
    """S12 U2: the Swift copies of the page wording read the same in English as providers.py does (ui_text.EN),
    because both are the same Chinese key."""

    def swift_keys(self):
        keys = set()
        for name in ("LocalPolish.swift", "CustomPolish.swift"):
            for lit in swift_l10n.scan((ROOT / "mac" / name).read_text(encoding="utf-8")):
                if lit.localized:
                    keys.add(lit.key)
        return keys - MAC_ONLY

    def test_every_page_word_of_the_swift_copies_is_in_the_backend_table_with_the_same_english(self):
        mac = dict(swift_l10n.parse_strings(
            (ROOT / "mac/Resources/en.lproj/Localizable.strings").read_text(encoding="utf-8")))
        problems = {}
        for key in sorted(self.swift_keys()):
            backend = ui_text.EN.get(key.replace("%@", "%s"))
            if backend != mac[key].replace("%@", "%s"):
                problems[key] = (mac[key], backend)
        self.assertEqual(problems, {})

    def test_providers_says_it_in_english_when_asked(self):
        self.assertEqual(providers.local_side_text(False, "", "en"), ui_text.EN["尚未選模型"])
        self.assertEqual(providers.local_status_text("ollama", None, "en"), ui_text.EN["偵測中…"])
        self.assertEqual(providers.custom_side_text(False, "", "en"), ui_text.EN["尚未設定"])


class WindowLabelTests(unittest.TestCase):
    def test_the_page_buttons_read_the_same_in_the_swift_window_code(self):
        code = strip_comments((ROOT / "mac" / "LocalPolishWindow.swift").read_text(encoding="utf-8"))
        for label in ("測試", "取消", "儲存"):
            self.assertIn('NSButton(title: NSLocalizedString("%s", comment: "")' % label, code, label)
        self.assertIn("LocalPolish.redetectButton", code)
        self.assertIn("LocalPolish.privacyNote", code)

    def test_comments_do_not_count_as_code(self):
        self.assertNotIn("偵測", strip_comments('// 「偵測」\n/// 偵測\nlet a = 1  // 偵測\n'))
        self.assertIn('"https://x"', strip_comments('let u = "https://x"  // note'))


if __name__ == "__main__":
    unittest.main()
