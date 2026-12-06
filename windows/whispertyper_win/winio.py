"""Thin ctypes wrappers around the Win32 pieces WhisperTyper needs.

No decisions live here: hotkey, session and output decisions are in the pure
policy modules (hotkey_policy, session, output_policy) and are unit-tested.
This module is verified by running the app (see windows/README.md).
"""
import ctypes
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

ULONG_PTR = ctypes.c_size_t
LRESULT = ctypes.c_ssize_t

# Handle-returning calls must be declared, or 64-bit handles get truncated.
kernel32.GetCurrentProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
kernel32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD))
advapi32.OpenProcessToken.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE))
advapi32.GetTokenInformation.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                         wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))

# Marker in dwExtraInfo so we can recognise our own injected keystrokes.
WT_SIGNATURE = 0x57545950  # "WTYP"

# ---------------------------------------------------------------------------
# Keyboard input (SendInput)
# ---------------------------------------------------------------------------
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
VK_CONTROL = 0x11
VK_V = 0x56
VK_MASK = 0xE8  # unassigned VK; AutoHotkey's "menu mask" key


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT


user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
user32.MapVirtualKeyW.restype = wintypes.UINT
MAPVK_VK_TO_VSC = 0
KEYEVENTF_EXTENDEDKEY = 0x0001
EXTENDED_VKS = {0xA5, 0xA3}  # Right Alt, Right Ctrl


def _key(vk, up=False):
    # Include the hardware scan code: some apps ignore VK-only synthetic keys.
    flags = (KEYEVENTF_KEYUP if up else 0) | (KEYEVENTF_EXTENDEDKEY if vk in EXTENDED_VKS else 0)
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.u.ki = KEYBDINPUT(wVk=vk, wScan=user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC),
                          dwFlags=flags, time=0, dwExtraInfo=WT_SIGNATURE)
    return inp


def _send(*inputs):
    arr = (INPUT * len(inputs))(*inputs)
    return user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT)) == len(inputs)


def send_mask_then_release(vk):
    """Replace a swallowed Alt release with: mask tap, then the Alt release.

    Injecting the mask from inside the hook while letting the real release
    through would queue the mask *after* the release, too late to stop the
    menu bar. So the caller swallows the real release and we replay it here.
    """
    return _send(_key(VK_MASK), _key(VK_MASK, up=True), _key(vk, up=True))


def send_ctrl_v():
    return _send(_key(VK_CONTROL), _key(VK_V), _key(VK_V, up=True), _key(VK_CONTROL, up=True))


# ---------------------------------------------------------------------------
# Low-level keyboard hook
# ---------------------------------------------------------------------------
WH_KEYBOARD_LL = 13
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x0100, 0x0101, 0x0104, 0x0105
WM_QUIT = 0x0012
LLKHF_INJECTED = 0x10


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
user32.SetWindowsHookExW.argtypes = (ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD)
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.CallNextHookEx.argtypes = (wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = (wintypes.HHOOK,)
user32.GetMessageW.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT)
user32.PostThreadMessageW.argtypes = (wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
kernel32.GetModuleHandleW.argtypes = (wintypes.LPCWSTR,)
kernel32.GetModuleHandleW.restype = wintypes.HMODULE


class KeyboardHook:
    """Runs a WH_KEYBOARD_LL hook on the calling thread.

    ``handler(vk, down, injected) -> bool`` returns True to swallow the event.
    It must return quickly (Windows drops slow hooks); do real work elsewhere.
    """

    def __init__(self, handler):
        self.handler = handler
        self._proc = HOOKPROC(self._callback)  # keep a reference alive
        self._hook = None
        self._thread_id = None

    def _callback(self, code, wparam, lparam):
        if code == 0:
            info = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            down = wparam in (WM_KEYDOWN, WM_SYSKEYDOWN)
            injected = bool(info.flags & LLKHF_INJECTED)
            try:
                if self.handler(info.vkCode, down, injected):
                    return 1
            except Exception:  # never let an exception kill the hook
                pass
        return user32.CallNextHookEx(self._hook, code, wparam, lparam)

    def run(self):
        self._thread_id = kernel32.GetCurrentThreadId()
        self._hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, kernel32.GetModuleHandleW(None), 0)
        if not self._hook:
            raise ctypes.WinError(ctypes.get_last_error())
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass
        finally:
            user32.UnhookWindowsHookEx(self._hook)
            self._hook = None

    def stop(self):
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)


# ---------------------------------------------------------------------------
# Clipboard
# ---------------------------------------------------------------------------
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
user32.OpenClipboard.argtypes = (wintypes.HWND,)
user32.SetClipboardData.argtypes = (wintypes.UINT, wintypes.HANDLE)
user32.SetClipboardData.restype = wintypes.HANDLE
kernel32.GlobalAlloc.argtypes = (wintypes.UINT, ctypes.c_size_t)
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalLock.argtypes = (wintypes.HGLOBAL,)
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = (wintypes.HGLOBAL,)
kernel32.GlobalFree.argtypes = (wintypes.HGLOBAL,)


def set_clipboard(text):
    """Put text on the clipboard. Returns True on success. Never restored later (RULES.md)."""
    data = (text + "\0").encode("utf-16-le")
    for _ in range(10):  # another app may hold the clipboard briefly
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return False
    try:
        user32.EmptyClipboard()
        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not handle:
            return False
        ptr = kernel32.GlobalLock(handle)
        ctypes.memmove(ptr, data, len(data))
        kernel32.GlobalUnlock(handle)
        if not user32.SetClipboardData(CF_UNICODETEXT, handle):
            kernel32.GlobalFree(handle)
            return False
        return True
    finally:
        user32.CloseClipboard()


