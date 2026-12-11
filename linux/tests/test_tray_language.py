"""S12 U3: the tray's menu and message texts follow the UI language (English unless the system language is
Chinese). The Chinese pins are today's wording, byte for byte."""
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from test_tray_refresh import FakeToggle, IDLE, make_tray, tray  # noqa: E402

linux_text = tray.linux_text  # the module the tray loaded (a stubbed import drops it from sys.modules)

LANGS = [{"id": "zh-TW", "label": "繁體中文"}, {"id": "en", "label": "English"}]
EN_LANGS = [{"id": "zh-TW", "label": "Traditional Chinese"}, {"id": "en", "label": "English"}]
AI = dict(IDLE, mode="ai", deepseek=True, translate="en", translate_languages=[{"id": "en", "label": "英文"}],
          speak_languages=LANGS)


class MenuLabelTests(unittest.TestCase):
    def test_spoken_language_label_in_english_matches_the_mac_wording(self):
        with linux_text.forced("en"):
            self.assertEqual(tray.speak_menu_label("en", EN_LANGS), "Spoken language: English")
            self.assertEqual(tray.speak_menu_label(None, None), "Spoken language: Traditional Chinese")

    def test_spoken_language_label_in_chinese_is_unchanged(self):
        with linux_text.forced("zh"):
            self.assertEqual(tray.speak_menu_label("en", LANGS), "說話語言：English")
            self.assertEqual(tray.speak_menu_label(None, None), "說話語言：繁體中文")

    def test_translate_item_in_english_matches_the_mac_wording(self):
        with linux_text.forced("en"):
            self.assertEqual(tray.translate_item_state(dict(AI, speak="en", speak_languages=EN_LANGS)),
                             ("Translate output (not available when speaking English)", False))
            self.assertEqual(tray.translate_item_state(dict(AI, speak="zh-TW")),
                             ("Translate output: Translate to English", True))
            self.assertEqual(tray.translate_item_state(dict(AI, translate="off")),
                             ("Translate output: Off", True))
            self.assertEqual(tray.translate_item_state(dict(AI, mode="raw")),
                             ("Translate output (choose \"AI polish\" and allow AI polishing first)", False))

    def test_translate_item_in_chinese_is_unchanged(self):
        with linux_text.forced("zh"):
            self.assertEqual(tray.translate_item_state(dict(AI, speak="en")), ("翻譯輸出（說English時不適用）", False))
            self.assertEqual(tray.translate_item_state(AI), ("翻譯輸出：翻成英文", True))
            self.assertEqual(tray.translate_item_state(dict(AI, translate="off")), ("翻譯輸出：關閉", True))

    def test_polish_and_status_labels(self):
        with linux_text.forced("en"):
            self.assertEqual(tray.polish_mode_label("groq"), "AI polish (Groq Qwen)")
            self.assertEqual(tray.polish_toggle_label("groq"), "Allow AI polish (Groq)")
            self.assertEqual(tray.key_status_text(False, None), "Not set up")
            self.assertEqual(tray.key_status_text(True, True), "Ready ✓")
            self.assertEqual(tray.key_status_text(True, None), "Not verified")
            self.assertEqual(tray.key_status_text(True, False), "Rejected; generate a new key in the provider's console")
            self.assertEqual(tray.polish_warning({"id": "x", "needs_key": True}, {}), "⚠ No key set")
            self.assertEqual([tray.state_label(s) for s in ("idle", "recording", "busy", "offline")],
                             ["Idle", "Recording", "Recognizing", "Starting"])
            self.assertEqual([tray.mode_label(m) for m in ("raw", "clean", "ai")],
                             ["Original", "On-device filler removal", "AI polish"])
        with linux_text.forced("zh"):
            self.assertEqual(tray.polish_mode_label("groq"), "AI 整理（Groq Qwen）")
            self.assertEqual(tray.polish_toggle_label("groq"), "允許 AI 潤飾（Groq）")
            self.assertEqual(tray.key_status_text(False, None), "尚未設定")
            self.assertEqual(tray.key_status_text(True, False), "被拒絕，請到後台重新產生")
            self.assertEqual(tray.polish_warning({"id": "x", "needs_key": True}, {}), "⚠ 尚未設定金鑰")
            self.assertEqual([tray.state_label(s) for s in ("idle", "recording", "busy", "offline")],
                             ["待命", "錄音中", "辨識中", "服務啟動中"])
            self.assertEqual([tray.mode_label(m) for m in ("raw", "clean", "ai")], ["原文", "本機去贅詞", "AI 整理"])


