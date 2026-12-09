"""WhisperTyper for Windows: wires the tested policies to Win32, audio, ASR and UI.

Threads:
  main      Tk UI loop (status pill, result window, key dialog)
  hook      WH_KEYBOARD_LL hook + message loop (decides fast, never blocks)
  control   serialises hotkey actions (start/stop recording)
  worker    one per utterance: transcribe -> pipeline -> paste / window
  tray      pystray (detached)
"""
import ctypes
import logging
import os
import queue
import subprocess
import sys
import threading
import time
import urllib.request
from ctypes import wintypes

from . import config, gpu, pipeline, winio

gpu.register_cuda_dlls()  # before anything imports ctranslate2
from .hotkey_policy import RightAltPolicy
from .output_policy import after_paste, before_paste
from .recorder import SAMPLE_RATE, Recorder
from .session import Session, build_reload_command, parse_wait_pid

import cloud_polish  # repo-root shared (custom service 「測試」)
import key_rejection  # repo-root shared (401/403 notice helper)
import providers  # repo-root shared (vendor table, key format check and verification)
import speech_gate  # repo-root shared silence gate
import translation  # repo-root shared (translate output)
from text_processing import filter_asr_result  # repo-root shared rules

HOTWORDS = os.environ.get(
    "WHISPERTYPER_HOTWORDS", "VS Code, GitHub, bug, Python, Windows, SSH, Linux, API")
MODE_LABELS = {"raw": "原文（只轉繁體）", "clean": "本機去贅詞", "ai": "AI 整理"}


def polish_menu_label(vendor):
    """Tray text for the AI polish mode: names the vendor from the table (Groq Qwen if unknown)."""
    labels = {o["id"]: o["label"] for o in providers.polish_options()}
    return "AI 整理（%s）" % labels.get(vendor, "Groq Qwen")


