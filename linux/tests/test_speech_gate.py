import importlib.util
import os
import tempfile
import unittest

import zh_ui  # noqa: F401  (fixes the UI language to Chinese for the wording pinned here)
import wave
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np

spec = importlib.util.spec_from_file_location("voicetyper", Path(__file__).resolve().parents[1] / "voicetyper.py")
vt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vt)


def write_wav(path, samples, rate=16000):
    pcm = (np.asarray(samples) * 32767).astype("<i2").tobytes()
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)


def loud(seconds=1.0):
    t = np.arange(int(16000 * seconds)) / 16000
    return 0.07 * np.sin(2 * np.pi * 220 * t)


class SpeechGateDaemonTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.wav = os.path.join(tmp.name, "rec.wav")
        write_wav(self.wav, loud())
        self.daemon = object.__new__(vt.Daemon)
        self.daemon.model = MagicMock()
        self.daemon.last_decode = {}
        for p in (patch.object(vt, "VOCAB_PATH", os.path.join(tmp.name, "none.txt"), create=True),
                  patch.object(vt, "read_conf", lambda: {})):
            p.start()
            self.addCleanup(p.stop)

    def test_no_speech_returns_empty_without_calling_engine(self):
        with patch.object(vt, "SPEECH_DETECTOR", lambda audio: []), \
             patch.object(vt.Daemon, "transcribe_engine") as engine:
            text = self.daemon.transcribe(self.wav)
        self.assertEqual(text, "")
        engine.assert_not_called()
        self.assertTrue(self.daemon.last_no_speech)

    def test_speech_detected_goes_on_to_engine(self):
        with patch.object(vt, "SPEECH_DETECTOR", lambda audio: [{"start": 0, "end": 16000}]), \
             patch.object(vt.Daemon, "transcribe_engine", return_value="你好") as engine:
            text = self.daemon.transcribe(self.wav)
        self.assertEqual(text, "你好")
        engine.assert_called_once()
        self.assertFalse(self.daemon.last_no_speech)

    def test_unloadable_audio_skips_gate_and_does_not_block(self):
        calls = []
        with patch.object(vt, "SPEECH_DETECTOR", lambda audio: calls.append(1) or []), \
             patch.object(vt.Daemon, "transcribe_engine", return_value="ok") as engine:
            text = self.daemon.transcribe("/nonexistent/rec.flac")
        self.assertEqual(text, "ok")
        self.assertEqual(calls, [])
        engine.assert_called_once()

    def test_detector_failure_still_sends_and_logs_detector_error(self):
        logs = []

        def broken(audio):
            raise RuntimeError("onnx exploded")

        with patch.object(vt, "SPEECH_DETECTOR", broken), \
             patch.object(vt, "log", lambda *a: logs.append(" ".join(str(x) for x in a))), \
             patch.object(vt.Daemon, "transcribe_engine", return_value="你好") as engine:
            text = self.daemon.transcribe(self.wav)
        self.assertEqual(text, "你好")
        engine.assert_called_once()
        gate_lines = [m for m in logs if m.startswith("speech gate")]
        self.assertEqual(len(gate_lines), 1)
        self.assertIn("reason=detector_error", gate_lines[0])
        self.assertNotIn("你好", gate_lines[0])

    def test_missing_wav_file_skips_gate_instead_of_crashing(self):
        with patch.object(vt, "SPEECH_DETECTOR", lambda audio: []), \
             patch.object(vt.Daemon, "transcribe_engine", return_value="ok"):
            self.assertEqual(self.daemon.transcribe("/nonexistent/clip.wav"), "ok")


class WorkNoSpeechTests(unittest.TestCase):
    def test_work_notifies_no_speech_and_archives_result(self):
        saved, notes = [], []

        class FakeArchive:
            def __init__(self, *a, **k):
                pass

            def save(self, wav, meta):
                saved.append(meta)

        d = object.__new__(vt.Daemon)
        d.model = MagicMock()
        d.stop_seconds = 0.1
        d.early_focus = d.early_focus_thread = None
        d.state = "busy"

        def blocked(path):
            d.last_no_speech = True
            return ""

        d.transcribe = blocked
        with patch.object(vt, "RecordingArchive", FakeArchive), \
             patch.object(vt, "get_mode", lambda: "ai"), \
             patch.object(vt, "read_conf", lambda: {}), \
             patch.object(vt, "log", lambda *a: None), \
             patch.object(vt, "notify", lambda title, msg, **k: notes.append(msg)):
            d.work()
        self.assertEqual(notes, ["未偵測到語音"])
        self.assertEqual(saved[0]["result"], "no_speech")


if __name__ == "__main__":
    unittest.main()
