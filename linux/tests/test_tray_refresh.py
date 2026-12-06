import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

TRAY = Path(__file__).resolve().parents[1] / "voicetyper-tray.py"


def load_tray():
    """Import the tray module without a display: gi and its repositories are stubbed."""
    gi = MagicMock()
    stubs = {"gi": gi, "gi.repository": gi.repository}
    with patch.dict(sys.modules, stubs):
        spec = importlib.util.spec_from_file_location("voicetyper_tray", TRAY)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


tray = load_tray()


class FakeToggle:
    """Stands in for a GTK check/radio item: get_active() is a local read, set_active a D-Bus write."""
    def __init__(self, active=False):
        self.active = active
        self.set_active = MagicMock(side_effect=self._set)
        self.set_label = MagicMock()

    def _set(self, value):
        self.active = value

    def get_active(self):
        return self.active


def make_tray():
    t = tray.Tray.__new__(tray.Tray)
    t.pending = True
    t.syncing = False
    t.data = {}
    t.indicator = MagicMock()
    t.status, t.engine, t.last = MagicMock(), MagicMock(), MagicMock()
    t.toggle, t.cancel = MagicMock(), MagicMock()
    t.ai, t.cloud_asr = FakeToggle(), FakeToggle()
    t.mode_items = {m: FakeToggle() for m in tray.MODES}
    return t


IDLE = {"state": "idle", "mode": "ai", "deepseek": False, "engine": "x"}


class RefreshTests(unittest.TestCase):
    def test_first_refresh_applies_everything(self):
        t = make_tray()
        self.assertFalse(t.refresh(dict(IDLE)))
        t.indicator.set_icon_full.assert_called_once()
        t.indicator.set_label.assert_called_once()
        t.status.set_label.assert_called_once()

    def test_same_data_twice_leaves_indicator_and_menu_alone(self):
        t = make_tray()
        t.refresh(dict(IDLE))
        t.pending = True
        self.assertFalse(t.refresh(dict(IDLE)))
        self.assertFalse(t.pending)
        t.indicator.set_icon_full.assert_called_once()
        t.indicator.set_label.assert_called_once()
        t.status.set_label.assert_called_once()
        t.toggle.set_sensitive.assert_called_once()
        t.mode_items["ai"].set_active.assert_called_once()

    def test_state_change_updates_indicator_with_new_icon(self):
        t = make_tray()
        t.refresh(dict(IDLE))
        t.refresh(dict(IDLE, state="busy"))
        self.assertEqual(t.indicator.set_icon_full.call_count, 2)
        self.assertTrue(t.indicator.set_icon_full.call_args[0][0].endswith("busy.svg"))

    def test_only_last_sentence_changes_menu_label_not_indicator(self):
        t = make_tray()
        t.refresh(dict(IDLE))
        t.refresh(dict(IDLE, last={"total": 2.0, "asr_engine": "local", "polish_engine": "none"}))
        self.assertEqual(t.last.set_label.call_count, 2)
        self.assertIn("2.0", t.last.set_label.call_args[0][0])
        t.indicator.set_icon_full.assert_called_once()

    def test_local_click_that_backend_did_not_confirm_is_restored(self):
        t = make_tray()
        t.refresh(dict(IDLE))
        t.cloud_asr.active = False  # user clicked it, but the backend command failed
        t.mode_items["ai"].active = False
        t.refresh(dict(IDLE))
        self.assertTrue(t.cloud_asr.active)
        self.assertTrue(t.mode_items["ai"].active)
        self.assertEqual(t.cloud_asr.set_active.call_count, 2)

    def test_toggles_already_matching_are_not_written(self):
        t = make_tray()
        t.cloud_asr.active = True
        t.mode_items["ai"].active = True
        t.refresh(dict(IDLE))
        t.refresh(dict(IDLE))
        t.cloud_asr.set_active.assert_not_called()
        t.mode_items["ai"].set_active.assert_not_called()
        t.ai.set_active.assert_not_called()  # deepseek False matches the default widget state

    def test_data_always_kept_and_syncing_cleared(self):
        t = make_tray()
        t.refresh(dict(IDLE))
        newer = dict(IDLE)
        t.refresh(newer)
        self.assertIs(t.data, newer)
        self.assertFalse(t.syncing)


if __name__ == "__main__":
    unittest.main()
