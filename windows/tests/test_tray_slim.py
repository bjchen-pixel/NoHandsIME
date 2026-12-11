"""S13: the slimmed system tray menu (status row, last sentence, record/cancel, modes in the Mac order, two submenus)."""
import sys
import unittest
from unittest import mock

import whispertyper_win  # noqa: F401
from whispertyper_win import config, text_en

from tests.test_app_groq import FakeMenu, FakeMenuItem, FakePystray
from tests.test_translate_app import _AppBase


class _SlimBase(_AppBase):
    LANG = "zh"

    def setUp(self):
        text_en.set_language(self.LANG)
        self.addCleanup(text_en.set_language, "zh")
        super().setUp()
        self.app._refresh_tray = lambda: None

    def layout(self):
        """Top-level menu entries, separators as '---'."""
        with mock.patch.dict(sys.modules, {"pystray": FakePystray}):
            return list(self.app._build_tray().menu.items)

    def shown(self, entries=None):
        return [e if isinstance(e, str) else e.text
                for e in (entries or self.layout()) if isinstance(e, str) or e.visible]

    def find(self, startswith, entries=None):
        return [e for e in (entries or self.layout()) if not isinstance(e, str) and e.text.startswith(startswith)][0]


class StatusRowTests(_SlimBase):
    def test_first_row_is_a_grey_status_and_engine_line(self):
        first = self.layout()[0]
        self.assertEqual(first.text, "● 待命 · 載入中…")
        self.assertFalse(first.enabled)

    def test_status_follows_the_session_state(self):
        self.app.session.toggle(0.0)
        self.assertEqual(self.layout()[0].text, "● 錄音中 · 載入中…")
        self.app.session.toggle(1.0)
        self.assertEqual(self.layout()[0].text, "● 辨識中 · 載入中…")


class LastSentenceTests(_SlimBase):
    def test_without_a_sentence_the_row_says_none_yet_and_is_disabled(self):
        row = self.layout()[1]
        self.assertEqual(row.text, "上一句：尚無")
        self.assertFalse(row.enabled)

    def test_after_a_dictation_the_row_shows_it_and_a_click_copies_the_whole_sentence(self):
        self.dictate("我明天開會討論預算。")
        row = self.layout()[1]
        self.assertEqual(row.text, "上一句：我明天開會討論預算。")
        self.assertTrue(row.enabled)
        with mock.patch("whispertyper_win.winio.set_clipboard", return_value=True) as clip:
            row.action(row, None)
        clip.assert_called_once_with("我明天開會討論預算。")
        self.assertEqual(self.app.notifications[-1], ("WhisperTyper", "已複製到剪貼簿"))

    def test_a_long_sentence_is_shortened_in_the_row_but_copied_in_full(self):
        long_text = "這是一句很長很長的話" * 6 + "。"
        self.app.last_sentence = long_text
        row = self.layout()[1]
        self.assertLess(len(row.text), len(long_text))
        self.assertTrue(row.text.endswith("…"))
        with mock.patch("whispertyper_win.winio.set_clipboard", return_value=True) as clip:
            row.action(row, None)
        clip.assert_called_once_with(long_text)

    def test_the_row_remembers_what_was_actually_delivered_not_the_text_before_sentence_end(self):
        config.set_speak("en")  # English adds a trailing space after the sentence
        self.dictate("Meet me at noon")
        delivered = self.app.pasted[-1][0]
        self.assertEqual(delivered, "Meet me at noon ")
        self.assertEqual(self.app.last_sentence, delivered)
        with mock.patch("whispertyper_win.winio.set_clipboard", return_value=True) as clip:
            self.app._copy_last_sentence()
        clip.assert_called_once_with(delivered)

    def test_copy_without_a_last_sentence_touches_nothing(self):
        with mock.patch("whispertyper_win.winio.set_clipboard", return_value=True) as clip:
            self.app._copy_last_sentence()
        clip.assert_not_called()
        self.assertEqual(self.app.notifications, [])

    def test_a_failed_copy_says_so(self):
        self.app.last_sentence = "你好"
        row = self.layout()[1]
        with mock.patch("whispertyper_win.winio.set_clipboard", return_value=False):
            row.action(row, None)
        self.assertEqual(self.app.notifications[-1][1], "未能複製到剪貼簿")


class LastSentencePasswordTests(_SlimBase):
    def deliver(self, text, outcome):
        self.app.last_sentence = text
        with mock.patch.object(self.app_mod.tsf_client, "deliver", return_value=outcome), \
                mock.patch("whispertyper_win.winio.set_clipboard", return_value=True):
            type(self.app).output(self.app, text, None)  # the real output (the base fakes it)

    def test_a_password_field_row_hides_the_text_and_cannot_be_clicked_or_copied(self):
        from whispertyper_win.tsf_client import Outcome
        self.deliver("我的密碼是 hunter2", Outcome("window", "密碼或私密欄位不自動輸入", "password", True))
        row = self.layout()[1]
        self.assertEqual(row.text, "上一句：（密碼欄，不顯示）")
        self.assertFalse(row.enabled)
        self.assertNotIn("hunter2", row.text)
        with mock.patch("whispertyper_win.winio.set_clipboard", return_value=True) as clip:
            self.app._copy_last_sentence()
        clip.assert_not_called()

    def test_a_later_normal_sentence_replaces_the_password_state(self):
        from whispertyper_win.tsf_client import Outcome
        self.deliver("secret", Outcome("window", "密碼或私密欄位不自動輸入", "password", True))
        self.dictate("我明天開會討論預算。")
        row = self.layout()[1]
        self.assertEqual(row.text, "上一句：我明天開會討論預算。")
        self.assertTrue(row.enabled)

    def test_a_non_password_window_fallback_still_shows_the_text_and_copies(self):
        from whispertyper_win.tsf_client import Outcome
        self.deliver("你好嗎", Outcome("window", "目前沒有可輸入的位置", "no pipes"))
        row = self.layout()[1]
        self.assertEqual(row.text, "上一句：你好嗎")
        self.assertTrue(row.enabled)

    def test_password_row_in_english(self):
        from whispertyper_win.tsf_client import Outcome
        text_en.set_language("en")
        self.deliver("secret", Outcome("window", "x", "password", True))
        self.assertEqual(self.layout()[1].text, "Last sentence: (password field, hidden)")

    def test_text_is_cut_at_24_characters_with_an_ellipsis_and_newlines_become_spaces(self):
        self.app.last_sentence = "一二三四五六七八九十" * 2 + "甲乙三四五\n六七"
        self.assertEqual(self.layout()[1].text, "上一句：" + "一二三四五六七八九十" * 2 + "甲乙三四…")
        self.app.last_sentence = "abc\ndef"
        self.assertEqual(self.layout()[1].text, "上一句：abc def")