class ProvidersAdapter:
    """What the 「服務與金鑰…」 window may do (ui.UI.show_providers). Never holds key text."""

    def __init__(self, app):
        self.app = app
        self.verified = {}  # vendor -> True/False/None learned this run

    def state(self):
        verified = dict(self.verified)
        for vendor in self.app.rejected_vendors():
            verified[vendor] = False
        return {"asr": config.get_asr(), "polish": config.get_polish(),
                "keys": config.key_status(), "verified": verified,
                "polish_options": providers.polish_options(), "key_options": providers.key_options(),
                "custom": self._custom_state(), **self._local_state()}

    @staticmethod
    def _local_state():
        models = {vendor: config.get_local_model(vendor) for vendor in providers.local_vendors()}
        return {vendor: {"configured": bool(model), "model": model or ""} for vendor, model in models.items()}

    def _custom_state(self):
        custom = self.custom_settings()
        custom["configured"] = bool(custom["base_url"] and custom["model"])
        return custom

    def select_asr(self, engine):
        self.app._set_asr(engine)

    def select_polish(self, engine):
        self.app._set_polish(engine)

    @staticmethod
    def validate_key(vendor, raw):
        return providers.validate_key(vendor, raw)

    @staticmethod
    def key_hint(vendor):
        """The table's key hint for the dialog, in parentheses ("" when the vendor has none)."""
        details = providers.key_details().get(vendor, {})
        return "（%s）" % details["key_hint"] if details.get("key_hint") else ""

    def save_and_verify_key(self, vendor, raw, done):
        name = {o["id"]: o["label"] for o in providers.key_options()}.get(vendor, vendor)

        def finished(verified, message):
            self.verified[vendor] = verified
            title = {True: "%s 金鑰已儲存，可以使用" % name, False: "%s 金鑰沒有生效" % name,
                     None: "%s 金鑰已儲存，尚未驗證" % name}[verified]
            self.app.notify(title, message)
            self.app._refresh_tray()
            done(verified, message)
        self.app.save_and_verify_key(vendor, raw, finished)


    # ---- local polish vendors (Ollama, LM Studio), for their pages ----
    def local_models(self, vendor):
        """{"running", "models", "model"}: what the vendor offers now plus the saved choice ("" if none).
        Blocks for up to about a second per probe: call it off the UI thread."""
        detected = providers.detect_local_models(vendor, opener=self.app.key_check_opener)
        return {**detected, "model": config.get_local_model(vendor) or ""}

    @staticmethod
    def save_local_model(vendor, model):
        """Validate and save the chosen model: (ok, message). Nothing is saved when not ok."""
        try:
            config.set_local_model(vendor, model)
        except ValueError as error:
            return False, str(error)
        except OSError:
            log.info("local model write failed")
            return False, "設定寫入失敗，請確認設定資料夾可以寫入。"
        return True, "已儲存"

    def save_local_page(self, vendor, model):
        """The local page's 「儲存」: (ok, message). Save the model, then select the vendor as polish;
        when the save fails nothing changes."""
        ok, message = self.save_local_model(vendor, model)
        if not ok:
            return False, message
        self.select_polish(vendor)
        return True, ""

    def test_local(self, vendor, model, done):
        """The 「測試」 button: polish one fixed sentence on a background thread, then done(ok, message)
        (the polished sentence, or the reason). done may run on a worker thread."""
        def run():
            done(*cloud_polish.test_local(vendor, model, opener=self.app.key_check_opener))
        self.app.spawn(run)

    # ---- custom (OpenAI-compatible) polish service, for the custom page ----
    @staticmethod
    def custom_settings():
        """{"base_url", "model", "has_key"}: what is saved ("" when unset). Never the key."""
        base_url, model = config.get_custom_settings()
        return {"base_url": base_url or "", "model": model or "",
                "has_key": bool(config.get_provider_key("custom"))}

    @staticmethod
    def save_custom(base_url, model):
        """Validate and save the address: (ok, message). Nothing is saved when not ok."""
        try:
            config.set_custom(base_url, model)
        except ValueError as error:
            return False, str(error)
        except OSError:
            log.info("custom settings write failed")
            return False, "自訂設定寫入失敗，請確認設定資料夾可以寫入。"
        return True, "已儲存"

    def save_custom_key(self, raw):
        """Save the optional key, or clear it when empty: (ok, message). Never echoes the key."""
        key, message = providers.validate_key("custom", raw)
        if key is None:
            return False, message
        try:
            if key:
                config.save_provider_key("custom", key)
            else:
                config.clear_provider_key("custom")
        except Exception:
            log.info("key save failed: custom")
            return False, ("金鑰清除失敗，請到 Windows 認證管理員或設定資料夾手動刪除" if not key
                           else "金鑰儲存失敗，請再試一次")
        self.app._key_saved("custom")
        return True, message

    def save_custom_page(self, base_url, model, typed_key, cleared):
        """The page's 「儲存」: (ok, message). Validate everything first, then write the key change,
        then the address, then select custom as polish. A failure leaves everything after it untouched."""
        action, key = providers.custom_key_action(typed_key, cleared)
        for checked, problem in (providers.validate_custom_url(base_url), providers.validate_custom_model(model)):
            if checked is None:
                return False, problem
        if action == "set":
            checked, problem = providers.validate_key("custom", key)
            if checked is None:
                return False, problem
        if action != "keep":
            ok, message = self.save_custom_key(key or "")
            if not ok:
                return False, message
        ok, message = self.save_custom(base_url, model)
        if not ok:
            return False, message
        self.select_polish("custom")
        return True, ""

    def test_custom(self, base_url, key, model, done):
        """The 「測試」 button: polish one fixed sentence on a background thread, then
        done(ok, message) (message is the polished sentence, or the reason). key None means the
        stored key, "" means no key. done may run on a worker thread; the key is never in a message."""
        def run():
            if key is None:
                ok, message, note = cloud_polish.test_custom_stored(
                    base_url, model, config.get_custom_settings()[0], config.get_provider_key("custom"),
                    opener=self.app.key_check_opener)
            else:
                checked, problem = providers.validate_key("custom", key)
                if checked is None:
                    done(False, problem)
                    return
                ok, message = cloud_polish.test_custom(base_url, checked, model, opener=self.app.key_check_opener)
                note = None
            if note:
                message += "\n" + note
            done(ok, message)
        self.app.spawn(run)


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "WhisperTyper"

