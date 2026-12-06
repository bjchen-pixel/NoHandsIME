import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

spec = importlib.util.spec_from_file_location("voicetyper", Path(__file__).resolve().parents[1] / "voicetyper.py")
vt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vt)


class FakeCC:
    def convert(self, text):
        return text.replace("软", "軟")  # stand-in for OpenCC s2tw


def make_daemon():
    d = object.__new__(vt.Daemon)  # no model loading
    d.cc = FakeCC()
    d.model = MagicMock()
    d.last_decode = {}
    return d


class GroqTranscribeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.keyfile = os.path.join(self.tmp.name, "groq.key")
        Path(self.keyfile).write_text("gsk_test\n")
        self.conf = {}
        self.vocab_path = os.path.join(self.tmp.name, "vocabulary.txt")  # absent by default
        for p in (patch.object(vt, "GROQ_KEYFILE", self.keyfile),
                  patch.object(vt, "VOCAB_PATH", self.vocab_path, create=True),
                  patch.object(vt, "read_conf", lambda: self.conf)):
            p.start()
            self.addCleanup(p.stop)
        self.daemon = make_daemon()
        self.daemon.transcribe_local = MagicMock(return_value="本機結果")

    def test_groq_success_returns_normalized_text_without_calling_local(self):
        result = {"text": "软體", "segments": [
            {"text": "软體", "avg_logprob": -0.2, "compression_ratio": 1.0, "no_speech_prob": 0.01}]}
        with patch.object(vt.cloud_asr, "groq_transcribe", return_value=result) as groq:
            text = self.daemon.transcribe("clip.wav")
        self.assertEqual(text, "軟體")
        groq.assert_called_once()
        self.daemon.transcribe_local.assert_not_called()

    def test_groq_success_records_engine_and_decode_stats(self):
        result = {"text": "a", "segments": [{"text": "a"}, {"text": "b"}]}
        with patch.object(vt.cloud_asr, "groq_transcribe", return_value=result):
            self.daemon.transcribe("clip.wav")
        self.assertEqual(self.daemon.last_asr_engine, "groq:whisper-large-v3")
        self.assertFalse(self.daemon.last_asr_fallback)
        self.assertEqual(self.daemon.last_decode, {
            "audio": 0.0, "speech": 0.0, "segments": 2, "retried": "-", "max_temp": 0.0})

    def test_groq_failure_falls_back_to_local(self):
        with patch.object(vt.cloud_asr, "groq_transcribe", return_value=None):
            text = self.daemon.transcribe("clip.wav")
        self.assertEqual(text, "本機結果")
        self.daemon.transcribe_local.assert_called_once_with("clip.wav")
        self.assertEqual(self.daemon.last_asr_engine, "local")
        self.assertTrue(self.daemon.last_asr_fallback)

    def test_low_confidence_garbage_is_empty_and_does_not_fall_back(self):
        result = {"text": "字幕由XX提供", "segments": [
            {"text": "字幕由XX提供", "avg_logprob": -3.48, "compression_ratio": 1.0, "no_speech_prob": 0.1}]}
        with patch.object(vt.cloud_asr, "groq_transcribe", return_value=result):
            text = self.daemon.transcribe("clip.wav")
        self.assertEqual(text, "")
        self.daemon.transcribe_local.assert_not_called()
        self.assertEqual(self.daemon.last_asr_engine, "groq:whisper-large-v3")

    def test_prompt_echo_on_silence_is_dropped(self):
        echo = "ChatGPT、Claude、Claude Code、Codex"
        result = {"text": echo, "segments": [
            {"text": echo, "avg_logprob": -0.3, "compression_ratio": 1.0, "no_speech_prob": 0.1}]}
        with patch.object(vt.cloud_asr, "groq_transcribe", return_value=result):
            self.assertEqual(self.daemon.transcribe("clip.wav"), "")
        self.daemon.transcribe_local.assert_not_called()

    def test_groq_called_with_vocabulary_prompt_key_and_log(self):
        with patch.object(vt.cloud_asr, "groq_transcribe", return_value={"text": ""}) as groq:
            self.daemon.transcribe("clip.wav")
        args, kwargs = groq.call_args
        self.assertEqual(args, ("clip.wav", "gsk_test"))
        self.assertEqual(kwargs["prompt"], vt.cloud_asr.build_prompt(vt.cloud_asr.DEFAULT_VOCABULARY))
        self.assertIs(kwargs["log"], vt.log)

    def test_asr_local_config_skips_groq(self):
        self.conf["asr"] = "local"
        with patch.object(vt.cloud_asr, "groq_transcribe") as groq:
            text = self.daemon.transcribe("clip.wav")
        groq.assert_not_called()
        self.assertEqual(text, "本機結果")
        self.assertEqual(self.daemon.last_asr_engine, "local")
        self.assertFalse(self.daemon.last_asr_fallback)

    def test_missing_key_skips_groq(self):
        os.remove(self.keyfile)
        with patch.object(vt.cloud_asr, "groq_transcribe") as groq:
            text = self.daemon.transcribe("clip.wav")
        groq.assert_not_called()
        self.assertEqual(text, "本機結果")
        self.assertEqual(self.daemon.last_asr_engine, "local")

    def test_asr_groq_config_and_unknown_value_use_groq(self):
        for value in ("groq", "GROQ", "bogus"):
            self.conf["asr"] = value
            with patch.object(vt.cloud_asr, "groq_transcribe", return_value={"text": ""}) as groq:
                self.daemon.transcribe("clip.wav")
            groq.assert_called_once()

    def test_fallback_flag_survives_real_local_transcribe(self):
        from types import SimpleNamespace as NS
        seg = NS(text="本機", avg_logprob=-0.2, compression_ratio=1.0, no_speech_prob=0.01, temperature=0.0)
        info = NS(duration=5.0, duration_after_vad=4.0)
        self.daemon = make_daemon()  # real transcribe_local against a fake model
        self.daemon.model.transcribe.return_value = ([seg], info)
        with patch.object(vt.cloud_asr, "groq_transcribe", return_value=None):
            text = self.daemon.transcribe("clip.txt")
        self.assertEqual(text, "本機")
        self.assertEqual(self.daemon.last_asr_engine, "local")
        self.assertTrue(self.daemon.last_asr_fallback)
        self.assertEqual(self.daemon.last_decode["audio"], 5.0)


class VocabularyWiringTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        keyfile = os.path.join(self.tmp.name, "groq.key")
        Path(keyfile).write_text("gsk_test\n")
        self.vocab_path = os.path.join(self.tmp.name, "vocabulary.txt")
        self.conf = {}
        self.logs = []
        for p in (patch.object(vt, "GROQ_KEYFILE", keyfile),
                  patch.object(vt, "VOCAB_PATH", self.vocab_path),
                  patch.object(vt, "read_conf", lambda: self.conf),
                  patch.object(vt, "log", lambda *a: self.logs.append(" ".join(str(x) for x in a)))):
            p.start()
            self.addCleanup(p.stop)
        self.daemon = make_daemon()
        self.daemon.transcribe_local = MagicMock(return_value="本機結果")

    def write_vocab(self, text):
        Path(self.vocab_path).write_text(text, encoding="utf-8")

    def sent_prompt(self, result=None):
        with patch.object(vt.cloud_asr, "groq_transcribe", return_value=result or {"text": ""}) as groq:
            self.daemon.transcribe("clip.wav")
        return groq.call_args.kwargs["prompt"]

    def test_vocabulary_file_drives_the_groq_prompt(self):
        self.write_vocab("# 常用詞\nChatGPT\n程式\n# 易混淆詞組\nGroq（甲） / Grok（乙）\n")
        self.assertEqual(self.sent_prompt(), "常用詞：ChatGPT、程式。")

    def test_vocabulary_edits_take_effect_on_next_call_without_restart(self):
        self.write_vocab("# 常用詞\nChatGPT\n")
        self.assertEqual(self.sent_prompt(), "常用詞：ChatGPT。")
        self.write_vocab("# 常用詞\nDeepSeek\n")
        self.assertEqual(self.sent_prompt(), "常用詞：DeepSeek。")

    def test_missing_vocabulary_keeps_builtin_prompt(self):
        self.assertEqual(self.sent_prompt(),
                         vt.cloud_asr.build_prompt(vt.cloud_asr.DEFAULT_VOCABULARY))

    def test_prompt_echo_check_uses_the_vocabulary_prompt_that_was_sent(self):
        self.write_vocab("# 常用詞\nZebra\nYak\n")
        echo = "Zebra、Yak"
        result = {"text": echo, "segments": [
            {"text": echo, "avg_logprob": -0.3, "compression_ratio": 1.0, "no_speech_prob": 0.1}]}
        with patch.object(vt.cloud_asr, "groq_transcribe", return_value=result):
            self.assertEqual(self.daemon.transcribe("clip.wav"), "")

    def test_fixed_corrections_applied_to_groq_text_and_recorded(self):
        self.write_vocab("# 固定改正\nCyberGPD => ChatGPT（3 次）\n")
        result = {"text": "CyberGPD 好用", "segments": [
            {"text": "CyberGPD 好用", "avg_logprob": -0.2, "compression_ratio": 1.0, "no_speech_prob": 0.01}]}
        with patch.object(vt.cloud_asr, "groq_transcribe", return_value=result):
            text = self.daemon.transcribe("clip.wav")
        self.assertEqual(text, "ChatGPT 好用")
        self.assertEqual(self.daemon.last_corrections, [("CyberGPD", "ChatGPT")])

    def test_fixed_corrections_applied_to_local_fallback_text(self):
        self.write_vocab("# 固定改正\nCyberGPD => ChatGPT\n")
        self.daemon.transcribe_local = MagicMock(return_value="本機 CyberGPD")
        with patch.object(vt.cloud_asr, "groq_transcribe", return_value=None):
            text = self.daemon.transcribe("clip.wav")
        self.assertEqual(text, "本機 ChatGPT")
        self.assertEqual(self.daemon.last_corrections, [("CyberGPD", "ChatGPT")])

    def test_fixed_corrections_applied_when_asr_is_local(self):
        self.write_vocab("# 固定改正\nCyberGPD => ChatGPT\n")
        self.conf["asr"] = "local"
        self.daemon.transcribe_local = MagicMock(return_value="CyberGPD")
        self.assertEqual(self.daemon.transcribe("clip.wav"), "ChatGPT")

    def test_no_vocabulary_means_no_corrections(self):
        self.daemon.transcribe_local = MagicMock(return_value="CyberGPD")
        self.conf["asr"] = "local"
        self.assertEqual(self.daemon.transcribe("clip.wav"), "CyberGPD")
        self.assertEqual(self.daemon.last_corrections, [])

    def test_logs_one_vocabulary_summary_line_per_transcription(self):
        self.write_vocab("# 常用詞\nChatGPT\n程式\n# 易混淆詞組\nGroq / Grok\n# 固定改正\nCyberGPD => ChatGPT\n")
        self.sent_prompt()
        lines = [m for m in self.logs if m.startswith("vocabulary")]
        prompt = "常用詞：ChatGPT、程式。"
        self.assertEqual(lines, ["vocabulary words=2 groups=1 corrections=1 prompt_terms=2 est_tokens=%d"
                                 % vt.vocabulary.estimate_tokens(prompt)])

    def test_logs_when_vocabulary_is_missing(self):
        self.sent_prompt()
        self.assertEqual([m for m in self.logs if m.startswith("vocabulary")],
                         ["vocabulary missing, using built-in list"])


