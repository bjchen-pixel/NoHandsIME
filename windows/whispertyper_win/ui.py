"""Tkinter UI: status pill (never takes focus), result window, providers window, key dialog.

All methods must be called on the Tk thread; other threads use ``UI.call``.
"""
import ctypes
import queue
import threading
import tkinter as tk
from ctypes import wintypes
from tkinter import simpledialog

import providers

from . import text_en
from .text_en import tr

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


def status_style(kind):
    """(text, background color) of the status pill for 'recording' or 'busy'."""
    return {
        "recording": (tr("●  錄音中…  右 Alt 結束 · Esc 取消"), "#c62828"),
        "busy": (tr("⏳  辨識中…"), "#37474f"),
    }[kind]


def localize(message):
    """A backend message (Chinese, possibly several lines) in the UI language; texts nobody translated stay as they are."""
    return "\n".join(tr(line) for line in message.split("\n"))


def localize_result(ok, message):
    """A test result: the sentence the model polished (first line of a success) is never looked up in the table."""
    lines = message.split("\n")
    return "\n".join(lines[:1] + [tr(line) for line in lines[1:]]) if ok else localize(message)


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
        text, color = status_style(kind)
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
        win.title(tr("WhisperTyper · 已複製到剪貼簿"))
        win.attributes("-topmost", True)
        win.minsize(460, 240)
        tk.Label(win, text=tr("未自動輸入：") + reason, font=FONT, anchor="w").pack(fill="x", padx=14, pady=(12, 4))
        box = tk.Text(win, font=FONT, wrap="word", height=7, width=48)
        box.insert("1.0", text)
        box.pack(fill="both", expand=True, padx=14)
        hint = tr("文字已在剪貼簿。點回要輸入的位置，按 Ctrl+V 即可貼上。關閉視窗不會清除剪貼簿。")
        if warning:
            hint = warning + "\n" + hint
        tk.Label(win, text=hint, font=("Microsoft JhengHei UI", 9), fg="#555", justify="left",
                 wraplength=440, anchor="w").pack(fill="x", padx=14, pady=6)
        buttons = tk.Frame(win)
        buttons.pack(fill="x", padx=14, pady=(0, 12))
        tk.Button(buttons, text=tr("關閉"), width=10, command=win.destroy).pack(side="right")
        tk.Button(buttons, text=tr("再複製一次"), width=12,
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
            tr("WhisperTyper · %s 金鑰") % "DeepSeek",
            tr("貼上你自己的 %s API Key（會存進 Windows 認證管理員，不會寫進檔案）：") % "DeepSeek",
            show="*", parent=self.root)
        if key and key.strip():
            on_key(key.strip())

    def ask_groq_key(self, on_key):
        key = simpledialog.askstring(
            tr("WhisperTyper · %s 金鑰") % "Groq",
            tr("貼上你自己的 Groq API Key（gsk_ 開頭，會存進 Windows 認證管理員，不會寫進檔案）："),
            show="*", parent=self.root)
        if key and key.strip():
            on_key(key.strip())

    # ---- 服務與金鑰 (docs/v2/PROVIDERS-SPEC.md) ----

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
        win.title(tr("WhisperTyper · 服務與金鑰"))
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

        header(tr("語音辨識"))
        self._asr_warn = radio(self._asr_var, "groq", tr("Groq（雲端，較準）"), self._providers_asr)
        radio(self._asr_var, "local", tr("本機（不送雲端）"), self._providers_asr)
        header(tr("AI 整理用哪一家"))
        note(tr("只在潤飾模式選「AI 整理」時使用；要不要用 AI 仍由選單的潤飾模式決定。"))
        state = adapter.state()  # the vendor rows come from the provider table, via the adapter
        self._polish_options = state.get("polish_options", [])
        self._key_options = state.get("key_options", [])
        self._polish_warns = {o["id"]: radio(self._polish_var, o["id"], o["label"], self._providers_polish)
                              for o in self._polish_options}
        if "custom" in self._polish_warns:  # 「設定…」 next to the custom radio reopens its page
            tk.Button(self._polish_warns["custom"].master, text=tr("設定…"), width=6,
                      command=self._open_custom_page).pack(side="left")
        for vendor in providers.local_vendors():  # 「選模型…」 next to a local radio opens its page
            if vendor in self._polish_warns:
                tk.Button(self._polish_warns[vendor].master, text=tr(providers.LOCAL_PICK_BUTTON), width=8,
                          command=lambda v=vendor: self._open_local_page(v)).pack(side="left")
        header(tr("金鑰"))
        note(tr("金鑰依廠商存放：Groq 一把同時給辨識與 AI 整理用。存在 Windows 認證管理員，不會顯示或寫進紀錄。"))
        self._key_rows = {}
        for option in self._key_options:
            vendor, name = option["id"], option["label"]
            row = tk.Frame(frame)
            row.pack(anchor="w", padx=(16, 0), pady=2, fill="x")
            tk.Label(row, text=name, font=FONT, width=9, anchor="w").pack(side="left")
            status = tk.Label(row, text=tr("尚未設定"), font=FONT, width=22, anchor="w")
            status.pack(side="left")
            button = tk.Button(row, text=tr("設定…"), width=8,
                               command=lambda v=vendor, n=name: self._ask_vendor_key(v, n))
            button.pack(side="left")
            env = tk.Label(frame, text="", font=(FONT[0], 9), fg="#666666")
            self._key_rows[vendor] = (status, button, env, row)
        buttons = tk.Frame(frame)
        buttons.pack(fill="x", pady=(14, 0))
        tk.Button(buttons, text=tr("關閉"), width=10, command=win.destroy).pack(side="right")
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
            return tr("尚未設定")
        return {True: tr("可以使用 ✓"), False: tr("被拒絕，請到後台重新產生")}.get(verified, tr("尚未驗證"))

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
        self._asr_warn.config(text="" if groq else tr("⚠ 尚未設定金鑰，會改用本機辨識"))
        for option in self._polish_options:
            missing = option["needs_key"] and not keys.get(option["id"], {}).get("present", False)
            self._polish_warns[option["id"]].config(text=tr("⚠ 尚未設定金鑰") if missing else "", fg="#e65100")
        custom = state.get("custom")
        if custom is not None and "custom" in self._polish_warns:
            self._polish_warns["custom"].config(
                text=providers.custom_side_text(custom["configured"], custom["model"], text_en.language()), fg="#888888")
        for vendor in providers.local_vendors():
            local = state.get(vendor)
            if local is not None and vendor in self._polish_warns:
                self._polish_warns[vendor].config(
                    text=providers.local_side_text(local["configured"], local["model"], text_en.language()), fg="#888888")
        for option in self._key_options:
            vendor, name = option["id"], option["label"]
            info = keys.get(vendor, {})
            status, button, env, row = self._key_rows[vendor]
            status.config(text=self.key_status_text(info.get("present", False), verified.get(vendor)),
                          fg="#c62828" if verified.get(vendor) is False else "#000000")
            button.config(text=tr("更換…") if info.get("present") else tr("設定…"))
            if info.get("from_env"):
                env.config(text=tr("目前使用環境變數的 %s 金鑰，在這裡更換不會生效。") % name)
                env.pack(anchor="w", padx=(16, 0), after=row)
            else:
                env.pack_forget()

    def _providers_asr(self):
        if not self._syncing:
            self._providers_adapter.select_asr(self._asr_var.get())
            self._providers_refresh()

    def _providers_polish(self):
        if self._syncing:
            return
        wanted = self._polish_var.get()
        if wanted == "custom":
            configured = self._providers_adapter.state()["custom"]["configured"]
            if providers.custom_choice_action(configured) == "open_page":
                self._providers_refresh()  # keep the previous vendor selected until a save succeeds
                self._open_custom_page()
                return
        if wanted in providers.local_vendors():
            configured = self._providers_adapter.state()[wanted]["configured"]
            if providers.local_choice_action(configured) == "open_page":
                self._providers_refresh()  # keep the previous vendor selected until a save succeeds
                self._open_local_page(wanted)
                return
        self._providers_adapter.select_polish(wanted)
        self._providers_refresh()

    def _open_local_page(self, vendor):
        """Local model page (Ollama, LM Studio): detection status, model dropdown, 重新偵測, 測試／儲存／取消."""
        adapter = self._providers_adapter
        dlg = tk.Toplevel(self._providers)
        dlg.title(providers.local_page_title(vendor, text_en.language()))
        dlg.resizable(False, False)
        dlg.transient(self._providers)
        frame = tk.Frame(dlg, padx=20, pady=16)
        frame.pack()
        small = (FONT[0], 9)
        # Tk wraps only at spaces: a narrow limit would split 「LM Studio」 across lines, so allow a wide line.
        status = tk.Label(frame, text=tr(providers.LOCAL_DETECTING_TEXT), font=FONT, wraplength=600,
                          justify="left", anchor="w")
        status.pack(anchor="w")
        tk.Label(frame, text=tr("模型"), font=FONT).pack(anchor="w", pady=(10, 0))
        row = tk.Frame(frame)
        row.pack(fill="x")
        choice = tk.StringVar()
        menu = tk.OptionMenu(row, choice, "")
        menu.config(width=36, font=FONT)
        menu.pack(side="left", fill="x", expand=True)
        redetect = tk.Button(row, text=tr(providers.LOCAL_REDETECT_BUTTON))
        redetect.pack(side="left", padx=(8, 0))
        result = tk.Label(frame, text="", font=(FONT[0], 10), wraplength=440, justify="left", anchor="w")
        result.pack(anchor="w", pady=(10, 0))
        tk.Label(frame, text=tr(providers.LOCAL_PRIVACY_NOTE), font=small, fg="#666666").pack(anchor="w", pady=(6, 0))
        buttons = tk.Frame(frame)
        buttons.pack(fill="x", pady=(12, 0))
        save = tk.Button(buttons, text=tr("儲存"), width=8)
        save.pack(side="right")
        tk.Button(buttons, text=tr("取消"), width=8, command=dlg.destroy).pack(side="right", padx=8)
        test = tk.Button(buttons, text=tr("測試"), width=8)
        test.pack(side="right")
        state = {"ids": [], "labels": {}, "generation": 0, "testing": False}

        def selected():
            return next((i for i, label in state["labels"].items() if label == choice.get()), None)

        def update_buttons(*_):
            ready = providers.local_can_submit(selected())
            test.config(state="normal" if ready and not state["testing"] else "disabled")
            save.config(state="normal" if ready else "disabled")

        def show(detection, saved):
            # Tk wraps only at spaces; a no-break space keeps 「LM Studio」 on one line.
            status.config(text=providers.local_status_text(vendor, detection, text_en.language()).replace('LM Studio', 'LM\u00a0Studio'))
            redetect.config(state="disabled" if detection is None else "normal")
            items, index = providers.local_model_items(detection["models"] if detection else [], saved, text_en.language())
            state["labels"] = dict(items)
            menu["menu"].delete(0, "end")
            for _id, label in items:
                menu["menu"].add_command(label=label, command=lambda l=label: (choice.set(l), update_buttons()))
            choice.set(items[index][1] if index is not None else "")
            menu.config(state="normal" if items else "disabled")
            update_buttons()

        def detect():
            state["generation"] += 1
            generation = state["generation"]
            show(None, "")

            def work():
                found = adapter.local_models(vendor)

                def apply():
                    if dlg.winfo_exists() and generation == state["generation"]:
                        show({"running": found["running"], "models": found["models"]}, found["model"])
                self.call(apply)
            threading.Thread(target=work, daemon=True).start()

        def show_result(ok, message):
            def apply():  # done() may run on a worker thread: hop to the Tk thread
                if not result.winfo_exists():
                    return
                state["testing"] = False
                test.config(text=tr("測試"))
                update_buttons()
                result.config(text=providers.custom_result_text(ok, localize_result(ok, message), text_en.language()),
                              fg="#2e7d32" if ok else "#c62828")
            self.call(apply)

        def run_test():
            state["testing"] = True
            test.config(state="disabled", text=tr(providers.CUSTOM_TESTING_TEXT))
            result.config(text="", fg="#000000")
            adapter.test_local(vendor, selected(), show_result)

        def run_save():
            ok, message = adapter.save_local_page(vendor, selected())
            if not ok:
                result.config(text=providers.custom_result_text(False, localize(message), text_en.language()), fg="#c62828")
                return
            dlg.destroy()
            self._providers_refresh()

        redetect.config(command=detect)
        test.config(command=run_test)
        save.config(command=run_save)
        dlg.bind("<Escape>", lambda _e: dlg.destroy())
        dlg.grab_set()
        show(None, "")
        detect()

    def _open_custom_page(self):
        """「自訂（OpenAI 相容）…」: address, optional key, model, 測試／儲存／取消."""
        adapter = self._providers_adapter
        settings = adapter.custom_settings()
        dlg = tk.Toplevel(self._providers)
        dlg.title(tr("WhisperTyper · 自訂（OpenAI 相容）"))
        dlg.resizable(False, False)
        dlg.transient(self._providers)
        frame = tk.Frame(dlg, padx=20, pady=16)
        frame.pack()
        small = (FONT[0], 9)
        tk.Label(frame, text=tr("網址"), font=FONT).pack(anchor="w")
        url = tk.Entry(frame, width=52, font=FONT)
        url.insert(0, settings["base_url"])
        url.pack(fill="x")
        tk.Label(frame, text=tr("例：https://…/v1　") + tr(providers.CUSTOM_URL_NOTE), font=small, fg="#666666").pack(anchor="w")
        tk.Label(frame, text=tr("金鑰（可留空）"), font=FONT).pack(anchor="w", pady=(10, 0))
        key_row = tk.Frame(frame)
        key_row.pack(fill="x")
        key = tk.Entry(key_row, show="●", width=40, font=FONT)
        key.pack(side="left", fill="x", expand=True)
        key_hint = tk.Label(frame, text="", font=small, fg="#666666")
        key_hint.pack(anchor="w")
        state = {"cleared": False}

        def show_hint():
            key_hint.config(text=providers.custom_key_placeholder(settings["has_key"], state["cleared"], text_en.language()))

        def clear_key():
            key.delete(0, "end")
            state["cleared"] = True
            show_hint()

        tk.Button(key_row, text=tr("清除金鑰"), command=clear_key).pack(side="left", padx=(8, 0))
        show_hint()
        tk.Label(frame, text=tr("模型"), font=FONT).pack(anchor="w", pady=(10, 0))
        model = tk.Entry(frame, width=52, font=FONT)
        model.insert(0, settings["model"])
        model.pack(fill="x")
        tk.Label(frame, text=tr("例：gpt-4o-mini / llama3"), font=small, fg="#666666").pack(anchor="w")
        result = tk.Label(frame, text="", font=(FONT[0], 10), wraplength=440, justify="left", anchor="w")
        result.pack(anchor="w", pady=(10, 0))
        tk.Label(frame, text=tr(providers.CUSTOM_PRIVACY_NOTE), font=small, fg="#666666").pack(anchor="w", pady=(6, 0))
        buttons = tk.Frame(frame)
        buttons.pack(fill="x", pady=(12, 0))
        save = tk.Button(buttons, text=tr("儲存"), width=8)
        save.pack(side="right")
        tk.Button(buttons, text=tr("取消"), width=8, command=dlg.destroy).pack(side="right", padx=8)
        test = tk.Button(buttons, text=tr("測試"), width=8)
        test.pack(side="right")

        def show_result(ok, message):
            # done() may run on a worker thread: hop to the Tk thread.
            def apply():
                if not result.winfo_exists():
                    return
                test.config(state="normal", text=tr("測試"))
                result.config(text=providers.custom_result_text(ok, localize_result(ok, message), text_en.language()),
                              fg="#2e7d32" if ok else "#c62828")
            self.call(apply)

        def run_test():
            test.config(state="disabled", text=tr(providers.CUSTOM_TESTING_TEXT))
            result.config(text="", fg="#000000")
            adapter.test_custom(url.get(), providers.custom_test_key(key.get(), state["cleared"]),
                                model.get(), show_result)

        def run_save():
            ok, message = adapter.save_custom_page(url.get(), model.get(), key.get(), state["cleared"])
            if not ok:
                result.config(text=providers.custom_result_text(False, localize(message), text_en.language()), fg="#c62828")
                return
            dlg.destroy()
            self._providers_refresh()

        test.config(command=run_test)
        save.config(command=run_save)
        dlg.bind("<Escape>", lambda _e: dlg.destroy())
        dlg.grab_set()
        url.focus_force()

    def _ask_vendor_key(self, vendor, name):
        adapter = self._providers_adapter
        dlg = tk.Toplevel(self._providers)
        dlg.title(tr("WhisperTyper · %s 金鑰") % name)
        dlg.resizable(False, False)
        dlg.transient(self._providers)
        frame = tk.Frame(dlg, padx=18, pady=14)
        frame.pack()
        hint = adapter.key_hint(vendor)
        tk.Label(frame, text=tr("貼上 %s API Key%s，存進 Windows 認證管理員：") % (name, hint), font=FONT).pack(anchor="w")
        entry = tk.Entry(frame, show="●", width=48, font=FONT)
        entry.pack(fill="x", pady=6)
        feedback = tk.Label(frame, text=tr("尚未輸入"), font=(FONT[0], 10), fg="#666666")
        feedback.pack(anchor="w")
        buttons = tk.Frame(frame)
        buttons.pack(fill="x", pady=(10, 0))
        save = tk.Button(buttons, text=tr("儲存並驗證"), width=12, state="disabled")
        save.pack(side="right")
        tk.Button(buttons, text=tr("取消"), width=8, command=dlg.destroy).pack(side="right", padx=8)

        def changed(_event=None):
            key, message = adapter.validate_key(vendor, entry.get())
            feedback.config(text=localize(message))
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
            feedback.config(text=tr("正在儲存並驗證…"))
            adapter.save_and_verify_key(vendor, raw, finished)

        entry.bind("<KeyRelease>", changed)
        entry.bind("<<Paste>>", lambda _e: dlg.after(10, changed))
        entry.bind("<Return>", submit)
        save.config(command=submit)
        dlg.bind("<Escape>", lambda _e: dlg.destroy())
        dlg.grab_set()
        entry.focus_force()

