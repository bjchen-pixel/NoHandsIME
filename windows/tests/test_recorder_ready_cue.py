import unittest

import numpy as np

import whispertyper_win  # noqa: F401
from whispertyper_win.recorder import Recorder


def block(value):
    return np.full((160, 1), value, dtype=np.float32)


class ReadyCueTests(unittest.TestCase):
    def setUp(self):
        self.rec = Recorder()
        self.calls = []
        # Arm the recorder as start() would, without opening a real microphone.
        self.rec._on_first_audio = lambda: self.calls.append(1)

    def test_cue_fires_once_on_first_audio_block(self):
        self.assertEqual(self.calls, [])
        for v in (0.1, 0.2, 0.3):
            self.rec._callback(block(v), 160, None, None)
        self.assertEqual(self.calls, [1])

    def test_failing_cue_does_not_lose_audio(self):
        def boom():
            raise RuntimeError("no sound device")
        self.rec._on_first_audio = boom
        self.rec._callback(block(0.1), 160, None, None)
        self.rec._callback(block(0.2), 160, None, None)
        self.assertEqual(len(self.rec.stop()), 320)

    def test_stop_disarms_cue(self):
        self.rec.stop()
        self.rec._callback(block(0.1), 160, None, None)
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
