import importlib.util
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

spec = importlib.util.spec_from_file_location("voicetyper", Path(__file__).resolve().parents[1] / "voicetyper.py")
vt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vt)


def make_daemon(ibus):
    d = vt.Daemon.__new__(vt.Daemon)
    d.ibus = ibus
    d.rec = None
    d.t0 = 0
    d.state = "recording"
    d.start_early_focus = MagicMock()
    d.work = MagicMock()
    return d


class StopEarlyFocusTests(unittest.TestCase):
    def stop(self, daemon):
        # t0=0 makes the recording long enough; WAV "exists"; no real thread runs.
        with patch.object(vt.os.path, "exists", return_value=True), \
                patch.object(vt.threading, "Thread") as thread:
            daemon.stop()
        return thread

    def test_ibus_available_skips_early_focus_but_still_works(self):
        d = make_daemon(ibus=object())
        d.early_focus, d.early_focus_thread = {"stale": 1}, object()
        thread = self.stop(d)
        d.start_early_focus.assert_not_called()
        thread.return_value.start.assert_called_once()
        self.assertEqual(d.state, "busy")
        self.assertIsNone(d.early_focus)
        self.assertIsNone(d.early_focus_thread)

    def test_paste_path_still_starts_early_focus(self):
        d = make_daemon(ibus=None)
        thread = self.stop(d)
        d.start_early_focus.assert_called_once()
        thread.return_value.start.assert_called_once()
        self.assertEqual(d.state, "busy")


if __name__ == "__main__":
    unittest.main()
