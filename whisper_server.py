#!/usr/bin/env python3
"""Local ASR service with responsive health/cancel endpoints and raw-text recovery."""
import io
import json
import math
import logging
import os
import tempfile
import threading
import time
import urllib.request
import wave
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
from scipy.signal import resample_poly
import cloud_asr
import cloud_polish
import key_rejection
import languages
import pipeline
import providers
import recording_archive
import text_processing
import translation
import vocabulary as vocab_module
from text_processing import (clean_fillers, filter_asr_result, normalize_text, deepseek_clean,
                             get_groq_key, asr_engine_setting, polish_engine_setting, deepseek_enabled,
                             translate_setting)
from ui_text import tr
from voice_activity import SileroSpeechDetector

MODEL_NAME = "mlx-community/whisper-large-v3-turbo"
HOST = "127.0.0.1"
PORT = 50123
API_VERSION = 2
DEFAULT_PROMPT = languages.parse(None).local_prompt  # the zh-TW entry; other languages: see languages.SPOKEN
VOCAB_PATH = os.path.expanduser(os.environ.get("WHISPERTYPER_VOCAB", "~/.config/whispertyper/vocabulary.txt"))
GROQ_ASR_ENGINE = "groq:" + cloud_asr.DEFAULT_MODEL
GROQ_POLISH_ENGINE = "groq:" + cloud_polish.POLISH_MODEL
MODES = ("raw", "clean", "ai")  # ai = DeepSeek 雲端整理（失敗時退回規則整理）
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("WhisperServer")
KEY_CHECK_OPENER = urllib.request.urlopen  # looked up at call time so tests can swap it
CUSTOM_TEST_OPENER = urllib.request.urlopen  # same, for the custom service 「測試」
LOCAL_DETECT_OPENER = None  # None = the no-redirect opener; tests swap it. Detection of Ollama / LM Studio
LOCAL_TEST_OPENER = None  # same, for the local vendors' 「測試」


def load_vocab(menu_words=None, spoken=None):
    """每次請求重新讀詞彙檔（不存在時用內建預設詞，英文只用 ASCII 的）；選單傳來的詞放最前面並去重。"""
    loaded = pipeline.vocab_or_builtin(vocab_module.load_vocabulary(VOCAB_PATH, log=logger.info), spoken)
    words = []
    for word in list(menu_words or []) + list(loaded.words):
        word = word.strip()
        if word and word not in words:
            words.append(word)
    return loaded._replace(words=words)


def audio_to_wav_bytes(audio):
    """16 kHz 單聲道 16-bit WAV 位元組（只在記憶體，不落地）。"""
    pcm = (np.clip(audio, -1.0, 1.0) * 32767.0).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(16000)
        target.writeframes(pcm.tobytes())
    return buffer.getvalue()


def write_config_value(name, value):
    """Set name=value in the config file (path resolved at call time); keep all other lines.
    The first occurrence is replaced and later duplicates dropped (read_config lets later lines win)."""
    path = text_processing.CONFIG_PATH
    try:
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError:
        lines = []
    result, replaced = [], False
    for line in lines:
        stripped = line.split("#", 1)[0]
        if "=" in stripped and stripped.split("=", 1)[0].strip() == name:
            if not replaced:
                result.append("%s=%s" % (name, value))
                replaced = True
            continue
        result.append(line)
    if not replaced:
        result.append("%s=%s" % (name, value))
    try:
        mode = os.stat(path).st_mode & 0o777
    except OSError:
        mode = None
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=directory, prefix=".config.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write("\n".join(result) + "\n")
        if mode is not None:
            os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise


KEY_PATHS = ("/groq_key", "/groq_key/check", "/deepseek_key", "/deepseek_key/check")


class KeyFieldError(ValueError):
    """The request's key field is malformed; its message is fixed text, safe to return."""


def _key_field(data):
    raw = data.get("key", "")
    if not isinstance(raw, str):
        raise KeyFieldError(tr("金鑰格式不正確。"))
    return raw


