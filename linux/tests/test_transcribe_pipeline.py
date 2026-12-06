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


class SimplifiedEchoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        keyfile = os.path.join(self.tmp.name, "groq.key")
        Path(keyfile).write_text("gsk_test\n")
        vocab = os.path.join(self.tmp.name, "vocabulary.txt")
        Path(vocab).write_text("## 常用詞\n軟體\n")
        for p in (patch.object(vt, "GROQ_KEYFILE", keyfile),
                  patch.object(vt, "VOCAB_PATH", vocab, create=True),
                  patch.object(vt, "read_conf", lambda: {})):
            p.start()
            self.addCleanup(p.stop)
        self.daemon = make_daemon()

    def test_simplified_echo_of_traditional_prompt_is_dropped(self):
        # FakeCC turns 软 into 軟; the prompt holds the traditional word.
        result = {"text": "软體", "segments": [
            {"text": "软體", "avg_logprob": -0.3, "compression_ratio": 1.0, "no_speech_prob": 0.1}]}
        with patch.object(vt.cloud_asr, "groq_transcribe", return_value=result):
            self.assertEqual(self.daemon.transcribe("clip.wav"), "")


class LocalPathEquivalenceTests(unittest.TestCase):
    """Local text must equal the old formula normalize(filter_asr_result(segments))."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for p in (patch.object(vt, "GROQ_KEYFILE", os.path.join(self.tmp.name, "none.key")),
                  patch.object(vt, "VOCAB_PATH", os.path.join(self.tmp.name, "v.txt"), create=True),
                  patch.object(vt, "read_conf", lambda: {"asr": "local"})):
            p.start()
            self.addCleanup(p.stop)
        self.daemon = make_daemon()
        self.daemon.cc.convert = lambda t: t.replace("对", "對")

    def decode(self, text):
        from types import SimpleNamespace as NS
        seg = NS(text=text, avg_logprob=-0.2, compression_ratio=1.0,
                 no_speech_prob=0.01, temperature=0.0)
        self.daemon.model.transcribe.return_value = ([seg], NS(duration=3.0, duration_after_vad=2.0))
        expected = self.daemon.normalize(vt.filter_asr_result({"segments": [
            {"text": text, "avg_logprob": -0.2, "compression_ratio": 1.0, "no_speech_prob": 0.01}]}))
        return self.daemon.transcribe("clip.txt"), expected

    def test_consecutive_ascii_punctuation_is_normalized_only_once(self):
        got, expected = self.decode("然後...我想")
        self.assertEqual(got, expected)

    def test_mixed_script_repetition_is_filtered_only_once(self):
        got, expected = self.decode("對對對對对")
        self.assertEqual(got, expected)


class LocalVocabularyWordTests(unittest.TestCase):
    def test_local_result_equal_to_a_vocabulary_word_is_kept(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        vocab = os.path.join(tmp.name, "vocabulary.txt")
        Path(vocab).write_text("## 常用詞\n程式\nGroq\n")
        daemon = make_daemon()
        daemon.transcribe_local = MagicMock(return_value={"text": "程式"})
        with patch.object(vt, "GROQ_KEYFILE", os.path.join(tmp.name, "none.key")), \
                patch.object(vt, "VOCAB_PATH", vocab, create=True), \
                patch.object(vt, "read_conf", lambda: {"asr": "local"}):
            self.assertEqual(daemon.transcribe("clip.wav"), "程式")


class LocalCrashAfterGroqFailureTests(unittest.TestCase):
    def test_engine_and_fallback_are_recorded_even_if_local_decode_raises(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        keyfile = os.path.join(tmp.name, "groq.key")
        Path(keyfile).write_text("gsk_test\n")
        daemon = make_daemon()
        daemon.model.transcribe.side_effect = RuntimeError("decode failed")
        with patch.object(vt, "GROQ_KEYFILE", keyfile), \
                patch.object(vt, "VOCAB_PATH", os.path.join(tmp.name, "v.txt"), create=True), \
                patch.object(vt, "read_conf", lambda: {}), \
                patch.object(vt.cloud_asr, "groq_transcribe", return_value=None):
            with self.assertRaises(RuntimeError):
                daemon.transcribe("clip.txt")
        self.assertEqual(daemon.last_asr_engine, "local")
        self.assertTrue(daemon.last_asr_fallback)


if __name__ == "__main__":
    unittest.main()
