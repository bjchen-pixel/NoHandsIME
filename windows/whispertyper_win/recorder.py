"""Microphone capture: 16 kHz mono float32, kept in memory (no WAV on disk)."""
import threading

import numpy as np

SAMPLE_RATE = 16000


class Recorder:
    def __init__(self):
        self._stream = None
        self._chunks = []
        self._lock = threading.Lock()
        self._on_first_audio = None

    def start(self, on_first_audio=None):
        """Open the microphone. on_first_audio runs once, on the audio thread, when the
        first block of sound arrives: the moment the user can start speaking."""
        import sounddevice as sd
        with self._lock:
            self._chunks = []
            self._on_first_audio = on_first_audio
        self._stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                                      callback=self._callback)
        self._stream.start()

    def _callback(self, indata, _frames, _time, _status):
        with self._lock:
            self._chunks.append(indata[:, 0].copy())
            notify, self._on_first_audio = self._on_first_audio, None
        if notify is not None:
            try:
                notify()
            except Exception:
                pass  # a failed cue must never break capture

    def stop(self):
        """Stop and return the captured audio (possibly empty)."""
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
            finally:
                stream.close()
        with self._lock:
            chunks, self._chunks = self._chunks, []
            self._on_first_audio = None
        return np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)
