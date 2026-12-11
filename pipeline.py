"""Shared text pipeline: normalize -> (rules | polishers) -> Result."""
from collections import namedtuple

import cloud_asr
import cloud_polish
import key_rejection
import languages
import providers
import text_processing
import translation
import vocabulary
from ui_text import tr

# key_rejected: provider ids whose key was refused (HTTP 401/403) during this call.
# Unreachable / timeout / 5xx never count.
Result = namedtuple("Result", "text warning polish_engine key_rejected", defaults=((),))
TranscribeResult = namedtuple(
    "TranscribeResult", "text engine fallback corrections_applied raw key_rejected",
    defaults=((),))


def other_spoken(spoken):
    """The spoken-language entry when it is not the default one (zh-TW), else None. Polishers are only
    handed an entry in that case, so zh-TW calls stay exactly as they were."""
    return spoken if spoken is not None and spoken.id != languages.DEFAULT else None


def _attach_rejected(error, rejected):
    """An exception escaping the pipeline keeps the rejections seen so far (error.key_rejected)."""
    try:
        error.key_rejected = tuple(rejected)
    except Exception:
        pass
    return error


def _collect_rejected(objects, rejected):
    for obj in objects:
        vendor = getattr(obj, "vendor", None)
        if vendor and getattr(obj, "key_rejected", False) and vendor not in rejected:
            rejected.append(vendor)


class GroqPolisher:
    """polish() returns text, or None with `warning` set to the reason."""

    vendor = "groq"

    def __init__(self, key_provider, log=None):
        self.name = "groq:" + cloud_polish.POLISH_MODEL
        self.warning = None
        self.key_rejected = False
        self._key_provider = key_provider
        self._log = log

    def polish(self, text, vocab, translate=None, spoken=None):
        self.key_rejected = False
        key = self._key_provider()
        if not key:
            self.warning = tr("找不到 Groq 金鑰，已改用規則整理。")
            return None
        key_rejection.clear()
        result = cloud_polish.groq_polish(text, key, vocab=vocab, log=self._log,
                                          **({"translate": translate} if translate else {}),
                                          **({"spoken": other_spoken(spoken)} if other_spoken(spoken) else {}))
        self.key_rejected = key_rejection.take()
        if result is None:
            self.warning = (tr("Groq 金鑰失效，已改用規則整理。") if self.key_rejected
                            else tr("Groq 潤飾未回應，已改用規則整理。"))
            return None
        self.warning = None
        return result


class OpenAIChatPolisher:
    """Polishes through the OpenAI-compatible endpoint a provider-table entry describes.
    polish() returns text, or None with `warning` set to the reason.
    `settings`, for a vendor whose address is the user's (custom), is a zero-arg callable returning
    (base_url, model); it is read on every call so a saved change applies to the next sentence."""

    def __init__(self, entry, key_provider, log=None, opener=None, settings=None):
        self.vendor = entry["id"]
        self.warning = None
        self.key_rejected = False
        self._entry = entry
        self._label = entry["label"]
        self._key_provider = key_provider
        self._log = log
        self._opener = opener
        self._settings = settings

    @property
    def name(self):
        """Engine name for logs and labels: "<vendor>:<model>", read from the current settings for a
        user-address vendor ("custom" alone when no model is saved). Never the address or a key."""
        if self._settings is None:
            return "%s:%s" % (self.vendor, self._entry["polish_model"])
        model = self._settings()[1]
        return "%s:%s" % (self.vendor, model) if model else self.vendor

    def polish(self, text, vocab, translate=None, spoken=None):
        self.key_rejected = False
        entry = self._entry
        if self._settings is not None:
            base_url, model = self._settings()
            if not base_url or not model:
                self.warning = (tr("%s 還沒選模型，已改用規則整理。") % self._label if self._entry.get("local_detect")
                                else tr("自訂服務還沒設定網址或模型，已改用規則整理。"))
                return None
            entry = {**entry, "base_url": base_url, "polish_model": model}
        key = self._key_provider()
        if not key and entry.get("needs_key", True):
            self.warning = tr("找不到 %s 金鑰，已改用規則整理。") % self._label
            return None
        key_rejection.clear()
        result = cloud_polish.chat_polish(text, key, entry, vocab=vocab,
                                          opener=self._opener, log=self._log, translate=translate,
                                          spoken=other_spoken(spoken))
        self.key_rejected = key_rejection.take()
        if result is None:
            self.warning = (tr("%s 金鑰失效，已改用規則整理。") if self.key_rejected
                            else tr("%s 潤飾未回應，已改用規則整理。")) % self._label
            return None
        self.warning = None
        return result