class RefreshTextTests(unittest.TestCase):
    def test_status_lines_in_english(self):
        t = make_tray()
        with linux_text.forced("en"):
            t.refresh(dict(IDLE, state="recording", engine="Groq"))
        t.status.set_label.assert_called_with("WhisperTyper · Recording")
        t.engine.set_label.assert_called_with("Recognition engine: Groq")
        t.last.set_label.assert_called_with("Last sentence: —")
        t.toggle.set_label.assert_called_with("Stop recording and recognize")

    def test_status_lines_in_chinese_are_unchanged(self):
        t = make_tray()
        with linux_text.forced("zh"):
            t.refresh(dict(IDLE, state="recording", engine="Groq"))
        t.status.set_label.assert_called_with("WhisperTyper · 錄音中")
        t.engine.set_label.assert_called_with("辨識引擎：Groq")
        t.last.set_label.assert_called_with("上一句：—")
        t.toggle.set_label.assert_called_with("結束錄音並辨識")

    def test_last_sentence_in_english(self):
        last = {"total": 1.5, "asr_engine": "local(fallback)", "polish_engine": "rules", "translated": True}
        with linux_text.forced("en"):
            self.assertEqual(tray.Tray.describe_last(last),
                             "1.5 s (recognition on-device (Groq failed) · polish rules (AI did not respond) · translated)")
        with linux_text.forced("zh"):
            self.assertEqual(tray.Tray.describe_last(last),
                             "1.5 秒（辨識 本機（Groq 失敗） · 潤飾 規則（AI 未回應） · 已翻譯）")


class SubmenuRowTests(unittest.TestCase):
    def rows(self, t, builder, languages):
        gtk = MagicMock()
        t.translate_menu, t.speak_menu = MagicMock(), MagicMock()
        with patch.object(tray, "Gtk", gtk):
            getattr(t, builder)(languages)
        return [call.args[1] for call in gtk.RadioMenuItem.new_with_label_from_widget.call_args_list]

    def test_translate_rows(self):
        langs = [{"id": "en", "label": "English"}, {"id": "ja", "label": "Japanese"}]
        with linux_text.forced("en"):
            self.assertEqual(self.rows(make_tray(), "build_translate_rows", langs),
                             ["Off", "Translate to English", "Translate to Japanese"])
        zh = [{"id": "en", "label": "英文"}]
        with linux_text.forced("zh"):
            self.assertEqual(self.rows(make_tray(), "build_translate_rows", zh), ["關閉", "翻成英文"])


class MessageTests(unittest.TestCase):
    def test_tray_messages_in_english(self):
        def down(command, timeout=1):
            raise OSError("no socket")
        with linux_text.forced("en"):
            self.assertEqual(tray.custom_test("https://x/v1", "m", "", False, send=down),
                             (False, "The speech service did not respond; please try again later."))
            self.assertEqual(tray.local_test("ollama", "m", send=lambda c, t=1: "not json"),
                             (False, "The speech service's reply could not be read."))
        with linux_text.forced("zh"):
            self.assertEqual(tray.custom_test("https://x/v1", "m", "", False, send=down),
                             (False, "語音服務沒有回應，請稍後再試。"))


if __name__ == "__main__":
    unittest.main()


def build_tray_menu():
    """Run Tray.__init__ against stubbed GTK and return every label the menu was built with."""
    gtk = MagicMock()
    with patch.object(tray, "Gtk", gtk), patch.object(tray, "Indicator", MagicMock()), \
            patch.object(tray, "GLib", MagicMock()), patch.object(tray.Tray, "autostart_enabled", return_value=False), \
            patch.object(tray.Tray, "poll", return_value=True):
        tray.Tray()
    labels = []
    for widget in (gtk.MenuItem, gtk.CheckMenuItem):
        labels += [call.kwargs["label"] for call in widget.call_args_list]
    labels += [call.args[1] for call in gtk.RadioMenuItem.new_with_label_from_widget.call_args_list]
    return labels


