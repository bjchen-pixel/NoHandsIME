import unittest

import numpy as np

import speech_gate


class SpyDetector:
    def __init__(self, segments=()):
        self.segments = list(segments)
        self.calls = 0

    def __call__(self, audio):
        self.calls += 1
        return self.segments


def loud(seconds=1.0, amplitude=0.07):
    t = np.arange(int(16000 * seconds)) / 16000
    return (amplitude * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


class SpeechGateTests(unittest.TestCase):
    def test_empty_audio_is_not_sent(self):
        detector = SpyDetector([{'start': 0, 'end': 100}])
        result = speech_gate.check_speech(np.zeros(0, dtype=np.float32), detector=detector)
        self.assertFalse(result.send)
        self.assertEqual(result.reason, 'empty')
        self.assertEqual(detector.calls, 0)

    def test_all_zeros_is_quiet_and_detector_not_called(self):
        detector = SpyDetector([{'start': 0, 'end': 100}])
        result = speech_gate.check_speech(np.zeros(16000, dtype=np.float32), detector=detector)
        self.assertFalse(result.send)
        self.assertEqual(result.reason, 'quiet')
        self.assertEqual(detector.calls, 0)

    def test_minus_60_dbfs_noise_is_quiet_and_detector_not_called(self):
        rng = np.random.default_rng(0)
        noise = (rng.standard_normal(16000) * 0.001).astype(np.float32)
        detector = SpyDetector([{'start': 0, 'end': 100}])
        result = speech_gate.check_speech(noise, detector=detector)
        self.assertFalse(result.send)
        self.assertEqual(result.reason, 'quiet')
        self.assertEqual(detector.calls, 0)

    def test_loud_audio_without_speech_segments_is_no_speech(self):
        result = speech_gate.check_speech(loud(), detector=SpyDetector([]))
        self.assertFalse(result.send)
        self.assertEqual(result.reason, 'no_speech')
        self.assertEqual(result.segments, 0)

    def test_loud_audio_with_speech_segments_is_sent_with_numbers(self):
        segments = [{'start': 0, 'end': 8000}, {'start': 9000, 'end': 16000}]
        result = speech_gate.check_speech(loud(), detector=SpyDetector(segments))
        self.assertTrue(result.send)
        self.assertEqual(result.reason, 'ok')
        self.assertEqual(result.segments, 2)
        self.assertAlmostEqual(result.rms, 0.07 / np.sqrt(2), places=3)

    def test_soft_start_followed_by_speech_is_sent(self):
        clip = np.concatenate([loud(1.0, 0.014), loud(2.0, 0.07)])
        detector = SpyDetector([{'start': 0, 'end': 48000}])
        result = speech_gate.check_speech(clip, detector=detector)
        self.assertTrue(result.send)
        self.assertEqual(detector.calls, 1)

    def test_quiet_speaker_just_above_threshold_is_sent(self):
        quiet = loud(1.0, 0.007 * np.sqrt(2))  # RMS ~0.007
        detector = SpyDetector([{'start': 0, 'end': 16000}])
        result = speech_gate.check_speech(quiet, detector=detector)
        self.assertAlmostEqual(result.rms, 0.007, places=4)
        self.assertTrue(result.send)
        self.assertEqual(detector.calls, 1)

    def test_detector_failure_does_not_block_sending(self):
        def broken(audio):
            raise ImportError('faster_whisper missing')
        result = speech_gate.check_speech(loud(), detector=broken)
        self.assertTrue(result.send)
        self.assertEqual(result.reason, 'detector_error')


class CustomThresholdTests(unittest.TestCase):
    def test_lower_threshold_lets_rms_0_002_reach_detector(self):
        audio = loud(1.0, 0.002 * np.sqrt(2))  # RMS ~0.002
        detector = SpyDetector([{'start': 0, 'end': 16000}])
        result = speech_gate.check_speech(audio, detector=detector, rms_threshold=0.0005)
        self.assertTrue(result.send)
        self.assertEqual(result.reason, 'ok')
        self.assertEqual(detector.calls, 1)

    def test_lower_threshold_follows_detector_when_no_segments(self):
        audio = loud(1.0, 0.002 * np.sqrt(2))
        result = speech_gate.check_speech(audio, detector=SpyDetector([]), rms_threshold=0.0005)
        self.assertFalse(result.send)
        self.assertEqual(result.reason, 'no_speech')

    def test_audio_below_custom_threshold_is_still_quiet(self):
        detector = SpyDetector([{'start': 0, 'end': 100}])
        for audio in (np.zeros(16000, dtype=np.float32), loud(1.0, 0.0001 * np.sqrt(2))):
            result = speech_gate.check_speech(audio, detector=detector, rms_threshold=0.0005)
            self.assertFalse(result.send)
            self.assertEqual(result.reason, 'quiet')
        self.assertEqual(detector.calls, 0)

    def test_default_threshold_unchanged_rms_0_002_is_quiet(self):
        detector = SpyDetector([{'start': 0, 'end': 100}])
        result = speech_gate.check_speech(loud(1.0, 0.002 * np.sqrt(2)), detector=detector)
        self.assertEqual(result.reason, 'quiet')
        self.assertEqual(detector.calls, 0)


class FasterWhisperDetectorTests(unittest.TestCase):
    def test_uses_mac_matching_vad_options_and_lazy_import(self):
        import sys
        import types
        from unittest import mock
        seen = {}

        class VadOptions:
            def __init__(self, **kwargs):
                seen['options'] = kwargs

        def get_speech_timestamps(audio, vad_options=None, sampling_rate=16000):
            seen['rate'] = sampling_rate
            return [{'start': 0, 'end': 100}]

        vad = types.ModuleType('faster_whisper.vad')
        vad.VadOptions = VadOptions
        vad.get_speech_timestamps = get_speech_timestamps
        package = types.ModuleType('faster_whisper')
        package.vad = vad
        with mock.patch.dict(sys.modules, {'faster_whisper': package, 'faster_whisper.vad': vad}):
            segments = speech_gate.faster_whisper_detector(loud())
        self.assertEqual(segments, [{'start': 0, 'end': 100}])
        self.assertEqual(seen['options'], {'speech_pad_ms': 200, 'min_silence_duration_ms': 250})
        self.assertEqual(seen['rate'], 16000)


if __name__ == '__main__':
    unittest.main()
