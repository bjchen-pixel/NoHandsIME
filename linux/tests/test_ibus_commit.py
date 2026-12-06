import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ibus_commit  # noqa: E402


class FakeBackend:
    def __init__(self, available=True, current="xkb:us::eng", focus=True, secure=False):
        self._available, self._current, self._focus = available, current, focus
        self._secure = secure
        self.user_switches_to = None  # simulates the user changing engine mid-delivery
        self.user_switches_at = "commit"  # which backend call the user switch happens in
        self.calls = []
        self.fail_on = {}  # method name -> exception to raise

    def _do(self, name, *args):
        self.calls.append((name,) + args)
        if name in self.fail_on:
            raise self.fail_on[name]

    def available(self):
        self._do("available")
        return self._available

    def current_engine(self):
        self._do("current_engine")
        return self._current

    def switch(self, name):
        self._do("switch", name)
        self._current = name

    def _maybe_user_switch(self, where):
        if self.user_switches_to is not None and self.user_switches_at == where:
            self._current = self.user_switches_to

    def wait_focus(self, timeout):
        self._do("wait_focus", timeout)
        self._maybe_user_switch("wait_focus")
        return self._focus

    def is_secure(self):
        self._do("is_secure")
        self._maybe_user_switch("is_secure")
        return self._secure

    def commit(self, text):
        self._do("commit", text)
        self._maybe_user_switch("commit")

    def restore(self, name):
        self._do("restore", name)
        self._current = name

    def names(self):
        return [c[0] for c in self.calls]