ZH_MENU = ["WhisperTyper · 待命", "辨識引擎：載入中…", "上一句：—", "変換：開始／結束錄音", "開始錄音", "取消錄音",
           "原文", "本機去贅詞", "AI 整理", "說話語言：繁體中文", "繁體中文", "English", "翻譯輸出：關閉", "關閉", "翻成英文",
           "翻成日文", "翻成韓文", "允許 AI 潤飾（Groq）", "自訂詞彙…", "服務與金鑰…", "登入後自動啟動", "查看記錄",
           "重啟並載入程式", "結束 WhisperTyper"]
EN_MENU = ["WhisperTyper · Idle", "Recognition engine: loading…", "Last sentence: —", "Henkan key: start / stop recording",
           "Start recording", "Cancel recording", "Original", "On-device filler removal", "AI polish",
           "Spoken language: Traditional Chinese", "Traditional Chinese", "English", "Translate output: Off", "Off",
           "Translate to English", "Translate to Japanese", "Translate to Korean", "Allow AI polish (Groq)",
           "Custom vocabulary…", "Services and keys…", "Start at login", "View log", "Restart and reload",
           "Quit WhisperTyper"]


class MenuBuildTests(unittest.TestCase):
    def test_the_whole_menu_in_chinese_is_unchanged(self):
        with linux_text.forced("zh"):
            self.assertCountEqual(build_tray_menu(), ZH_MENU)

    def test_the_whole_menu_in_english(self):
        with linux_text.forced("en"):
            self.assertCountEqual(build_tray_menu(), EN_MENU)


class NotificationTests(unittest.TestCase):
    """notify-send texts of the tray, in both languages."""

    def notes(self, lang, action):
        run = MagicMock()
        with linux_text.forced(lang), patch.object(tray, "subprocess", run):
            action()
        return [call.args[0][1:] for call in run.run.call_args_list + run.Popen.call_args_list
                if call.args[0][0] == "notify-send"]

    def test_vocabulary_file_that_cannot_be_opened(self):
        t = make_tray()
        with patch.object(tray, "VOCAB_PATH", tray.Path("/nonexistent-dir/vocabulary.txt")), \
                patch.object(tray, "CONFIG_DIR", tray.Path("/proc/none")):
            en = self.notes("en", t.open_vocabulary)
            zh = self.notes("zh", t.open_vocabulary)
        self.assertEqual(en, [["WhisperTyper", "Cannot open the vocabulary file: /nonexistent-dir/vocabulary.txt"]])
        self.assertEqual(zh, [["WhisperTyper", "無法開啟詞彙檔：/nonexistent-dir/vocabulary.txt"]])

    def test_the_service_is_not_ready(self):
        tray.Tray.command  # the method under test starts a thread; call its worker through a fake GLib
        t = make_tray()
        with patch.object(tray, "request", side_effect=OSError), patch.object(tray, "GLib") as glib, \
                patch.object(tray.threading, "Thread") as thread:
            thread.side_effect = lambda target, daemon: MagicMock(start=target)
            glib.idle_add = MagicMock()
            en = self.notes("en", lambda: t.command("toggle"))
            zh = self.notes("zh", lambda: t.command("toggle"))
        self.assertEqual(en, [["WhisperTyper", "The speech service is not ready yet; please try again shortly."]])
        self.assertEqual(zh, [["WhisperTyper", "語音服務尚未就緒，請稍後再試。"]])

    def test_autostart_cannot_be_changed(self):
        t = make_tray()
        failed = MagicMock(returncode=1)
        item = MagicMock()
        item.get_active.return_value = True
        run = MagicMock()
        run.run.return_value = failed
        for lang, expected in (("en", "Could not change the start-at-login setting."), ("zh", "無法變更自動啟動設定。")):
            run.run.reset_mock()
            with linux_text.forced(lang), patch.object(tray, "subprocess", run):
                t.change_autostart(item)
            self.assertEqual(run.run.call_args_list[-1].args[0], ["notify-send", "WhisperTyper", expected])

    def test_reload_cannot_find_the_source_directory(self):
        t = make_tray()
        t.data = {"state": "idle"}
        with patch.object(tray, "resolve_repo_dir", return_value=None):
            en = self.notes("en", t.reload_app)
            zh = self.notes("zh", t.reload_app)
        self.assertEqual(en, [["WhisperTyper", "Cannot find the project source directory; run bash linux/install-ui.sh from it first."]])
        self.assertEqual(zh, [["WhisperTyper", "找不到專案原始碼目錄，請先在專案目錄執行 bash linux/install-ui.sh。"]])


