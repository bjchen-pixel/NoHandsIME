"""S12 U3: what the daemon shows (notifications, the fallback window, the menu data it reports) follows the
UI language. The Chinese pins are today's wording, byte for byte."""
import json
import unittest
from unittest.mock import MagicMock, patch

import zh_ui  # noqa: F401  (fixes the default UI language to Chinese)
from test_status_asr import SocketBase, vt

linux_text = vt.linux_text


def lang_cases(test, expect_en, expect_zh, call):
    with linux_text.forced("en"):
        test.assertEqual(call(), expect_en)
    with linux_text.forced("zh"):
        test.assertEqual(call(), expect_zh)


class FallbackWindowTests(unittest.TestCase):
    def test_reasons(self):
        for kind, en, zh in (("secure", "The current field is a secure input field", "目前輸入框是安全輸入欄位"),
                             ("readonly", "The current field is read-only", "目前輸入框是唯讀欄位"),
                             ("unavailable", "Could not confirm an editable field", "無法確認可編輯欄位"),
                             ("none", "There is no editable input field right now", "目前沒有可編輯的輸入欄位")):
            lang_cases(self, en, zh, lambda: vt.fallback_reason(kind))

    def test_window_body_and_command(self):
        lang_cases(self,
                   "Not typed automatically: R\n\nhello\n\nThe text is on the clipboard. Click back where you want to type and press Ctrl+V.\n"
                   "You can select and copy this text. Closing the window does not clear the clipboard.",
                   "未自動輸入：R\n\nhello\n\n文字已留在剪貼簿。點回要輸入的位置，按 Ctrl+V 即可貼上。\n"
                   "這段文字可以選取複製。關閉視窗不會清除剪貼簿。",
                   lambda: vt.fallback_window_body("hello", "R", copied=True))
        lang_cases(self,
                   "Not typed automatically: R\n\nhello\n\nCould not copy to the clipboard. Select the text above and press Ctrl+C to copy.",
                   "未自動輸入：R\n\nhello\n\n未能複製到剪貼簿。請選取上方文字，按 Ctrl+C 複製。",
                   lambda: vt.fallback_window_body("hello", "R", copied=False))
        lang_cases(self, ["zenity", "--text-info", "--no-markup", "--title=VoiceTyper · Copied to the clipboard",
                          "--width=520", "--height=360", "--ok-label=Close"],
                   ["zenity", "--text-info", "--no-markup", "--title=VoiceTyper · 已複製到剪貼簿",
                    "--width=520", "--height=360", "--ok-label=關閉"], lambda: vt.fallback_window_command(True))
        lang_cases(self, "--title=VoiceTyper · Could not copy; select the text",
                   "--title=VoiceTyper · 未能複製，請選取文字", lambda: vt.fallback_window_command(False)[3])

    def test_delivery_failures_reach_the_window_in_the_ui_language(self):
        reasons = []
        for lang in ("en", "zh"):
            with linux_text.forced(lang):
                vt.perform_delivery("x", classify=lambda: "editable", copy_text=lambda _t: False,
                                    paste_keys=lambda: True, show_fallback=lambda *a: reasons.append(a[1]),
                                    notify=lambda *a, **k: None, sleep=lambda _s: None)
        self.assertEqual(reasons, ["Could not prepare the clipboard", "無法準備剪貼簿"])


