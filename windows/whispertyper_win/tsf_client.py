"""TSF 送字用戶端：把文字交給前景程式裡的 WhisperTyper 文字服務（named pipe）。"""
import re
import time
from collections import namedtuple

from .text_en import tr

Outcome = namedtuple("Outcome", "action reason detail secure", defaults=(False,))

_KNOWN = ("inserted", "password", "no_focus", "not_active", "timeout", "error")
# 驗證版 DLL 的舊字樣
_LEGACY = {"no focused document": "no_focus", "no context": "no_focus", "not active": "not_active"}
_NO_PLACE = ("no_focus", "not_active")
_OS_ERRORS = {5: "denied", 2: "gone"}
MAX_UNITS = 100000  # UTF-16 code unit；DLL 接收緩衝 256 KB
_BUSY = 231
_BUSY_SECONDS = 1.0
_BUSY_STEP = 0.02


# ---- 真實 IO 實作（薄；不做單元測試）----

PIPE_DIR = "\\\\.\\pipe\\"


def real_foreground():
    """前景視窗的 (pid, tid)；取不到回 (0, 0)。"""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return 0, 0
    pid = wintypes.DWORD()
    tid = user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value, tid


def real_list_pipes():
    import os
    return os.listdir(PIPE_DIR)


def real_open_pipe(name):
    return open(PIPE_DIR + name, "r+b", buffering=0)


def _note(raw):
    """回覆行 -> (note token, ms 字串或 None)；壞格式、未知 token 一律 error。"""
    line = raw.decode("ascii", "replace")
    if "note=" not in line:
        return "error", None
    token = line.split("note=", 1)[1].strip()
    token = _LEGACY.get(token, token)
    m = re.search(r"\bms=([0-9.]+)", line)
    return (token if token in _KNOWN else "error"), (m.group(1) if m else None)


def _talk(open_pipe, name, data):
    h = open_pipe(name)
    try:
        # write 中途丟 OSError 仍視為沒送出、試下一條：pipe 是 message mode，DLL 只處理完整訊息
        h.write(data)
        # 寫入之後才失敗：字可能已插入，不能當成沒送
        try:
            raw = h.read(4096)
        except OSError:
            return "noreply", None
        return _note(raw) if raw else ("noreply", None)
    finally:
        h.close()


def _send_one(open_pipe, name, data, sleep, clock):
    """送到一條 pipe，回傳 note token 或 denied/gone/busy/error。"""
    deadline = clock() + _BUSY_SECONDS
    while True:
        try:
            return _talk(open_pipe, name, data)
        except OSError as e:
            code = getattr(e, "winerror", None)
            if code == _BUSY:
                if clock() >= deadline:
                    return "busy", None
                sleep(_BUSY_STEP)
                continue
            return _OS_ERRORS.get(code, "error"), None


def deliver(text, *, foreground=None, list_pipes=None, open_pipe=None, sleep=time.sleep, clock=time.monotonic):
    foreground = foreground or real_foreground
    list_pipes = list_pipes or real_list_pipes
    open_pipe = open_pipe or real_open_pipe
    if not text:
        return Outcome("done", "", "empty text")
    if len(text.encode("utf-16-le")) // 2 > MAX_UNITS:
        return Outcome("window", tr("文字太長，請手動貼上"), "too long: %d chars" % len(text))
    pid, tid = foreground() or (0, 0)
    if not pid:
        return Outcome("window", tr("目前沒有可輸入的位置"), "no foreground window")
    prefix = "WhisperTyperTip-%d-" % pid
    mine = "%s%d" % (prefix, tid)
    names = sorted((n for n in list_pipes() if n.startswith(prefix)),
                   key=lambda n: (n != mine, n))
    if not names:
        return Outcome("window", tr("這個程式沒有載入 WhisperTyper 輸入法"), "no pipes for pid %d" % pid)
    data = text.encode("utf-16-le")
    results = []
    trail = []
    for name in names:
        note, ms = _send_one(open_pipe, name, data, sleep, clock)
        results.append(note)
        trail.append("%s:%s%s" % (name, note, "(%sms)" % ms if ms else ""))
        if note == "inserted":
            return Outcome("done", "", trail[-1])
        if note == "password":
            return Outcome("window", tr("密碼或私密欄位不自動輸入"), trail[-1], secure=True)
        if note in ("timeout", "noreply"):
            return Outcome("window", tr("輸入法沒有回應"), trail[-1])
    detail = " ".join(trail)
    if all(r in _NO_PLACE for r in results):
        return Outcome("window", tr("目前沒有可輸入的位置"), detail)
    if "denied" in results:
        return Outcome("window", tr("以系統管理員身分執行的程式無法自動輸入"), detail)
    return Outcome("window", tr("系統輸入法送字失敗"), detail)
