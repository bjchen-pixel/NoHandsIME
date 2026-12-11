import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

import zh_ui  # noqa: F401  (fixes the UI language to Chinese for the pins below)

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
    t.toggle, t.cancel, t.reload_item = MagicMock(), MagicMock(), MagicMock()
    t.ai = FakeToggle()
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
        t.refresh(dict(IDLE, last={"total": 2.0, "asr_engine": "local", "polish_engine": "none", "text": "你好世界"}))
        self.assertEqual(t.last.set_label.call_count, 2)
        self.assertIn("你好世界", t.last.set_label.call_args[0][0])
        t.indicator.set_icon_full.assert_called_once()

    def test_local_click_that_backend_did_not_confirm_is_restored(self):
        t = make_tray()
        t.refresh(dict(IDLE))
        t.mode_items["ai"].active = False  # user clicked another mode, but the backend command failed
        t.refresh(dict(IDLE))
        self.assertTrue(t.mode_items["ai"].active)
        self.assertEqual(t.mode_items["ai"].set_active.call_count, 2)

    def test_toggles_already_matching_are_not_written(self):
        t = make_tray()
        t.mode_items["ai"].active = True
        t.refresh(dict(IDLE))
        t.refresh(dict(IDLE))
        t.mode_items["ai"].set_active.assert_not_called()
        t.ai.set_active.assert_not_called()  # deepseek False matches the default widget state

    def test_data_always_kept_and_syncing_cleared(self):
        t = make_tray()
        t.refresh(dict(IDLE))
        newer = dict(IDLE)
        t.refresh(newer)
        self.assertIs(t.data, newer)
        self.assertFalse(t.syncing)

    def test_reload_item_disabled_when_recording_or_busy_and_enabled_when_idle_or_offline(self):
        t = make_tray()
        t.refresh(dict(IDLE, state="idle"))
        t.reload_item.set_sensitive.assert_called_with(True)

        t.refresh(dict(IDLE, state="recording"))
        t.reload_item.set_sensitive.assert_called_with(False)

        t.refresh(dict(IDLE, state="busy"))
        self.assertEqual(t.reload_item.set_sensitive.call_count, 2)  # False -> False not repeated

        t.refresh(dict(IDLE, state="offline"))
        t.reload_item.set_sensitive.assert_called_with(True)


class ReloadTests(unittest.TestCase):
    def test_resolve_repo_dir_reads_source_dir_marker(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            (repo / "linux").mkdir(parents=True)
            (repo / "linux/install-ui.sh").write_text("#!/bin/sh\n", encoding="utf-8")
            installed = root / "installed"
            installed.mkdir()
            (installed / "source_dir").write_text(str(repo) + "\n", encoding="utf-8")
            self.assertEqual(tray.resolve_repo_dir(installed), repo.resolve())

    def test_resolve_repo_dir_returns_none_when_repo_missing(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            installed = Path(tmp) / "installed"
            installed.mkdir()
            (installed / "source_dir").write_text(str(Path(tmp) / "vanished") + "\n", encoding="utf-8")
            self.assertIsNone(tray.resolve_repo_dir(installed))

    def test_reload_notifies_and_does_not_spawn_when_repo_missing(self):
        t = make_tray()
        t.data = {"state": "idle"}
        with patch.object(tray, "resolve_repo_dir", return_value=None), \
             patch.object(tray.subprocess, "run") as run_mock:
            t.reload_app()
        run_mock.assert_called_once()
        self.assertEqual(run_mock.call_args[0][0][0], "notify-send")

    def test_reload_ignored_while_recording_or_busy(self):
        t = make_tray()
        for busy_state in ("recording", "busy"):
            t.data = {"state": busy_state}
            with patch.object(tray, "resolve_repo_dir") as res_mock, \
                 patch.object(tray.subprocess, "run") as run_mock:
                t.reload_app()
            res_mock.assert_not_called()
            run_mock.assert_not_called()

    def test_reload_launches_transient_systemd_unit_outside_tray_cgroup(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "linux").mkdir()
            (repo / "linux/install-ui.sh").write_text("#!/bin/sh\n", encoding="utf-8")
            script = repo / "linux/reload.sh"
            script.write_text("#!/bin/sh\n", encoding="utf-8")
            t = make_tray()
            t.data = {"state": "idle"}
            ok = MagicMock(returncode=0)
            with patch.object(tray, "resolve_repo_dir", return_value=repo), \
                 patch.object(tray.subprocess, "run", return_value=ok) as run_mock:
                t.reload_app()
            cmd = run_mock.call_args[0][0]
            self.assertEqual(cmd[:3], ["systemd-run", "--user", "--collect"])
            self.assertIn(str(script), cmd)
            self.assertEqual(cmd[-1], str(repo))


if __name__ == "__main__":
    unittest.main()


class ProvidersMenuTests(unittest.TestCase):
    """The cloud-ASR toggle and Groq key item moved into 「服務與金鑰…」 (PROVIDERS-SPEC §6)."""

    def test_key_status_text_covers_the_four_states(self):
        self.assertEqual(tray.key_status_text(False, None), "尚未設定")
        self.assertEqual(tray.key_status_text(False, True), "尚未設定")
        self.assertEqual(tray.key_status_text(True, None), "尚未驗證")
        self.assertEqual(tray.key_status_text(True, True), "可以使用 ✓")
        self.assertTrue(tray.key_status_text(True, False).startswith("被拒絕"))

    def test_ai_mode_label_follows_the_polish_vendor(self):
        t = make_tray()
        t.refresh(dict(IDLE, polish="deepseek"))
        t.mode_items["ai"].set_label.assert_called_with("AI 整理（DeepSeek）")
        t.refresh(dict(IDLE, polish="groq"))
        t.mode_items["ai"].set_label.assert_called_with("AI 整理（Groq Qwen）")

    def test_rejected_vendors_from_the_daemon_mark_the_key_rejected(self):
        t = make_tray()
        t.refresh(dict(IDLE, rejected=["groq"]))
        self.assertIs(t.key_verified["groq"], False)

    def test_open_window_is_updated_on_every_refresh(self):
        t = make_tray()
        t.providers_window = MagicMock()
        data = dict(IDLE, asr="local")
        t.refresh(data)
        t.providers_window.update.assert_called_once_with(data, {})