# ---------------------------------------------------------------------------
# Focus probe -> "editable" | "password" | "none" | "unknown"
# ---------------------------------------------------------------------------
class GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hwndActive", wintypes.HWND),
                ("hwndFocus", wintypes.HWND), ("hwndCapture", wintypes.HWND),
                ("hwndMenuOwner", wintypes.HWND), ("hwndMoveSize", wintypes.HWND),
                ("hwndCaret", wintypes.HWND), ("rcCaret", wintypes.RECT)]


user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
user32.GetGUIThreadInfo.argtypes = (wintypes.DWORD, ctypes.POINTER(GUITHREADINFO))
user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
user32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
GWL_STYLE = -16
ES_PASSWORD = 0x0020
ES_READONLY = 0x0800
NO_INPUT_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}


def _class_name(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _foreground_is_elevated_beyond_us(hwnd):
    """UIPI silently drops SendInput into elevated windows; detect that case."""
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    TOKEN_QUERY = 0x0008
    TokenElevation = 20

    def elevated(process):
        token = wintypes.HANDLE()
        if not advapi32.OpenProcessToken(process, TOKEN_QUERY, ctypes.byref(token)):
            return None
        try:
            value, size = wintypes.DWORD(), wintypes.DWORD()
            if not advapi32.GetTokenInformation(token, TokenElevation, ctypes.byref(value),
                                                ctypes.sizeof(value), ctypes.byref(size)):
                return None
            return bool(value.value)
        finally:
            kernel32.CloseHandle(token)

    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not process:
        # Can't even query it: typically an elevated / protected process.
        return not elevated(kernel32.GetCurrentProcess())
    try:
        target = elevated(process)
    finally:
        kernel32.CloseHandle(process)
    me = elevated(kernel32.GetCurrentProcess())
    return bool(target) and not me


def _uia_focus():
    """Return a classified focused UIA control, or unknown if UIA is unavailable."""
    try:
        import comtypes
        import comtypes.client
        from .output_policy import classify_uia_control
        comtypes.CoInitialize()
        try:
            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen import UIAutomationClient as uia
            automation = comtypes.client.CreateObject(uia.CUIAutomation, interface=uia.IUIAutomation)
            element = automation.GetFocusedElement()
            if not element:
                return "unknown"
            control_type = element.CurrentControlType
            if element.CurrentIsPassword:
                return "password"
            kind = {uia.UIA_EditControlTypeId: "edit", uia.UIA_ComboBoxControlTypeId: "combo",
                    uia.UIA_DocumentControlTypeId: "document"}.get(control_type, "other")
            read_only = None
            try:
                value = element.GetCurrentPattern(uia.UIA_ValuePatternId)
                if value:
                    read_only = bool(value.QueryInterface(uia.IUIAutomationValuePattern).CurrentIsReadOnly)
            except Exception:
                pass
            text_edit = False
            property_id = getattr(uia, "UIA_IsTextEditPatternAvailablePropertyId", None)
            if property_id is not None:
                try:
                    text_edit = bool(element.GetCurrentPropertyValue(property_id))
                except Exception:
                    pass
            return classify_uia_control(kind, password=False, read_only=read_only, text_edit=text_edit)
        finally:
            comtypes.CoUninitialize()
    except Exception:
        return "unknown"


def probe_focus():
    hwnd = user32.GetForegroundWindow()
    if not hwnd or _class_name(hwnd) in NO_INPUT_CLASSES:
        return "none"
    if _foreground_is_elevated_beyond_us(hwnd):
        return "none"
    tid = user32.GetWindowThreadProcessId(hwnd, None)
    info = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
    caret = False
    if user32.GetGUIThreadInfo(tid, ctypes.byref(info)):
        focus = info.hwndFocus
        if focus and _class_name(focus).lower().startswith(("edit", "richedit")):
            style = user32.GetWindowLongW(focus, GWL_STYLE)
            if style & ES_PASSWORD:
                return "password"
            if style & ES_READONLY:
                return "readonly"
        caret = bool(info.hwndCaret)
    uia_focus = _uia_focus()
    if uia_focus != "unknown":
        return uia_focus
    # An actual OS caret is editing evidence when UIA is unavailable.
    # Do not search other windows or trust an opaque document instead.
    return "editable" if caret else "unknown"


def foreground_window():
    return user32.GetForegroundWindow()


def describe_focus():
    """Diagnostics for the log: process / class names only, never titles or text."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "fg=none"
    pid = wintypes.DWORD()
    tid = user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    exe = "?"
    process = kernel32.OpenProcess(0x1000, False, pid.value)
    if process:
        try:
            buf = ctypes.create_unicode_buffer(520)
            size = wintypes.DWORD(520)
            if kernel32.QueryFullProcessImageNameW(process, 0, buf, ctypes.byref(size)):
                exe = buf.value.rsplit("\\", 1)[-1]
        finally:
            kernel32.CloseHandle(process)
    info = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
    focus_class = caret = "-"
    if user32.GetGUIThreadInfo(tid, ctypes.byref(info)):
        focus_class = _class_name(info.hwndFocus) if info.hwndFocus else "-"
        caret = "yes" if info.hwndCaret else "no"
    uia_desc = "-"
    try:
        import comtypes
        import comtypes.client
        comtypes.CoInitialize()
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as uia
        element = comtypes.client.CreateObject(
            uia.CUIAutomation, interface=uia.IUIAutomation).GetFocusedElement()
        if element:
            uia_desc = "%d/%s" % (element.CurrentControlType, element.CurrentClassName[:30])
    except Exception:
        pass
    return "fg=%s class=%s focus=%s caret=%s uia=%s" % (exe, _class_name(hwnd), focus_class, caret, uia_desc)
