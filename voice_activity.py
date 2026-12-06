"""Local Silero speech boundaries. The archived WAV is never rewritten."""


class SileroSpeechDetector:
    def __init__(self):
        self.model = None

    def __call__(self, audio):
        import torch
        from silero_vad import load_silero_vad, get_speech_timestamps
        if self.model is None:
            torch.set_num_threads(1)
            self.model = load_silero_vad()
        return get_speech_timestamps(
            torch.from_numpy(audio), self.model, sampling_rate=16000,
            speech_pad_ms=200, min_silence_duration_ms=250)
