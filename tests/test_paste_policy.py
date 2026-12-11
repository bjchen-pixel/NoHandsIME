"""Regression tests for Linux focus classification and paste dispatch.

No AT-SPI, ydotool, wl-copy, or desktop session is used. Only a confirmed
editable text role is pasted. Unknown focus, web documents, readonly fields,
passwords, buttons, and the desktop keep the text and open the fallback.
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux"))
os.environ["LC_ALL"] = "zh_TW.UTF-8"  # these cases assert the Chinese UI wording
os.environ.pop("LANGUAGE", None)  # LANGUAGE would outrank LC_ALL
import voicetyper as vt


def node(depth, role, editable=False, protected=False, read_only=False, app_name="app", toolkit="gtk"):
    return {
        "depth": depth, "role": role, "editable": editable, "protected": protected,
        "read_only": read_only, "app_name": app_name, "toolkit": toolkit,
    }


class FocusClassificationTests(unittest.TestCase):
    def test_editable_target_is_the_deepest_text_caret(self):
        candidates = [
            node(1, "application", toolkit="gtk"),
            node(2, "frame", toolkit="gtk"),
            node(6, "entry", editable=True, toolkit="gtk"),
        ]
        self.assertEqual(vt.select_focused(candidates)["role"], "entry")
        self.assertEqual(vt.focus_kind_from_candidates(candidates), "editable")
        self.assertEqual(vt.delivery_action("editable"), "paste_verified")

    def test_electron_frame_does_not_hide_a_deeper_entry(self):
        candidates = [
            node(2, "frame", app_name="code", toolkit="Electron"),
            node(8, "entry", editable=True, app_name="code", toolkit="Electron"),
        ]
        self.assertEqual(vt.focus_kind_from_candidates(candidates), "editable")

    def test_unknown_electron_or_browser_focus_does_not_paste(self):
        self.assertEqual(vt.focus_kind_from_candidates([]), "unavailable")
        self.assertEqual(vt.delivery_action("unavailable"), "fallback")
        self.assertNotEqual(vt.delivery_action("unavailable"), "paste_verified")
        for candidate in (
            node(3, "frame", app_name="ChatGPT", toolkit="Chrome"),
            node(4, "document web", app_name="Chrome", toolkit="Chrome"),
            node(4, "document web", editable=True, app_name="Firefox", toolkit="Gecko"),
            node(2, "application", app_name="code", toolkit="Electron"),
            node(5, "entry", editable=False, app_name="gedit", toolkit="gtk"),
        ):
            kind = vt.focus_kind_from_candidates([candidate])
            self.assertNotEqual(kind, "editable", candidate)
            self.assertEqual(vt.delivery_action(kind), "fallback", candidate)

    def test_readonly_field_is_not_pasted(self):
        kind = vt.focus_kind_from_candidates([
            node(4, "entry", editable=True, read_only=True, app_name="gedit", toolkit="gtk"),
        ])
        self.assertEqual(kind, "readonly")
        self.assertEqual(vt.delivery_action(kind), "fallback")
        self.assertEqual(vt.fallback_reason(kind), "目前輸入框是唯讀欄位")

    def test_confirmed_non_editor_and_desktop_shell_do_not_paste(self):
        for candidate in (
            node(4, "push button", app_name="ChatGPT", toolkit="Chrome"),
            node(3, "window", app_name="org.gnome.Nautilus", toolkit="gtk"),
            node(2, "panel", app_name="gnome-shell", toolkit="gtk"),
            node(5, "list item", app_name="Files", toolkit="gtk"),
        ):
            self.assertEqual(vt.focus_kind_from_candidates([candidate]), "rejected", candidate)
        self.assertEqual(vt.delivery_action("rejected"), "fallback")

    def test_secure_field_is_never_an_unverified_paste(self):
        self.assertEqual(
            vt.focus_kind_from_candidates([node(5, "password text", editable=True, protected=True)]),
            "secure",
        )
        self.assertEqual(
            vt.classify_focus("entry", editable=True, protected=True, toolkit="gtk"),
            "secure",
        )
        self.assertEqual(vt.delivery_action("secure"), "fallback")

    def test_focus_switch_uses_the_deepest_current_node(self):
        before = [node(4, "entry", editable=True, app_name="editor", toolkit="gtk")]
        after = [node(3, "push button", app_name="editor", toolkit="gtk")]
        self.assertEqual(vt.focus_kind_from_candidates(before), "editable")
        self.assertEqual(vt.focus_kind_from_candidates(after), "rejected")


class DeliverySequenceTests(unittest.TestCase):
    def run_delivery(self, kinds):
        events = []
        board = {"text": "舊剪貼簿", "writes": 0}
        pending = list(kinds)

        def copy_text(text):
            events.append("copy")
            board["writes"] += 1
            board["text"] = text
            return True

        def classify():
            events.append("classify")
            return pending.pop(0)

        def paste_keys():
            events.append(("paste", board["text"], board["writes"]))
            return True

        def show(text, reason, copied):
            events.append(("fallback", reason, copied, board["text"], board["writes"]))

        def notify(title, body="", timeout=2000, urgency="normal"):
            events.append(("notify", title))

        def sleep(seconds):
            events.append(("sleep", seconds))

        action = vt.perform_delivery("語音測試", classify, copy_text, paste_keys, show, notify, sleep)
        return action, events, board

    def test_editable_pastes_once_without_fallback_or_second_clipboard_write(self):
        action, events, board = self.run_delivery(["editable"])
        self.assertEqual(action, "paste_verified")
        self.assertEqual(events, [
            "copy", ("sleep", vt.CLIPBOARD_SETTLE_SECONDS), "classify",
            ("paste", "語音測試", 1),
        ])
        self.assertEqual(board, {"text": "語音測試", "writes": 1})

    def test_unknown_focus_copies_text_and_shows_it_without_pasting(self):
        action, events, board = self.run_delivery(["unavailable"])
        self.assertEqual(action, "fallback")
        self.assertIn(("fallback", "無法確認可編輯欄位", True, "語音測試", 1), events)
        self.assertNotIn("paste", [item[0] for item in events if isinstance(item, tuple)])
        self.assertEqual(board, {"text": "語音測試", "writes": 1})

    def test_focus_change_during_clipboard_delay_uses_the_later_target(self):
        events = []
        state = {"kind": "editable"}

        def copy_text(text):
            events.append("copy")
            return True

        def sleep(_seconds):
            events.append("sleep")
            state["kind"] = "rejected"

        def classify():
            events.append(("classify", state["kind"]))
            return state["kind"]

        def paste_keys():
            events.append("paste")
            return True

        def show(text, reason, copied):
            events.append(("fallback", reason, copied))

        action = vt.perform_delivery("不該貼", classify, copy_text, paste_keys, show, lambda *args, **kwargs: None, sleep)
        self.assertEqual(action, "fallback")
        self.assertEqual(events, ["copy", "sleep", ("classify", "rejected"), ("fallback", "目前沒有可編輯的輸入欄位", True)])

    def test_delay_moving_to_unknown_focus_does_not_paste(self):
        state = {"kind": "editable"}

        def sleep(_seconds):
            state["kind"] = "unavailable"

        def classify():
            return state["kind"]

        pasted = []
        shown = []

        def paste_keys():
            pasted.append("改貼")
            return True

        action = vt.perform_delivery(
            "改貼", classify, lambda text: True, paste_keys,
            lambda text, reason, copied: shown.append((text, reason, copied)),
            lambda *args, **kwargs: None, sleep,
        )
        self.assertEqual(action, "fallback")
        self.assertEqual(pasted, [])
        self.assertEqual(shown, [("改貼", "無法確認可編輯欄位", True)])

    def test_no_editable_target_and_secure_field_keep_text_without_pasting(self):
        for kind, reason in (
            ("rejected", "目前沒有可編輯的輸入欄位"),
            ("secure", "目前輸入框是安全輸入欄位"),
            ("readonly", "目前輸入框是唯讀欄位"),
            ("unavailable", "無法確認可編輯欄位"),
        ):
            action, events, board = self.run_delivery([kind])
            self.assertEqual(action, "fallback")
            self.assertIn(("fallback", reason, True, "語音測試", 1), events)
            self.assertFalse(any(isinstance(item, tuple) and item[0] == "paste" for item in events))
            self.assertEqual(board["writes"], 1)

    def test_failed_paste_keeps_the_single_clipboard_write_and_shows_fallback(self):
        def paste_keys():
            return False

        shown = []
        action = vt.perform_delivery(
            "貼不上", lambda: "editable", lambda text: True, paste_keys,
            lambda text, reason, copied: shown.append((reason, copied)),
            lambda *args, **kwargs: None, lambda _seconds: None,
        )
        self.assertEqual(action, "fallback")
        self.assertEqual(shown, [("自動貼上未成功", True)])

    def test_clipboard_preparation_failure_does_not_paste(self):
        pasted = []
        shown = []
        action = vt.perform_delivery(
            "沒寫入", lambda: "editable", lambda text: False,
            lambda: pasted.append("paste") or True,
            lambda text, reason, copied: shown.append((reason, copied)),
            lambda *args, **kwargs: None, lambda _seconds: None,
        )
        self.assertEqual(action, "fallback")
        self.assertEqual(pasted, [])
        self.assertEqual(shown, [("無法準備剪貼簿", False)])

    def test_fallback_window_shows_the_full_text_in_a_selectable_view(self):
        body = vt.fallback_window_body("完整辨識結果\n第二行", "無法確認可編輯欄位")
        self.assertIn("完整辨識結果\n第二行", body)
        command = vt.fallback_window_command()
        self.assertIn("--text-info", command)
        self.assertIn("--no-markup", command)
        self.assertNotIn("--text=" + body, command)
        self.assertFalse(any(item.startswith("--text=") for item in command))


if __name__ == "__main__":
    unittest.main()