class IBusCommitterTests(unittest.TestCase):
    def make(self, **kw):
        timeout = kw.pop("focus_timeout", None)
        backend = FakeBackend(**kw)
        args = {} if timeout is None else {"focus_timeout": timeout}
        return backend, ibus_commit.IBusCommitter(backend, "wt-engine", **args)

    def test_empty_or_whitespace_text_is_skipped_without_touching_backend(self):
        for text in ("", "  \n\t", None):
            backend, c = self.make()
            self.assertEqual(c.deliver(text), "ibus_skipped_empty")
            self.assertEqual(backend.calls, [])

    def test_unavailable_ibus_does_not_switch_or_commit(self):
        backend, c = self.make(available=False)
        self.assertEqual(c.deliver("hi"), "ibus_unavailable")
        self.assertNotIn("switch", backend.names())
        self.assertNotIn("commit", backend.names())

    def test_normal_path_switch_focus_commit_restore_in_order(self):
        backend, c = self.make(current="xkb:us::eng")
        self.assertEqual(c.deliver("你好"), "ibus_committed")
        self.assertEqual(
            [x for x in backend.calls if x[0] != "available"],
            [("current_engine",), ("switch", "wt-engine"), ("wait_focus", 0.3), ("is_secure",),
             ("commit", "你好"), ("current_engine",), ("restore", "xkb:us::eng")])

    def test_focus_timeout_is_passed_to_wait_focus(self):
        backend, c = self.make(focus_timeout=1.5)
        c.deliver("hi")
        self.assertIn(("wait_focus", 1.5), backend.calls)

    def test_no_focus_skips_commit_and_restores_previous_engine(self):
        backend, c = self.make(focus=False, current="xkb:us::eng")
        self.assertEqual(c.deliver("hi"), "ibus_no_focus")
        self.assertNotIn("commit", backend.names())
        self.assertEqual(backend.calls[-1], ("restore", "xkb:us::eng"))

    def test_backend_error_after_switch_restores_and_reports_error(self):
        for failing in ("wait_focus", "commit"):
            backend, c = self.make(current="xkb:us::eng")
            backend.fail_on[failing] = RuntimeError("boom")
            self.assertEqual(c.deliver("hi"), "ibus_error", failing)
            self.assertEqual(backend.calls[-1], ("restore", "xkb:us::eng"), failing)

    def test_restore_failure_after_success_never_raises_and_keeps_result(self):
        backend, c = self.make()
        backend.fail_on["restore"] = RuntimeError("boom")
        self.assertEqual(c.deliver("hi"), "ibus_committed")

    def test_restore_failure_after_error_still_reports_error(self):
        backend, c = self.make()
        backend.fail_on["commit"] = RuntimeError("boom")
        backend.fail_on["restore"] = RuntimeError("boom2")
        self.assertEqual(c.deliver("hi"), "ibus_error")

    def test_restore_failure_after_no_focus_keeps_no_focus(self):
        backend, c = self.make(focus=False)
        backend.fail_on["restore"] = RuntimeError("boom")
        self.assertEqual(c.deliver("hi"), "ibus_no_focus")

    def test_error_before_switch_never_raises(self):
        for failing in ("available", "current_engine", "switch"):
            backend, c = self.make()
            backend.fail_on[failing] = RuntimeError("boom")
            self.assertEqual(c.deliver("hi"), "ibus_error", failing)
            self.assertNotIn("commit", backend.names())

    def test_stale_own_engine_restores_last_known_real_engine(self):
        backend, c = self.make(current="xkb:us::eng")
        c.deliver("one")
        for stale in ("wt-engine", None):
            backend._current = stale
            backend.calls.clear()
            self.assertEqual(c.deliver("two"), "ibus_committed")
            self.assertEqual(backend.calls[-1], ("restore", "xkb:us::eng"), stale)

    def test_stale_own_engine_with_no_known_engine_skips_restore(self):
        for stale in ("wt-engine", None):
            backend, c = self.make(current=stale)
            self.assertEqual(c.deliver("hi"), "ibus_committed")
            self.assertNotIn("restore", backend.names(), stale)

    def test_first_deliver_restores_users_engine_read_before_switch(self):
        backend, c = self.make(current="xkb:us::eng")
        c.deliver("hi")
        self.assertEqual(backend.calls[-1], ("restore", "xkb:us::eng"))
        self.assertEqual(backend._current, "xkb:us::eng")

    def test_switch_failure_still_attempts_restore_of_previous_engine(self):
        backend, c = self.make(current="xkb:us::eng")
        backend.fail_on["switch"] = RuntimeError("half applied")
        self.assertEqual(c.deliver("hi"), "ibus_error")
        self.assertEqual(backend.calls[-1], ("restore", "xkb:us::eng"))

    def test_failure_before_any_switch_never_calls_restore(self):
        for failing in ("available", "current_engine"):
            backend, c = self.make()
            backend.fail_on[failing] = RuntimeError("boom")
            self.assertEqual(c.deliver("hi"), "ibus_error", failing)
            self.assertNotIn("restore", backend.names(), failing)
            self.assertNotIn("switch", backend.names(), failing)

    def test_secure_field_is_never_committed_and_engine_is_restored(self):
        backend, c = self.make(secure=True, current="xkb:us::eng")
        self.assertEqual(c.deliver("secret"), "ibus_secure")
        self.assertNotIn("commit", backend.names())
        self.assertEqual(backend.calls[-1], ("restore", "xkb:us::eng"))

    def test_secure_check_failure_fails_closed(self):
        backend, c = self.make(current="xkb:us::eng")
        backend.fail_on["is_secure"] = RuntimeError("boom")
        self.assertEqual(c.deliver("secret"), "ibus_secure")
        self.assertNotIn("commit", backend.names())
        self.assertEqual(backend.calls[-1], ("restore", "xkb:us::eng"))

    def test_secure_is_checked_only_after_focus_arrives(self):
        backend, c = self.make(focus=False)
        self.assertEqual(c.deliver("hi"), "ibus_no_focus")
        self.assertNotIn("is_secure", backend.names())

    def test_user_chosen_engine_during_delivery_is_not_overridden(self):
        backend, c = self.make(current="xkb:us::eng")
        backend.user_switches_to = "mozc-jp"
        self.assertEqual(c.deliver("hi"), "ibus_committed")
        self.assertNotIn("restore", backend.names())
        self.assertEqual(backend._current, "mozc-jp")

    def test_restore_happens_when_engine_is_still_ours_or_already_prev(self):
        for after in (None, "xkb:us::eng"):  # None: nobody touched it, still our engine
            backend, c = self.make(current="xkb:us::eng")
            backend.user_switches_to = after
            self.assertEqual(c.deliver("hi"), "ibus_committed", after)
            self.assertEqual(backend.calls[-1], ("restore", "xkb:us::eng"), after)

    def test_restore_happens_when_engine_reads_as_none(self):
        backend, c = self.make(current="xkb:us::eng")
        orig = backend.current_engine
        reads = []

        def reader():
            reads.append(1)
            return orig() if len(reads) == 1 else None
        backend.current_engine = reader
        c.deliver("hi")
        self.assertEqual(backend.calls[-1], ("restore", "xkb:us::eng"))

    def test_failure_reading_engine_before_restore_restores_as_usual(self):
        backend, c = self.make(current="xkb:us::eng")
        orig = backend.current_engine
        state = {"n": 0}

        def flaky():
            state["n"] += 1
            if state["n"] >= 2:
                raise RuntimeError("boom")
            return orig()
        backend.current_engine = flaky
        self.assertEqual(c.deliver("hi"), "ibus_committed")
        self.assertEqual(backend.calls[-1], ("restore", "xkb:us::eng"))

    def test_user_chosen_engine_is_not_overridden_for_every_result(self):
        cases = [
            ("ibus_no_focus", "wait_focus", {"focus": False}, {}),
            ("ibus_secure", "is_secure", {"secure": True}, {}),
            ("ibus_error", "is_secure", {}, {"commit": RuntimeError("boom")}),
        ]
        for result, where, kwargs, fails in cases:
            backend, c = self.make(current="xkb:us::eng", **kwargs)
            backend.user_switches_to = "mozc-jp"
            backend.user_switches_at = where
            backend.fail_on.update(fails)
            self.assertEqual(c.deliver("hi"), result)
            self.assertNotIn("restore", backend.names(), result)
            self.assertEqual(backend._current, "mozc-jp", result)