class RecordRowsTests(_SlimBase):
    def test_idle_menu_offers_start_recording_and_hides_cancel(self):
        shown = self.shown()
        self.assertIn("開始錄音（右 Alt）", shown)
        self.assertNotIn("取消本次輸入（Esc）", shown)

    def test_while_recording_the_row_says_stop_and_cancel_appears(self):
        self.app.session.toggle(0.0)
        shown = self.shown()
        self.assertIn("停止錄音（右 Alt）", shown)
        self.assertNotIn("開始錄音（右 Alt）", shown)
        self.assertIn("取消本次輸入（Esc）", shown)

    def test_while_recognizing_cancel_is_still_offered(self):
        self.app.session.toggle(0.0)
        self.app.session.toggle(1.0)
        self.assertIn("取消本次輸入（Esc）", self.shown())

    def test_clicking_the_record_row_triggers_the_hotkey_action(self):
        row = self.find("開始錄音")
        row.action(row, None)
        self.assertEqual(self.app.actions.get_nowait(), "toggle")

    def test_clicking_cancel_triggers_the_escape_action(self):
        self.app.session.toggle(0.0)
        row = self.find("取消本次輸入")
        row.action(row, None)
        self.assertEqual(self.app.actions.get_nowait(), "cancel")


class LayoutTests(_SlimBase):
    def test_idle_menu_order_in_chinese(self):
        config.set_mode("raw")
        shown = self.shown()
        self.assertEqual(shown[0][:6], "● 待命 ·")
        self.assertEqual(shown[1], "上一句：尚無")
        self.assertEqual(shown[2:4], ["---", "開始錄音（右 Alt）"])
        self.assertEqual(shown[4], "---")
        self.assertEqual(shown[5:8], ["去贅字", "AI 整理（Groq Qwen）", "原文"])
        self.assertEqual(shown[8:10], ["說話語言：繁體中文", "翻譯輸出（需選 AI 整理並允許雲端 AI 潤飾）"])
        self.assertEqual(shown[10:], ["---", "設定", "疑難排解", "---", "結束"])

    def test_the_mode_rows_keep_their_radio_selection(self):
        config.set_mode("clean")
        rows = [self.find(t) for t in ("去贅字", "AI 整理", "原文")]
        self.assertEqual([r.checked(r) for r in rows], [True, False, False])

    def test_settings_submenu(self):
        settings = self.find("設定").action
        self.assertIsInstance(settings, FakeMenu)
        self.assertEqual(self.shown(settings.items), ["服務與金鑰…", "自訂詞彙…", "---", "允許雲端 AI 潤飾", "開機自動啟動"])
        allow = self.find("允許雲端 AI 潤飾", settings.items)
        self.assertEqual(allow.checked(allow), config.deepseek_enabled())

    def test_troubleshooting_submenu_has_the_log_and_reload(self):
        trouble = self.find("疑難排解").action
        self.assertIsInstance(trouble, FakeMenu)
        self.assertEqual(self.shown(trouble.items), ["開啟記錄檔", "---", "重啟並載入程式"])


class EnglishLayoutTests(_SlimBase):
    LANG = "en"

    def test_idle_menu_in_english(self):
        config.set_mode("raw")
        self.assertEqual(self.shown(), [
            "● Idle · loading…", "Last sentence: none yet", "---", "Start recording (Right Alt)", "---",
            "Clean up", "AI polish (Groq Qwen)", "Original",
            "Spoken language: Traditional Chinese",
            "Translate output (choose \"AI polish\" and allow cloud AI polishing first)",
            "---", "Settings", "Troubleshooting", "---", "Quit"])

    def test_recording_rows_in_english(self):
        self.app.session.toggle(0.0)
        shown = self.shown()
        self.assertEqual(shown[0], "● Recording · loading…")
        self.assertIn("Stop recording (Right Alt)", shown)
        self.assertIn("Cancel this input (Esc)", shown)

    def test_submenus_in_english(self):
        settings = self.find("Settings").action
        self.assertEqual(self.shown(settings.items), [
            "Services and keys…", "Custom vocabulary…", "---", "Allow cloud AI polishing", "Start with Windows"])
        trouble = self.find("Troubleshooting").action
        self.assertEqual(self.shown(trouble.items), ["Open log file", "---", "Restart and reload"])

    def test_copy_feedback_in_english(self):
        self.app.last_sentence = "Hello"
        row = self.layout()[1]
        self.assertEqual(row.text, "Last sentence: Hello")
        with mock.patch("whispertyper_win.winio.set_clipboard", return_value=True):
            row.action(row, None)
        self.assertEqual(self.app.notifications[-1], ("WhisperTyper", "Copied to the clipboard"))


if __name__ == "__main__":
    unittest.main()