class EngineReportingTests(unittest.TestCase):
    def setUp(self):
        self.daemon = make_daemon()
        self.daemon.stop_seconds = 0.1
        self.daemon.early_focus = self.daemon.early_focus_thread = None
        self.daemon.state = "busy"

    def run_work(self, engine, decode, fallback=False, corrections=None):
        logs, saved = [], []

        def fake_transcribe(path):
            self.daemon.last_asr_engine = engine
            self.daemon.last_asr_fallback = fallback
            self.daemon.last_decode = decode
            if corrections is not None:
                self.daemon.last_corrections = corrections
            return "你好"

        class FakeArchive:
            def __init__(self, *a, **k):
                pass

            def save(self, wav, meta):
                saved.append(meta)

        self.daemon.transcribe = fake_transcribe
        self.daemon.output = lambda text, warning=None: "done"
        with patch.object(vt, "log", lambda *a: logs.append(" ".join(str(x) for x in a))), \
                patch.object(vt, "get_mode", lambda: "raw"), \
                patch.object(vt, "process_text", lambda text, mode, norm, **kw: (text, None)), \
                patch.object(vt, "RecordingArchive", FakeArchive), \
                patch.object(vt, "read_conf", lambda: {}):
            self.daemon.work()
        return logs, saved

    def test_timing_line_and_archive_report_groq_engine(self):
        decode = {"audio": 0.0, "speech": 0.0, "segments": 2, "retried": "-", "max_temp": 0.0}
        logs, saved = self.run_work("groq:whisper-large-v3", decode)
        timing = [m for m in logs if m.startswith("timing ")]
        self.assertEqual(len(timing), 1)
        self.assertIn(" asr_engine=groq:whisper-large-v3 polish_engine=", timing[0])
        self.assertEqual(saved[0]["asr_engine"], "groq:whisper-large-v3")

    def test_timing_line_and_archive_report_local_engine(self):
        decode = {"audio": 5.0, "speech": 4.0, "segments": 1, "retried": 0, "max_temp": 0.0}
        logs, saved = self.run_work("local", decode)
        timing = [m for m in logs if m.startswith("timing ")][0]
        self.assertIn(" asr_engine=local polish_engine=", timing)
        self.assertEqual(saved[0]["asr_engine"], "local")

    def test_timing_line_marks_local_fallback(self):
        decode = {"audio": 5.0, "speech": 4.0, "segments": 1, "retried": 0, "max_temp": 0.0}
        logs, saved = self.run_work("local", decode, fallback=True)
        timing = [m for m in logs if m.startswith("timing ")][0]
        self.assertIn(" asr_engine=local(fallback) polish_engine=", timing)
        self.assertEqual(saved[0]["asr_engine"], "local")
        self.assertTrue(saved[0]["asr_fallback"])

    def test_archive_meta_lists_corrections_applied(self):
        decode = {"audio": 0.0, "speech": 0.0, "segments": 1, "retried": "-", "max_temp": 0.0}
        _, saved = self.run_work("local", decode, corrections=[("CyberGPD", "ChatGPT")])
        self.assertEqual(saved[0]["corrections_applied"], [["CyberGPD", "ChatGPT"]])

    def test_corrections_from_previous_utterance_do_not_leak(self):
        decode = {"audio": 0.0, "speech": 0.0, "segments": 1, "retried": "-", "max_temp": 0.0}
        self.daemon.last_corrections = [("舊", "新")]
        _, saved = self.run_work("local", decode)
        self.assertEqual(saved[0]["corrections_applied"], [])


if __name__ == "__main__":
    unittest.main()
