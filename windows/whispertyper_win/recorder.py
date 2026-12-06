"""Microphone capture: 16 kHz mono float32, kept in memory (no WAV on disk)."""
import threading

import numpy as np

SAMPLE_RATE = 16000


class Recorder:
    def __init__(self):
        self._stream = None
        self._chunks = []
        self._lock = threading.Lock()

    def start(self):
        import sounddevice as sd
        with self._lock:
            self._chunks = []
        self._stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                                      callback=self._callback)
        self._stream.start()

    def _callback(self, indata, _frames, _time, _status):
        with self._lock:
            self._chunks.append(indata[:, 0].copy())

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
        return np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)
