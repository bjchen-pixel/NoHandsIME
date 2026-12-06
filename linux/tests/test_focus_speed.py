import importlib.util
from pathlib import Path
import threading
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("voicetyper", Path(__file__).resolve().parents[1] / "voicetyper.py")
vt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vt)


class FakeNode:
    def __init__(self, role, states=(), children=(), name="", pid=None):
        self.role, self.states, self.children = role, set(states), list(children)
        self.name, self.pid = name, pid
        self.children_accessed = False

    def get_state_set(self):
        return self

    def contains(self, state):
        return state in self.states

    def get_role_name(self):
        return self.role

    def get_child_count(self):
        self.children_accessed = True
        return len(self.children)

    def get_child_at_index(self, index):
        self.children_accessed = True
        return self.children[index]

    def get_name(self):
        return self.name

    def get_process_id(self):
        return self.pid


def make_desktop():
    from gi.repository import Atspi
    focused = (Atspi.StateType.FOCUSED, Atspi.StateType.EDITABLE)
    mine = FakeNode("application", children=[FakeNode("entry", focused)], name="mine", pid=100)
    other = FakeNode("application", children=[FakeNode("entry", focused)], name="other", pid=200)
    return FakeNode("desktop", children=[other, mine]), mine, other


class OnlyPidTests(unittest.TestCase):
    def collect(self, desktop, **kw):
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
        with patch.object(Atspi, "init"), patch.object(Atspi, "get_desktop", return_value=desktop):
            return vt.collect_atspi_focus(**kw)

    def test_only_pid_never_walks_other_apps(self):
        desktop, mine, other = make_desktop()
        found = self.collect(desktop, only_pid=100)
        self.assertEqual([c["pid"] for c in found], [100])
        self.assertFalse(other.children_accessed)

    def test_no_only_pid_walks_every_app(self):
        desktop, mine, other = make_desktop()
        found = self.collect(desktop)
        self.assertEqual(sorted(c["pid"] for c in found), [100, 200])
        self.assertTrue(other.children_accessed)


class ProbeArgsTests(unittest.TestCase):
    def test_probe_with_pid(self):
        self.assertEqual(vt.parse_probe_args(["--probe-focus", "1234"]), (True, 1234))

    def test_probe_without_pid(self):
        self.assertEqual(vt.parse_probe_args(["--probe-focus"]), (True, None))

    def test_invalid_pid_behaves_like_no_pid(self):
        for bad in ("abc", "", "-5", "0", "1.5"):
            self.assertEqual(vt.parse_probe_args(["--probe-focus", bad]), (True, None), bad)

    def test_not_a_probe(self):
        self.assertEqual(vt.parse_probe_args([]), (False, None))
        self.assertEqual(vt.parse_probe_args(["--other"]), (False, None))


def bare_daemon():
    return object.__new__(vt.Daemon)


class EditableFocusTests(unittest.TestCase):
    def test_no_desktop_focus_returns_unavailable_without_probe(self):
        d = bare_daemon()
        with patch.object(vt.Daemon, "desktop_focus", return_value=None), \
                patch.object(vt.subprocess, "run") as run:
            self.assertEqual(d.editable_focus(), "unavailable")
            run.assert_not_called()

    def test_probe_receives_desktop_pid(self):
        import json as _json
        d = bare_daemon()
        desktop = {"pid": 321, "wm_class": "x"}
        cands = [{"pid": 321, "role": "entry", "editable": True, "depth": 1,
                  "protected": False, "read_only": False, "app_name": "a", "toolkit": ""}]
        class Done:
            stdout = _json.dumps(cands)
        with patch.object(vt.Daemon, "desktop_focus", return_value=desktop), \
                patch.object(vt.subprocess, "run", return_value=Done()) as run:
            self.assertEqual(d.editable_focus(), "editable")
            cmd = run.call_args[0][0]
            self.assertEqual(cmd[-2:], ["--probe-focus", "321"])


class CanReuseTests(unittest.TestCase):
    A = {"pid": 1, "wm_class": "code"}

    def test_same_window_reusable(self):
        self.assertTrue(vt.can_reuse_focus(self.A, {"pid": 1, "wm_class": "code"}))

    def test_different_pid_or_class_not_reusable(self):
        self.assertFalse(vt.can_reuse_focus(self.A, {"pid": 2, "wm_class": "code"}))
        self.assertFalse(vt.can_reuse_focus(self.A, {"pid": 1, "wm_class": "firefox"}))

    def test_missing_or_non_dict_not_reusable(self):
        self.assertFalse(vt.can_reuse_focus(None, self.A))
        self.assertFalse(vt.can_reuse_focus(self.A, None))
        self.assertFalse(vt.can_reuse_focus(None, None))
        self.assertFalse(vt.can_reuse_focus("x", "x"))


