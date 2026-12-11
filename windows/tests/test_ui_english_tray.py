"""S12 U4: the system tray menu and tooltip in English and (byte-identical) Chinese."""
import sys
import unittest
from unittest import mock

import whispertyper_win  # noqa: F401
from whispertyper_win import config, text_en

from tests.test_app_groq import FakeMenuItem, FakePystray
from tests.test_translate_app import _AppBase


class _TrayBase(_AppBase):
    LANG = "zh"

    def setUp(self):
        text_en.set_language(self.LANG)
        self.addCleanup(text_en.set_language, "zh")
        super().setUp()

    def tray(self):
        self.app._refresh_tray = lambda: None
        with mock.patch.dict(sys.modules, {"pystray": FakePystray}):
            icon = self.app._build_tray()
        items = [it for it in icon.menu.items if isinstance(it, FakeMenuItem)]
        return icon, items

    def texts(self):
        return [it.text for it in self.tray()[1]]


class ChineseTrayTests(_TrayBase):
    def test_the_chinese_tray_menu_is_unchanged(self):
        config.set_mode("raw")  # translation needs AI mode, so the item shows why it is unavailable
        # S13 (spec change): slimmed menu, modes in the Mac order, settings and troubleshooting in submenus.
        texts = self.texts()
        self.assertEqual(texts[0], "● 待命 · 載入中…")
        self.assertEqual(texts[1:4], ["上一句：尚無", "開始錄音（右 Alt）", "取消本次輸入（Esc）"])
        self.assertEqual(texts[4:7], ["去贅字", "AI 整理（Groq Qwen）", "原文"])
        self.assertEqual(texts[7], "說話語言：繁體中文")
        self.assertEqual(texts[8], "翻譯輸出（需選 AI 整理並允許雲端 AI 潤飾）")
        self.assertEqual(texts[9:], ["設定", "疑難排解", "結束"])

    def test_the_chinese_translate_submenu_and_tooltip_are_unchanged(self):
        items = self.tray()[1]
        translate = [i for i in items if i.text.startswith("翻譯輸出")][0]
        self.assertEqual([r.text for r in translate.action.items], ["關閉", "翻成英文", "翻成日文", "翻成韓文"])
        self.assertEqual(self.app_mod.App._tray_title(), "WhisperTyper · 右 Alt 開始／結束")


class EnglishTrayTests(_TrayBase):
    LANG = "en"

    def test_the_tray_menu_is_english(self):
        config.set_mode("raw")
        # S13 (spec change): slimmed menu, modes in the Mac order, settings and troubleshooting in submenus.
        texts = self.texts()
        self.assertEqual(texts[0], "● Idle · loading…")
        self.assertEqual(texts[1:4], ["Last sentence: none yet", "Start recording (Right Alt)",
                                      "Cancel this input (Esc)"])
        self.assertEqual(texts[4:7], ["Clean up", "AI polish (Groq Qwen)", "Original"])
        self.assertEqual(texts[7], "Spoken language: Traditional Chinese")
        self.assertEqual(texts[8], "Translate output (choose \"AI polish\" and allow cloud AI polishing first)")
        self.assertEqual(texts[9:], ["Settings", "Troubleshooting", "Quit"])

    def test_the_spoken_language_rows_name_chinese_in_english(self):
        speak = [i for i in self.tray()[1] if i.text.startswith("Spoken language")][0]
        self.assertEqual([r.text for r in speak.action.items], ["Traditional Chinese", "English"])

    def test_the_translate_submenu_is_english(self):
        translate = [i for i in self.tray()[1] if i.text.startswith("Translate output")][0]
        self.assertEqual([r.text for r in translate.action.items],
                         ["Off", "Translate to English", "Translate to Japanese", "Translate to Korean"])

    def test_translate_item_says_why_it_is_unavailable_when_speaking_english(self):
        config.set_speak("en")
        translate = [i for i in self.tray()[1] if i.text.startswith("Translate output")][0]
        self.assertEqual(translate.text, "Translate output (not available when speaking English)")

    def test_translate_item_names_the_chosen_language(self):
        config.set_mode("ai")
        config.set_translate("ja")
        with mock.patch.object(config, "deepseek_enabled", return_value=True):
            translate = [i for i in self.tray()[1] if i.text.startswith("Translate output")][0]
            self.assertEqual(translate.text, "Translate output: Translate to Japanese")

    def test_translate_item_when_off_says_off_like_the_mac(self):
        config.set_mode("ai")
        config.set_translate("off")
        with mock.patch.object(config, "deepseek_enabled", return_value=True):
            translate = [i for i in self.tray()[1] if i.text.startswith("Translate output")][0]
            self.assertEqual(translate.text, "Translate output: Off")

    def test_the_tooltip_is_english(self):
        title = self.app_mod.App._tray_title
        self.assertEqual(title(), "WhisperTyper · Right Alt to start/stop")
        config.set_translate("ja")
        self.assertEqual(title(), "WhisperTyper · Right Alt to start/stop · translate JA")
        config.set_speak("en")
        self.assertEqual(title(), "WhisperTyper · Right Alt to start/stop · speaking EN")


if __name__ == "__main__":
    unittest.main()
