import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("voicetyper", Path(__file__).resolve().parents[1] / "voicetyper.py")
vt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vt)


class DaemonNormalizeTests(unittest.TestCase):
    """Linux converts exactly like Mac/Windows: shared text_processing.to_traditional + fix_punct."""

    def setUp(self):
        self.daemon = object.__new__(vt.Daemon)  # no model, no self.cc

    def test_same_conversions_as_the_shared_module(self):
        for simplified, expected in (("权限", "權限"), ("全局", "全局"), ("软件和网络", "軟體和網路"),
                                     ("设置", "設定"), ("台湾", "台灣")):
            self.assertEqual(self.daemon.normalize(simplified), expected)

    def test_punctuation_is_still_fixed_and_empty_text_passes_through(self):
        self.assertEqual(self.daemon.normalize("好,的"), "好，的")
        self.assertEqual(self.daemon.normalize(""), "")

    def test_keep_words_from_vocabulary_file_apply_on_next_utterance_in_asr_and_polish(self):
        import os
        import tempfile
        from unittest.mock import MagicMock, patch

        with tempfile.TemporaryDirectory() as tmp:
            vpath = os.path.join(tmp, "vocabulary.txt")
            kpath = os.path.join(tmp, "groq.key")
            Path(kpath).write_text("gsk_test\n", encoding="utf-8")
            self.daemon.model = MagicMock()
            self.daemon.last_decode = {}
            asr_payload = {"text": "游錫堃與软件", "segments": [
                {"text": "游錫堃與软件", "avg_logprob": -0.2, "compression_ratio": 1.0, "no_speech_prob": 0.01}
            ]}
            with patch.object(vt, "GROQ_KEYFILE", kpath), \
                 patch.object(vt, "VOCAB_PATH", vpath, create=True), \
                 patch.object(vt, "read_conf", lambda: {}), \
                 patch.object(vt.cloud_asr, "groq_transcribe", return_value=asr_payload), \
                 patch.object(vt.cloud_polish, "groq_polish", return_value="游錫堃討論萬里長征與网络"):
                raw1 = self.daemon.transcribe("clip.wav")
                out1, _ = vt.process_text(raw1, "ai", self.daemon.normalize, vocab=self.daemon.last_vocab)
                self.assertEqual(raw1, "遊錫堃與軟體")
                self.assertEqual(out1, "遊錫堃討論萬里長徵與網路")

                Path(vpath).write_text("# 保持原樣\n游錫堃\n萬里長征\n", encoding="utf-8")
                raw2 = self.daemon.transcribe("clip.wav")
                out2, _ = vt.process_text(raw2, "ai", self.daemon.normalize, vocab=self.daemon.last_vocab)
                self.assertEqual(raw2, "游錫堃與軟體")
                self.assertEqual(out2, "游錫堃討論萬里長征與網路")


if __name__ == "__main__":
    unittest.main()