class NotificationTests(SocketBase):
    def notes(self, lang, action):
        notes = []
        with linux_text.forced(lang), patch.object(vt, "notify", lambda title, body="", **k: notes.append((title, body))):
            action()
        return notes

    def test_busy_toggle(self):
        self.daemon.state = "busy"
        self.assertEqual(self.notes("en", lambda: self.daemon.handle("toggle")),
                         [("VoiceTyper", "Still recognizing the previous recording; please wait")])
        self.assertEqual(self.notes("zh", lambda: self.daemon.handle("toggle")), [("VoiceTyper", "還在辨識上一段，請稍候")])

    def test_ai_toggle(self):
        self.assertEqual(self.notes("en", lambda: self.daemon.handle("ai")),
                         [("VoiceTyper AI polish: Off", "Outputs the raw recognized text only")])
        self.assertEqual(self.notes("zh", lambda: self.daemon.handle("ai")),
                         [("VoiceTyper AI 修正：開啟", "會用 AI 去除贅詞、處理改口")])

    def test_result_copied_notice(self):
        for lang, expect in (("en", ("📋 Copied to the clipboard", "hi\n(Copied to the clipboard; press Ctrl+V to paste)")),
                             ("zh", ("📋 已複製到剪貼簿", "hi\n（已複製到剪貼簿，請按 Ctrl+V 貼上）"))):
            notes = []

            def fake_delivery(text, show_fallback, **_):
                show_fallback(text, "r", True)
                return "fallback"
            with linux_text.forced(lang), patch.object(vt, "perform_delivery", fake_delivery), \
                    patch.object(vt, "notify", lambda title, body="", **k: notes.append((title, body))), \
                    patch.object(vt.Daemon, "show_result_window", MagicMock()):
                self.daemon.ibus = None
                self.daemon.output("hi")
            self.assertEqual(notes, [expect])

    def test_key_rejected_notice(self):
        for lang, expect in (("en", "The Groq key is invalid; fell back to rule-based cleanup. Replace it in \"Services and keys…\"."),
                             ("zh", "Groq 金鑰失效，已改用規則整理。請到「服務與金鑰…」更換。")):
            with patch.object(vt, "KEY_NOTIFIED_MTIME", {}), patch.object(vt, "log", lambda *a: None):
                with patch.object(vt, "KEY_NOTICES", vt.key_rejection.KeyRejectionNotices()):
                    notes = self.notes(lang, lambda: vt.notify_key_rejected("groq", "polish"))
            self.assertEqual([body for _t, body in notes], [expect])


class ReportedMenuDataTests(SocketBase):
    def test_language_names_are_reported_in_the_ui_language(self):
        with linux_text.forced("en"):
            status = self.status()
        self.assertEqual(status["translate_languages"],
                         [{"id": "en", "label": "English"}, {"id": "ja", "label": "Japanese"}, {"id": "ko", "label": "Korean"}])
        self.assertEqual(status["speak_languages"],
                         [{"id": "zh-TW", "label": "Traditional Chinese"}, {"id": "en", "label": "English"}])
        with linux_text.forced("zh"):
            status = self.status()
        self.assertEqual(status["translate_languages"][0], {"id": "en", "label": "英文"})
        self.assertEqual(status["speak_languages"][0], {"id": "zh-TW", "label": "繁體中文"})

    def test_engine_line(self):
        with linux_text.forced("en"):
            self.assertEqual(self.status()["engine"], "small · CPU int8 (on-device)")
        with linux_text.forced("zh"):
            self.assertEqual(self.status()["engine"], "small · CPU int8（本機）")


class SocketReplyTests(SocketBase):
    def reply(self, lang, command):
        with linux_text.forced(lang):
            return json.loads(self.daemon.handle(command))["message"]

    def test_bad_request_and_saved(self):
        self.assertEqual(self.reply("en", "custom-set nonsense"), "The request is not valid")
        self.assertEqual(self.reply("zh", "custom-set nonsense"), "請求格式不正確")
        body = json.dumps({"base_url": "https://api.example.com/v1", "model": "m"})
        self.assertEqual(self.reply("en", "custom-set " + body), "Saved")
        self.assertEqual(self.reply("zh", "custom-set " + body), "已儲存")

    def test_a_validation_message_from_a_shared_module_is_translated(self):
        body = json.dumps({"base_url": "http://example.com/v1", "model": "m"})
        self.assertEqual(self.reply("en", "custom-set " + body),
                         "The address must start with https://; http:// is only allowed for this computer (localhost).")


class WarningTests(unittest.TestCase):
    def test_translation_failure_notice(self):
        notes = []
        d = object.__new__(vt.Daemon)
        with patch.object(vt, "notify", lambda title, body="", **k: notes.append((title, body))), \
                linux_text.forced("en"):
            vt.announce_warning(vt.translation.FAILED_WARNING)
        self.assertEqual(notes, [("VoiceTyper", "Translation failed; the Chinese text was sent.")])

    def test_the_clean_command_appends_the_warning_in_the_ui_language(self):
        with linux_text.forced("en"):
            self.assertEqual(vt.warning_text("AI 潤飾已在設定中關閉，只做規則整理。"),
                             "AI polish is turned off in the settings; only rule-based cleanup is done.")


if __name__ == "__main__":
    unittest.main()