class DeepSeekPolisher:
    """Wraps clean_fn(text) -> (text, warning); a warning means failure."""

    name = "deepseek"
    vendor = "deepseek"

    def __init__(self, clean_fn):
        self.warning = None
        self.key_rejected = False
        self._clean_fn = clean_fn

    def polish(self, text, vocab, translate=None, spoken=None):
        if translate:
            self.key_rejected = False
            self.warning = tr("DeepSeek 舊式整理不支援翻譯。")
            return None
        if other_spoken(spoken):
            self.key_rejected = False
            self.warning = tr("DeepSeek 舊式整理只支援繁體中文。")
            return None
        result, warning = self._clean_fn(text)
        self.warning = warning
        self.key_rejected = warning == text_processing.DEEPSEEK_REJECTED_WARNING
        return None if warning else result


DEFAULT_POLISH_VENDOR = "groq"


def build_polishers(vendor, *, builders, key_for, log=None, opener=None, custom_settings=None,
                    local_model=None, translate=None, spoken=None):
    """Polisher list for the chosen vendor. `builders` maps vendor id -> zero-arg callable that
    returns the platform's own polisher (Groq, DeepSeek); any other table vendor speaking
    openai_chat gets a generic polisher whose key comes from key_for(vendor_id).
    The "custom" vendor takes its address from custom_settings() -> (base_url, model); without that hook
    it behaves as unset. A local vendor (Ollama, LM Studio) has its address in the table and takes only the
    chosen model from local_model(vendor_id) -> model or None (unset without the hook).
    With `translate` set, or a spoken language other than zh-TW, deepseek skips its `builders` wrapper for the table's OpenAIChatPolisher. An unknown or non-polishing vendor falls back to the default (Groq)."""
    if not providers.is_valid_polish(vendor):
        vendor = DEFAULT_POLISH_VENDOR
    entry = providers.provider(vendor)
    # Translating, the legacy DeepSeek wrapper (own prompt, no translation) gives way to the table entry.
    legacy_deepseek_unfit = translation.parse(translate) or other_spoken(spoken)
    if vendor in builders and not (legacy_deepseek_unfit and vendor == "deepseek"):
        return [builders[vendor]()]
    if entry["polish_api"] != "openai_chat":
        return [builders[DEFAULT_POLISH_VENDOR]()]
    settings = None
    if vendor == "custom":
        settings = custom_settings or (lambda: (None, None))
    elif entry.get("local_detect"):
        settings = lambda: (entry["base_url"], local_model(vendor) if local_model else None)
    return [OpenAIChatPolisher(entry, lambda: key_for(vendor), log=log, opener=opener, settings=settings)]