def key_status():
    """{"groq": {"present", "from_env"}, "deepseek": {...}}; booleans only, never the key.
    Paths come from the PROVIDERS table (key_file inside KEY_DIR), resolved at call time."""
    result = {}
    for provider in providers.PROVIDERS:
        if provider["needs_key"]:
            present, from_env = text_processing.key_presence(
                provider["env_var"], text_processing.provider_key_file(provider["id"]), provider["keychain_service"])
            result[provider["id"]] = {"present": present, "from_env": from_env}
    return result


def refresh_keychain_presence(provider_id=None):
    """Re-ask the keychain (cached for /health) for one vendor, or for all vendors that need a key."""
    for provider in providers.PROVIDERS:
        if provider["needs_key"] and provider_id in (None, provider["id"]):
            text_processing.refresh_keychain_presence(provider["keychain_service"])


def custom_polish_state():
    """{"base_url", "model", "has_key"} of the custom polish service; never the key itself."""
    base_url, model = text_processing.custom_settings()
    entry = providers.provider("custom")
    present, _ = text_processing.key_presence("", text_processing.provider_key_file("custom"),
                                              entry["keychain_service"])
    return {"base_url": base_url or "", "model": model or "", "has_key": present}


def _custom_fields(data):
    """Validated (base_url, model) of a custom-service request; ValueError carries the message to show."""
    base_url, message = providers.validate_custom_url(data.get("base_url"))
    if base_url is None:
        raise ValueError(message)
    model, message = providers.validate_custom_model(data.get("model"))
    if model is None:
        raise ValueError(message)
    return base_url, model


def custom_polish_test(data, lang=None):
    """Body of POST /custom_polish/test: {"ok", "message", "text"?}. A key in the request wins (empty
    means no key); without one the stored key is used only when the URL is the stored one (see providers.stored_key_for_test). The key is never part of the reply."""
    if "key" in data:
        key = _key_field(data)
        key, message = providers.validate_key("custom", key)
        if key is None:
            return {"ok": False, "message": tr(message, lang)}
        ok, message = cloud_polish.test_custom(data.get("base_url"), key, data.get("model"),
                                               opener=CUSTOM_TEST_OPENER)
        note = None
    else:
        ok, message, note = cloud_polish.test_custom_stored(
            data.get("base_url"), data.get("model"), text_processing.custom_settings()[0],
            text_processing.get_provider_key("custom"), opener=CUSTOM_TEST_OPENER)
    extra = "\n" + tr(note, lang) if note else ""
    if ok:
        return {"ok": True, "message": tr("測試成功，整理結果：", lang) + message + extra, "text": message}
    return {"ok": False, "message": tr(message, lang) + extra}


def local_models_state(vendor):
    """Body of GET /local_models/<vendor>: {"running", "models", "model"}; model is the saved choice ("" if none)."""
    detected = providers.detect_local_models(vendor, opener=LOCAL_DETECT_OPENER)
    return {**detected, "model": text_processing.local_model(vendor) or ""}


def local_model_test(vendor, data, lang=None):
    """Body of POST /local_models/<vendor>/test: {"ok", "message", "text"?}; same wording as the custom test."""
    ok, message = cloud_polish.test_local(vendor, data.get("model"), opener=LOCAL_TEST_OPENER)
    if ok:
        return {"ok": True, "message": tr("測試成功，整理結果：", lang) + message, "text": message}
    return {"ok": False, "message": tr(message, lang)}


def local_vendor_health():
    """{vendor: {"configured", "model"}} for each local polish vendor, for /health."""
    models = {vendor: text_processing.local_model(vendor) for vendor in providers.local_vendors()}
    return {vendor: {"configured": bool(model), "model": model or ""} for vendor, model in models.items()}


class Cancelled(Exception):
    pass