class KeyDialogTests(unittest.TestCase):
    def build(self, lang):
        gtk = MagicMock()
        gtk.Dialog.return_value.run.return_value = gtk.ResponseType.CANCEL
        t = make_tray()
        with linux_text.forced(lang), patch.object(tray, "Gtk", gtk):
            t.ask_key("groq")
        dialog = gtk.Dialog.call_args
        labels = [call.kwargs.get("label") for call in gtk.Label.call_args_list]
        checks = [call.kwargs.get("label") for call in gtk.CheckButton.call_args_list]
        return dialog.kwargs["title"], gtk.Dialog.return_value.add_buttons.call_args.args[::2], labels, checks

    def test_key_dialog_in_english(self):
        title, buttons, labels, checks = self.build("en")
        self.assertEqual(title, "WhisperTyper · Groq key")
        self.assertEqual(buttons, ("Cancel", "Save and verify"))
        self.assertEqual(labels, ["Paste your Groq API key (stored only on this computer, permissions 600):", "Nothing entered yet"])
        self.assertEqual(checks, ["Show the key (to check it)"])

    def test_key_dialog_in_chinese_is_unchanged(self):
        title, buttons, labels, checks = self.build("zh")
        self.assertEqual(title, "WhisperTyper · Groq 金鑰")
        self.assertEqual(buttons, ("取消", "儲存並驗證"))
        self.assertEqual(labels, ["貼上 Groq API Key（只存在這台電腦，權限 600）：", "尚未輸入"])
        self.assertEqual(checks, ["顯示內容（核對用）"])


class PageResultTests(unittest.TestCase):
    """What the custom and local pages show as a result line: validation problems, daemon replies and the
    tray's own failures are all in the UI language by the time the page gets them."""

    def daemon(self, reply):
        return lambda command, timeout=1: __import__("json").dumps(reply, ensure_ascii=False)

    def test_a_validation_problem_is_shown_in_the_ui_language(self):
        with linux_text.forced("en"):
            self.assertEqual(tray.custom_save("http://example.com/v1", "m", "", False, send=self.daemon({"ok": True})),
                             (False, "The address must start with https://; http:// is only allowed for this computer (localhost)."))
        with linux_text.forced("zh"):
            self.assertEqual(tray.custom_save("http://example.com/v1", "m", "", False, send=self.daemon({"ok": True})),
                             (False, "網址要以 https:// 開頭；http:// 只能用在本機（localhost）。"))

    def test_a_failed_key_write_is_shown_in_the_ui_language(self):
        with linux_text.forced("en"), patch.object(tray.cloud_asr, "save_key", side_effect=OSError):
            ok, message = tray.custom_save("https://api.example.com/v1", "m", "sk-custom-secret-123", False,
                                           send=self.daemon({"ok": True}))
        self.assertEqual((ok, message), (False, "The key could not be saved; please try again"))

    def test_a_daemon_message_is_shown_in_the_ui_language(self):
        reply = {"ok": False, "message": "連不上，請確認網址與服務是否已啟動。"}
        with linux_text.forced("en"):
            self.assertEqual(tray.custom_test("https://x/v1", "m", "", False, send=self.daemon(reply)),
                             (False, "Cannot connect; check the address and that the service is running."))
            self.assertEqual(tray.local_test("ollama", "m", send=self.daemon(reply)),
                             (False, "Cannot connect; check the address and that the service is running."))
