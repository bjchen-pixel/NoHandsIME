import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("voicetyper", Path(__file__).resolve().parents[1] / "voicetyper.py")
vt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vt)


class PolicyTests(unittest.TestCase):
    def test_shared_delivery_cases(self):
        cases = json.loads((Path(__file__).resolve().parents[2] / "shared/DELIVERY_CASES.json").read_text())
        for case in cases:
            self.assertEqual(vt.delivery_action(case["focus"]) == "paste_verified", case["paste"], case)

    def test_deep_webview_records_pid_and_ignores_active_state(self):
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi

        class Node:
            def __init__(self, role, states=(), children=()):
                self.role, self.states, self.children = role, set(states), list(children)
            def get_state_set(self):
                return self
            def contains(self, state):
                return state in self.states
            def get_role_name(self):
                return self.role
            def get_child_count(self):
                return len(self.children)
            def get_child_at_index(self, index):
                return self.children[index]
            def get_name(self):
                return "deep-webview-test"
            def get_process_id(self):
                return 4242

        entry = Node("entry", (Atspi.StateType.FOCUSED, Atspi.StateType.EDITABLE))
        branch = entry
        for _ in range(27):
            branch = Node("panel", children=[branch])
        frame = Node("frame", [Atspi.StateType.ACTIVE], [branch])
        desktop = Node("desktop", children=[Node("application", children=[frame])])
        with patch.object(Atspi, "init"), patch.object(Atspi, "get_desktop", return_value=desktop):
            focus = vt.collect_atspi_focus()
            self.assertEqual(focus[0]["depth"], 29)
            self.assertEqual(vt.focus_kind_from_candidates(focus), "editable")
            self.assertEqual(focus[0]["pid"], 4242)
            # The desktop, not the app's ACTIVE state, picks the window.
            frame.states.clear()
            self.assertEqual(vt.collect_atspi_focus()[0]["pid"], 4242)

    def test_only_confirmed_editable_focus_sends_keys(self):
        for kind in ("unavailable", "secure", "readonly", "rejected", "editable"):
            calls = []
            vt.perform_delivery("test", lambda: kind, lambda text: True,
                                lambda: calls.append("paste") or True,
                                lambda *args: calls.append("window"),
                                lambda *args, **kwargs: None, lambda duration: None)
            self.assertEqual(calls, ["paste"] if kind == "editable" else ["window"])

    def _deliver_with_ibus(self, ibus_commit):
        calls = []
        result = vt.perform_delivery(
            "test", lambda: calls.append("classify") or "editable",
            lambda text: calls.append("copy") or True,
            lambda: calls.append("paste") or True,
            lambda *args: calls.append("window"),
            lambda *args, **kwargs: None, lambda duration: None,
            ibus_commit=ibus_commit)
        return result, calls

    def test_ibus_committed_skips_clipboard_and_paste_path(self):
        seen = []
        result, calls = self._deliver_with_ibus(lambda text: seen.append(text) or "ibus_committed")
        self.assertEqual(result, "ibus_committed")
        self.assertEqual(seen, ["test"])
        self.assertEqual(calls, [])

    def test_ibus_other_result_falls_back_to_existing_path(self):
        for outcome in ("ibus_unavailable", "ibus_no_focus", "ibus_error", "ibus_skipped_empty", None):
            result, calls = self._deliver_with_ibus(lambda text, o=outcome: o)
            self.assertEqual(result, "paste_verified", outcome)
            self.assertEqual(calls, ["copy", "classify", "paste"], outcome)

    def test_ibus_exception_falls_back_to_existing_path(self):
        def boom(text):
            raise RuntimeError("ibus down")
        result, calls = self._deliver_with_ibus(boom)
        self.assertEqual(result, "paste_verified")
        self.assertEqual(calls, ["copy", "classify", "paste"])

    def test_ibus_secure_never_falls_through_to_paste(self):
        for copied in (True, False):
            calls, windows = [], []
            result = vt.perform_delivery(
                "secret", lambda: calls.append("classify") or "editable",
                lambda text: calls.append("copy") or copied,
                lambda: calls.append("paste") or True,
                lambda *args: windows.append(args),
                lambda *args, **kwargs: None, lambda duration: None,
                ibus_commit=lambda text: "ibus_secure")
            self.assertEqual(result, "fallback")
            self.assertEqual(calls, ["copy"])
            self.assertEqual(windows, [("secret", vt.fallback_reason("secure"), copied)])

    def test_ibus_secure_never_pastes_even_if_copy_or_fallback_raises(self):
        for failing in ("copy", "window"):
            calls = []

            def copy(text):
                calls.append("copy")
                if failing == "copy":
                    raise RuntimeError("clipboard down")
                return True

            def window(*args):
                calls.append("window")
                if failing == "window":
                    raise RuntimeError("window down")
            try:
                result = vt.perform_delivery(
                    "secret", lambda: calls.append("classify") or "editable", copy,
                    lambda: calls.append("paste") or True, window,
                    lambda *a, **k: None, lambda d: None,
                    ibus_commit=lambda text: "ibus_secure")
                self.assertEqual(result, "fallback", failing)
            except RuntimeError:
                pass  # raising is acceptable; pasting is not
            self.assertNotIn("classify", calls, failing)
            self.assertNotIn("paste", calls, failing)

    def test_clipboard_failure_never_sends_keys(self):
        paste = unittest.mock.Mock()
        window = unittest.mock.Mock()
        vt.perform_delivery("test", lambda: "editable", lambda text: False,
                            paste, window, lambda *a, **k: None, lambda t: None)
        paste.assert_not_called()
        self.assertFalse(window.call_args.args[2])

    def test_modes_and_ai_fallback(self):
        # DeepSeek path (the default polish provider is now Groq; see test_polish_provider.py)
        with patch.object(vt, "read_conf", lambda: {"polish": "deepseek"}), \
                patch.object(vt, "ai_clean", return_value=("整理完成", None)) as ai:
            self.assertEqual(vt.process_text("嗯，測試", "raw", str.strip), ("嗯，測試", None))
            self.assertEqual(vt.process_text("嗯，測試", "clean", str.strip), ("測試", None))
            ai.assert_not_called()
            self.assertEqual(vt.process_text("嗯，測試", "ai", str.strip), ("整理完成", None))
        with patch.object(vt, "read_conf", lambda: {"polish": "deepseek"}), \
                patch.object(vt, "ai_clean", return_value=("嗯，測試", "逾時")):
            self.assertEqual(vt.process_text("嗯，測試", "ai", str.strip), ("測試", "逾時"))

    def test_settings_and_status_protocol(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(vt, "CONF", folder + "/config"), \
                patch.object(vt, "GROQ_KEYFILE", folder + "/groq.key"), \
                patch.object(vt, "KEYFILE", folder + "/deepseek.key"):
            daemon = vt.Daemon.__new__(vt.Daemon)
            daemon.state = "idle"
            daemon.lock = threading.Lock()
            vt.set_mode("clean")
            vt.set_ai(False)
            data = json.loads(daemon.handle("status-json"))
            self.assertEqual((data["state"], data["mode"], data["deepseek"]), ("idle", "clean", False))
            self.assertEqual(daemon.handle("mode raw"), "mode=raw")
            with self.assertRaises(ValueError):
                daemon.handle("mode invalid")


class DesktopFocusParseTests(unittest.TestCase):
    def test_parses_gdbus_output(self):
        out = "('{\"ok\":true,\"pid\":8567,\"wm_class\":\"ChatGPT\"}',)\n"
        self.assertEqual(vt.parse_desktop_focus(out), {"pid": 8567, "wm_class": "ChatGPT"})

    def test_unusable_output_is_none(self):
        for out in ("('{\"ok\":false}',)", "", "garbage", "('{not json}',)",
                    "('{\"ok\":true,\"wm_class\":\"X\"}',)",
                    "('{\"ok\":true,\"pid\":\"abc\",\"wm_class\":\"X\"}',)",
                    "('{\"ok\":true,\"pid\":0,\"wm_class\":\"X\"}',)"):
            self.assertIsNone(vt.parse_desktop_focus(out), out)


class DesktopDecisionTests(unittest.TestCase):
    CANDIDATES = [
        {"pid": 100, "depth": 9, "role": "entry", "editable": True, "app_name": "Code", "toolkit": "Chromium"},
        {"pid": 200, "depth": 5, "role": "document web", "editable": False, "app_name": "ChatGPT", "toolkit": "Chromium"},
    ]

    def test_stale_focus_in_other_app_is_not_pasted_into(self):
        self.assertEqual(vt.focus_kind_with_desktop({"pid": 200, "wm_class": "ChatGPT"}, self.CANDIDATES), "unavailable")

    def test_editable_in_desktop_focused_app(self):
        self.assertEqual(vt.focus_kind_with_desktop({"pid": 100, "wm_class": "Code"}, self.CANDIDATES), "editable")

    def test_no_desktop_focus_or_no_matching_app_is_unavailable(self):
        self.assertEqual(vt.focus_kind_with_desktop(None, self.CANDIDATES), "unavailable")
        self.assertEqual(vt.focus_kind_with_desktop({"pid": 999, "wm_class": "X"}, self.CANDIDATES), "unavailable")

    def test_deepest_node_within_desktop_app_wins(self):
        cands = self.CANDIDATES + [{"pid": 200, "depth": 20, "role": "entry", "editable": True, "app_name": "ChatGPT", "toolkit": "Chromium"}]
        self.assertEqual(vt.focus_kind_with_desktop({"pid": 200, "wm_class": "ChatGPT"}, cands), "editable")


class EditableFocusWiringTests(unittest.TestCase):
    CANDIDATES = [{"pid": 100, "depth": 9, "role": "entry", "editable": True, "app_name": "Code", "toolkit": "gtk"}]

    def run_focus(self, gdbus_out):
        import subprocess as sp

        def fake_run(cmd, **kwargs):
            if cmd[0] == "gdbus":
                if gdbus_out is None:
                    raise sp.CalledProcessError(1, cmd)
                return sp.CompletedProcess(cmd, 0, stdout=gdbus_out, stderr="")
            return sp.CompletedProcess(cmd, 0, stdout=json.dumps(self.CANDIDATES), stderr="")

        daemon = vt.Daemon.__new__(vt.Daemon)
        with patch.object(vt.subprocess, "run", side_effect=fake_run):
            return daemon.editable_focus()

    def test_follows_desktop_focus(self):
        self.assertEqual(self.run_focus("('{\"ok\":true,\"pid\":100,\"wm_class\":\"Code\"}',)"), "editable")
        self.assertEqual(self.run_focus("('{\"ok\":true,\"pid\":200,\"wm_class\":\"ChatGPT\"}',)"), "unavailable")

    def test_extension_missing_or_no_focus_never_pastes(self):
        self.assertEqual(self.run_focus(None), "unavailable")
        self.assertEqual(self.run_focus("('{\"ok\":false}',)"), "unavailable")


if __name__ == "__main__":
    unittest.main()
