"""Tests for recording_archive: WAV + JSON sidecar archive with pruning.

Only temp directories are used. No network, microphone, or real home dir.
"""
import json
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from recording_archive import RecordingArchive, archive_settings


class ArchiveTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.dir = self.root / "recordings"
        self.src = self.root / "input.wav"
        self.src.write_bytes(b"RIFFfakewavdata")
        self.logs = []

    def archive(self, **kw):
        kw.setdefault("log", self.logs.append)
        return RecordingArchive(self.dir, **kw)


class SaveCopiesTests(ArchiveTestCase):
    def test_save_copies_wav_and_writes_json_sidecar(self):
        out = self.archive().save(str(self.src), {"text": "hi"})
        self.assertEqual(out, str(self.dir / "WhisperTyper_000001.wav"))
        self.assertEqual(Path(out).read_bytes(), b"RIFFfakewavdata")
        self.assertTrue((self.dir / "WhisperTyper_000001.json").exists())
        self.assertEqual(self.src.read_bytes(), b"RIFFfakewavdata")


class SequenceTests(ArchiveTestCase):
    def test_sequence_continues_from_highest_existing_number(self):
        self.dir.mkdir()
        (self.dir / "WhisperTyper_000007.wav").write_bytes(b"x")
        (self.dir / "WhisperTyper_000003.wav").write_bytes(b"x")
        out = self.archive().save(str(self.src), {})
        self.assertEqual(Path(out).name, "WhisperTyper_000008.wav")


class JsonContentTests(ArchiveTestCase):
    def test_json_has_meta_saved_at_source_and_readable_chinese(self):
        out = self.archive().save(str(self.src), {"text": "你好世界", "n": 3})
        raw = Path(out).with_suffix(".json").read_text(encoding="utf-8")
        self.assertIn("你好世界", raw)
        data = json.loads(raw)
        self.assertEqual(data["text"], "你好世界")
        self.assertEqual(data["n"], 3)
        self.assertEqual(data["source"], str(self.src))
        from datetime import datetime
        parsed = datetime.fromisoformat(data["saved_at"])
        self.assertEqual(data["saved_at"], parsed.isoformat(timespec="seconds"))


class PermissionTests(ArchiveTestCase):
    def test_directory_is_0700_and_files_are_0600(self):
        old = os.umask(0o022)
        self.addCleanup(os.umask, old)
        out = self.archive().save(str(self.src), {})
        mode = lambda p: stat.S_IMODE(os.stat(p).st_mode)
        self.assertEqual(mode(self.dir), 0o700)
        self.assertEqual(mode(out), 0o600)
        self.assertEqual(mode(Path(out).with_suffix(".json")), 0o600)


class RaceTests(ArchiveTestCase):
    def test_existing_target_is_not_overwritten_and_next_number_is_used(self):
        self.dir.mkdir()
        taken = self.dir / "WhisperTyper_000001.wav"
        taken.write_bytes(b"other process")
        # Stale listing: another process created 000001 after we scanned.
        with mock.patch("recording_archive.os.listdir", return_value=[]):
            out = self.archive().save(str(self.src), {})
        self.assertEqual(taken.read_bytes(), b"other process")
        self.assertEqual(Path(out).name, "WhisperTyper_000002.wav")
        self.assertEqual(Path(out).read_bytes(), b"RIFFfakewavdata")


class PruneTests(ArchiveTestCase):
    def names(self):
        return sorted(os.listdir(self.dir))

    def test_only_newest_keep_recordings_remain_with_both_files_pruned(self):
        arch = self.archive(keep=2)
        for _ in range(4):
            arch.save(str(self.src), {})
        self.assertEqual(self.names(), [
            "WhisperTyper_000003.json", "WhisperTyper_000003.wav",
            "WhisperTyper_000004.json", "WhisperTyper_000004.wav"])

    def test_orphan_json_counts_as_its_number_and_is_pruned(self):
        self.dir.mkdir()
        (self.dir / "WhisperTyper_000001.json").write_text("{}")
        arch = self.archive(keep=1)
        arch.save(str(self.src), {})
        self.assertEqual(self.names(), [
            "WhisperTyper_000002.json", "WhisperTyper_000002.wav"])

    def test_foreign_files_are_never_deleted_or_counted(self):
        self.dir.mkdir()
        for n in ("notes.txt", "WhisperTyper_12.wav", "other_000001.wav",
                  "WhisperTyper_000001.wav.bak"):
            (self.dir / n).write_text("keep me")
        arch = self.archive(keep=1)
        arch.save(str(self.src), {})
        arch.save(str(self.src), {})
        self.assertEqual(self.names(), [
            "WhisperTyper_000001.wav.bak", "WhisperTyper_000002.json",
            "WhisperTyper_000002.wav", "WhisperTyper_12.wav",
            "notes.txt", "other_000001.wav"])


class DisabledTests(ArchiveTestCase):
    def test_disabled_writes_nothing_creates_no_directory_returns_none(self):
        self.assertIsNone(self.archive(enabled=False).save(str(self.src), {}))
        self.assertFalse(self.dir.exists())


class NeverRaisesTests(ArchiveTestCase):
    def assert_logged_and_clean(self, result):
        self.assertIsNone(result)
        self.assertEqual(len(self.logs), 1)
        self.assertTrue(self.logs[0])
        if self.dir.is_dir():
            self.assertEqual(os.listdir(self.dir), [])

    def test_missing_source_wav_returns_none_and_logs(self):
        result = self.archive().save(str(self.root / "nope.wav"), {})
        self.assert_logged_and_clean(result)

    def test_unusable_directory_returns_none_and_logs(self):
        blocker = self.root / "recordings"
        blocker.write_text("i am a file, not a directory")
        self.assert_logged_and_clean(self.archive().save(str(self.src), {}))

    def test_non_serializable_meta_returns_none_and_leaves_no_half_pair(self):
        result = self.archive().save(str(self.src), {"bad": object()})
        self.assert_logged_and_clean(result)

    def test_prune_failure_does_not_destroy_the_new_recording(self):
        arch = self.archive()
        with mock.patch.object(RecordingArchive, "_prune", side_effect=OSError("boom")):
            out = arch.save(str(self.src), {})
        self.assertEqual(out, str(self.dir / "WhisperTyper_000001.wav"))
        self.assertTrue(Path(out).exists())
        self.assertTrue(Path(out).with_suffix(".json").exists())


class SettingsTests(unittest.TestCase):
    def test_defaults_when_absent(self):
        self.assertEqual(archive_settings({}), (True, 200))

    def test_archive_truthy_values_case_insensitive(self):
        for v in ("on", "1", "true", "yes", "ON", "True", "YES", " yes "):
            self.assertTrue(archive_settings({"archive": v})[0], v)

    def test_archive_anything_else_is_off(self):
        for v in ("off", "0", "false", "no", "", "maybe"):
            self.assertFalse(archive_settings({"archive": v})[0], v)

    def test_archive_keep_valid_integer(self):
        self.assertEqual(archive_settings({"archive_keep": "50"}), (True, 50))

    def test_archive_keep_invalid_falls_back_to_200(self):
        for v in ("abc", "", "0", "-5", "1.5"):
            self.assertEqual(archive_settings({"archive_keep": v})[1], 200, v)


if __name__ == "__main__":
    unittest.main()
