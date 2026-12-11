"""S13: behaviour of the slimmed tray menu (last-sentence copy row, recording rows, structure and mode order)."""
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import real_config_guard  # noqa: E402
from test_tray_refresh import IDLE, make_tray, tray  # noqa: E402

linux_text = tray.linux_text
LAST = {"total": 1.2, "asr_engine": "local", "polish_engine": "none", "text": "今天天氣很好，我們去散步。"}


class LastSentenceCopyTests(unittest.TestCase):
    def setUp(self):
        real_config_guard.start()

    def tearDown(self):
        self.assertEqual(real_config_guard.stop(), [], "a test opened a file in the real ~/.config/voicetyper")

    def test_the_row_is_clickable_only_when_there_is_a_last_sentence(self):
        t = make_tray()
        t.refresh(dict(IDLE))
        t.last.set_sensitive.assert_called_with(False)
        t.refresh(dict(IDLE, last=LAST))
        t.last.set_sensitive.assert_called_with(True)
        t.refresh(dict(IDLE, last=dict(LAST, text="")))
        t.last.set_sensitive.assert_called_with(False)

    def test_clicking_copies_the_whole_sentence_to_the_clipboard_and_says_so(self):
        t = make_tray()
        t.refresh(dict(IDLE, last=LAST))
        run = MagicMock()
        run.run.return_value.returncode = 0
        with linux_text.forced("en"), patch.object(tray, "subprocess", run):
            t.copy_last()
        copy = [c for c in run.run.call_args_list if c.args[0] == ["wl-copy"]]
        self.assertEqual(copy[0].kwargs["input"], LAST["text"].encode())
        run.run.assert_called_with(["notify-send", "WhisperTyper", "Copied to the clipboard"])

    def test_a_failed_copy_is_reported_instead(self):
        t = make_tray()
        t.refresh(dict(IDLE, last=LAST))
        run = MagicMock()
        run.run.return_value.returncode = 1
        with linux_text.forced("en"), patch.object(tray, "subprocess", run):
            t.copy_last()
        run.run.assert_called_with(["notify-send", "WhisperTyper", "Could not prepare the clipboard"])

    def test_clicking_with_no_last_sentence_does_nothing(self):
        t = make_tray()
        t.refresh(dict(IDLE))
        run = MagicMock()
        with patch.object(tray, "subprocess", run):
            t.copy_last()
        run.run.assert_not_called()

    def label(self, data, lang="zh"):
        t = make_tray()
        with linux_text.forced(lang):
            t.refresh(dict(IDLE, **data))
        return t, t.last.set_label.call_args.args[0]

    def test_the_row_shows_the_sentence_itself(self):
        self.assertEqual(self.label({"last": LAST})[1], "上一句：今天天氣很好，我們去散步。")
        self.assertEqual(self.label({"last": dict(LAST, text="Hello there")}, "en")[1], "Last sentence: Hello there")

    def test_a_long_sentence_is_cut_at_24_characters_with_an_ellipsis_and_newlines_become_spaces(self):
        text = "一二三四五六七八九十" * 2 + "甲乙三四五六七"
        shown = self.label({"last": dict(LAST, text=text)})[1]
        self.assertEqual(shown, "上一句：" + "一二三四五六七八九十" * 2 + "甲乙三四…")
        self.assertEqual(self.label({"last": dict(LAST, text="abcdefghijklmnopqrstuvwx")})[1], "上一句：abcdefghijklmnopqrstuvwx")
        self.assertEqual(self.label({"last": dict(LAST, text="第一行\n\n第二行")})[1], "上一句：第一行 第二行")

    def test_without_a_last_sentence_the_row_keeps_its_placeholder(self):
        self.assertEqual(self.label({})[1], "上一句：—")
        self.assertEqual(self.label({}, "en")[1], "Last sentence: —")

    def test_a_password_field_row_says_so_cannot_be_clicked_and_copies_nothing(self):
        secure = {"total": 1.0, "asr_engine": "local", "polish_engine": "none", "text": "", "secure": True}
        t, shown = self.label({"last": secure})
        self.assertEqual(shown, "上一句：（密碼欄，不顯示）")
        t.last.set_sensitive.assert_called_with(False)
        self.assertEqual(self.label({"last": secure}, "en")[1], "Last sentence: (password field, hidden)")
        run = MagicMock()
        with patch.object(tray, "subprocess", run):
            t.copy_last()
        run.run.assert_not_called()

    def test_a_secure_flag_wins_even_if_text_were_present(self):
        t, shown = self.label({"last": dict(LAST, secure=True)})
        self.assertEqual(shown, "上一句：（密碼欄，不顯示）")
        t.last.set_sensitive.assert_called_with(False)
        run = MagicMock()
        with patch.object(tray, "subprocess", run):
            t.copy_last()
        run.run.assert_not_called()



