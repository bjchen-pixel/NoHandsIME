import importlib.util
import json
import os
import tempfile
import threading
import types
import unittest

import real_config_guard
import zh_ui  # noqa: F401  (fixes the UI language to Chinese for the wording pinned here)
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
        self.deepseek_keyfile = os.path.join(tmp.name, "deepseek.key")
        self.vocab_path = os.path.join(tmp.name, "vocabulary.txt")
        for p in (patch.object(vt, "CONF", self.conf_path), patch.object(vt, "GROQ_KEYFILE", self.keyfile),
                  patch.object(vt, "KEYFILE", self.deepseek_keyfile), patch.object(vt, "VOCAB_PATH", self.vocab_path)):
            p.start()
            self.addCleanup(p.stop)
        self.daemon = make_daemon()
        real_config_guard.start()
        self.addCleanup(self.assert_no_real_config_opened)

    def assert_no_real_config_opened(self):
        self.assertEqual(real_config_guard.stop(), [], "a test opened a file in the real ~/.config/voicetyper")

    def status(self):
        return json.loads(self.daemon.handle("status-json"))


class RealConfigGuardTests(SocketBase):
    def test_the_guard_notices_a_read_of_the_real_config_dir(self):
        probe = os.path.join(real_config_guard.REAL_DIR, "no-such-file.key")
        with self.assertRaises(OSError):
            open(probe).close()
        self.assertEqual(real_config_guard.stop(), [probe])
        real_config_guard.start()  # the cleanup stops it once more

    def test_a_status_report_reads_no_real_key_file(self):
        self.status()


class AiToggleNoticeTests(SocketBase):
    def test_ai_toggle_notification_names_no_vendor(self):
        notes = []
        with patch.object(vt, "notify", lambda title, msg, **k: notes.append(msg)):
            self.daemon.handle("ai")  # default on -> off
            self.daemon.handle("ai")  # -> on
        self.assertEqual(len(notes), 2)
        for msg in notes:
            self.assertNotIn("DeepSeek", msg)
            self.assertNotIn("Groq", msg)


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


class PolishCommandTests(SocketBase):
    def test_polish_command_sets_config_and_keeps_other_keys(self):
        vt.write_conf({"mode": "raw", "asr": "local"})
        self.assertEqual(self.daemon.handle("polish deepseek"), "ok")
        self.assertEqual(vt.read_conf(), {"mode": "raw", "asr": "local", "polish": "deepseek"})
        self.assertEqual(self.daemon.handle("polish groq"), "ok")
        self.assertEqual(vt.read_conf()["polish"], "groq")
        self.assertEqual(self.status()["polish"], "groq")

    def test_invalid_polish_value_is_an_error_and_changes_nothing(self):
        vt.write_conf({"polish": "deepseek"})
        for bad in ("polish local", "polish ", "polish DEEPSEEK"):
            self.assertEqual(self.daemon.handle(bad), "error")
        self.assertEqual(vt.read_conf(), {"polish": "deepseek"})

    def test_table_vendor_is_accepted_by_command_and_reported_in_status(self):
        fake = {"id": "fake", "label": "Fake", "asr": False, "polish": True, "needs_key": True,
                "key_file": "fake.key", "env_var": "FAKE_KEY", "keychain_service": "FAKE_KEY",
                "polish_api": "openai_chat", "base_url": "https://fake.test/v1",
                "polish_model": "fake-1", "polish_extra": {}, "asr_prompt": False}
        with patch.object(vt.providers, "PROVIDERS", vt.providers.PROVIDERS + [fake]):
            self.assertEqual(self.daemon.handle("polish fake"), "ok")
            self.assertEqual(vt.read_conf()["polish"], "fake")
            self.assertEqual(self.status()["polish"], "fake")
            vt.write_conf({"polish": "FAKE"})
            self.assertEqual(self.status()["polish"], "fake")  # read side is case-insensitive
            vt.write_conf({"polish": "fake"})
            for bad in ("polish local", "polish nonsense", "polish FAKE"):
                self.assertEqual(self.daemon.handle(bad), "error")
            self.assertEqual(vt.read_conf(), {"polish": "fake"})
        self.assertEqual(self.status()["polish"], "groq")  # vendor left the table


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