def process(text, mode, *, polishers, normalize, vocab=None,
            clean=text_processing.clean_filler_words, disabled_warning=None, translate=None, spoken=None):
    """`text` is already normalized by transcribe(); converting again would damage it
    (OpenCC is not idempotent). Only polisher output, which may be simplified, is normalized.
    `translate` (a code from translation.LANGUAGES) makes the polisher clean up and translate instead:
    the result gets the translation check and is never normalized (OpenCC would damage Japanese kanji);
    any failure sends the rule-cleaned Chinese with translation.FAILED_WARNING.
    `spoken` (a languages.SPOKEN entry other than zh-TW) is handed to the polisher and to the safety check;
    `normalize` and `clean` are the caller's, already chosen for that language."""
    translate = translation.parse(translate)
    spoken = None if translate else other_spoken(spoken)  # a spoken language other than zh-TW (translate wins)
    if mode == "raw":
        return Result(text, None, "none")
    cleaned = clean(text)
    if mode == "clean":
        return Result(cleaned, None, "none")
    if len(text.strip()) < (1 if translate else 3):
        return Result(text, None, "none")
    if disabled_warning:
        return Result(cleaned, translation.FAILED_WARNING if translate else disabled_warning, "rules")
    warning = None
    rejected = []
    for polisher in polishers:
        try:
            result = (polisher.polish(text, vocab, translate=translate) if translate
                      else polisher.polish(text, vocab, spoken=spoken) if spoken
                      else polisher.polish(text, vocab))
        except Exception as error:
            _collect_rejected([polisher], rejected)
            raise _attach_rejected(error, rejected)
        _collect_rejected([polisher], rejected)
        if result is None:
            warning = polisher.warning
            continue
        problem = (translation.problem(text, result, translate) if translate
                   else text_processing.deepseek_problem(text, result, spoken))
        if problem:
            warning = problem
            continue
        if translate:
            return Result(result, None, polisher.name, tuple(rejected))
        return Result(normalize(result), None, polisher.name, tuple(rejected))
    return Result(cleaned, translation.FAILED_WARNING if translate else warning, "rules", tuple(rejected))


class GroqTranscriber:
    """Groq Whisper; extra options (wav_bytes, language, ...) go straight to cloud_asr."""

    uses_prompt = True
    vendor = "groq"

    def __init__(self, key, *, log=None, **options):
        self.name = "groq:" + cloud_asr.DEFAULT_MODEL
        self.key_rejected = False
        self._key = key
        self._log = log
        self._options = options

    def transcribe(self, audio, prompt):
        key_rejection.clear()
        result = cloud_asr.groq_transcribe(audio, self._key, prompt=prompt, log=self._log,
                                           **self._options)
        self.key_rejected = key_rejection.take()
        return result


def vocab_or_builtin(loaded, spoken=None):
    """No vocabulary file: use the built-in words as the base (no groups/corrections).
    A spoken language that wants ASCII-only built-ins (English) drops the Chinese ones."""
    if loaded is not None:
        return loaded
    words = list(cloud_asr.DEFAULT_VOCABULARY)
    if spoken is not None and spoken.builtin_ascii_only:
        words = [word for word in words if word.isascii()]
    return vocabulary.Vocabulary(words, [], [], [])


def describe_segment_scores(raw):
    """Per-segment quality numbers for the log (never the text, only its length)."""
    def num(v):
        return '-' if v is None else '%.2f' % v
    return ' '.join('[lp=%s ns=%s cr=%s len=%d]' % (
        num(seg.get('avg_logprob')), num(seg.get('no_speech_prob')),
        num(seg.get('compression_ratio')), len(seg.get('text') or ''))
        for seg in (raw.get('segments') or []) if isinstance(seg, dict))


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


def transcribe(audio, *, transcribers, prompt, normalize, corrections=(), log=None):
    failed = False
    rejected = []
    for transcriber in transcribers:
        try:
            raw = transcriber.transcribe(audio, prompt)
        except Exception as error:
            _collect_rejected([transcriber], rejected)
            raise _attach_rejected(error, rejected)
        _collect_rejected([transcriber], rejected)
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
        if log and count_segment_stats(raw)[1]:
            log("asr segment scores | " + describe_segment_scores(raw))
        return TranscribeResult(text, transcriber.name, failed, applied, raw, tuple(rejected))
    return TranscribeResult("", None, failed, [], None, tuple(rejected))