log = logging.getLogger("whispertyper")
SPEECH_DETECTOR = speech_gate.faster_whisper_detector  # patched in tests


def _setup_logging():
    os.makedirs(config.config_dir(), exist_ok=True)
    handler = logging.FileHandler(os.path.join(config.config_dir(), "whispertyper.log"), encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])


SYNCHRONIZE = 0x00100000


def _wait_for_process_exit(pid, timeout=10.0):
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
    if not handle:
        return
    try:
        kernel32.WaitForSingleObject(handle, int(timeout * 1000))
    finally:
        kernel32.CloseHandle(handle)


def _single_instance(reloading=False):
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    deadline = time.monotonic() + (5.0 if reloading else 0.0)
    while True:
        handle = kernel32.CreateMutexW(None, False, "Local\\WhisperTyper.SingleInstance")
        if ctypes.get_last_error() != 183:  # ERROR_ALREADY_EXISTS
            return handle
        kernel32.CloseHandle(handle)
        if time.monotonic() >= deadline:
            ctypes.windll.user32.MessageBoxW(None, "WhisperTyper 已經在執行（看右下角系統匣）。", "WhisperTyper", 0x40)
            sys.exit(0)
        time.sleep(0.05)


class App:
    def __init__(self):
        from .ui import UI
        self.ui = UI()
        self.session = Session()
        self.session_lock = threading.Lock()
        self.policy = RightAltPolicy()
        self.recorder = Recorder()
        self.actions = queue.Queue()
        self.model = None
        self.model_ready = threading.Event()
        self.model_error = None
        self.tray = None
        self._warned = set()
        self.key_notices = key_rejection.KeyRejectionNotices()
        self._rejected = set()
        self.spawn = lambda fn: threading.Thread(target=fn, daemon=True).start()
        self.key_check_opener = urllib.request.urlopen
        self.engine = "載入中…"
        self.hook = winio.KeyboardHook(self._on_key)

    # ------------------------------------------------------------------ model
    def _load_model(self):
        try:
            import numpy as np
            from faster_whisper import WhisperModel
            from .engine_policy import candidates, describe, load_first

            from faster_whisper.utils import download_model

            def model_path(name):
                """Local folder for the model; downloads only when it is not cached.

                Resolved separately from construction so a CUDA failure while building
                the model is never mistaken for "not cached" (no bogus download/network).
                """
                if os.path.isdir(name):
                    return name
                try:
                    return download_model(name, local_files_only=True)
                except Exception:
                    log.info("model %s not cached, downloading", name)
                    self.notify("正在下載辨識模型", "%s，第一次需要幾分鐘。" % name)
                    return download_model(name)

            def factory(candidate):
                return WhisperModel(model_path(candidate.model), device=candidate.device,
                                    compute_type=candidate.compute_type,
                                    cpu_threads=min(8, os.cpu_count() or 4))

            def warmup(model):
                # A missing cuBLAS/cuDNN only fails at the first transcription.
                list(model.transcribe(np.zeros(16000, dtype=np.float32), language="zh")[0])

            t = time.time()
            compute_types = gpu.cuda_compute_types()
            log.info("cuda compute types: %s", sorted(compute_types) if compute_types else compute_types)
            cands = candidates(gpu.cuda_device_count(), os.environ, cuda_compute_types=compute_types)
            # Low priority while loading so a login-time start doesn't compete with boot.
            _set_priority(BELOW_NORMAL_PRIORITY_CLASS)
            try:
                self.model, chosen, failures = load_first(cands, factory, warmup)
            finally:
                _set_priority(NORMAL_PRIORITY_CLASS)
            for candidate, message in failures:
                log.warning("engine %s failed: %s", describe(candidate), message)
            if failures:
                gpu_failed = any(c.device == "cuda" for c, _m in failures)
                self.notify("顯示卡無法使用" if gpu_failed else "辨識模型無法載入",
                            "已改用 %s 辨識。" % describe(chosen))
            self.engine = describe(chosen)
            log.info("engine %s ready in %.1fs", self.engine, time.time() - t)
            self._refresh_tray()
        except Exception as error:
            self.model_error = error
            log.exception("model load failed")
            self.notify("辨識模型載入失敗", str(error))
        finally:
            self.model_ready.set()

    def _decode_local_segments(self, audio):
        self.model_ready.wait()
        if self.model is None:
            return None
        segments, _info = self.model.transcribe(
            audio, language="zh", beam_size=5, vad_filter=True, hotwords=HOTWORDS,
            condition_on_previous_text=False, no_speech_threshold=0.5, log_prob_threshold=-1.0)
        return list(segments)

    def transcribe(self, audio):
        segments = self._decode_local_segments(audio) or []
        decoded = {"segments": [
            {"text": s.text, "avg_logprob": s.avg_logprob, "compression_ratio": s.compression_ratio,
             "no_speech_prob": s.no_speech_prob} for s in segments]}
        return filter_asr_result(decoded)

    # ----------------------------------------------------------------- hotkey
    def _on_key(self, vk, down, injected):
        decision = self.policy.on_key(vk, down, injected, recording=self.session.state == "recording")
        if decision.action:
            self.actions.put(decision.action)
        if decision.send_mask:
            # Swallow the real release and replay "mask, release" (see winio).
            winio.send_mask_then_release(vk)
            return True
        return decision.suppress

    def _control_loop(self):
        while True:
            action = self.actions.get()
            try:
                if action == "toggle":
                    self._toggle()
                elif action == "cancel":
                    self._cancel()
                elif action == "quit":
                    return
            except Exception:
                log.exception("action %s failed", action)

    def _toggle(self):
        with self.session_lock:
            result = self.session.toggle(time.monotonic())
        if result == "start":
            try:
                self.recorder.start(on_first_audio=self._play_ready_cue)
            except Exception as error:
                log.exception("microphone failed")
                with self.session_lock:
                    self.session.cancel()
                self.notify("無法開啟麥克風", str(error))
                return
            self.ui.call(self.ui.show_status, "recording")
            self._refresh_tray()
            log.info("recording started | %s", winio.describe_focus())
        elif result == "too_short":
            self.recorder.stop()
            self.ui.call(self.ui.show_status, None)
            self._refresh_tray()
        elif result == "transcribe":
            # Session is busy now; every path below must reach session.finish().
            started = False
            try:
                audio = self.recorder.stop()
                self.ui.call(self.ui.show_status, "busy")
                self._refresh_tray()
                threading.Thread(target=self._work, args=(audio,), daemon=True).start()
                started = True
            except Exception as error:
                log.exception("stopping recording failed")
                self.notify("錄音結束失敗", str(error))
            finally:
                if not started:
                    with self.session_lock:
                        self.session.finish()
                    self.ui.call(self.ui.show_status, None)
        elif result == "busy_notice":
            self.notify("WhisperTyper", "還在辨識上一段，請稍候")

    def _play_ready_cue(self):
        """Soft system sound once the microphone delivers audio: "you can speak now".
        Called on the audio thread; SND_ASYNC returns at once. No sound file → silent."""
        import winsound
        path = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Media", "Speech On.wav")
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)

    def _cancel(self):
        with self.session_lock:
            result = self.session.cancel()
        if result == "cancelled":
            self.recorder.stop()
            self.ui.call(self.ui.show_status, None)
            self._refresh_tray()

    # ----------------------------------------------------------------- worker
    def _work(self, audio):
        stage = "asr"
        try:
            if len(audio) < SAMPLE_RATE * 0.2:
                self.ui.call(self.ui.show_status, None)
                self.notify("WhisperTyper", "沒有錄到聲音，請檢查麥克風")
                return
            asr_setting = config.get_asr()
            groq_key = config.get_groq_key() if asr_setting != "local" else None
            if asr_setting == "local" or not groq_key:
                self.model_ready.wait()
                if self.model is None:
                    self.ui.call(self.ui.show_status, None)
                    self.notify("辨識模型無法使用", str(self.model_error))
                    return
            vocab_path = config.vocabulary_path()
            t = time.time()
            asr = pipeline.transcribe(
                audio, asr=asr_setting, groq_key=groq_key,
                local_decode=self._decode_local_segments,
                vocab_path=vocab_path, log=log.info,
                speech_detector=SPEECH_DETECTOR)
            asr_elapsed = time.time() - t
            log.info("%s", pipeline.format_asr_log(len(audio) / SAMPLE_RATE, asr, asr_elapsed))
            for vendor in asr.key_rejected:
                self._notify_key_rejected(vendor, "asr")
            if asr.gate is not None and asr.gate.reason == "detector_error":
                log.info("%s", pipeline.format_gate_log(asr.gate))  # VAD broken: RMS-only
            if asr.gate is not None and not asr.gate.send:
                log.info("%s", pipeline.format_gate_log(asr.gate))
                self.ui.call(self.ui.show_status, None)
                self.notify("WhisperTyper", "未偵測到語音")
                return
            if asr.engine is None:
                self.ui.call(self.ui.show_status, None)
                self.notify("辨識模型無法使用", str(self.model_error or "雲端與本機辨識皆失敗"))
                return
            if not asr.text:
                self.ui.call(self.ui.show_status, None)
                self.notify("WhisperTyper", "沒有聽到內容")
                return
            mode = config.get_mode()
            polish_setting = config.get_polish()
            translate = config.get_translate()  # once per sentence: a changed setting applies to the next one
            polish_info = {}
            stage = "polish"
            t = time.time()
            text, warning = pipeline.process(
                asr.text, mode,
                polish=polish_setting,
                groq_key_provider=config.get_groq_key,
                key_for=config.get_provider_key,
                custom_settings=config.get_custom_settings,
                local_model=config.get_local_model,
                key_provider=config.get_key,
                deepseek_enabled=config.deepseek_enabled(),
                vocab=asr.vocab,
                already_normalized=True,
                info=polish_info,
                log=log.info,
                **({"translate": translate} if translate else {}))
            polish_elapsed = time.time() - t
            log.info("%s", pipeline.format_polish_log(
                mode, text, polish_elapsed, polish_info.get("polish_engine", "none"), warning))
            for vendor in polish_info.get("key_rejected", ()):
                self._notify_key_rejected(vendor, "polish")
                warning = None  # the key notice replaces the repeating fallback warning
            if asr.fallback and not asr.key_rejected:
                asr_notice = "Groq 雲端辨識未回應，已改用本機辨識。"
                warning = (asr_notice + " " + warning) if warning else asr_notice
            self.ui.call(self.ui.show_status, None)
            self.output(text, warning)
        except Exception as error:
            log.exception("transcription failed")
            # A crash after a rejection (e.g. local fallback failing) must not hide the bad key.
            for vendor in getattr(error, "key_rejected", ()):
                self._notify_key_rejected(vendor, stage)
            self.ui.call(self.ui.show_status, None)
            self.notify("WhisperTyper 錯誤", str(error))
        finally:
            with self.session_lock:
                self.session.finish()
            self._refresh_tray()

    def output(self, text, warning):
        copied = winio.set_clipboard(text)
        if copied:
            time.sleep(0.15)
        # Observe the destination after clipboard publication, immediately
        # before dispatch; never reactivate a previous window.
        focus = winio.probe_focus()
        action, reason = before_paste(focus)
        log.info("focus=%s -> %s | copied=%s %s", focus, action, copied, winio.describe_focus())
        if action == "paste" and copied:
            sent = winio.send_ctrl_v()
            log.info("ctrl+v sent=%s", sent)
            action, reason = after_paste(sent)
        elif action == "paste":
            action, reason = "window", "無法寫入剪貼簿"
        if action == "window":
            if not copied:
                reason += "（剪貼簿也寫入失敗，請在視窗內手動複製）"
            self.ui.call(self.ui.show_result, text, reason, warning)
        elif warning and self._should_warn(warning):
            title = ("已貼上中文（翻譯失敗）" if translation.FAILED_WARNING in warning
                     else "已貼上（規則整理）")
            self.notify(title, warning)

    # Setup states (no key / DeepSeek off) would repeat on every utterance:
    # tell the user once per run. Transient failures (timeout, odd result) always show.
    ONCE_PER_RUN = ("找不到 DeepSeek 金鑰", "AI 潤飾已在設定中關閉", "找不到 Groq 金鑰")

    def _should_warn(self, warning):
        if not warning.startswith(self.ONCE_PER_RUN):
            return True
        if warning in self._warned:
            return False
        self._warned.add(warning)
        return True

    def _notify_key_rejected(self, vendor, stage):
        """Key refused (401/403): tray notice once per vendor per run (reset when the key is saved)."""
        log.info("%s", key_rejection.log_line(vendor, stage))
        self._rejected.add(vendor)
        if self.key_notices.should_notify(vendor):
            self.notify("WhisperTyper", key_rejection.message(vendor, stage))

    # ------------------------------------------------------------------- tray
    def notify(self, title, message):
        log.info("notify: %s", title)
        if self.tray is not None:
            try:
                self.tray.notify(message or " ", title)
            except Exception:
                pass

    def _icon_image(self):
        from PIL import Image, ImageDraw
        color = {"recording": "#c62828", "busy": "#f9a825"}.get(self.session.state, "#1565c0")
        image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.ellipse((2, 2, 62, 62), fill=color)
        draw.rounded_rectangle((24, 12, 40, 38), radius=8, fill="white")
        draw.arc((16, 22, 48, 46), start=0, end=180, fill="white", width=4)
        draw.line((32, 46, 32, 54), fill="white", width=4)
        if config.get_translate():  # translate mode: a green corner dot (the tooltip names the language)
            draw.ellipse((40, 40, 63, 63), fill="#2e7d32", outline="white", width=3)
        return image

    def _refresh_tray(self):
        if self.tray is not None:
            try:
                self.tray.icon = self._icon_image()
                self.tray.title = self._tray_title()
                self.tray.update_menu()
            except Exception:
                log.exception("tray refresh failed")

    def _build_tray(self):
        import pystray
        item, menu = pystray.MenuItem, pystray.Menu

        def mode_label(mode):
            if mode == "ai":  # the AI mode names the vendor it will use
                return lambda _i: polish_menu_label(config.get_polish())
            return MODE_LABELS[mode]

        def mode_item(mode):
            return item(mode_label(mode), lambda _i, _m: self._set_mode(mode),
                        checked=lambda _i: config.get_mode() == mode, radio=True)

        def translate_item(value, label):
            return item(label, lambda _i, _m: self._set_translate(value),
                        checked=lambda _i: (config.get_translate() or "off") == value, radio=True)

        def translate_usable(_i=None):
            # Translation rides on AI polishing: only in AI mode with cloud polishing allowed.
            return config.get_mode() == "ai" and config.deepseek_enabled()

        translate_menu = menu(translate_item("off", "關閉"), *[
            translate_item(code, "翻成" + name) for code, name, _native in translation.LANGUAGES])

        return pystray.Icon("WhisperTyper", self._icon_image(), self._tray_title(), menu(
            item("右 Alt：開始／結束錄音　Esc：取消", None, enabled=False),
            item(lambda _i: "辨識引擎：" + pipeline.describe_active_asr(
                config.get_asr(), bool(config.get_groq_key()), self.engine), None, enabled=False),
            menu.SEPARATOR,
            mode_item("raw"), mode_item("clean"), mode_item("ai"),
            item(lambda _i: config.translate_menu_label(config.get_translate() or "off") if translate_usable()
                 else "翻譯輸出（需選 AI 整理並允許雲端 AI 潤飾）", translate_menu, enabled=translate_usable),
            menu.SEPARATOR,
            item("允許雲端 AI 潤飾", lambda _i, _m: self._toggle_deepseek(),
                 checked=lambda _i: config.deepseek_enabled()),
            item("服務與金鑰…", lambda _i, _m: self.ui.call(self.ui.show_providers, self.providers_adapter)),
            item("自訂詞彙…", lambda _i, _m: self._open_vocabulary()),
            item("開機自動啟動", lambda _i, _m: self._toggle_autostart(),
                 checked=lambda _i: self._autostart_enabled()),
            item("開啟記錄檔", lambda _i, _m: os.startfile(os.path.join(config.config_dir(), "whispertyper.log"))),
            menu.SEPARATOR,
            item("重啟並載入程式", lambda _i, _m: self.reload_app(),
                 enabled=lambda _i: self.can_reload()),
            item("結束", lambda _i, _m: self.quit()),
        ))

    def _set_mode(self, mode):
        config.set_mode(mode)
        self._refresh_tray()

    def _set_translate(self, value):
        config.set_translate(value)
        self._refresh_tray()

    @staticmethod
    def _tray_title():
        """Tooltip; names the output language while translating so it is never left on unnoticed."""
        badge = config.translate_badge(config.get_translate() or "off")
        return "WhisperTyper · 右 Alt 開始／結束" + (" · 翻譯 " + badge if badge else "")

    def _set_asr(self, engine):
        config.set_asr(engine)
        self._refresh_tray()

    def _set_polish(self, engine):
        config.set_polish(engine)
        self._refresh_tray()

    def _open_vocabulary(self):
        """Same as Linux/Mac 「自訂詞彙…」: create the file from the template if missing, then open it."""
        try:
            path = config.ensure_vocabulary_file()
            os.startfile(path)
            self.notify("自訂詞彙", "改完存檔，下一句就生效（不用重啟）。")
        except OSError as error:
            log.warning("open vocabulary failed: %s", type(error).__name__)
            self.notify("無法開啟詞彙檔", config.vocabulary_path())

    def _toggle_deepseek(self):
        config.set_deepseek(not config.deepseek_enabled())
        self._refresh_tray()

    def _save_groq_key(self, raw_key):
        cleaned = "".join((raw_key or "").split())
        half = len(cleaned) // 2
        if len(cleaned) % 2 == 0 and cleaned.startswith("gsk_") and cleaned[:half] == cleaned[half:]:
            cleaned = cleaned[:half]
        try:
            config.save_groq_key(cleaned)
            self._key_saved("groq")
            self.notify("Groq 金鑰已儲存", "存在 Windows 認證管理員（WhisperTyper）。")
            self._refresh_tray()
        except Exception as error:
            self.notify("金鑰儲存失敗", str(error))

    def _key_saved(self, vendor):
        """A new key is stored: re-arm the rejection notice and forget the old rejection."""
        self.key_notices.reset(vendor)
        self._rejected.discard(vendor)

    @property
    def providers_adapter(self):
        # Lazy: tests build App without __init__; the window keeps one adapter per run.
        if "_providers_adapter" not in self.__dict__:
            self._providers_adapter = ProvidersAdapter(self)
        return self._providers_adapter

    def rejected_vendors(self):
        """Vendors whose key was refused (401/403) this run and not replaced since."""
        return sorted(self._rejected)

    def save_and_verify_key(self, vendor, raw, done):
        """Validate, store in Credential Manager, then verify online on a background thread.

        done(verified, message): True / False / None (could not reach the vendor). An invalid or
        unstorable key calls done(False, message) at once without touching stored state. The key
        is never logged, notified or put in a message. done may run on a worker thread."""
        key, message = providers.validate_key(vendor, raw)
        if key is None:
            done(False, message)
            return
        try:
            config.save_provider_key(vendor, key)
        except Exception:
            log.info("key save failed: %s", vendor)
            done(False, "金鑰儲存失敗，請再試一次")
            return
        self._key_saved(vendor)

        def verify():
            verified, text = providers.check_key(vendor, key, opener=self.key_check_opener)
            if verified is False:
                self._rejected.add(vendor)
            done(verified, text)
        self.spawn(verify)

    def _save_key(self, key):
        try:
            config.save_key(key)
            self._key_saved("deepseek")
            self.notify("DeepSeek 金鑰已儲存", "存在 Windows 認證管理員（WhisperTyper）。")
        except Exception as error:
            self.notify("金鑰儲存失敗", str(error))

    # -------------------------------------------------------------- autostart
    @staticmethod
    def _launch_command():
        # The base interpreter's pythonw.exe (no console). uv's venv launcher would
        # re-exec the console python.exe and open a terminal window; WhisperTyper.pyw
        # adds the venv packages itself.
        pythonw = os.path.join(sys.base_prefix, "pythonw.exe")
        entry = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "WhisperTyper.pyw")
        return '"%s" "%s"' % (pythonw, entry)

    def _autostart_enabled(self):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                return winreg.QueryValueEx(key, RUN_NAME)[0] == self._launch_command()
        except OSError:
            return False

    def _toggle_autostart(self):
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if self._autostart_enabled():
                winreg.DeleteValue(key, RUN_NAME)
            else:
                winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, self._launch_command())
        self._refresh_tray()

    # -------------------------------------------------------------------- run
    def can_reload(self):
        with self.session_lock:
            return self.session.can_reload()

    def reload_app(self):
        if not self.can_reload():
            return
        entry = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "WhisperTyper.pyw")
        cmd, flags = build_reload_command(
            sys.base_prefix, entry, os.getpid(), fallback_executable=sys.executable)
        try:
            subprocess.Popen(cmd, cwd=os.path.dirname(entry), creationflags=flags, close_fds=True)
        except OSError as error:
            log.exception("reload launch failed")
            self.notify("無法重新啟動", str(error))
            return
        log.info("reloading into new process (old pid=%d)", os.getpid())
        self.quit()

    def quit(self):
        self.actions.put("quit")
        self.hook.stop()
        if self.tray is not None:
            self.tray.stop()
        self.ui.call(self.ui.quit)

    def run(self):
        threading.Thread(target=self._load_model, daemon=True).start()
        threading.Thread(target=self._control_loop, daemon=True).start()
        threading.Thread(target=self.hook.run, daemon=True, name="hook").start()
        _wait_for_taskbar()
        self.tray = self._build_tray()
        self.tray.run_detached()
        log.info("started (mode=%s)", config.get_mode())
        self.ui.run()
        log.info("stopped")


