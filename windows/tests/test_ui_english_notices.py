"""S12 U4: notifications, the copy-fallback window's texts and the delivery reasons, in English and (pinned) Chinese."""
import unittest
from unittest import mock

import whispertyper_win  # noqa: F401
import translation
from whispertyper_win import text_en, tsf_client

from tests.test_translate_app import _AppBase
from tests.test_tsf_client import reply, run


class _Lang(_AppBase):
    LANG = "en"

    def setUp(self):
        text_en.set_language(self.LANG)
        self.addCleanup(text_en.set_language, "zh")
        super().setUp()
        self.shown = []
        self.app.ui = mock.Mock()
        self.app.ui.call = lambda fn, *args: self.shown.append(args)

    def output_with(self, outcome, warning, copied=True):
        with mock.patch.object(self.app_mod.tsf_client, "deliver", return_value=outcome), \
                mock.patch.object(self.app_mod.winio, "set_clipboard", return_value=copied):
            self.app_mod.App.output(self.app, "hello", warning)  # the base class stubs output()


class EnglishDeliveryReasonTests(unittest.TestCase):
    def setUp(self):
        text_en.set_language("en")
        self.addCleanup(text_en.set_language, "zh")

    def test_a_password_field_is_explained_in_english(self):
        out, _world = run({"WhisperTyperTip-100-7": reply("password")})
        self.assertEqual(out.reason, "Not typed automatically into a password or private field")

    def test_no_foreground_window_is_explained_in_english(self):
        out = tsf_client.deliver("hi", foreground=lambda: (0, 0), list_pipes=lambda: [], open_pipe=None)
        self.assertEqual(out.reason, "There is nowhere to type right now")


class ChineseDeliveryReasonTests(unittest.TestCase):
    def test_the_chinese_reasons_are_unchanged(self):
        text_en.set_language("zh")
        self.addCleanup(text_en.set_language, "zh")
        out, _world = run({"WhisperTyperTip-100-7": reply("password")})
        self.assertEqual(out.reason, "密碼或私密欄位不自動輸入")


class EnglishNoticeTests(_Lang):
    def test_a_recording_with_no_sound_is_reported_in_english(self):
        self.app._work([0.0] * 10)
        self.assertEqual(self.app.notifications[-1], ("WhisperTyper", "No sound was recorded; check the microphone"))

    def test_the_fallback_window_gets_english_reason_and_warning(self):
        self.output_with(tsf_client.Outcome("window", text_en.tr("密碼或私密欄位不自動輸入"), "x"),
                         "找不到 Groq 金鑰，已改用規則整理。")
        self.assertEqual(self.shown, [("hello", "Not typed automatically into a password or private field",
                                       "No Groq key found; fell back to rule-based cleanup.")])

    def test_a_failed_clipboard_adds_the_english_hint(self):
        self.output_with(tsf_client.Outcome("window", "Reason", "x"), None, copied=False)
        self.assertEqual(self.shown[0][1],
                         "Reason (the clipboard could not be written either; copy manually in the window)")

    def test_a_delivered_sentence_with_a_warning_notifies_in_english(self):
        self.output_with(tsf_client.Outcome("done", "", "x"), "Groq 潤飾未回應，已改用規則整理。")
        self.assertEqual(self.app.notifications[-1],
                         ("Pasted (rule-based cleanup)", "Groq polish did not answer; fell back to rule-based cleanup."))

    def test_a_failed_translation_says_so_in_english(self):
        self.output_with(tsf_client.Outcome("done", "", "x"), translation.FAILED_WARNING)
        self.assertEqual(self.app.notifications[-1],
                         ("Pasted in Chinese (translation failed)", "Translation failed; the Chinese text was sent."))

    def test_the_cloud_recognition_fallback_notice_and_the_warning_after_it_are_both_english(self):
        warning = self.app_mod.ASR_FALLBACK_NOTICE + " " + "Groq 潤飾未回應，已改用規則整理。"
        self.output_with(tsf_client.Outcome("done", "", "x"), warning)
        self.assertEqual(self.app.notifications[-1][1],
                         "Groq cloud recognition did not answer; fell back to on-device recognition. "
                         "Groq polish did not answer; fell back to rule-based cleanup.")


    def test_opening_the_vocabulary_file_notifies_in_english(self):
        with mock.patch.object(self.app_mod.config, "ensure_vocabulary_file", return_value="vocab.txt"), \
                mock.patch.object(self.app_mod.os, "startfile", create=True):
            self.app_mod.App._open_vocabulary(self.app)
        self.assertEqual(self.app.notifications[-1],
                         ("Custom vocabulary", "Save the file after editing; it takes effect from the next sentence (no restart needed)."))


class ChineseNoticeTests(_Lang):
    LANG = "zh"

    def test_the_chinese_notices_are_unchanged(self):
        self.app._work([0.0] * 10)
        self.assertEqual(self.app.notifications[-1], ("WhisperTyper", "沒有錄到聲音，請檢查麥克風"))
        warning = self.app_mod.ASR_FALLBACK_NOTICE + " " + "Groq 潤飾未回應，已改用規則整理。"
        self.output_with(tsf_client.Outcome("done", "", "x"), warning)
        self.assertEqual(self.app.notifications[-1],
                         ("已貼上（規則整理）", "Groq 雲端辨識未回應，已改用本機辨識。 Groq 潤飾未回應，已改用規則整理。"))
        self.output_with(tsf_client.Outcome("window", "原因", "x"), None, copied=False)
        self.assertEqual(self.shown[-1], ("hello", "原因（剪貼簿也寫入失敗，請在視窗內手動複製）", None))

    def test_opening_the_vocabulary_file_notifies_in_chinese(self):
        with mock.patch.object(self.app_mod.config, "ensure_vocabulary_file", return_value="vocab.txt"), \
                mock.patch.object(self.app_mod.os, "startfile", create=True):
            self.app_mod.App._open_vocabulary(self.app)
        self.assertEqual(self.app.notifications[-1], ("自訂詞彙", "改完存檔，下一句就生效（不用重啟）。"))


if __name__ == "__main__":
    unittest.main()
