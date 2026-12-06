"""Shared text pipeline: normalize -> (rules | polishers) -> Result."""
from collections import namedtuple

import cloud_asr
import cloud_polish
import text_processing
import vocabulary

Result = namedtuple("Result", "text warning polish_engine")
TranscribeResult = namedtuple("TranscribeResult", "text engine fallback corrections_applied raw")


class GroqPolisher:
    """polish() returns text, or None with `warning` set to the reason."""

    def __init__(self, key_provider, log=None):
        self.name = "groq:" + cloud_polish.POLISH_MODEL
        self.warning = None
        self._key_provider = key_provider
        self._log = log

    def polish(self, text, vocab):
        key = self._key_provider()
        if not key:
            self.warning = "找不到 Groq 金鑰，已改用規則整理。"
            return None
        result = cloud_polish.groq_polish(text, key, vocab=vocab, log=self._log)
        if result is None:
            self.warning = "Groq 潤飾未回應，已改用規則整理。"
            return None
        self.warning = None
        return result


class DeepSeekPolisher:
    """Wraps clean_fn(text) -> (text, warning); a warning means failure."""

    name = "deepseek"

    def __init__(self, clean_fn):
        self.warning = None
        self._clean_fn = clean_fn

    def polish(self, text, vocab):
        result, warning = self._clean_fn(text)
        self.warning = warning
        return None if warning else result


def process(text, mode, *, polishers, normalize, vocab=None,
            clean=text_processing.clean_filler_words, disabled_warning=None):
    """`text` is already normalized by transcribe(); converting again would damage it
    (OpenCC is not idempotent). Only polisher output, which may be simplified, is normalized."""
    if mode == "raw":
        return Result(text, None, "none")
    cleaned = clean(text)
    if mode == "clean":
        return Result(cleaned, None, "none")
    if len(text.strip()) < 3:
        return Result(text, None, "none")
    if disabled_warning:
        return Result(cleaned, disabled_warning, "rules")
    warning = None
    for polisher in polishers:
        result = polisher.polish(text, vocab)
        if result is None:
            warning = polisher.warning
            continue
        problem = text_processing.deepseek_problem(text, result)
        if problem:
            warning = problem
            continue
        return Result(normalize(result), None, polisher.name)
    return Result(cleaned, warning, "rules")


class GroqTranscriber:
    """Groq Whisper; extra options (wav_bytes, language, ...) go straight to cloud_asr."""

    uses_prompt = True

    def __init__(self, key, *, log=None, **options):
        self.name = "groq:" + cloud_asr.DEFAULT_MODEL
        self._key = key
        self._log = log
        self._options = options

    def transcribe(self, audio, prompt):
        return cloud_asr.groq_transcribe(audio, self._key, prompt=prompt, log=self._log,
                                         **self._options)


def vocab_or_builtin(loaded):
    """No vocabulary file: use the built-in words as the base (no groups/corrections)."""
    if loaded is not None:
        return loaded
    return vocabulary.Vocabulary(list(cloud_asr.DEFAULT_VOCABULARY), [], [], [])


def transcribe(audio, *, transcribers, prompt, normalize, corrections=()):
    failed = False
    for transcriber in transcribers:
        raw = transcriber.transcribe(audio, prompt)
        if raw is None:
            failed = True
            continue
        # Normalize first: Whisper may echo the prompt in simplified characters.
        text = normalize(text_processing.filter_asr_result(raw))
        if getattr(transcriber, "uses_prompt", True):
            # A transcriber that decodes with its own prompt names it in `echo_prompt`.
            echo = getattr(transcriber, "echo_prompt", None)
            text = cloud_asr.drop_prompt_echo(text, normalize(prompt if echo is None else echo))
        applied = []
        if corrections:
            text, applied = vocabulary.apply_corrections(text, corrections)
        return TranscribeResult(text, transcriber.name, failed, applied, raw)
    return TranscribeResult("", None, failed, [], None)