class StatusKeysTests(SocketBase):
    def setUp(self):
        super().setUp()
        self.ds_keyfile = os.path.join(os.path.dirname(self.keyfile), "deepseek.key")
        notes = []
        for p in (patch.object(vt, "KEYFILE", self.ds_keyfile),
                  patch.object(vt, "KEY_NOTICES", vt.key_rejection.KeyRejectionNotices()),
                  patch.object(vt, "KEY_NOTIFIED_MTIME", {}),
                  patch.object(vt, "log", lambda *a: None),
                  patch.object(vt, "notify", lambda *a, **k: notes.append(a)),
                  patch.dict(os.environ, {"GROQ_API_KEY": "gsk_env", "DEEPSEEK_API_KEY": "sk-env"})):
            p.start()
            self.addCleanup(p.stop)

    def test_keys_report_presence_per_vendor_from_the_key_files_only(self):
        self.assertEqual(self.status()["keys"], {
            "groq": {"present": False, "from_env": False},
            "deepseek": {"present": False, "from_env": False},
            "openai": {"present": False, "from_env": False},
            "gemini": {"present": False, "from_env": False},
            "openrouter": {"present": False, "from_env": False}})
        Path(self.ds_keyfile).write_text("sk-" + "d" * 30 + "\n")
        keys = self.status()["keys"]
        self.assertEqual(keys["deepseek"], {"present": True, "from_env": False})
        self.assertEqual(keys["groq"], {"present": False, "from_env": False})
        Path(self.keyfile).write_text(SECRET + "\n")
        Path(self.ds_keyfile).write_text("  \n")
        keys = self.status()["keys"]
        self.assertEqual(keys["groq"]["present"], True)
        self.assertEqual(keys["deepseek"]["present"], False)

    def test_status_never_contains_any_key_text(self):
        Path(self.keyfile).write_text(SECRET + "\n")
        Path(self.ds_keyfile).write_text("sk-secretsecretsecret\n")
        raw = self.daemon.handle("status-json")
        self.assertNotIn(SECRET[4:], raw)
        self.assertNotIn("secretsecret", raw)

    def test_rejected_lists_vendors_until_their_key_file_changes(self):
        Path(self.keyfile).write_text(SECRET + "\n")
        Path(self.ds_keyfile).write_text("sk-" + "d" * 30 + "\n")
        self.assertEqual(self.status()["rejected"], [])
        vt.notify_key_rejected("deepseek", "polish")
        self.assertEqual(self.status()["rejected"], ["deepseek"])
        vt.notify_key_rejected("groq", "asr")
        self.assertEqual(sorted(self.status()["rejected"]), ["deepseek", "groq"])
        Path(self.ds_keyfile).write_text("sk-" + "e" * 30 + "\n")
        os.utime(self.ds_keyfile, ns=(1, 1))  # a different mtime, however fast the test runs
        self.assertEqual(self.status()["rejected"], ["groq"])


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
        self.assertEqual(set(last), {"total", "asr_engine", "polish_engine", "result", "text"})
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


    def test_last_text_is_the_delivered_sentence_on_success(self):
        self.run_work(text="你好世界")
        self.assertEqual(self.status()["last"]["text"], "你好世界")

    def test_last_text_is_empty_when_asr_fails(self):
        def boom(path):
            raise RuntimeError("asr down")

        self.daemon.transcribe = boom
        with patch.object(vt, "notify"):
            self.daemon.work()
        last = self.status()["last"]
        self.assertEqual((last["result"], last["text"]), ("error", ""))

    def test_last_text_is_empty_when_nothing_was_heard(self):
        self.run_work(text="")
        self.assertEqual(self.status()["last"]["text"], "")

    def test_last_text_is_empty_when_no_speech_detected(self):
        def transcribe(path):
            self.daemon.last_no_speech = True
            return ""

        self.daemon.transcribe = transcribe
        self.daemon.work()
        last = self.status()["last"]
        self.assertEqual((last["result"], last["text"]), ("no_speech", ""))

    def test_last_text_is_empty_when_polish_raises_after_asr_heard_something(self):
        self.daemon.transcribe = lambda path: "原始辨識"

        def process(t, mode, norm, vocab=None, info=None):
            raise RuntimeError("polish down")

        with patch.object(vt, "process_text", process), patch.object(vt, "notify"):
            self.daemon.work()
        last = self.status()["last"]
        self.assertEqual((last["result"], last["text"]), ("error", ""))


    def run_real_delivery(self, ibus_result, text="我的密碼是 hunter2"):
        """work() with the real output(): only the ibus engine and the clipboard/window are stubbed."""
        self.daemon.transcribe = lambda path: text
        self.daemon.ibus = types.SimpleNamespace(deliver=lambda t: ibus_result)
        self.daemon.copy_clipboard = lambda t: True
        with patch.object(vt, "process_text", lambda t, m, n, vocab=None, info=None: (t, None)), \
                patch.object(vt.Daemon, "show_result_window", MagicMock()):
            self.daemon.work()

    def test_a_password_field_marks_last_secure_and_never_exposes_the_text(self):
        self.run_real_delivery("ibus_secure")
        raw = self.daemon.handle("status-json")
        last = json.loads(raw)["last"]
        self.assertIs(last["secure"], True)
        self.assertEqual(last["text"], "")
        self.assertNotIn("hunter2", raw)

    def test_a_normal_delivery_has_no_secure_flag_and_keeps_the_text(self):
        self.run_real_delivery("ibus_committed", text="你好世界")
        last = self.status()["last"]
        self.assertNotIn("secure", last)
        self.assertEqual(last["text"], "你好世界")

    def test_a_non_password_fallback_keeps_the_text_and_is_not_secure(self):
        self.daemon.classify_for_delivery = lambda: "readonly"
        self.run_real_delivery(None, text="唯讀欄位的句子")
        last = self.status()["last"]
        self.assertNotIn("secure", last)
        self.assertEqual(last["text"], "唯讀欄位的句子")

    def test_the_atspi_secure_kind_is_also_marked_secure(self):
        self.daemon.classify_for_delivery = lambda: "secure"
        self.run_real_delivery(None)
        last = self.status()["last"]
        self.assertIs(last["secure"], True)
        self.assertEqual(last["text"], "")


if __name__ == "__main__":
    unittest.main()
