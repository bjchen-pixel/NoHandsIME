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
from ctypes import wintypes

from . import config, gpu, pipeline, winio

gpu.register_cuda_dlls()  # before anything imports ctranslate2
from .hotkey_policy import RightAltPolicy
from .output_policy import after_paste, before_paste
from .recorder import SAMPLE_RATE, Recorder
from .session import Session, build_reload_command, parse_wait_pid

from text_processing import filter_asr_result  # repo-root shared rules

HOTWORDS = os.environ.get(
    "WHISPERTYPER_HOTWORDS", "VS Code, GitHub, bug, Python, Windows, SSH, Linux, API")
MODE_LABELS = {"raw": "原文（只轉繁體）", "clean": "本機去贅詞", "ai": "AI 整理（DeepSeek）"}
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "WhisperTyper"

log = logging.getLogger("whispertyper")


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

    def transcribe(self, audio):
        segments, _info = self.model.transcribe(
            audio, language="zh", beam_size=5, vad_filter=True, hotwords=HOTWORDS,
            condition_on_previous_text=False, no_speech_threshold=0.5, log_prob_threshold=-1.0)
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
                self.recorder.start()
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

    def _cancel(self):
        with self.session_lock:
            result = self.session.cancel()
        if result == "cancelled":
            self.recorder.stop()
            self.ui.call(self.ui.show_status, None)
            self._refresh_tray()

    # ----------------------------------------------------------------- worker
    def _work(self, audio):
        try:
            self.model_ready.wait()
            if self.model is None:
                self.ui.call(self.ui.show_status, None)
                self.notify("辨識模型無法使用", str(self.model_error))
                return
            if len(audio) < SAMPLE_RATE * 0.2:
                self.ui.call(self.ui.show_status, None)
                self.notify("WhisperTyper", "沒有錄到聲音，請檢查麥克風")
                return
            t = time.time()
            transcript = self.transcribe(audio)
            log.info("asr %.1fs audio -> %d chars in %.1fs",
                     len(audio) / SAMPLE_RATE, len(transcript), time.time() - t)
            if not transcript:
                self.ui.call(self.ui.show_status, None)
                self.notify("WhisperTyper", "沒有聽到內容")
                return
            mode = config.get_mode()
            t = time.time()
            text, warning = pipeline.process(
                transcript, mode, key_provider=config.get_key,
                deepseek_enabled=config.deepseek_enabled())
            log.info("mode=%s -> %d chars in %.1fs%s", mode, len(text), time.time() - t,
                     " (fallback)" if warning else "")
            self.ui.call(self.ui.show_status, None)
            self.output(text, warning)
        except Exception as error:
            log.exception("transcription failed")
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
            self.notify("已貼上（規則整理）", warning)

    # Setup states (no key / DeepSeek off) would repeat on every utterance:
    # tell the user once per run. Transient failures (timeout, odd result) always show.
    ONCE_PER_RUN = ("找不到 DeepSeek 金鑰", "DeepSeek 已在設定中關閉")

    def _should_warn(self, warning):
        if not warning.startswith(self.ONCE_PER_RUN):
            return True
        if warning in self._warned:
            return False
        self._warned.add(warning)
        return True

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
        return image

    def _refresh_tray(self):
        if self.tray is not None:
            try:
                self.tray.icon = self._icon_image()
                self.tray.update_menu()
            except Exception:
                log.exception("tray refresh failed")

    def _build_tray(self):
        import pystray
        item, menu = pystray.MenuItem, pystray.Menu

        def mode_item(mode):
            return item(MODE_LABELS[mode], lambda _i, _m: self._set_mode(mode),
                        checked=lambda _i: config.get_mode() == mode, radio=True)

        return pystray.Icon("WhisperTyper", self._icon_image(), "WhisperTyper · 右 Alt 開始／結束", menu(
            item("右 Alt：開始／結束錄音　Esc：取消", None, enabled=False),
            item(lambda _i: "辨識引擎：" + self.engine, None, enabled=False),
            menu.SEPARATOR,
            mode_item("raw"), mode_item("clean"), mode_item("ai"),
            menu.SEPARATOR,
            item("允許送到 DeepSeek", lambda _i, _m: self._toggle_deepseek(),
                 checked=lambda _i: config.deepseek_enabled()),
            item("設定 DeepSeek 金鑰…", lambda _i, _m: self.ui.call(self.ui.ask_key, self._save_key)),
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

    def _toggle_deepseek(self):
        config.set_deepseek(not config.deepseek_enabled())
        self._refresh_tray()

    def _save_key(self, key):
        try:
            config.save_key(key)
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
