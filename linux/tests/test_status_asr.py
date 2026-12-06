import importlib.util
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

spec = importlib.util.spec_from_file_location("voicetyper", Path(__file__).resolve().parents[1] / "voicetyper.py")
vt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vt)

SECRET = "gsk_" + "Sx7" * 17 + "Q"


class FakeCC:
    def convert(self, text):
        return text


def make_daemon():
    d = object.__new__(vt.Daemon)
    d.cc = FakeCC()
    d.model = MagicMock()
    d.last_decode = {}
    d.stop_seconds = 0.1
    d.early_focus = d.early_focus_thread = None
    d.state = "idle"
    d.lock = threading.Lock()
    return d


class SocketBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.conf_path = os.path.join(tmp.name, "voicetyper.conf")
        self.keyfile = os.path.join(tmp.name, "groq.key")
        for p in (patch.object(vt, "CONF", self.conf_path), patch.object(vt, "GROQ_KEYFILE", self.keyfile)):
            p.start()
            self.addCleanup(p.stop)
        self.daemon = make_daemon()

    def status(self):
        return json.loads(self.daemon.handle("status-json"))


class AsrCommandTests(SocketBase):
    def test_asr_command_sets_config_and_keeps_other_keys(self):
        vt.write_conf({"mode": "raw", "polish": "deepseek"})
        self.assertEqual(self.daemon.handle("asr local"), "ok")
        self.assertEqual(vt.read_conf(), {"mode": "raw", "polish": "deepseek", "asr": "local"})
        self.assertEqual(self.daemon.handle("asr groq"), "ok")
        self.assertEqual(vt.read_conf()["asr"], "groq")
        self.assertEqual(vt.read_conf()["mode"], "raw")

    def test_invalid_asr_value_is_an_error_and_changes_nothing(self):
        vt.write_conf({"asr": "local"})
        for bad in ("asr cloud", "asr ", "asr GROQ"):
            self.assertEqual(self.daemon.handle(bad), "error")
        self.assertEqual(vt.read_conf(), {"asr": "local"})


class StatusJsonTests(SocketBase):
    def test_engine_text_describes_reality(self):
        Path(self.keyfile).write_text(SECRET + "\n")
        self.assertEqual(self.status()["engine"], "Groq whisper-large-v3（雲端）")
        vt.write_conf({"asr": "local"})
        self.assertEqual(self.status()["engine"], "small · CPU int8（本機）")
        vt.write_conf({"asr": "groq"})
        os.remove(self.keyfile)
        self.assertEqual(self.status()["engine"], "small · CPU int8（本機）")

    def test_asr_and_polish_default_to_groq_and_follow_config(self):
        st = self.status()
        self.assertEqual((st["asr"], st["polish"]), ("groq", "groq"))
        vt.write_conf({"asr": "local", "polish": "deepseek"})
        st = self.status()
        self.assertEqual((st["asr"], st["polish"]), ("local", "deepseek"))
        vt.write_conf({"asr": "bogus", "polish": "bogus"})
        st = self.status()
        self.assertEqual((st["asr"], st["polish"]), ("groq", "groq"))

    def test_groq_key_is_a_bool_and_never_the_key(self):
        self.assertIs(self.status()["groq_key"], False)
        Path(self.keyfile).write_text("  \n")
        self.assertIs(self.status()["groq_key"], False)
        Path(self.keyfile).write_text(SECRET + "\n")
        self.assertIs(self.status()["groq_key"], True)
        self.assertNotIn(SECRET[4:], self.daemon.handle("status-json"))

    def test_existing_keys_remain(self):
        st = self.status()
        for k in ("state", "mode", "deepseek", "engine"):
            self.assertIn(k, st)


class LastUtteranceTests(SocketBase):
    def setUp(self):
        super().setUp()

        class FakeArchive:
            def __init__(self, *a, **k):
                pass

            def save(self, wav, meta):
                pass

        self.logs = []
        for p in (patch.object(vt, "log", lambda *a: self.logs.append(" ".join(str(x) for x in a))),
                  patch.object(vt, "RecordingArchive", FakeArchive),
                  patch.object(vt, "get_mode", lambda: "ai"),
                  patch.object(vt, "notify", lambda *a, **k: None)):
            p.start()
            self.addCleanup(p.stop)
        self.daemon.stop_seconds = 0.54

    def run_work(self, text="你好世界", output="done", polish_engine="groq:qwen/qwen3.8-27b", asr_engine="groq:whisper-large-v3"):
        def transcribe(path):
            self.daemon.last_asr_engine = asr_engine
            return text

        def process(t, mode, norm, vocab=None, info=None):
            info["polish_engine"] = polish_engine
            return t, None

        self.daemon.transcribe = transcribe
        self.daemon.output = lambda t, warning=None: output
        with patch.object(vt, "process_text", process):
            self.daemon.work()

    def test_last_is_null_before_any_utterance(self):
        self.assertIsNone(self.status()["last"])

    def test_last_reports_total_engines_and_result_after_work(self):
        self.run_work()
        last = self.status()["last"]
        self.assertEqual(set(last), {"total", "asr_engine", "polish_engine", "result"})
        self.assertEqual(last["asr_engine"], "groq:whisper-large-v3")
        self.assertEqual(last["polish_engine"], "groq:qwen/qwen3.8-27b")
        self.assertEqual(last["result"], "done")
        self.assertIsInstance(last["total"], float)
        self.assertEqual(last["total"], round(last["total"], 1))
        timing = [m for m in self.logs if m.startswith("timing ")][0]
        self.assertIn("total=%.1fs" % last["total"], timing)

    def test_last_reflects_the_most_recent_utterance_including_empty(self):
        self.run_work()
        self.run_work(text="", asr_engine="local")
        last = self.status()["last"]
        self.assertEqual((last["result"], last["asr_engine"], last["polish_engine"]), ("empty", "local", "none"))

    def test_fallback_asr_engine_is_marked_like_the_log_line(self):
        def transcribe(path):
            self.daemon.last_asr_engine = "local"
            self.daemon.last_asr_fallback = True
            return "x"

        self.daemon.transcribe = transcribe
        self.daemon.output = lambda t, warning=None: "done"
        with patch.object(vt, "process_text", lambda t, m, n, vocab=None, info=None: (t, None)):
            self.daemon.work()
        self.assertEqual(self.status()["last"]["asr_engine"], "local(fallback)")


if __name__ == "__main__":
    unittest.main()
