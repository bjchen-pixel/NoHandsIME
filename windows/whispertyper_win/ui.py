"""Tkinter UI: status pill (never takes focus), result window, key dialog.

All methods must be called on the Tk thread; other threads use ``UI.call``.
"""
import ctypes
import queue
import tkinter as tk
from ctypes import wintypes
from tkinter import simpledialog

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetParent.argtypes = (wintypes.HWND,)
user32.GetParent.restype = wintypes.HWND
user32.GetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int)
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t)
user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
user32.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wintypes.UINT)
GWL_EXSTYLE = -20
WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x8, 0x80, 0x08000000
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
HWND_TOPMOST = wintypes.HWND(-1)
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x1, 0x2, 0x10

FONT = ("Microsoft JhengHei UI", 11)
STATUS_STYLE = {
    "recording": ("●  錄音中…  右 Alt 結束 · Esc 取消", "#c62828"),
    "busy": ("⏳  辨識中…", "#37474f"),
}


class UI:
    def __init__(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("WhisperTyper")
        self._queue = queue.Queue()
        self._pill = None
        self._pill_hwnd = None
        self._result = None
        self.root.after(50, self._drain)

    # ---- cross-thread ----
    def call(self, fn, *args):
        self._queue.put((fn, args))

    def _drain(self):
        try:
            while True:
                fn, args = self._queue.get_nowait()
                try:
                    fn(*args)
                except Exception as error:  # UI errors must not kill the loop
                    print("ui error:", repr(error), flush=True)
        except queue.Empty:
            pass
        self.root.after(50, self._drain)

    def run(self):
        self.root.mainloop()

    def quit(self):
        self.root.quit()

    # ---- status pill ----
    def _ensure_pill(self):
        if self._pill is not None:
            return
        pill = tk.Toplevel(self.root)
        pill.overrideredirect(True)
        pill.attributes("-topmost", True)
        pill.attributes("-alpha", 0.92)
        self._pill_label = tk.Label(pill, font=FONT, fg="white", padx=16, pady=7)
        self._pill_label.pack()
        pill.update_idletasks()
        hwnd = user32.GetParent(pill.winfo_id()) or pill.winfo_id()
        style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
        user32.ShowWindow(hwnd, SW_HIDE)
        self._pill, self._pill_hwnd = pill, hwnd

    def show_status(self, kind):
        """kind: 'recording' | 'busy' | None (hide). Never steals keyboard focus."""
        self._ensure_pill()
        if kind is None:
            user32.ShowWindow(self._pill_hwnd, SW_HIDE)
            return
        text, color = STATUS_STYLE[kind]
        self._pill_label.configure(text=text, bg=color)
        self._pill.configure(bg=color)
        self._pill.update_idletasks()
        w, h = self._pill.winfo_reqwidth(), self._pill.winfo_reqheight()
        x = (self.root.winfo_screenwidth() - w) // 2
        y = self.root.winfo_screenheight() - h - 80
        self._pill.geometry("+%d+%d" % (x, y))
        user32.ShowWindow(self._pill_hwnd, SW_SHOWNOACTIVATE)
        user32.SetWindowPos(self._pill_hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)

    # ---- result window (copy fallback) ----
    def show_result(self, text, reason, warning=None):
        if self._result is not None:
            self._result.destroy()
        win = tk.Toplevel(self.root)
        self._result = win
        win.title("WhisperTyper · 已複製到剪貼簿")
        win.attributes("-topmost", True)
        win.minsize(460, 240)
        tk.Label(win, text="未自動輸入：" + reason, font=FONT, anchor="w").pack(fill="x", padx=14, pady=(12, 4))
        box = tk.Text(win, font=FONT, wrap="word", height=7, width=48)
        box.insert("1.0", text)
        box.pack(fill="both", expand=True, padx=14)
        hint = "文字已在剪貼簿。點回要輸入的位置，按 Ctrl+V 即可貼上。關閉視窗不會清除剪貼簿。"
        if warning:
            hint = warning + "\n" + hint
        tk.Label(win, text=hint, font=("Microsoft JhengHei UI", 9), fg="#555", justify="left",
                 wraplength=440, anchor="w").pack(fill="x", padx=14, pady=6)
        buttons = tk.Frame(win)
        buttons.pack(fill="x", padx=14, pady=(0, 12))
        tk.Button(buttons, text="關閉", width=10, command=win.destroy).pack(side="right")
        tk.Button(buttons, text="再複製一次", width=12,
                  command=lambda: self._copy(box.get("1.0", "end-1c"))).pack(side="right", padx=8)
        win.bind("<Escape>", lambda _e: win.destroy())
        win.update_idletasks()
        x = (win.winfo_screenwidth() - win.winfo_reqwidth()) // 2
        y = (win.winfo_screenheight() - win.winfo_reqheight()) // 3
        win.geometry("+%d+%d" % (x, y))
        win.lift()
        win.focus_force()

    def _copy(self, text):
        from . import winio
        winio.set_clipboard(text)

    # ---- key dialog ----
    def ask_key(self, on_key):
        key = simpledialog.askstring(
            "WhisperTyper · DeepSeek 金鑰",
            "貼上你自己的 DeepSeek API Key（會存進 Windows 認證管理員，不會寫進檔案）：",
            show="*", parent=self.root)
        if key and key.strip():
            on_key(key.strip())
