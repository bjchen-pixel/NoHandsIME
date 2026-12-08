import unittest

import numpy as np

import whispertyper_win  # noqa: F401
from whispertyper_win import pipeline


class FakeSegment:
    text = '你好'
    avg_logprob = -0.2
    compression_ratio = 1.2
    no_speech_prob = 0.05


def loud_audio():
    t = np.arange(16000) / 16000
    return (0.07 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def forbidden_opener(*args, **kwargs):
    raise AssertionError('Groq must not be called')


class Recorder:
    def __init__(self, segments=None):
        self.calls = 0
        self.segments = segments

    def __call__(self, audio):
        self.calls += 1
        return self.segments if self.segments is not None else [FakeSegment()]


class SpeechGatePipelineTests(unittest.TestCase):
    def test_blocked_audio_skips_groq_and_local_and_flags_no_speech(self):
        local = Recorder()
        result = pipeline.transcribe(
            loud_audio(), asr='groq', groq_key='gsk_x', local_decode=local,
            opener=forbidden_opener, speech_detector=lambda audio: [])
        self.assertEqual(result.text, '')
        self.assertIsNotNone(result.engine)
        self.assertEqual(local.calls, 0)
        self.assertEqual(result.gate.reason, 'no_speech')
        self.assertFalse(result.gate.send)

    def test_passing_gate_runs_normal_pipeline(self):
        local = Recorder()
        result = pipeline.transcribe(
            loud_audio(), asr='local', local_decode=local,
            speech_detector=lambda audio: [{'start': 0, 'end': 16000}])
        self.assertEqual(local.calls, 1)
        self.assertEqual(result.text, '你好')
        self.assertTrue(result.gate.send)

    def test_windows_quiet_laptop_mic_speech_reaches_transcription(self):
        t = np.arange(16000) / 16000
        quiet = (0.002 * np.sqrt(2) * np.sin(2 * np.pi * 220 * t)).astype(np.float32)  # RMS ~0.002
        local = Recorder()
        result = pipeline.transcribe(
            quiet, asr='local', local_decode=local,
            speech_detector=lambda audio: [{'start': 0, 'end': 16000}])
        self.assertNotEqual(result.engine, 'speech_gate')
        self.assertEqual(local.calls, 1)
        self.assertTrue(result.gate.send)

    def test_windows_all_zero_audio_is_still_blocked_quiet(self):
        local = Recorder()
        result = pipeline.transcribe(
            np.zeros(16000, dtype=np.float32), asr='local', local_decode=local,
            speech_detector=lambda audio: [{'start': 0, 'end': 16000}])
        self.assertEqual(local.calls, 0)
        self.assertEqual(result.gate.reason, 'quiet')

    def test_windows_threshold_constant(self):
        self.assertEqual(pipeline.WINDOWS_RMS_THRESHOLD, 0.0005)

    def test_without_detector_behaviour_is_unchanged(self):
        local = Recorder()
        result = pipeline.transcribe(
            np.zeros(16000, dtype=np.float32), asr='local', local_decode=local)
        self.assertEqual(local.calls, 1)
        self.assertEqual(result.text, '你好')
        self.assertIsNone(result.gate)

    def test_legacy_positional_construction_still_works(self):
        r = pipeline.WinTranscribeResult('t', 'local', False, 1, 0, None)
        self.assertIsNone(r.gate)

    def test_format_gate_log_has_numbers_only(self):
        from speech_gate import SpeechCheck
        line = pipeline.format_gate_log(SpeechCheck(False, 'quiet', 0.0012, 0))
        self.assertEqual(line, 'speech gate blocked | reason=quiet rms=0.0012 segments=0')


if __name__ == '__main__':
    unittest.main()
