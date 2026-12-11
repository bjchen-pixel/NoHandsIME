import importlib.util
import io
import os
import sys
import tempfile
import unittest

import zh_ui  # noqa: F401  (fixes the UI language to Chinese for the wording pinned here)
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
spec = importlib.util.spec_from_file_location("voicetyper", REPO / "linux" / "voicetyper.py")
vt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vt)

import key_rejection


def http_error(code):
    return urllib.error.HTTPError("https://example.invalid", code, "err", {}, io.BytesIO(b"{}"))


class WorkKeyRejectedTests(unittest.TestCase):
    """Runs Daemon.work() end to end with fakes: no network, no mic, no real recording."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.groq_key = self.tmp / "groq.key"
        self.groq_key.write_text("gsk_test\n")
        self.ds_key = self.tmp / "deepseek.key"
        self.ds_key.write_text("sk-test\n")
        self.conf = {"asr": "groq", "polish": "groq", "mode": "ai"}
        self.notify = MagicMock()
        self.asr_calls = []
        patches = [
            patch.object(vt, "WAV", str(self.tmp / "rec.wav")),  # never the real recording
            patch.object(vt, "GROQ_KEYFILE", str(self.groq_key)),
            patch.object(vt, "KEYFILE", str(self.ds_key)),
            patch.object(vt, "VOCAB_PATH", str(self.tmp / "vocabulary.txt"), create=True),
            patch.object(vt, "read_conf", lambda: self.conf),
            patch.object(vt, "notify", self.notify),
            patch.object(vt, "KEY_NOTICES", key_rejection.KeyRejectionNotices()),
            patch.object(vt, "KEY_NOTIFIED_MTIME", {}),
            patch.object(vt, "log", lambda *a: None),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        d = object.__new__(vt.Daemon)
        d.model = MagicMock()
        d.stop_seconds = 0.0
        d.normalize = lambda text: text
        d.transcribe = lambda path: d.transcribe_engine(path, "")
        d.transcribe_local = MagicMock(return_value={"text": "我明天下午開會討論預算"})
        d.output = MagicMock(return_value="done")
        d.archive = MagicMock()
        self.daemon = d

    def groq_asr(self, error):
        """groq_transcribe as the real one behaves on `error`, with the opener faked."""
        real = vt.cloud_asr.groq_transcribe

        def fake(path, key, **kwargs):
            self.asr_calls.append(key)
            return real(path, key, wav_bytes=b"RIFF", opener=self.raiser(error), **kwargs)
        return patch.object(vt.cloud_asr, "groq_transcribe", fake)

    @staticmethod
    def raiser(error):
        def opener(request, timeout=None):
            raise error
        return opener

    def critical(self):
        return [c for c in self.notify.call_args_list if c.kwargs.get("urgency") == "critical"]

    def test_rejected_groq_asr_key_notifies_critical_once_over_two_utterances(self):
        self.conf["mode"] = "raw"
        with self.groq_asr(http_error(401)):
            self.daemon.work()
            self.daemon.work()
        self.assertEqual(len(self.asr_calls), 2)
        calls = self.critical()
        self.assertEqual(len(calls), 1)
        self.assertIn(key_rejection.message("groq", "asr"), calls[0].args + tuple(calls[0].kwargs.values()))
        self.daemon.output.assert_called_with("我明天下午開會討論預算", warning=None)  # local fallback still delivers

    def test_unreachable_or_server_errors_do_not_notify_critical(self):
        self.conf["mode"] = "raw"
        for error in (TimeoutError("slow"), urllib.error.URLError("down"), http_error(500), http_error(429)):
            with self.subTest(repr(error)), self.groq_asr(error):
                self.daemon.work()
        self.assertEqual(self.critical(), [])

    def test_changing_the_key_file_re_arms_the_notice(self):
        self.conf["mode"] = "raw"
        with self.groq_asr(http_error(403)):
            self.daemon.work()
            self.groq_key.write_text("gsk_other\n")
            os.utime(self.groq_key, ns=(1, 1))  # a different mtime, however fast the test runs
            self.daemon.work()
        self.assertEqual(len(self.critical()), 2)

    def test_rejected_deepseek_polish_notifies_critical_once(self):
        self.conf.update(asr="local", polish="deepseek")
        with patch.object(vt.urllib.request, "urlopen", self.raiser(http_error(401))):
            self.daemon.work()
            self.daemon.work()
        calls = self.critical()
        self.assertEqual(len(calls), 1)
        self.assertIn(key_rejection.message("deepseek", "polish"),
                      calls[0].args + tuple(calls[0].kwargs.values()))

    def test_rejected_groq_polish_notifies_critical(self):
        self.conf.update(asr="local", polish="groq")
        real = vt.pipeline.cloud_polish.groq_polish

        def fake(text, key, **kwargs):
            return real(text, key, opener=self.raiser(http_error(401)), **kwargs)
        with patch.object(vt.pipeline.cloud_polish, "groq_polish", fake):
            self.daemon.work()
        calls = self.critical()
        self.assertEqual(len(calls), 1)
        self.assertIn(key_rejection.message("groq", "polish"),
                      calls[0].args + tuple(calls[0].kwargs.values()))

    def test_unreachable_deepseek_polish_does_not_notify_critical(self):
        self.conf.update(asr="local", polish="deepseek")
        with patch.object(vt.urllib.request, "urlopen", self.raiser(TimeoutError("slow"))):
            self.daemon.work()
        self.assertEqual(self.critical(), [])

    def test_log_line_has_vendor_and_stage_but_never_the_key(self):
        self.conf["mode"] = "raw"
        lines = []
        with patch.object(vt, "log", lambda *a: lines.append(" ".join(str(x) for x in a))), \
                self.groq_asr(http_error(401)):
            self.daemon.work()
        self.assertIn("key rejected: groq (asr)", lines)
        self.assertFalse([l for l in lines if "gsk_test" in l])

    def key_notices(self):
        return [c for c in self.notify.call_args_list if c.kwargs.get("sync_id") == "voicetyper-key"]

    def test_key_notice_is_sticky_critical_and_does_not_share_the_normal_sync_id(self):
        self.conf["mode"] = "raw"
        with self.groq_asr(http_error(401)):
            self.daemon.work()
        calls = self.key_notices()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].kwargs["timeout"], 0)
        self.assertEqual(calls[0].kwargs["urgency"], "critical")
        self.assertEqual(calls[0].kwargs["sync_id"], "voicetyper-key")

    def test_rejection_is_still_reported_when_the_local_fallback_then_crashes(self):
        self.conf["mode"] = "raw"
        self.daemon.transcribe_local = MagicMock(side_effect=RuntimeError("decoder crashed"))
        with self.groq_asr(http_error(401)):
            self.daemon.work()
            self.daemon.work()
        calls = self.key_notices()
        self.assertEqual(len(calls), 1)  # once per run, even through two crashes
        self.assertIn(key_rejection.message("groq", "asr"), calls[0].args + tuple(calls[0].kwargs.values()))

    def test_crash_without_rejection_has_no_key_notice(self):
        self.conf["mode"] = "raw"
        self.daemon.transcribe_local = MagicMock(side_effect=RuntimeError("decoder crashed"))
        with self.groq_asr(TimeoutError("slow")):
            self.daemon.work()
        self.assertEqual(self.key_notices(), [])


class AiCleanStatusTests(unittest.TestCase):
    """Linux has its own DeepSeek call (ai_clean); same 401/403-only rule."""
    TEXT = "今天天氣很好我們去公園走走吧"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        key = Path(tmp.name) / "deepseek.key"
        key.write_text("sk-test\n")
        for p in (patch.object(vt, "KEYFILE", str(key)),
                  patch.object(vt, "read_conf", lambda: {}),
                  patch.object(vt, "log", lambda *a: None)):
            p.start()
            self.addCleanup(p.stop)

    def call(self, error):
        def opener(request, timeout=None):
            raise error
        with patch.object(vt.urllib.request, "urlopen", opener):
            return vt.ai_clean(self.TEXT)

    def test_401_and_403_return_the_rejected_warning(self):
        for code in (401, 403):
            with self.subTest(code):
                text, warning = self.call(http_error(code))
                self.assertEqual(text, self.TEXT)
                self.assertEqual(warning, vt.DEEPSEEK_REJECTED_WARNING)

    def test_429_500_and_network_errors_are_not_rejections(self):
        for error in (http_error(429), http_error(500), urllib.error.URLError("down"), TimeoutError("slow")):
            with self.subTest(repr(error)):
                text, warning = self.call(error)
                self.assertEqual(text, self.TEXT)
                self.assertIsNotNone(warning)
                self.assertNotEqual(warning, vt.DEEPSEEK_REJECTED_WARNING)


class NotifySyncHintTests(unittest.TestCase):
    def test_critical_key_notice_uses_its_own_sync_hint_so_later_notices_do_not_replace_it(self):
        with patch.object(vt.subprocess, "Popen") as popen:
            vt.notify("t", "b", urgency="critical", sync_id="voicetyper-key")
            vt.notify("t", "b")
        first, second = (c.args[0] for c in popen.call_args_list)
        self.assertIn("string:x-canonical-private-synchronous:voicetyper-key", first)
        self.assertIn("string:x-canonical-private-synchronous:voicetyper", second)


if __name__ == "__main__":
    unittest.main()
