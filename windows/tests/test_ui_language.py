"""S12 U4: the Windows UI follows the Windows display language (Chinese -> today's Chinese, anything else -> English)."""
import os
import types
import unittest
from unittest import mock

import whispertyper_win  # noqa: F401  (puts the repo root on sys.path)
from whispertyper_win import text_en


def language_for(langid):
    """ui_language() on a Windows whose display language id is `langid`."""
    env = {k: v for k, v in os.environ.items() if k != "WHISPERTYPER_UI_LANG"}
    with mock.patch.dict(os.environ, env, clear=True), \
            mock.patch.object(text_en, "_windows_langid", return_value=langid, create=True):
        return text_en.ui_language()


class UiLanguageTests(unittest.TestCase):
    def test_traditional_chinese_windows_is_chinese(self):
        self.assertEqual(language_for(0x0404), "zh")

    def test_simplified_chinese_windows_is_chinese(self):
        self.assertEqual(language_for(0x0804), "zh")

    def test_english_windows_is_english(self):
        self.assertEqual(language_for(0x0409), "en")

    def test_japanese_windows_is_english(self):
        self.assertEqual(language_for(0x0411), "en")

    def test_the_env_override_beats_the_windows_language(self):
        with mock.patch.dict(os.environ, {"WHISPERTYPER_UI_LANG": "en"}), \
                mock.patch.object(text_en, "_windows_langid", return_value=0x0404, create=True):
            self.assertEqual(text_en.ui_language(), "en")

    def test_without_the_windows_api_the_ui_stays_chinese_as_before(self):
        env = {k: v for k, v in os.environ.items() if k != "WHISPERTYPER_UI_LANG"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(text_en, "ctypes", types.SimpleNamespace()):  # no windll
            self.assertEqual(text_en.ui_language(), "zh")


class TrTests(unittest.TestCase):
    def tearDown(self):
        text_en.set_language("zh")

    def test_chinese_ui_returns_the_chinese_text_unchanged(self):
        with mock.patch.dict(text_en.EN, {"測試句": "A test sentence"}):
            self.assertEqual(text_en.tr("測試句", "zh"), "測試句")

    def test_english_ui_returns_the_windows_table_entry(self):
        with mock.patch.dict(text_en.EN, {"測試句": "A test sentence"}):
            self.assertEqual(text_en.tr("測試句", "en"), "A test sentence")

    def test_english_ui_falls_back_to_the_shared_table(self):
        self.assertEqual(text_en.tr("尚未輸入", "en"), "Nothing entered yet")
        self.assertEqual(text_en.tr("已輸入 12 字元 ✓", "en"), "12 characters entered ✓")

    def test_a_text_nobody_translated_stays_as_written(self):
        self.assertEqual(text_en.tr("沒有人翻過的句子", "en"), "沒有人翻過的句子")

    def test_without_a_language_the_current_ui_language_is_used(self):
        text_en.set_language("en")
        self.assertEqual(text_en.tr("尚未輸入"), "Nothing entered yet")
        text_en.set_language("zh")
        self.assertEqual(text_en.tr("尚未輸入"), "尚未輸入")


if __name__ == "__main__":
    unittest.main()
