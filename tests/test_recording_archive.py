"""Tests for recording_archive: WAV + JSON sidecar archive with pruning.

Only temp directories are used. No network, microphone, or real home dir.
"""
import json
import os
import stat
import sys
import tempfile
import unittest
from datetime import datetime
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from recording_archive import RecordingArchive, archive_settings, write_sidecar, _PATTERN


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


class SidecarTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.logs = []

    def test_non_archive_names_write_nothing(self):
        for name in ("temp.wav", "WhisperTyper_12345.wav", "WhisperTyper_1234567.wav",
                     "WhisperTyper_000001.json", "xWhisperTyper_000001.wav",
                     "WhisperTyper_000001.wav.tmp"):
            self.assertIsNone(write_sidecar(self.dir / name, {"a": 1}), name)
        self.assertEqual(os.listdir(self.dir), [])

    def test_matching_name_writes_sidecar_with_meta_saved_at_and_source(self):
        wav = self.dir / "WhisperTyper_000042.wav"
        out = write_sidecar(wav, {"asr_text": "hi", "mode": "x"})
        self.assertEqual(out, str(self.dir / "WhisperTyper_000042.json"))
        data = json.loads(Path(out).read_text(encoding="utf-8"))
        self.assertEqual(data["asr_text"], "hi")
        self.assertEqual(data["mode"], "x")
        self.assertEqual(data["source"], str(wav))
        saved = datetime.fromisoformat(data["saved_at"])
        self.assertIsNotNone(saved.utcoffset())
        self.assertEqual(saved.microsecond, 0)
        self.assertEqual(os.listdir(self.dir), ["WhisperTyper_000042.json"])

    def test_chinese_stays_readable_in_file_bytes(self):
        out = write_sidecar(self.dir / "WhisperTyper_000001.wav", {"final_text": "你好"})
        self.assertIn("你好".encode("utf-8"), Path(out).read_bytes())

    def test_sidecar_is_owner_only(self):
        out = write_sidecar(self.dir / "WhisperTyper_000001.wav", {})
        self.assertEqual(stat.S_IMODE(os.stat(out).st_mode), 0o600)

    def test_retry_replaces_content_and_leaves_no_temp_file(self):
        wav = self.dir / "WhisperTyper_000001.wav"
        write_sidecar(wav, {"final_text": "old", "only_old": 1})
        out = write_sidecar(wav, {"final_text": "new"})
        data = json.loads(Path(out).read_text(encoding="utf-8"))
        self.assertEqual(data["final_text"], "new")
        self.assertNotIn("only_old", data)
        self.assertEqual(os.listdir(self.dir), ["WhisperTyper_000001.json"])

    def test_missing_directory_returns_none_logs_and_does_not_raise(self):
        wav = self.dir / "nope" / "WhisperTyper_000001.wav"
        self.assertIsNone(write_sidecar(wav, {}, log=self.logs.append))
        self.assertEqual(len(self.logs), 1)
        self.assertTrue(self.logs[0].startswith("recording sidecar skipped: "))
        self.assertEqual(os.listdir(self.dir), [])

    def test_failure_while_replacing_leaves_no_temp_file_and_keeps_old_sidecar(self):
        wav = self.dir / "WhisperTyper_000001.wav"
        old = write_sidecar(wav, {"final_text": "old"})
        with mock.patch("os.replace", side_effect=OSError("boom")):
            self.assertIsNone(write_sidecar(wav, {"final_text": "new"}, log=self.logs.append))
        self.assertIn("OSError: boom", self.logs[0])
        self.assertEqual(os.listdir(self.dir), ["WhisperTyper_000001.json"])
        self.assertEqual(json.loads(Path(old).read_text(encoding="utf-8"))["final_text"], "old")

    def test_failures_without_log_return_none_and_do_not_raise(self):
        self.assertIsNone(write_sidecar(self.dir / "nope" / "WhisperTyper_000001.wav", {}))
        self.assertIsNone(write_sidecar(self.dir / "WhisperTyper_000001.wav", {"x": object()}))
        self.assertEqual(os.listdir(self.dir), [])

    def _capture_replace(self, wav):
        """Run write_sidecar with os.replace failing; return (tmp_path, dir listing then)."""
        seen = {}
        real_listdir = os.listdir

        def fake_replace(src, dst):
            seen["src"], seen["dst"] = src, dst
            seen["listing"] = real_listdir(self.dir)
            raise OSError("stop")
        with mock.patch("os.replace", side_effect=fake_replace):
            write_sidecar(wav, {})
        return seen

    def test_temp_file_is_in_same_directory_as_the_sidecar(self):
        seen = self._capture_replace(self.dir / "WhisperTyper_000001.wav")
        self.assertEqual(os.path.dirname(seen["src"]), os.path.dirname(seen["dst"]))
        self.assertEqual(os.path.dirname(seen["dst"]), str(self.dir))

    def test_temp_file_does_not_disturb_archive_numbering_or_pruning(self):
        seen = self._capture_replace(self.dir / "WhisperTyper_000005.wav")
        tmp_name = os.path.basename(seen["src"])
        self.assertIn(tmp_name, seen["listing"])
        self.assertIsNone(_PATTERN.match(tmp_name))
        # re-create a leftover temp file and confirm the archive ignores it
        (self.dir / tmp_name).write_bytes(b"x")
        src = self.dir / "in.wav"
        src.write_bytes(b"x")
        arch = RecordingArchive(self.dir, keep=1)
        out = arch.save(str(src), {})
        self.assertEqual(Path(out).name, "WhisperTyper_000001.wav")
        self.assertTrue((self.dir / tmp_name).exists())

    def test_saved_at_is_local_time_with_seconds_precision(self):
        out = write_sidecar(self.dir / "WhisperTyper_000001.wav", {})
        stamp = json.loads(Path(out).read_text(encoding="utf-8"))["saved_at"]
        self.assertRegex(stamp, r"T\d\d:\d\d:\d\d[+-]\d\d:\d\d$")
        self.assertEqual(datetime.fromisoformat(stamp).utcoffset(),
                         datetime.now().astimezone().utcoffset())


if __name__ == "__main__":
    unittest.main()