class ClassifyForDeliveryTests(unittest.TestCase):
    A = {"pid": 1, "wm_class": "code"}

    def daemon_with_early(self, snapshot):
        d = bare_daemon()
        with patch.object(vt.Daemon, "focus_snapshot", snapshot):
            d.start_early_focus()
            d.early_focus_thread.join(2)
        return d

    def test_same_window_reuses_early_kind(self):
        d = self.daemon_with_early(lambda self_: (self.A, "editable"))
        with patch.object(vt.Daemon, "desktop_focus", return_value=dict(self.A)), \
                patch.object(vt.Daemon, "editable_focus", return_value="rejected") as fresh:
            self.assertEqual(d.classify_for_delivery(), "editable")
            fresh.assert_not_called()

    def test_switched_window_uses_fresh_result(self):
        d = self.daemon_with_early(lambda self_: (self.A, "editable"))
        for now in ({"pid": 2, "wm_class": "code"}, {"pid": 1, "wm_class": "term"}):
            with patch.object(vt.Daemon, "desktop_focus", return_value=now), \
                    patch.object(vt.Daemon, "editable_focus", return_value="rejected") as fresh:
                self.assertEqual(d.classify_for_delivery(), "rejected")
                fresh.assert_called_once()

    def test_early_check_raised_uses_fresh_result(self):
        def boom(self_):
            raise RuntimeError("x")
        d = self.daemon_with_early(boom)
        with patch.object(vt.Daemon, "desktop_focus", return_value=dict(self.A)), \
                patch.object(vt.Daemon, "editable_focus", return_value="secure"):
            self.assertEqual(d.classify_for_delivery(), "secure")

    def logged(self, d, now):
        lines = []
        with patch.object(vt, "log", lambda *a: lines.append(" ".join(str(x) for x in a))), \
                patch.object(vt.Daemon, "desktop_focus", return_value=now), \
                patch.object(vt.Daemon, "editable_focus", return_value="rejected"):
            d.classify_for_delivery()
        return [l for l in lines if l.startswith("focus reuse=")]

    def test_logs_reuse_yes(self):
        d = self.daemon_with_early(lambda self_: (self.A, "editable"))
        self.assertEqual(self.logged(d, dict(self.A)), ["focus reuse=yes reason=same_window"])

    def test_logs_reuse_no_with_reason(self):
        d = self.daemon_with_early(lambda self_: (self.A, "editable"))
        self.assertEqual(self.logged(d, {"pid": 9, "wm_class": "x"}), ["focus reuse=no reason=window_changed"])
        self.assertEqual(self.logged(bare_daemon(), dict(self.A)), ["focus reuse=no reason=no_early_check"])
        d2 = self.daemon_with_early(lambda self_: (None, "unavailable"))
        self.assertEqual(self.logged(d2, dict(self.A)), ["focus reuse=no reason=early_unavailable"])

    def test_early_unavailable_is_not_reused(self):
        d = self.daemon_with_early(lambda self_: (self.A, "unavailable"))
        lines = []
        with patch.object(vt, "log", lambda *a: lines.append(" ".join(str(x) for x in a))), \
                patch.object(vt.Daemon, "desktop_focus", return_value=dict(self.A)), \
                patch.object(vt.Daemon, "editable_focus", return_value="editable") as fresh:
            self.assertEqual(d.classify_for_delivery(), "editable")
            fresh.assert_called_once()
        self.assertIn("focus reuse=no reason=early_unavailable", lines)

    def test_no_early_check_uses_fresh_result(self):
        d = bare_daemon()
        with patch.object(vt.Daemon, "desktop_focus", return_value=dict(self.A)), \
                patch.object(vt.Daemon, "editable_focus", return_value="editable"):
            self.assertEqual(d.classify_for_delivery(), "editable")

    def test_desktop_unavailable_now_uses_fresh_result(self):
        d = self.daemon_with_early(lambda self_: (self.A, "editable"))
        with patch.object(vt.Daemon, "desktop_focus", return_value=None), \
                patch.object(vt.Daemon, "editable_focus", return_value="unavailable"):
            self.assertEqual(d.classify_for_delivery(), "unavailable")

    def test_early_check_that_never_finishes_falls_back(self):
        gate = threading.Event()
        d = bare_daemon()
        d.early_focus_wait = 0.05
        with patch.object(vt.Daemon, "focus_snapshot", lambda self_: (gate.wait(5), (self.A, "editable"))[1]):
            d.start_early_focus()
            with patch.object(vt.Daemon, "desktop_focus", return_value=dict(self.A)), \
                    patch.object(vt.Daemon, "editable_focus", return_value="rejected"):
                self.assertEqual(d.classify_for_delivery(), "rejected")
            gate.set()
            d.early_focus_thread.join(2)


if __name__ == "__main__":
    unittest.main()
