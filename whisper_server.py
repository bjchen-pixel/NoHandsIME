#!/usr/bin/env python3
"""Local ASR service with responsive health/cancel endpoints and raw-text recovery."""
import io
import json
import math
import logging
import os
import threading
import time
import wave
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
from scipy.signal import resample_poly
import cloud_asr
import cloud_polish
import recording_archive
import vocabulary as vocab_module
from text_processing import (clean_filler_words, filter_asr_result, normalize_text, deepseek_clean,
                             get_groq_key, asr_engine_setting, polish_engine_setting, deepseek_enabled)
from voice_activity import SileroSpeechDetector

MODEL_NAME = "mlx-community/whisper-large-v3-turbo"
HOST = "127.0.0.1"
PORT = 50123
API_VERSION = 2
DEFAULT_PROMPT = (
    "這是一段台灣繁體中文與英文夾雜的語音，"
    "請依照實際語音內容轉寫，保留原意與數字。"
)
VOCAB_PATH = os.path.expanduser(os.environ.get("WHISPERTYPER_VOCAB", "~/.config/whispertyper/vocabulary.txt"))
GROQ_ASR_ENGINE = "groq:" + cloud_asr.DEFAULT_MODEL
GROQ_POLISH_ENGINE = "groq:" + cloud_polish.POLISH_MODEL
MODES = ("raw", "clean", "ai")  # ai = DeepSeek 雲端整理（失敗時退回規則整理）
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("WhisperServer")


def load_vocab(menu_words=None):
    """每次請求重新讀詞彙檔（不存在時用內建預設詞）；選單傳來的詞放最前面並去重。"""
    loaded = vocab_module.load_vocabulary(VOCAB_PATH, log=logger.info)
    if loaded is None:
        loaded = vocab_module.Vocabulary(list(cloud_asr.DEFAULT_VOCABULARY), [], [], [])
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


class Cancelled(Exception):
    pass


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

    def local_transcribe(self, audio, prompt=None, language="zh", vocabulary=None):
        options = {"temperature": (0., .2, .4, .6, .8, 1.),
                   "word_timestamps": True, "hallucination_silence_threshold": 2.,
                   "condition_on_previous_text": True,
                   "initial_prompt": prompt or DEFAULT_PROMPT}
        if vocabulary:
            options["initial_prompt"] += " 自訂詞彙：" + "、".join(vocabulary)
        if language:
            options["language"] = language
        decoded = self.decode(audio, **options)
        text = normalize_text(filter_asr_result(decoded))
        # 靜音／雜訊時 Whisper 偶爾把提示詞當結果念出來：整句都落在提示詞內就丟棄。
        return cloud_asr.drop_prompt_echo(text, options["initial_prompt"])

    def polish(self, raw_text, vocab):
        """ai 模式潤飾；回傳 (text, warning, engine)。失敗一律退回規則整理，仍可直接使用。"""
        def rules(warning):
            return clean_filler_words(raw_text), warning, "rules"
        if len(raw_text.strip()) < 3:
            return raw_text, None, "rules"
        if not deepseek_enabled():
            return rules("DeepSeek 已在設定中關閉，只做規則整理。")
        if polish_engine_setting() == "deepseek":
            cleaned, warning = deepseek_clean(raw_text)
            return (rules(warning) if warning else (cleaned, None, "deepseek"))
        key = get_groq_key()
        if not key:
            return rules("找不到 Groq 金鑰，已改用規則整理。")
        cleaned = cloud_polish.groq_polish(raw_text, key, vocab=vocab, log=logger.info)
        if cleaned is None:
            return rules("Groq 潤飾未回應，已改用規則整理。")
        return cleaned, None, GROQ_POLISH_ENGINE

    def warmup(self):
        try:
            with self.lock:
                self.speech_detector(np.zeros(512, dtype=np.float32))
                self.decode(np.zeros(16000, dtype=np.float32), language="zh", temperature=0.0)
                self.warmed = True
                self.warmup_error = None
            logger.info("ASR ready")
        except Exception:
            self.warmup_error = "模型載入失敗，請檢查本機模型與 Python 環境。"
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

    def transcribe_file(self, wav_path, prompt=None, language="zh", mode=None, request_id=None, vocabulary=None):
        self.check_cancelled(request_id)
        if not self.warmed:
            raise RuntimeError(self.warmup_error or "模型仍在準備中，請稍後重試。")
        with self.lock:
            self.check_cancelled(request_id)
            started = time.monotonic()
            if not os.path.isfile(wav_path):
                raise FileNotFoundError("找不到這段錄音，請重新錄製。")
            if os.path.getsize(wav_path) > 100 * 1024 * 1024:
                raise ValueError("錄音過大，請分段輸入。")
            with wave.open(wav_path, "rb") as source:
                frames, rate = source.getnframes(), source.getframerate()
                channels, width = source.getnchannels(), source.getsampwidth()
                if width not in (2, 3, 4) or channels < 1 or rate not in (16000, 44100, 48000):
                    raise ValueError("請使用 16／44.1／48 kHz、16／24／32-bit PCM WAV 錄音。")
                body = source.readframes(frames)
            duration = frames / rate
            result = {"text": "", "raw_text": "", "mode": mode or self.mode, "duration": round(duration, 2), "latency": 0, "request_id": request_id, "refinement_warning": None, "polish_engine": "none"}
            if duration < 0.25 or not body:
                return result
            if len(body) != frames * channels * width:
                raise ValueError("錄音未完整儲存，請重新錄製。")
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
                raise ValueError("語音偵測區段無效。")
            result["speech_start"] = round(first / 16000, 3)
            result["speech_end"] = round(last / 16000, 3)
            audio = audio[first:last]
            vocab = load_vocab(vocabulary)
            key = get_groq_key() if asr_engine_setting() == "groq" else None
            raw_text = None
            if key:
                cloud_prompt = cloud_asr.build_prompt(vocab_module.asr_prompt_terms(vocab, budget=80))
                cloud_kwargs = {"language": language} if language else {}
                cloud = cloud_asr.groq_transcribe(wav_path, key, prompt=cloud_prompt, log=logger.info,
                                                  wav_bytes=audio_to_wav_bytes(audio), **cloud_kwargs)
                self.check_cancelled(request_id)
                if cloud is not None:
                    raw_text = cloud_asr.drop_prompt_echo(normalize_text(filter_asr_result(cloud)), cloud_prompt)
                    result["asr_engine"] = GROQ_ASR_ENGINE
            if raw_text is None:
                result["asr_engine"] = "local(fallback)" if key else "local"
                raw_text = self.local_transcribe(audio, prompt, language, vocabulary)
                self.check_cancelled(request_id)
            raw_text, _ = vocab_module.apply_corrections(raw_text, vocab.corrections)
            logger.info("ASR engine: %s", result["asr_engine"])
            result["raw_text"] = raw_text
            result["asr_latency"] = round(time.monotonic() - started, 3)
            if not raw_text:
                result["latency"] = round(time.monotonic() - started, 3)
                return result
            if result["mode"] == "ai":
                cleaned, warning, result["polish_engine"] = self.polish(raw_text, vocab)
                result["text"], result["refinement_warning"] = normalize_text(cleaned), warning
            elif result["mode"] == "clean":
                result["text"] = clean_filler_words(raw_text)
            else:
                result["text"] = raw_text
            self.check_cancelled(request_id)
            result["latency"] = round(time.monotonic() - started, 3)
            logger.info("Transcription complete: mode=%s duration=%.2fs elapsed=%.2fs", result["mode"], duration, result["latency"])
            return result