BELOW_NORMAL_PRIORITY_CLASS = 0x4000
NORMAL_PRIORITY_CLASS = 0x20


def _set_priority(priority_class):
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), priority_class)


def _wait_for_taskbar(timeout=60):
    """At login the Run key can fire before Explorer's taskbar exists; the tray icon needs it."""
    user32 = ctypes.WinDLL("user32")
    user32.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
    user32.FindWindowW.restype = wintypes.HWND
    deadline = time.time() + timeout
    waited = False
    while not user32.FindWindowW("Shell_TrayWnd", None) and time.time() < deadline:
        waited = True
        time.sleep(1)
    if waited:
        log.info("waited for taskbar")
        time.sleep(2)  # let the notification area finish initialising


def _log_uncaught(exc_type, exc, tb):
    log.critical("uncaught exception", exc_info=(exc_type, exc, tb))


def main():
    _setup_logging()
    # pythonw has no console: send every crash to the log instead of losing it.
    sys.excepthook = _log_uncaught
    threading.excepthook = lambda args: _log_uncaught(args.exc_type, args.exc_value, args.exc_traceback)
    # Own app identity, so notifications are labelled WhisperTyper rather than "Python".
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("WhisperTyper")
    wait_pid = parse_wait_pid(sys.argv, current_pid=os.getpid())
    if wait_pid is not None:
        log.info("waiting for previous instance pid=%d to exit", wait_pid)
        _wait_for_process_exit(wait_pid)
    _mutex = _single_instance(reloading=wait_pid is not None)  # noqa: F841  (held for process lifetime)
    try:
        App().run()
    except Exception:
        log.critical("WhisperTyper crashed", exc_info=True)
        raise