class LocalMacTranscriber:
    """Adapts the local mlx decode to the pipeline protocol: returns the raw, unfiltered
    decoded dict. Its echo check compares against its own initial_prompt, not the cloud one."""

    def __init__(self, engine, audio, prompt, language, vocabulary, after_groq_failure=False, spoken=None):
        self.name = "local(fallback)" if after_groq_failure else "local"
        self.uses_prompt = True
        self._engine = engine
        self._audio = audio
        self._options = engine.local_options(prompt, language, vocabulary, spoken)
        self.echo_prompt = self._options["initial_prompt"]

    def transcribe(self, _wav_path, _prompt):
        return self._engine.decode(self._audio, **self._options)


class CancelCheckedTranscriber:
    """Runs check() once the wrapped transcriber returns (as the cloud and local calls did before)."""

    def __init__(self, inner, check):
        self._inner = inner
        self._check = check
        self.name = inner.name
        self.uses_prompt = inner.uses_prompt
        if hasattr(inner, "echo_prompt"):
            self.echo_prompt = inner.echo_prompt
        self.vendor = getattr(inner, "vendor", None)

    @property
    def key_rejected(self):
        return getattr(self._inner, "key_rejected", False)

    def transcribe(self, audio, prompt):
        raw = self._inner.transcribe(audio, prompt)
        self._check()
        return raw


def with_sentence_end(text, spoken):
    """The delivered text: the spoken language's sentence_end appended to non-empty text that does not
    already end in whitespace."""
    if not text or text[-1].isspace():
        return text
    return text + spoken.sentence_end


FROM_SETTING = object()  # transcribe_file(language=...) default: the speak= entry's Whisper code