engine = WhisperEngine()


class RequestHandler(BaseHTTPRequestHandler):
    def _send_json(self, data, status=200):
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

    def do_GET(self):
        if self.path != "/health":
            return self._send_json({"error": "Not Found"}, 404)
        self._send_json({"status": "ready" if engine.warmed else "error" if engine.warmup_error else "warming", "error": engine.warmup_error, "model": engine.model_name, "mode": engine.mode, "port": PORT, "api_version": API_VERSION})

    def do_POST(self):
        # Native local client only; web pages cannot issue credential-less local jobs.
        if self.headers.get("Origin"):
            return self._send_json({"error": "僅接受本機原生客戶端。"}, 403)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 16384:
                raise ValueError("請求大小不正確。")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("請求必須是 JSON 物件。")
            request_id = data.get("request_id")
            if request_id is not None and (not isinstance(request_id, str) or not 1 <= len(request_id) <= 100):
                raise ValueError("request_id 格式不正確。")
            if self.path == "/cancel":
                if not request_id:
                    raise ValueError("缺少 request_id。")
                engine.cancel(request_id)
                return self._send_json({"success": True, "request_id": request_id})
            if self.path == "/mode":
                mode = data.get("mode")
                if mode not in MODES:
                    raise ValueError("無效模式。")
                engine.mode = mode
                return self._send_json({"success": True, "mode": mode})
            if self.path != "/transcribe":
                return self._send_json({"error": "Not Found"}, 404)
            mode = data.get("mode", engine.mode)
            path = data.get("wav_path")
            words = data.get("vocabulary", [])
            if mode not in MODES or not isinstance(path, str):
                raise ValueError("錄音路徑或模式不正確。")
            if not isinstance(words, list) or len(words) > 100 or any(not isinstance(w, str) or len(w) > 80 for w in words):
                raise ValueError("自訂詞彙格式不正確。")
            prompt, language = data.get("prompt"), data.get("language", "zh")
            if prompt is not None and (not isinstance(prompt, str) or len(prompt) > 2000):
                raise ValueError("提示內容過長或格式不正確。")
            if language is not None and (not isinstance(language, str) or len(language) > 20):
                raise ValueError("語言格式不正確。")
            result = engine.transcribe_file(path, prompt=prompt, language=language, mode=mode, request_id=request_id, vocabulary=words)
            self._send_json({"success": True, **result})
            if result.get("raw_text"):  # archive sidecar for scoring; written after the reply, never raises
                recording_archive.write_sidecar(path, {
                    "asr_engine": result.get("asr_engine"), "asr_text": result["raw_text"],
                    "final_text": result["text"], "mode": result["mode"],
                    "polish_engine": result.get("polish_engine"), "duration": result.get("duration"),
                    "latency": result.get("latency"), "refinement_warning": result.get("refinement_warning"),
                }, log=logger.info)
        except Cancelled:
            self._send_json({"success": False, "cancelled": True, "error": "本次輸入已取消。"}, 409)
        except (ValueError, FileNotFoundError, wave.Error) as error:
            self._send_json({"success": False, "error": str(error)}, 400)
        except RuntimeError as error:
            self._send_json({"success": False, "error": str(error)}, 503)
        except Exception:
            logger.error("Transcription request failed")
            self._send_json({"success": False, "error": "辨識失敗，錄音仍可重試。"}, 500)

    def log_message(self, *args):
        pass


def main():
    server = ThreadingHTTPServer((HOST, PORT), RequestHandler)
    server.daemon_threads = True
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
