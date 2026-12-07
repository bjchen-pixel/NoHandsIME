import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

spec = importlib.util.spec_from_file_location("voicetyper", Path(__file__).resolve().parents[1] / "voicetyper.py")
vt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vt)

GROQ_WARNING = "Groq 潤飾未回應，已改用規則整理。"
NO_KEY_WARNING = "找不到 Groq 金鑰，已改用規則整理。"


class PolishProviderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.keyfile = os.path.join(tmp.name, "groq.key")
        Path(self.keyfile).write_text("gsk_test\n")
        self.conf = {}
        self.groq = MagicMock(return_value="潤飾結果")
        self.ai_clean = MagicMock(return_value=("deepseek 結果", None))
        for p in (patch.object(vt, "GROQ_KEYFILE", self.keyfile),
                  patch.object(vt, "read_conf", lambda: self.conf),
                  patch.object(vt.cloud_polish, "groq_polish", self.groq),
                  patch.object(vt, "ai_clean", self.ai_clean)):
            p.start()
            self.addCleanup(p.stop)

    def test_groq_is_the_default_provider(self):
        result = vt.process_text("嗯，今天要開會", "ai", str.strip)
        self.assertEqual(result, ("潤飾結果", None))
        self.groq.assert_called_once()
        self.assertEqual(self.groq.call_args.args[:2], ("嗯，今天要開會", "gsk_test"))
        self.ai_clean.assert_not_called()

    def test_groq_failure_falls_back_to_rules_with_warning(self):
        self.groq.return_value = None
        self.assertEqual(vt.process_text("嗯，今天要開會", "ai", str.strip), ("今天要開會", GROQ_WARNING))
        self.ai_clean.assert_not_called()

    def test_missing_key_falls_back_to_rules_without_calling_groq(self):
        os.remove(self.keyfile)
        self.assertEqual(vt.process_text("嗯，今天要開會", "ai", str.strip), ("今天要開會", NO_KEY_WARNING))
        self.groq.assert_not_called()
        self.ai_clean.assert_not_called()

    def test_polish_deepseek_uses_ai_clean_only(self):
        self.conf["polish"] = "deepseek"
        self.assertEqual(vt.process_text("嗯，今天要開會", "ai", str.strip), ("deepseek 結果", None))
        self.ai_clean.assert_called_once_with("嗯，今天要開會")
        self.groq.assert_not_called()

    def test_deepseek_failure_still_falls_back_to_rules(self):
        self.conf["polish"] = "deepseek"
        self.ai_clean.return_value = ("嗯，今天要開會", "逾時")
        self.assertEqual(vt.process_text("嗯，今天要開會", "ai", str.strip), ("今天要開會", "逾時"))

    def test_ai_switch_off_disables_both_providers(self):
        for switch in ({"deepseek": "off"}, {"ai_cleanup": "off"}):
            for provider in ("groq", "deepseek"):
                with self.subTest(switch=switch, provider=provider):
                    self.conf.clear()
                    self.conf.update(switch, polish=provider)
                    result = vt.process_text("嗯，今天要開會", "ai", str.strip)
                    self.assertEqual(result[0], "今天要開會")
                    self.groq.assert_not_called()
                    self.ai_clean.assert_not_called()

    def test_disabled_warning_is_vendor_neutral(self):
        self.conf.update(deepseek="off", polish="groq")
        self.assertEqual(vt.process_text("嗯，今天要開會", "ai", str.strip),
                         ("今天要開會", "AI 潤飾已在設定中關閉，只做規則整理。"))

    def test_short_text_skips_polishing(self):
        self.assertEqual(vt.process_text("好", "ai", str.strip), ("好", None))
        self.groq.assert_not_called()

    def test_vocabulary_is_passed_to_groq(self):
        vocab = object()
        vt.process_text("嗯，今天要開會", "ai", str.strip, vocab=vocab)
        self.assertIs(self.groq.call_args.kwargs["vocab"], vocab)

    def engine(self, text="嗯，今天要開會", mode="ai"):
        info = {}
        vt.process_text(text, mode, str.strip, info=info)
        return info.get("polish_engine")

    def test_engine_reported_for_every_outcome(self):
        self.assertEqual(self.engine(), "groq:qwen/qwen3.8-27b")
        self.assertEqual(self.engine(mode="raw"), "none")
        self.assertEqual(self.engine(mode="clean"), "none")
        self.assertEqual(self.engine(text="好"), "none")
        self.groq.return_value = None
        self.assertEqual(self.engine(), "rules")
        self.groq.return_value = "潤飾結果"
        self.conf["deepseek"] = "off"
        self.assertEqual(self.engine(), "rules")
        del self.conf["deepseek"]
        os.remove(self.keyfile)
        self.assertEqual(self.engine(), "rules")
        self.conf["polish"] = "deepseek"
        self.assertEqual(self.engine(), "deepseek")
        self.ai_clean.return_value = ("嗯，今天要開會", "逾時")
        self.assertEqual(self.engine(), "rules")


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
    d.state = "busy"
    return d


class WorkWiringTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.vocab_path = os.path.join(tmp.name, "vocabulary.txt")
        Path(self.vocab_path).write_text("# 常用詞\nGroq\n")
        self.logs, self.saved, self.process_calls = [], [], []
        saved = self.saved

        class FakeArchive:
            def __init__(self, *a, **k):
                pass

            def save(self, wav, meta):
                saved.append(meta)

        self.daemon = make_daemon()
        self.daemon.transcribe_engine = lambda path, prompt: "你好世界"
        self.daemon.output = lambda text, warning=None: "done"
        for p in (patch.object(vt, "VOCAB_PATH", self.vocab_path),
                  patch.object(vt, "log", lambda *a: self.logs.append(" ".join(str(x) for x in a))),
                  patch.object(vt, "get_mode", lambda: "ai"),
                  patch.object(vt, "RecordingArchive", FakeArchive),
                  patch.object(vt, "read_conf", lambda: {}),
                  # Never read the user's real last recording (/run/user/.../voicetyper-rec.wav):
                  # with the speech gate, a silent last take made these tests fail on the dev machine.
                  patch.object(vt, "WAV", os.path.join(tmp.name, "absent.wav"))):
            p.start()
            self.addCleanup(p.stop)

    def test_transcribe_keeps_the_loaded_vocabulary_for_polishing(self):
        self.daemon.transcribe("clip.wav")
        self.assertEqual(self.daemon.last_vocab.words, ["Groq"])

    def test_transcribe_without_vocabulary_file_uses_builtin_words_as_last_vocab(self):
        self.daemon.last_vocab = "stale"
        os.remove(self.vocab_path)
        self.daemon.transcribe("clip.wav")
        self.assertEqual(self.daemon.last_vocab.words, list(vt.cloud_asr.DEFAULT_VOCABULARY))
        self.assertEqual(self.daemon.last_vocab.corrections, [])

    def run_work(self, process_text):
        with patch.object(vt, "process_text", process_text):
            self.daemon.work()

    def test_work_passes_the_utterance_vocabulary_to_process_text(self):
        seen = {}

        def fake(text, mode, norm, vocab=None, info=None):
            seen["vocab"] = vocab
            return text, None

        self.run_work(fake)
        self.assertEqual(seen["vocab"].words, ["Groq"])

    def test_timing_line_and_archive_meta_carry_polish_engine(self):
        def fake(text, mode, norm, vocab=None, info=None):
            info["polish_engine"] = "groq:qwen/qwen3.8-27b"
            return text, None

        self.run_work(fake)
        timing = [m for m in self.logs if m.startswith("timing ")]
        self.assertEqual(len(timing), 1)
        self.assertTrue(timing[0].endswith(" polish_engine=groq:qwen/qwen3.8-27b"), timing[0])
        self.assertEqual(self.saved[0]["polish_engine"], "groq:qwen/qwen3.8-27b")

    def test_polish_engine_is_none_when_nothing_was_polished(self):
        self.daemon.transcribe_engine = lambda path, prompt: ""
        self.run_work(lambda *a, **k: self.fail("not reached"))
        timing = [m for m in self.logs if m.startswith("timing ")][0]
        self.assertTrue(timing.endswith(" polish_engine=none"), timing)
        self.assertEqual(self.saved[0]["polish_engine"], "none")


class DeepseekKeyPickupTests(unittest.TestCase):
    def test_a_newly_saved_deepseek_key_is_used_on_the_next_sentence(self):
        import io
        import json
        import cloud_asr
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        keyfile = os.path.join(tmp.name, "deepseek.key")
        seen = []

        class Reply(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def urlopen(request, timeout=None):
            seen.append(request.get_header("Authorization"))
            return Reply(json.dumps({"choices": [{"message": {"content": "今天要開會"}}]}).encode())

        with patch.object(vt, "KEYFILE", keyfile), patch.object(vt, "read_conf", lambda: {}), \
                patch.object(vt.urllib.request, "urlopen", urlopen):
            self.assertIn("找不到 DeepSeek 金鑰", vt.ai_clean("嗯，今天要開會")[1])
            cloud_asr.save_key(keyfile, "sk-first")
            vt.ai_clean("嗯，今天要開會")
            cloud_asr.save_key(keyfile, "sk-second")
            vt.ai_clean("嗯，今天要開會")
        self.assertEqual(seen, ["Bearer sk-first", "Bearer sk-second"])


if __name__ == "__main__":
    unittest.main()
