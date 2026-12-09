"""ASR + text pipeline adapter for Windows over the repo-root shared pipeline."""
import array
from collections import namedtuple
import importlib.util
import io
import json
import os
import sys
import urllib.error
import urllib.request
import wave

import whispertyper_win  # noqa: F401  (puts repo root on sys.path)
import cloud_asr
import cloud_polish
import key_rejection
import providers
import translation
from text_processing import (DEEPSEEK_MODEL, DEEPSEEK_REJECTED_WARNING, DEEPSEEK_PROMPT, DEEPSEEK_TIMEOUT,
                             clean_filler_words,
                             normalize_text)
import speech_gate
import vocabulary

ASR_PROMPT_BUDGET = 80
WinTranscribeResult = namedtuple(
    'WinTranscribeResult',
    'text engine fallback raw_segments dropped_segments vocab gate key_rejected')
# gate: speech_gate.SpeechCheck or None; key_rejected: vendor ids whose key was refused (401/403)
WinTranscribeResult.__new__.__defaults__ = (None, ())


def _load_shared():
    # This module is also called "pipeline"; load the repo-root one by path so the
    # two never shadow each other regardless of sys.path order.
    path = os.path.join(whispertyper_win.REPO_ROOT, 'pipeline.py')
    spec = importlib.util.spec_from_file_location('_whispertyper_shared_pipeline', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


shared_pipeline = _load_shared()


def audio_to_wav_bytes(audio, sample_rate=16000):
    """Encode 16 kHz mono float32 audio in [-1.0, 1.0] into in-memory PCM16 WAV bytes."""
    if hasattr(audio, 'clip') and hasattr(audio, 'astype'):
        pcm_bytes = (audio.clip(-1.0, 1.0) * 32767.0).astype('<i2').tobytes()
    else:
        clamped = array.array(
            'h', (int(max(-1.0, min(1.0, float(x))) * 32767.0) for x in audio))
        if sys.byteorder != 'little':
            clamped.byteswap()
        pcm_bytes = clamped.tobytes()
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(sample_rate)
        target.writeframes(pcm_bytes)
    return buffer.getvalue()


class LocalWhisperTranscriber:
    """Wraps faster-whisper decoding into an unfiltered segments dict for shared transcribe()."""

    uses_prompt = False

    def __init__(self, decode_fn, *, after_groq_failure=False):
        self.name = 'local(fallback)' if after_groq_failure else 'local'
        self._decode_fn = decode_fn

    def transcribe(self, audio, prompt):
        segments = self._decode_fn(audio)
        if segments is None:
            return None
        return {'segments': [
            {'text': s.text, 'avg_logprob': s.avg_logprob,
             'compression_ratio': s.compression_ratio, 'no_speech_prob': s.no_speech_prob}
            for s in segments
        ]}


def count_segment_stats(raw):
    """Return (raw_segments, dropped_segments) matching text_processing.filter_asr_result."""
    if not isinstance(raw, dict) or not isinstance(raw.get('segments'), list):
        return 0, 0
    segments = raw['segments']
    dropped = 0
    for segment in segments:
        if any(segment.get(key) is not None and compare(segment[key], threshold)
               for key, compare, threshold in (
                   ('avg_logprob', lambda v, t: v < t, -1.0),
                   ('compression_ratio', lambda v, t: v > t, 2.4),
                   ('no_speech_prob', lambda v, t: v > t, 0.6))):
            dropped += 1
            continue
        seg_text = segment.get('text', '')
        if '\ufffd' in seg_text or any(ord(c) < 32 and c not in '\n\r\t' for c in seg_text):
            dropped += 1
    return len(segments), dropped


# Laptop mic arrays record real speech near RMS 0.002, far below the Linux-calibrated 0.005.
# The VAD does the real speech check, so the RMS gate only needs to drop digital silence.
# Linux keeps speech_gate.RMS_THRESHOLD (0.005).
WINDOWS_RMS_THRESHOLD = 0.0005


def transcribe(audio, *, asr='groq', groq_key=None, local_decode, vocab_path=None,
               opener=urllib.request.urlopen, log=None, speech_detector=None):
    """Run shared pipeline.transcribe (Groq -> local fallback) and return segment stats."""
    gate = None
    if speech_detector is not None:
        gate = speech_gate.check_speech(audio, detector=speech_detector,
                                       rms_threshold=WINDOWS_RMS_THRESHOLD)
        if not gate.send:
            return WinTranscribeResult('', 'speech_gate', False, 0, 0, None, gate)
    loaded = vocabulary.load_vocabulary(vocab_path, log=log) if vocab_path else None
    vocab = shared_pipeline.vocab_or_builtin(loaded)
    if loaded is not None:
        terms = vocabulary.asr_prompt_terms(vocab, budget=ASR_PROMPT_BUDGET)
        prompt = cloud_asr.build_prompt(terms)
    else:
        prompt = cloud_asr.build_prompt(vocab.words)

    use_groq = (asr != 'local') and bool(groq_key)
    transcribers = []
    if use_groq:
        transcribers.append(shared_pipeline.GroqTranscriber(
            groq_key, log=log, wav_bytes=audio_to_wav_bytes(audio), opener=opener))
    transcribers.append(LocalWhisperTranscriber(local_decode, after_groq_failure=use_groq))

    norm = ((lambda text: normalize_text(text, extra_keep=vocab.keep_words))
            if vocab.keep_words else normalize_text)
    result = shared_pipeline.transcribe(
        audio, transcribers=transcribers, prompt=prompt,
        normalize=norm, corrections=vocab.corrections)
    raw_segments, dropped_segments = count_segment_stats(result.raw)
    return WinTranscribeResult(
        result.text, result.engine, result.fallback,
        raw_segments, dropped_segments, vocab, gate, result.key_rejected)


class _GroqPolisher(shared_pipeline.GroqPolisher):
    """GroqPolisher that also honors an injected opener in offline unit tests."""

    def __init__(self, key_provider, *, opener=urllib.request.urlopen, log=None):
        super().__init__(key_provider, log=log)
        self._opener = opener

    def polish(self, text, vocab, translate=None):
        if self._opener is urllib.request.urlopen:
            return super().polish(text, vocab, translate=translate)
        key = self._key_provider()
        if not key:
            self.warning = '找不到 Groq 金鑰，已改用規則整理。'
            return None
        self.key_rejected = False
        key_rejection.clear()
        result = cloud_polish.groq_polish(
            text, key, vocab=vocab, opener=self._opener, log=self._log,
            **({'translate': translate} if translate else {}))
        self.key_rejected = key_rejection.take()
        if result is None:
            self.warning = ('Groq 金鑰失效，已改用規則整理。' if self.key_rejected
                            else 'Groq 潤飾未回應，已改用規則整理。')
            return None
        self.warning = None
        return result


def _call_deepseek(transcript, key, opener):
    return cloud_polish.openai_chat(
        providers.provider('deepseek')['base_url'], key, DEEPSEEK_MODEL, DEEPSEEK_PROMPT, transcript,
        timeout=DEEPSEEK_TIMEOUT, opener=opener)


def process(transcript, mode, *, key_provider=lambda: None, deepseek_enabled=True,
            opener=urllib.request.urlopen, polish=None, groq_key_provider=None, key_for=None,
            vocab=None, already_normalized=None, info=None, log=None, custom_settings=None,
            local_model=None, translate=None):
    """Return (text, warning). `translate` (en/ja/ko) cleans up and translates instead; `info` then
    carries translate and translated.

    When called after pipeline.transcribe (with `polish` specified or
    `already_normalized=True`), `transcript` is already Traditional Chinese and is
    NOT converted again (OpenCC s2twp is not idempotent). Legacy callers omitting
    `polish` and `already_normalized` retain single-pass normalization + DeepSeek.
    """
    if info is None:
        info = {}
    if not transcript:
        info['polish_engine'] = 'none'
        info['translate'] = None
        info['translated'] = False
        return '', None
    keep = getattr(vocab, 'keep_words', ())
    norm = (lambda sent: normalize_text(sent, extra_keep=keep)) if keep else normalize_text
    if already_normalized is None:
        already_normalized = polish is not None
    text = transcript if already_normalized else norm(transcript)

    def clean_fn(sent):
        key = key_provider()
        if not key:
            return sent, '找不到 DeepSeek 金鑰，已改用規則整理。'
        try:
            return _call_deepseek(sent, key, opener), None
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                return sent, DEEPSEEK_REJECTED_WARNING
            return sent, 'DeepSeek 未回應，已改用規則整理。'
        except Exception:
            return sent, 'DeepSeek 未回應，已改用規則整理。'

    provider = ('deepseek' if polish is None else polish).lower()
    gkey = groq_key_provider or (lambda: None)
    polishers = shared_pipeline.build_polishers(
        provider,
        builders={'groq': lambda: _GroqPolisher(gkey, opener=opener, log=log),
                  'deepseek': lambda: shared_pipeline.DeepSeekPolisher(clean_fn)},
        key_for=key_for or (lambda vendor: None), log=log, opener=opener,
        custom_settings=custom_settings, local_model=local_model,
        **({'translate': translate} if translate else {}))

    result = shared_pipeline.process(
        text, mode, polishers=polishers,
        normalize=norm, vocab=vocab, clean=clean_filler_words,
        disabled_warning=None if deepseek_enabled else 'AI 潤飾已在設定中關閉，只做規則整理。',
        **({'translate': translate} if translate else {}))
    info['polish_engine'] = result.polish_engine
    translate = translation.parse(translate)
    info['translate'] = translate
    info['translated'] = bool(translate) and mode == 'ai' and result.polish_engine not in ('rules', 'none')
    info['key_rejected'] = result.key_rejected
    return result.text, result.warning


def describe_active_asr(asr_setting, has_groq_key, local_engine):
    """Human-readable ASR engine status for the system tray header."""
    if (asr_setting or 'groq').lower() != 'local' and has_groq_key:
        return 'Groq %s（雲端）' % cloud_asr.DEFAULT_MODEL
    return local_engine


def format_asr_log(audio_seconds, asr_result, elapsed):
    """Diagnostic log line for ASR stage (numbers and engine names only, never text)."""
    return ('asr %.1fs audio -> %d chars in %.1fs | engine=%s segments=%d dropped=%d'
            % (audio_seconds, len(asr_result.text), elapsed,
               asr_result.engine or 'none', asr_result.raw_segments,
               asr_result.dropped_segments))


def format_gate_log(gate):
    """Diagnostic log line for a gate decision (numbers and reason only)."""
    return 'speech gate %s | reason=%s rms=%.4f segments=%d' % (
        'passed' if gate.send else 'blocked', gate.reason, gate.rms, gate.segments)


def format_polish_log(mode, text, elapsed, polish_engine, warning):
    """Diagnostic log line for polish stage (numbers and engine names only, never text)."""
    return ('mode=%s -> %d chars in %.1fs | polish=%s%s'
            % (mode, len(text), elapsed, polish_engine or 'none',
               ' (fallback)' if warning else ''))