class RecordingRowTests(unittest.TestCase):
    def label(self, lang, state):
        t = make_tray()
        with linux_text.forced(lang):
            t.refresh(dict(IDLE, state=state))
        return t.toggle.set_label.call_args.args[0]

    def test_the_hotkey_is_part_of_the_toggle_row_title(self):
        self.assertEqual(self.label("zh", "idle"), "開始錄音（変換）")
        self.assertEqual(self.label("zh", "recording"), "停止錄音（変換）")
        self.assertEqual(self.label("en", "idle"), "Start recording (Henkan)")
        self.assertEqual(self.label("en", "recording"), "Stop recording (Henkan)")

    def test_cancel_row_shows_only_while_recording_or_recognizing(self):
        shown = {}
        for state in ("idle", "recording", "busy", "offline"):
            t = make_tray()
            t.refresh(dict(IDLE, state=state))
            shown[state] = t.cancel.set_visible.call_args.args[0]
        self.assertEqual(shown, {"idle": False, "recording": True, "busy": True, "offline": False})

    def test_the_cancel_row_is_visible_again_after_it_was_hidden(self):
        t = make_tray()
        for state in ("idle", "recording", "idle"):
            t.refresh(dict(IDLE, state=state))
        self.assertEqual([c.args[0] for c in t.cancel.set_visible.call_args_list], [False, True, False])


class FakeGtk:
    """A just-enough Gtk to build the real menu and read it back as a tree."""
    class Widget:
        def __init__(self, label="", **_):
            self.label, self.submenu, self.children = label, None, []
            self.sensitive = True
            self.visible, self.no_show_all = False, False  # GTK widgets start hidden

        def set_visible(self, value):
            self.visible = value

        def set_no_show_all(self, value):
            self.no_show_all = value

        def show_all(self):  # like GTK: shows everything except rows marked no_show_all
            if self.no_show_all:
                return
            self.visible = True
            for child in self.children + ([self.submenu] if self.submenu is not None else []):
                child.show_all()

        def connect(self, *_):
            pass

        def set_sensitive(self, value):
            self.sensitive = value

        def set_submenu(self, menu):
            self.submenu = menu

        def append(self, item):
            self.children.append(item)

        def get_children(self):
            return list(self.children)

        def remove(self, item):
            self.children.remove(item)

        def __getattr__(self, name):  # set_active, set_visible, show_all ... are no-ops here
            if name.startswith(("set_", "show", "get_")):
                return lambda *a, **k: None
            raise AttributeError(name)

    class Menu(Widget):
        pass

    class MenuItem(Widget):
        pass

    class CheckMenuItem(Widget):
        kind = "check"

    class SeparatorMenuItem(Widget):
        pass

    class RadioMenuItem(Widget):
        kind = "radio"

        @classmethod
        def new_with_label_from_widget(cls, group, label):
            return cls(label)

    class Dialog(Widget):
        pass


def build_menu(lang):
    with patch.object(tray, "Gtk", FakeGtk), patch.object(tray, "Indicator", MagicMock()), \
            patch.object(tray, "GLib", MagicMock()), patch.object(tray.Tray, "autostart_enabled", return_value=False), \
            patch.object(tray.Tray, "poll", return_value=True), linux_text.forced(lang):
        built = tray.Tray()
    return built


def outline(menu):
    """Nested list: a label, "---" for a separator, (label, [children]) for a submenu."""
    rows = []
    for item in menu.children:
        if isinstance(item, FakeGtk.SeparatorMenuItem):
            rows.append("---")
        elif item.submenu is not None:
            rows.append((item.label, outline(item.submenu)))
        else:
            rows.append(item.label)
    return rows


ZH_TOP = ["● 待命 · 載入中…", "上一句：—", "---", "開始錄音（変換）", "取消錄音", "---", "去贅字", "AI 整理", "原文",
          ("說話語言：繁體中文", ["繁體中文", "English"]),
          ("翻譯輸出：關閉", ["關閉", "翻成英文", "翻成日文", "翻成韓文"]), "---",
          ("設定", ["服務與金鑰…", "自訂詞彙…", "---", "允許 AI 潤飾（Groq）", "登入後自動啟動"]),
          ("疑難排解", ["查看記錄", "---", "重啟並載入程式"]), "---", "結束 WhisperTyper"]


class MenuStructureTests(unittest.TestCase):
    def setUp(self):
        real_config_guard.start()

    def tearDown(self):
        self.assertEqual(real_config_guard.stop(), [], "a test opened a file in the real ~/.config/voicetyper")

    def test_the_chinese_menu_from_top_to_bottom(self):
        self.assertEqual(outline(build_menu("zh").menu), ZH_TOP)

    def test_the_cancel_row_is_hidden_when_idle_even_after_the_menu_is_shown(self):
        built = build_menu("zh")
        self.assertFalse(built.cancel.visible)
        self.assertTrue(built.toggle.visible)  # the fake really does show ordinary rows

    def test_the_cancel_row_appears_once_recording_starts(self):
        built = build_menu("zh")
        built.refresh(dict(IDLE, state="recording"))
        self.assertTrue(built.cancel.visible)

    def test_the_english_menu_has_the_same_shape(self):
        english = outline(build_menu("en").menu)
        self.assertEqual(english[0], "● Idle · loading…")
        self.assertEqual(english[3], "Start recording (Henkan)")
        self.assertEqual(english[6:9], ["Clean up", "AI polish", "Original"])
        self.assertEqual(english[12], ("Settings", ["Services and keys…", "Custom vocabulary…", "---",
                                                    "Allow AI polish (Groq)", "Start at login"]))
        self.assertEqual(english[13], ("Troubleshooting", ["View log", "---", "Restart and reload"]))
        self.assertEqual(["---" if row == "---" else 0 for row in english],
                         ["---" if row == "---" else 0 for row in ZH_TOP])


if __name__ == "__main__":
    unittest.main()
