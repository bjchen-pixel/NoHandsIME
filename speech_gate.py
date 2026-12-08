"""Silence / no-speech gate shared by Linux and Windows (mirrors the Mac backend)."""
from collections import namedtuple

import numpy as np

RMS_THRESHOLD = 0.005

SpeechCheck = namedtuple('SpeechCheck', 'send reason rms segments')


def check_speech(audio, *, detector, rms_threshold=RMS_THRESHOLD):
    if len(audio) == 0:
        return SpeechCheck(False, 'empty', 0.0, 0)
    rms = float(np.sqrt(np.mean(np.square(audio, dtype=np.float64))))
    if rms < rms_threshold:
        return SpeechCheck(False, 'quiet', rms, 0)
    try:
        segments = list(detector(audio) or [])
    except Exception:
        return SpeechCheck(True, 'detector_error', rms, 0)  # fail open: never lose speech
    if not segments:
        return SpeechCheck(False, 'no_speech', rms, 0)
    return SpeechCheck(True, 'ok', rms, len(segments))


def faster_whisper_detector(audio):
    """Speech segments via faster-whisper's onnx Silero VAD (imported lazily; no torch)."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    options = VadOptions(speech_pad_ms=200, min_silence_duration_ms=250)
    return list(get_speech_timestamps(audio, vad_options=options, sampling_rate=16000))