class WhisperEngine:
    def __init__(self, model_name=MODEL_NAME, transcriber=None):
        self.model_name = model_name
        self.transcriber = transcriber
        self.speech_detector = SileroSpeechDetector()
        self.lock = threading.Lock()
        self.jobs_lock = threading.Lock()
        self.jobs = OrderedDict()
        self.warmed = False
        self.warmup_error = None
        self.mode = "clean"

    def decode(self, audio, **options):
        if self.transcriber is None:
            import mlx_whisper
            self.transcriber = mlx_whisper.transcribe
        return self.transcriber(audio, path_or_hf_repo=self.model_name, **options)

    def local_options(self, prompt=None, language="zh", vocabulary=None, spoken=None):
        spoken = spoken or languages.parse(None)
        options = {"temperature": (0., .2, .4, .6, .8, 1.),
                   "word_timestamps": True, "hallucination_silence_threshold": 2.,
                   "condition_on_previous_text": True,
                   "initial_prompt": prompt or spoken.local_prompt}
        if vocabulary:
            options["initial_prompt"] += spoken.local_vocab_prefix + spoken.asr_sep.join(vocabulary)
        if language:
            options["language"] = language
        return options

    def polishers(self, translate=None, spoken=None):
        """(polishers, disabled_warning) for ai mode; each name is looked up at call time.
        `translate` (a language code) makes DeepSeek use the table entry, see pipeline.build_polishers."""
        if not deepseek_enabled():
            return [], tr("AI 潤飾已在設定中關閉，只做規則整理。")
        builders = {
            "groq": lambda: pipeline.GroqPolisher(lambda: get_groq_key(), log=logger.info),
            "deepseek": lambda: pipeline.DeepSeekPolisher(lambda text: deepseek_clean(text)),
        }
        return pipeline.build_polishers(
            polish_engine_setting(), builders=builders, log=logger.info,
            key_for=lambda vendor: text_processing.get_provider_key(vendor),
            custom_settings=lambda: text_processing.custom_settings(),
            local_model=lambda vendor: text_processing.local_model(vendor),
            **({"translate": translate} if translate else {}),
            **({"spoken": spoken} if spoken else {})), None

    def warmup(self):
        try:
            with self.lock:
                self.speech_detector(np.zeros(512, dtype=np.float32))
                self.decode(np.zeros(16000, dtype=np.float32), language="zh", temperature=0.0)
                self.warmed = True
                self.warmup_error = None
            logger.info("ASR ready")
        except Exception:
            self.warmup_error = tr("模型載入失敗，請檢查本機模型與 Python 環境。")
            logger.error("ASR warmup failed")

    def cancel(self, request_id):
        with self.jobs_lock:
            self.jobs[request_id] = True
            self.jobs.move_to_end(request_id)
            # Keep bounded cancellation tombstones, including requests not started yet.
            while len(self.jobs) > 512:
                self.jobs.popitem(last=False)

    def check_cancelled(self, request_id):
        if request_id:
            with self.jobs_lock:
                if self.jobs.get(request_id):
                    raise Cancelled()

    def transcribe_file(self, wav_path, prompt=None, language=FROM_SETTING, mode=None, request_id=None, vocabulary=None,
                        spoken=None):
        spoken = spoken or text_processing.speak_setting()  # read once per sentence: a changed setting applies to the next one
        if language is FROM_SETTING:
            language = spoken.whisper
        self.check_cancelled(request_id)
        if not self.warmed:
            raise RuntimeError(self.warmup_error or tr("模型仍在準備中，請稍後重試。"))
        with self.lock:
            self.check_cancelled(request_id)
            started = time.monotonic()
            if not os.path.isfile(wav_path):
                raise FileNotFoundError(tr("找不到這段錄音，請重新錄製。"))
            if os.path.getsize(wav_path) > 100 * 1024 * 1024:
                raise ValueError(tr("錄音過大，請分段輸入。"))
            with wave.open(wav_path, "rb") as source:
                frames, rate = source.getnframes(), source.getframerate()
                channels, width = source.getnchannels(), source.getsampwidth()
                if width not in (2, 3, 4) or channels < 1 or rate not in (16000, 44100, 48000):
                    raise ValueError(tr("請使用 16／44.1／48 kHz、16／24／32-bit PCM WAV 錄音。"))
                body = source.readframes(frames)
            duration = frames / rate
            result = {"text": "", "raw_text": "", "mode": mode or self.mode, "duration": round(duration, 2), "latency": 0, "request_id": request_id, "refinement_warning": None, "polish_engine": "none", "key_rejected": [],
                      "translate": None, "translated": False}
            if duration < 0.25 or not body:
                return result
            if len(body) != frames * channels * width:
                raise ValueError(tr("錄音未完整儲存，請重新錄製。"))
            if width == 3:
                # Packed little-endian signed 24-bit PCM; sign-extend before scaling.
                octets = np.frombuffer(body, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
                samples = octets[:, 0] | (octets[:, 1] << 8) | (octets[:, 2] << 16)
                samples = (samples ^ 0x800000) - 0x800000
                audio = samples.astype(np.float32) / 8388608.0
            else:
                dtype, scale = ("<i2", 32768.0) if width == 2 else ("<i4", 2147483648.0)
                audio = np.frombuffer(body, dtype=dtype).astype(np.float32) / scale
            if channels > 1:
                audio = audio.reshape(-1, channels).mean(axis=1)
            if rate != 16000:
                # Only the ASR array is resampled; never rewrite the archived original.
                divisor = math.gcd(rate, 16000)
                audio = resample_poly(audio, 16000 // divisor, rate // divisor).astype(np.float32)
            self.check_cancelled(request_id)
            if np.sqrt(np.mean(audio ** 2)) < 0.005:
                return result
            vad_started = time.monotonic()
            speech = self.speech_detector(audio)
            result["vad_latency"] = round(time.monotonic() - vad_started, 3)
            self.check_cancelled(request_id)
            if not speech:
                result["latency"] = round(time.monotonic() - started, 3)
                return result
            # Keep internal pauses and continuity; remove only non-speech edges.
            first = max(0, min(int(part["start"]) for part in speech))
            last = min(len(audio), max(int(part["end"]) for part in speech))
            if last <= first:
                raise ValueError(tr("語音偵測區段無效。"))
            result["speech_start"] = round(first / 16000, 3)
            result["speech_end"] = round(last / 16000, 3)
            audio = audio[first:last]
            vocab = load_vocab(vocabulary, spoken)
            norm = ((lambda text: normalize_text(text, extra_keep=vocab.keep_words, spoken=spoken))
                    if vocab.keep_words else (lambda text: normalize_text(text, spoken=spoken)))
            key = get_groq_key() if asr_engine_setting() == "groq" else None
            cloud_prompt = ""
            transcribers = []
            check = lambda: self.check_cancelled(request_id)
            if key:
                cloud_prompt = cloud_asr.build_prompt(
                    vocab_module.asr_prompt_terms(vocab, budget=80, prefix=spoken.asr_prefix,
                                                  suffix=spoken.asr_suffix, sep=spoken.asr_sep), spoken)
                cloud_kwargs = {"language": language} if language else {}
                transcribers.append(CancelCheckedTranscriber(
                    pipeline.GroqTranscriber(key, log=logger.info, wav_bytes=audio_to_wav_bytes(audio),
                                             **cloud_kwargs), check))
            transcribers.append(CancelCheckedTranscriber(
                LocalMacTranscriber(self, audio, prompt, language, vocabulary, after_groq_failure=bool(key),
                                    spoken=spoken), check))
            asr = pipeline.transcribe(wav_path, transcribers=transcribers, prompt=cloud_prompt,
                                      normalize=norm, corrections=vocab.corrections,
                                      log=logger.info)
            result["asr_engine"] = asr.engine
            result["key_rejected"] = list(asr.key_rejected)
            for vendor in asr.key_rejected:
                logger.info(key_rejection.log_line(vendor, "asr"))
            raw_text = asr.text
            logger.info("ASR engine: %s", result["asr_engine"])
            result["raw_text"] = raw_text
            result["asr_latency"] = round(time.monotonic() - started, 3)
            if not raw_text:
                result["latency"] = round(time.monotonic() - started, 3)
                return result
            translate = translate_setting()  # read once per sentence: a changed setting applies to the next one
            if translate and spoken.id != languages.DEFAULT:
                # translation assumes Mandarin input: with another spoken language the setting is skipped
                logger.info("translate=%s skipped: speak=%s", translate, spoken.id)
                translate = None
            result["translate"] = translate
            polishers, disabled_warning = (self.polishers(translate, spoken) if translate or spoken.id != languages.DEFAULT
                                           else self.polishers()) if result["mode"] == "ai" else ([], None)
            processed = pipeline.process(raw_text, result["mode"], polishers=polishers, normalize=norm,
                                         vocab=vocab, clean=lambda text: clean_fillers(text, spoken), disabled_warning=disabled_warning,
                                         translate=translate, spoken=spoken)
            result["translated"] = bool(translate) and result["mode"] == "ai" and processed.polish_engine not in (
                "rules", "none")
            result["text"], result["refinement_warning"] = processed.text, processed.warning
            result["polish_engine"] = processed.polish_engine
            for vendor in processed.key_rejected:
                logger.info(key_rejection.log_line(vendor, "polish"))
                if vendor not in result["key_rejected"]:
                    result["key_rejected"].append(vendor)
            self.check_cancelled(request_id)
            result["latency"] = round(time.monotonic() - started, 3)
            logger.info("Transcription complete: mode=%s duration=%.2fs elapsed=%.2fs speak=%s",
                        result["mode"], duration, result["latency"], spoken.id)
            return result


engine = WhisperEngine()


def _rejected_of(error):
    """key_rejected for an error reply: vendors refused before the failure (see pipeline)."""
    vendors = list(getattr(error, "key_rejected", ()) or ())
    for vendor in vendors:
        logger.info(key_rejection.log_line(vendor, "error"))
    return {"key_rejected": vendors}


UI_TEXT_FIELDS = ("error", "message", "refinement_warning")  # reply fields that carry text for the user


class RequestHandler(BaseHTTPRequestHandler):
    def _send_json(self, data, status=200, localized=False):
        # Every text the UI may show goes out in the UI language. `localized`: the caller already did that (its
        # message holds model output, which must never be looked up in the table).
        if not localized:
            data = {key: tr(value, self.lang) if key in UI_TEXT_FIELDS and isinstance(value, str) else value
                    for key, value in data.items()}
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    @property
    def lang(self):
        """The UI language the app reports on every request (X-UI-Language); none means Chinese."""
        return self.headers.get("X-UI-Language")

    def do_GET(self):
        if self.path == "/custom_polish":
            return self._send_json(custom_polish_state())
        if self.path.startswith("/local_models/"):
            vendor = self.path[len("/local_models/"):]
            if vendor not in providers.local_vendors():
                return self._send_json({"error": "Not Found"}, 404)
            return self._send_json(local_models_state(vendor))
        if self.path != "/health":
            return self._send_json({"error": "Not Found"}, 404)
        self._send_json({"status": "ready" if engine.warmed else "error" if engine.warmup_error else "warming", "error": engine.warmup_error, "model": engine.model_name, "mode": engine.mode, "port": PORT, "api_version": API_VERSION, "asr": asr_engine_setting(), "polish": polish_engine_setting(), "keys": key_status(), "polish_vendors": providers.polish_options(self.lang), "key_vendors": providers.key_options(self.lang), "key_details": providers.key_details(self.lang), "custom": {"configured": all(text_processing.custom_settings())}, "translate": text_processing.translate_setting() or "off", "translate_languages": [{"id": code, "label": tr(label, self.lang)} for code, label, _ in translation.LANGUAGES], "speak": text_processing.speak_setting().id, "speak_languages": [{"id": entry.id, "label": tr(entry.label, self.lang)} for entry in languages.SPOKEN], **local_vendor_health()})

    def _key_endpoint(self, data):
        """Key endpoints: an unexpected error gets a fixed message; only its type name is logged
        (exception text could carry the key). Expected input errors (ValueError from _key_field) pass through."""
        try:
            if self.path == "/deepseek_key/check":
                key, message = providers.validate_deepseek_key(_key_field(data))
                return self._send_json({"success": True, "valid": key is not None, "message": message})
            if self.path == "/deepseek_key":
                key, message = providers.validate_deepseek_key(_key_field(data))
                if key is None:
                    return self._send_json({"success": False, "error": message}, 400)
                cloud_asr.save_key(text_processing.provider_key_file("deepseek"), key)
                refresh_keychain_presence("deepseek")
                verified, message = providers.check_deepseek_key(key, opener=KEY_CHECK_OPENER)
                return self._send_json({"success": True, "verified": verified, "message": message})
            if self.path == "/groq_key/check":
                key, message = cloud_asr.validate_groq_key(_key_field(data))
                return self._send_json({"success": True, "valid": key is not None, "message": message})
            if self.path == "/groq_key":
                key, message = cloud_asr.validate_groq_key(_key_field(data))
                if key is None:
                    return self._send_json({"success": False, "error": message}, 400)
                cloud_asr.save_key(text_processing.GROQ_KEY_FILE, key)
                refresh_keychain_presence("groq")
                verified, message = cloud_asr.check_groq_key(key, opener=KEY_CHECK_OPENER)
                return self._send_json({"success": True, "verified": verified, "message": message})
        except KeyFieldError:
            raise
        except Exception as error:
            logger.error("Key request failed: %s", type(error).__name__)
            return self._send_json({"success": False, "error": tr("金鑰處理失敗，請稍後重試。")}, 500)

    def _local_models_post(self, data):
        """POST /local_models/<vendor>: save the chosen model (400 with a message when invalid);
        POST /local_models/<vendor>/test: try it without saving.
        Only the table's local vendors exist here; any other id is 404."""
        vendor, testing = self.path[len("/local_models/"):], False
        if vendor.endswith("/test"):
            vendor, testing = vendor[:-len("/test")], True
        if vendor not in providers.local_vendors():
            return self._send_json({"error": "Not Found"}, 404)
        if testing:
            return self._send_json(local_model_test(vendor, data, self.lang), localized=True)
        model, message = providers.validate_custom_model(data.get("model"))
        if model is None:
            raise ValueError(message)
        write_config_value(providers.provider(vendor)["model_key"], model)
        return self._send_json({"success": True, "model": model})

    def _provider_key_endpoint(self, data):
        """POST /provider_key/<id>[/check] for any table vendor with a key_file: format check, or
        save to the table's key_file and verify online (when the table has a check). A vendor whose key is
        optional (custom) accepts an empty key, which deletes the stored one. Same secrecy rules as _key_endpoint."""
        vendor, check = self.path[len("/provider_key/"):], False
        if vendor.endswith("/check"):
            vendor, check = vendor[:-len("/check")], True
        entry = providers.provider(vendor)
        if entry is None or not entry.get("key_file"):
            return self._send_json({"error": "Not Found"}, 404)
        try:
            key, message = providers.validate_key(vendor, _key_field(data))
            if check:
                return self._send_json({"success": True, "valid": key is not None, "message": message})
            if key is None:
                return self._send_json({"success": False, "error": message}, 400)
            path = text_processing.provider_key_file(vendor)
            if key == "":
                try:
                    os.remove(path)
                except FileNotFoundError:
                    pass
                gone = text_processing.delete_keychain_item(entry.get("keychain_service"))
                text_processing.refresh_keychain_presence(entry.get("keychain_service"))
                if not gone:
                    return self._send_json({"success": False, "error": tr("鑰匙圈裡的金鑰刪除失敗，請到「鑰匙圈存取」手動刪除 %s。")
                                            % entry["keychain_service"]}, 500)
                return self._send_json({"success": True, "verified": None, "message": tr("已清除金鑰")})
            cloud_asr.save_key(path, key)
            refresh_keychain_presence(vendor)
            if not entry.get("check"):
                return self._send_json({"success": True, "verified": None,
                                        "message": tr("金鑰已儲存（這項服務沒有線上驗證，請用「測試」確認）")})
            verified, message = providers.check_key(vendor, key, opener=KEY_CHECK_OPENER)
            return self._send_json({"success": True, "verified": verified, "message": message})
        except KeyFieldError:
            raise
        except Exception as error:
            logger.error("Key request failed: %s", type(error).__name__)
            return self._send_json({"success": False, "error": tr("金鑰處理失敗，請稍後重試。")}, 500)

    def do_POST(self):
        # Native local client only; web pages cannot issue credential-less local jobs.
        if self.headers.get("Origin"):
            return self._send_json({"error": tr("僅接受本機原生客戶端。")}, 403)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 16384:
                raise ValueError(tr("請求大小不正確。"))
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError(tr("請求必須是 JSON 物件。"))
            request_id = data.get("request_id")
            if request_id is not None and (not isinstance(request_id, str) or not 1 <= len(request_id) <= 100):
                raise ValueError(tr("request_id 格式不正確。"))
            if self.path == "/cancel":
                if not request_id:
                    raise ValueError(tr("缺少 request_id。"))
                engine.cancel(request_id)
                return self._send_json({"success": True, "request_id": request_id})
            if self.path == "/mode":
                mode = data.get("mode")
                if mode not in MODES:
                    raise ValueError(tr("無效模式。"))
                engine.mode = mode
                return self._send_json({"success": True, "mode": mode})
            if self.path == "/asr":
                asr = data.get("asr")
                if asr not in ("groq", "local"):
                    raise ValueError(tr("辨識引擎只能是 groq 或 local。"))
                write_config_value("asr", asr)
                return self._send_json({"success": True, "asr": asr})
            if self.path == "/translate":
                translate = data.get("translate")
                if not isinstance(translate, str) or translate not in ("off",) + tuple(
                        code for code, _, _ in translation.LANGUAGES):
                    raise ValueError(tr("輸出語言只能是 off 或 %s。") % " 或 ".join(
                        code for code, _, _ in translation.LANGUAGES))
                write_config_value("translate", translate)
                return self._send_json({"success": True, "translate": translate})
            if self.path == "/speak":
                speak = data.get("speak")
                if not isinstance(speak, str) or speak not in tuple(entry.id for entry in languages.SPOKEN):
                    raise ValueError(tr("說話語言只能是 %s。") % " 或 ".join(entry.id for entry in languages.SPOKEN))
                write_config_value("speak", speak)
                return self._send_json({"success": True, "speak": speak})
            if self.path == "/polish":
                polish = data.get("polish")
                if not providers.is_valid_polish(polish):
                    raise ValueError(tr("潤飾服務只能是 %s。") % " 或 ".join(providers.polish_vendors()))
                write_config_value("polish", polish)
                return self._send_json({"success": True, "polish": polish})
            if self.path.startswith("/local_models/"):
                return self._local_models_post(data)
            if self.path == "/custom_polish":
                base_url, model = _custom_fields(data)
                if data.get("check_only"):  # the page validates everything before it writes anything
                    return self._send_json({"success": True, "base_url": base_url, "model": model})
                write_config_value("custom_url", base_url)
                write_config_value("custom_model", model)
                return self._send_json({"success": True, "base_url": base_url, "model": model})
            if self.path == "/custom_polish/test":
                return self._send_json(custom_polish_test(data, self.lang), localized=True)
            if self.path in KEY_PATHS:
                return self._key_endpoint(data)
            if self.path.startswith("/provider_key/"):
                return self._provider_key_endpoint(data)
            if self.path != "/transcribe":
                return self._send_json({"error": "Not Found"}, 404)
            mode = data.get("mode", engine.mode)
            path = data.get("wav_path")
            words = data.get("vocabulary", [])
            if mode not in MODES or not isinstance(path, str):
                raise ValueError(tr("錄音路徑或模式不正確。"))
            if not isinstance(words, list) or len(words) > 100 or any(not isinstance(w, str) or len(w) > 80 for w in words):
                raise ValueError(tr("自訂詞彙格式不正確。"))
            # no "language" field: the speak= setting decides (an explicit one is still honored for older apps)
            prompt = data.get("prompt")
            spoken = text_processing.speak_setting()
            language = data["language"] if "language" in data else spoken.whisper
            if prompt is not None and (not isinstance(prompt, str) or len(prompt) > 2000):
                raise ValueError(tr("提示內容過長或格式不正確。"))
            if language is not None and (not isinstance(language, str) or len(language) > 20):
                raise ValueError(tr("語言格式不正確。"))
            result = engine.transcribe_file(path, prompt=prompt, language=language, mode=mode, request_id=request_id, vocabulary=words,
                                          spoken=spoken)
            self._send_json({"success": True, **result, "text": with_sentence_end(result["text"], spoken)})
            if result.get("raw_text"):  # archive sidecar for scoring; written after the reply, never raises
                recording_archive.write_sidecar(path, {
                    "asr_engine": result.get("asr_engine"), "asr_text": result["raw_text"],
                    "final_text": result["text"], "mode": result["mode"],
                    "polish_engine": result.get("polish_engine"), "duration": result.get("duration"),
                    "latency": result.get("latency"), "refinement_warning": result.get("refinement_warning"),
                    "translate": result.get("translate"), "translated": result.get("translated", False),
                }, log=logger.info)
        except Cancelled:
            self._send_json({"success": False, "cancelled": True, "error": tr("本次輸入已取消。")}, 409)
        except (ValueError, FileNotFoundError, wave.Error) as error:
            self._send_json({"success": False, "error": str(error), **_rejected_of(error)}, 400)
        except RuntimeError as error:
            self._send_json({"success": False, "error": str(error), **_rejected_of(error)}, 503)
        except Exception as error:
            logger.error("Transcription request failed")
            self._send_json({"success": False, "error": tr("辨識失敗，錄音仍可重試。"), **_rejected_of(error)}, 500)

    def log_message(self, *args):
        pass


def main():
    server = ThreadingHTTPServer((HOST, PORT), RequestHandler)
    server.daemon_threads = True
    refresh_keychain_presence()
    threading.Thread(target=engine.warmup, daemon=True).start()
    logger.info("Local service listening on %s:%s", HOST, PORT)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
