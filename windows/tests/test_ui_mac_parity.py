"""S12 U4: the Windows and Mac apps word the same Chinese text the same way in English
(mac/Resources/en.lproj; %@ there is %s here), so a user of both sees one product."""
import importlib.util
import pathlib
import unittest

import whispertyper_win  # noqa: F401
from whispertyper_win import text_en

ROOT = pathlib.Path(whispertyper_win.__file__).resolve().parent.parent.parent
MAC = ROOT / "mac/Resources/en.lproj"

# Windows says "PC" where the Mac says "Mac": same Chinese, intentionally different English.
PLATFORM_WORDS = {"本機（不送雲端）", "⚠ 尚未設定金鑰，會改用本機辨識"}


def mac_strings(name):
    spec = importlib.util.spec_from_file_location("swift_l10n_for_windows_tests", ROOT / "tests/swift_l10n.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return dict(module.parse_strings((MAC / name).read_text(encoding="utf-8")))


def windows_english(zh, lang="en"):
    return text_en.tr(zh, lang)


class MacParityTests(unittest.TestCase):
    def test_shared_texts_read_the_same_in_english(self):
        mac = mac_strings("Localizable.strings")
        differing, shared = {}, 0
        for zh, english in text_en.EN.items():
            if zh in PLATFORM_WORDS:
                continue
            for key in (zh, zh.replace("%s", "%@")):
                if key in mac:
                    shared += 1
                    if mac[key].replace("%@", "%s") != english:
                        differing[zh] = (mac[key], english)
        self.assertEqual(differing, {})
        self.assertGreater(shared, 25)

    def test_the_state_words_read_like_the_macs_state_table(self):
        state = mac_strings("State.strings")
        for zh, english in text_en.EN_STATE.items():
            self.assertEqual(state.get(zh), english, zh)

    def test_the_spoken_language_and_translate_menu_texts_match_the_mac(self):
        mac = mac_strings("Localizable.strings")
        self.assertEqual(windows_english("說話語言：%s"), mac["說話語言：%@"].replace("%@", "%s"))
        self.assertEqual(windows_english("翻譯輸出（說%s時不適用）"), mac["翻譯輸出（說%@時不適用）"].replace("%@", "%s"))
        self.assertEqual(windows_english("翻成%s"), mac["翻成%@"].replace("%@", "%s"))

    def test_the_translate_menu_title_reads_like_the_macs(self):
        """What the Mac menu actually shows: 翻譯輸出：%@ filled with 翻成%@ (a language) or State 關閉 (off)."""
        mac = mac_strings("Localizable.strings")
        state = mac_strings("State.strings")
        mac_on = mac["翻譯輸出：%@"].replace("%@", mac["翻成%@"].replace("%@", "Japanese"))
        mac_off = mac["翻譯輸出：%@"].replace("%@", state["關閉"])
        self.assertEqual(mac_on, "Translate output: Translate to Japanese")
        self.assertEqual(mac_off, "Translate output: Off")
        self.assertEqual(windows_english("翻譯輸出：%s").replace("%s", windows_english("翻成%s") % "Japanese"), mac_on)
        self.assertEqual(windows_english("翻譯輸出：%s").replace("%s", text_en.tr_state("關閉", "en")), mac_off)

    def test_the_polish_mode_labels_match_the_mac(self):
        mac = mac_strings("Localizable.strings")
        self.assertEqual(windows_english("AI 整理"), mac["AI 整理"])
        self.assertEqual(windows_english("AI 整理（%s）"), mac["AI 整理（%@）"].replace("%@", "%s"))
        self.assertEqual(windows_english("原文"), mac["原文"])


if __name__ == "__main__":
    unittest.main()
