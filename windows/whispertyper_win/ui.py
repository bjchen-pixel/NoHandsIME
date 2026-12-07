"""Tkinter UI: status pill (never takes focus), result window, providers window, key dialog.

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

    def ask_groq_key(self, on_key):
        key = simpledialog.askstring(
            "WhisperTyper · Groq 金鑰",
            "貼上你自己的 Groq API Key（gsk_ 開頭，會存進 Windows 認證管理員，不會寫進檔案）：",
            show="*", parent=self.root)
        if key and key.strip():
            on_key(key.strip())

    # ---- 服務與金鑰 (docs/v2/PROVIDERS-SPEC.md) ----
    KEY_VENDORS = (("groq", "Groq"), ("deepseek", "DeepSeek"))

    def show_providers(self, adapter):
        """adapter: state() -> {asr, polish, keys: {vendor: {present, from_env}}, verified: {vendor: bool|None}},
        select_asr(engine), select_polish(engine), validate_key(vendor, raw) -> (key|None, message),
        save_and_verify_key(vendor, raw, done(verified, message)). The window never stores key text."""
        if getattr(self, "_providers", None) is not None and self._providers.winfo_exists():
            self._providers_refresh()
            self._providers.lift()
            self._providers.focus_force()
            return
        win = tk.Toplevel(self.root)
        win.title("WhisperTyper · 服務與金鑰")
        win.resizable(False, False)
        self._providers, self._providers_adapter = win, adapter
        frame = tk.Frame(win, padx=20, pady=16)
        frame.pack(fill="both")
        self._asr_var, self._polish_var = tk.StringVar(), tk.StringVar()
        self._syncing = False

        def header(text):
            tk.Label(frame, text=text, font=(FONT[0], 11, "bold")).pack(anchor="w", pady=(10, 2))

        def note(text):
            label = tk.Label(frame, text=text, font=(FONT[0], 9), fg="#666666", wraplength=440, justify="left")
            label.pack(anchor="w")
            return label

        def radio(var, value, text, command):
            row = tk.Frame(frame)
            row.pack(anchor="w", padx=(16, 0))
            tk.Radiobutton(row, text=text, variable=var, value=value, font=FONT, command=command).pack(side="left")
            warn = tk.Label(row, text="", fg="#e65100", font=(FONT[0], 10))
            warn.pack(side="left", padx=8)
            return warn

        header("語音辨識")
        self._asr_warn = radio(self._asr_var, "groq", "Groq（雲端，較準）", self._providers_asr)
        radio(self._asr_var, "local", "本機（不送雲端）", self._providers_asr)
        header("AI 整理用哪一家")
        note("只在潤飾模式選「AI 整理」時使用；要不要用 AI 仍由選單的潤飾模式決定。")
        self._polish_groq_warn = radio(self._polish_var, "groq", "Groq Qwen", self._providers_polish)
        self._polish_deepseek_warn = radio(self._polish_var, "deepseek", "DeepSeek", self._providers_polish)
        header("金鑰")
        note("金鑰依廠商存放：Groq 一把同時給辨識與 AI 整理用。存在 Windows 認證管理員，不會顯示或寫進紀錄。")
        self._key_rows = {}
        for vendor, name in self.KEY_VENDORS:
            row = tk.Frame(frame)
            row.pack(anchor="w", padx=(16, 0), pady=2, fill="x")
            tk.Label(row, text=name, font=FONT, width=9, anchor="w").pack(side="left")
            status = tk.Label(row, text="尚未設定", font=FONT, width=22, anchor="w")
            status.pack(side="left")
            button = tk.Button(row, text="設定…", width=8,
                               command=lambda v=vendor, n=name: self._ask_vendor_key(v, n))
            button.pack(side="left")
            env = tk.Label(frame, text="", font=(FONT[0], 9), fg="#666666")
            self._key_rows[vendor] = (status, button, env, row)
        buttons = tk.Frame(frame)
        buttons.pack(fill="x", pady=(14, 0))
        tk.Button(buttons, text="關閉", width=10, command=win.destroy).pack(side="right")
        win.bind("<Escape>", lambda _e: win.destroy())
        self._providers_refresh()
        win.update_idletasks()
        x = (win.winfo_screenwidth() - win.winfo_reqwidth()) // 2
        y = (win.winfo_screenheight() - win.winfo_reqheight()) // 3
        win.geometry("+%d+%d" % (x, y))
        win.lift()
        win.focus_force()

    @staticmethod
    def key_status_text(present, verified):
        if not present:
            return "尚未設定"
        return {True: "可以使用 ✓", False: "被拒絕，請到後台重新產生"}.get(verified, "尚未驗證")

    def _providers_refresh(self):
        win = getattr(self, "_providers", None)
        if win is None or not win.winfo_exists():
            return
        state = self._providers_adapter.state()
        self._syncing = True
        self._asr_var.set(state.get("asr", "groq"))
        self._polish_var.set(state.get("polish", "groq"))
        self._syncing = False
        keys, verified = state.get("keys", {}), state.get("verified", {})
        groq = keys.get("groq", {}).get("present", False)
        deepseek = keys.get("deepseek", {}).get("present", False)
        self._asr_warn.config(text="" if groq else "⚠ 尚未設定金鑰，會改用本機辨識")
        self._polish_groq_warn.config(text="" if groq else "⚠ 尚未設定金鑰")
        self._polish_deepseek_warn.config(text="" if deepseek else "⚠ 尚未設定金鑰")
        for vendor, name in self.KEY_VENDORS:
            info = keys.get(vendor, {})
            status, button, env, row = self._key_rows[vendor]
            status.config(text=self.key_status_text(info.get("present", False), verified.get(vendor)),
                          fg="#c62828" if verified.get(vendor) is False else "#000000")
            button.config(text="更換…" if info.get("present") else "設定…")
            if info.get("from_env"):
                env.config(text="目前使用環境變數的 %s 金鑰，在這裡更換不會生效。" % name)
                env.pack(anchor="w", padx=(16, 0), after=row)
            else:
                env.pack_forget()

    def _providers_asr(self):
        if not self._syncing:
            self._providers_adapter.select_asr(self._asr_var.get())
            self._providers_refresh()

    def _providers_polish(self):
        if not self._syncing:
            self._providers_adapter.select_polish(self._polish_var.get())
            self._providers_refresh()

    def _ask_vendor_key(self, vendor, name):
        adapter = self._providers_adapter
        dlg = tk.Toplevel(self._providers)
        dlg.title("WhisperTyper · %s 金鑰" % name)
        dlg.resizable(False, False)
        dlg.transient(self._providers)
        frame = tk.Frame(dlg, padx=18, pady=14)
        frame.pack()
        hint = "（gsk_ 開頭、56 字元）" if vendor == "groq" else ""
        tk.Label(frame, text="貼上 %s API Key%s，存進 Windows 認證管理員：" % (name, hint), font=FONT).pack(anchor="w")
        entry = tk.Entry(frame, show="●", width=48, font=FONT)
        entry.pack(fill="x", pady=6)
        feedback = tk.Label(frame, text="尚未輸入", font=(FONT[0], 10), fg="#666666")
        feedback.pack(anchor="w")
        buttons = tk.Frame(frame)
        buttons.pack(fill="x", pady=(10, 0))
        save = tk.Button(buttons, text="儲存並驗證", width=12, state="disabled")
        save.pack(side="right")
        tk.Button(buttons, text="取消", width=8, command=dlg.destroy).pack(side="right", padx=8)

        def changed(_event=None):
            key, message = adapter.validate_key(vendor, entry.get())
            feedback.config(text=message)
            save.config(state="normal" if key else "disabled")

        def finished(verified, message):
            # Called from a worker thread; hop to the Tk thread.
            self.call(lambda: (self._providers_refresh(),
                               feedback.winfo_exists() and dlg.destroy()))

        def submit(_event=None):
            if str(save["state"]) != "normal":
                return
            raw = entry.get()
            entry.delete(0, "end")
            save.config(state="disabled")
            feedback.config(text="正在儲存並驗證…")
            adapter.save_and_verify_key(vendor, raw, finished)

        entry.bind("<KeyRelease>", changed)
        entry.bind("<<Paste>>", lambda _e: dlg.after(10, changed))
        entry.bind("<Return>", submit)
        save.config(command=submit)
        dlg.bind("<Escape>", lambda _e: dlg.destroy())
        dlg.grab_set()
        entry.focus_force()

