#!/usr/bin/env python3
"""Persistent GNOME indicator; recording stays in the existing daemon."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("AyatanaAppIndicator3", "0.1")
from gi.repository import Gtk, GLib, AyatanaAppIndicator3 as Indicator

ROOT = Path(__file__).resolve().parent
sys.path.append(str(ROOT.parent))  # repo checkout: shared modules live one level up
import cloud_asr  # noqa: E402  (installed next to this file by install-ui.sh)
import providers  # noqa: E402

CONFIG_DIR = Path.home() / ".config/voicetyper"
VOCAB_PATH = CONFIG_DIR / "vocabulary.txt"
GROQ_KEY_PATH = CONFIG_DIR / "groq.key"
KEY_VENDORS = (("groq", "Groq"), ("deepseek", "DeepSeek"))
VOCAB_TEMPLATE = """# 常用詞
# 一行一個，越容易被聽錯的放越前面（辨識提示只取最前面約 16 個）

# 易混淆詞組
# 例：Groq（AI 推論服務） / Grok（X 的聊天機器人）

# 固定改正
# 例：CyberGPD => ChatGPT（只放錯字在別處不可能正確的）

# 保持原樣
# 例：游錫堃（已是正確繁體、但簡轉繁會誤改的詞，一行一個，至少 2 個字）
"""
SOCK = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "voicetyper.sock")
LABELS = {"idle": "待命", "recording": "錄音中", "busy": "辨識中", "offline": "服務啟動中"}
MODES = {"raw": "原文（只轉繁體）", "clean": "本機去贅詞", "ai": "AI 整理"}


def request(command):
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(1)
        client.connect(SOCK)
        client.sendall(command.encode())
        return client.recv(65536).decode()


def can_reload(state):
    return state not in {"recording", "busy"}


def resolve_repo_dir(installed_root=ROOT):
    marker = Path(installed_root) / "source_dir"
    candidates = []
    try:
        saved = marker.read_text(encoding="utf-8").strip()
        if saved:
            candidates.append(Path(saved))
    except OSError:
        pass
    candidates.append(Path(installed_root).parent)
    for candidate in candidates:
        if (candidate / "linux/install-ui.sh").is_file():
            return candidate.resolve()
    return None


def key_status_text(present, verified):
    """Spec §2: 尚未設定／尚未驗證／可以使用／被拒絕."""
    if not present:
        return "尚未設定"
    return {True: "可以使用 ✓", False: "被拒絕，請到後台重新產生"}.get(verified, "尚未驗證")


class ProvidersWindow(Gtk.Window):
    """「服務與金鑰…」 (docs/v2/PROVIDERS-SPEC.md). Choices apply at once; keys go through ask_key."""

    def __init__(self, tray):
        super().__init__(title="WhisperTyper · 服務與金鑰")
        self.tray = tray
        self.syncing = False
        self.set_default_size(480, -1)
        self.set_border_width(18)
        self.connect("delete-event", self.on_close)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.add(box)

        def header(text):
            label = Gtk.Label(xalign=0)
            label.set_markup("<b>%s</b>" % text)
            box.pack_start(label, False, False, 4)

        def note(text):
            label = Gtk.Label(label=text, xalign=0)
            label.set_line_wrap(True)
            label.set_max_width_chars(60)
            label.get_style_context().add_class("dim-label")
            box.pack_start(label, False, False, 0)
            return label

        def radio_row(group, text):
            row = Gtk.Box(spacing=10, margin_start=16)
            button = Gtk.RadioButton.new_with_label_from_widget(group, text)
            warn = Gtk.Label(xalign=0)
            row.pack_start(button, False, False, 0)
            row.pack_start(warn, False, False, 0)
            box.pack_start(row, False, False, 0)
            return button, warn

        header("語音辨識")
        self.asr_groq, self.asr_warn = radio_row(None, "Groq（雲端，較準）")
        self.asr_local, _ = radio_row(self.asr_groq, "本機（不送雲端）")
        header("AI 整理用哪一家")
        note("只在潤飾模式選「AI 整理」時使用；要不要用 AI 仍由選單的潤飾模式決定。")
        self.polish_groq, self.polish_groq_warn = radio_row(None, "Groq Qwen")
        self.polish_deepseek, self.polish_deepseek_warn = radio_row(self.polish_groq, "DeepSeek")
        for button, command in ((self.asr_groq, "asr groq"), (self.asr_local, "asr local"),
                                (self.polish_groq, "polish groq"), (self.polish_deepseek, "polish deepseek")):
            button.connect("toggled", self.on_choice, command)

        header("金鑰")
        note("金鑰依廠商存放：Groq 一把同時給辨識與 AI 整理用。只存在這台電腦（~/.config/voicetyper/，權限 600），不會顯示或寫進紀錄。")
        self.key_rows = {}
        for vendor, name in KEY_VENDORS:
            row = Gtk.Box(spacing=10, margin_start=16)
            label = Gtk.Label(label=name, xalign=0)
            label.set_size_request(90, -1)
            status = Gtk.Label(label="尚未設定", xalign=0)
            status.set_size_request(220, -1)
            button = Gtk.Button(label="設定…")
            button.connect("clicked", lambda _b, v=vendor: self.tray.ask_key(v, parent=self))
            for widget, expand in ((label, False), (status, True), (button, False)):
                row.pack_start(widget, expand, expand, 0)
            box.pack_start(row, False, False, 0)
            env = note("")
            env.set_margin_start(16)
            env.set_no_show_all(True)
            self.key_rows[vendor] = (status, button, env)

        close = Gtk.Button(label="關閉")
        close.connect("clicked", lambda *_: self.hide())
        bottom = Gtk.Box()
        bottom.pack_end(close, False, False, 0)
        box.pack_start(bottom, False, False, 8)
        box.show_all()

    def on_close(self, *_):
        self.hide()
        return True  # keep the window object; reopened from the menu

    def on_choice(self, button, command):
        if not self.syncing and button.get_active():
            self.tray.command(command)

    def update(self, data, verified):
        self.syncing = True
        asr = data.get("asr", "groq")
        polish = data.get("polish", "groq")
        (self.asr_local if asr == "local" else self.asr_groq).set_active(True)
        (self.polish_deepseek if polish == "deepseek" else self.polish_groq).set_active(True)
        keys = data.get("keys") or {}
        groq = keys.get("groq", {}).get("present", bool(data.get("groq_key")))
        deepseek = keys.get("deepseek", {}).get("present", False)
        self.asr_warn.set_text("" if groq else "⚠ 尚未設定金鑰，會改用本機辨識")
        self.polish_groq_warn.set_text("" if groq else "⚠ 尚未設定金鑰")
        self.polish_deepseek_warn.set_text("" if deepseek else "⚠ 尚未設定金鑰")
        for vendor, name in KEY_VENDORS:
            info = keys.get(vendor, {})
            present = info.get("present", groq if vendor == "groq" else False)
            status, button, env = self.key_rows[vendor]
            status.set_text(key_status_text(present, verified.get(vendor)))
            button.set_label("更換…" if present else "設定…")
            env.set_text("目前使用環境變數的 %s 金鑰，在這裡更換不會生效。" % name)
            env.set_visible(bool(info.get("from_env")))
        self.syncing = False


class Tray:
    def __init__(self):
        self.pending = False
        self.syncing = False
        self.data = {}
        self.key_verified = {}      # vendor -> True/False/None learned this run (never the key)
        self.providers_window = None
        self.indicator = Indicator.Indicator.new(
            "whispertyper", str(ROOT / "icons/idle.svg"), Indicator.IndicatorCategory.APPLICATION_STATUS)
        self.indicator.set_title("WhisperTyper")
        self.indicator.set_status(Indicator.IndicatorStatus.ACTIVE)
        self.menu = Gtk.Menu()
        self.status = self.item("WhisperTyper · 待命", sensitive=False)
        self.engine = self.item("辨識引擎：載入中…", sensitive=False)
        self.last = self.item("上一句：—", sensitive=False)
        self.item("変換：開始／結束錄音", sensitive=False)
        self.separator()
        self.toggle = self.item("開始錄音", lambda *_: self.command("toggle", delay=True))
        self.cancel = self.item("取消錄音", lambda *_: self.command("cancel"))
        self.separator()
        self.mode_items = {}
        group = None
        for mode, label in MODES.items():
            item = Gtk.RadioMenuItem.new_with_label_from_widget(group, label)
            if group is None:
                group = item
            item.connect("toggled", self.mode_changed, mode)
            self.mode_items[mode] = item
            self.menu.append(item)
        self.separator()
        self.ai = Gtk.CheckMenuItem(label="允許 AI 潤飾（Groq）")
        self.ai.connect("toggled", lambda *_: None if self.syncing else self.command("ai"))
        self.menu.append(self.ai)
        self.item("自訂詞彙…", self.open_vocabulary)
        self.item("服務與金鑰…", self.show_providers)
        self.autostart = Gtk.CheckMenuItem(label="登入後自動啟動")
        self.autostart.set_active(self.autostart_enabled())
        self.autostart.connect("toggled", self.change_autostart)
        self.menu.append(self.autostart)
        self.item("查看記錄", self.show_logs)
        self.separator()
        self.reload_item = self.item("重啟並載入程式", self.reload_app)
        self.item("結束 WhisperTyper", self.quit)
        self.menu.show_all()
        self.indicator.set_menu(self.menu)
        GLib.timeout_add(500, self.poll)
        self.poll()

    def item(self, label, callback=None, sensitive=True):
        item = Gtk.MenuItem(label=label)
        item.set_sensitive(sensitive)
        if callback:
            item.connect("activate", callback)
        self.menu.append(item)
        return item

    def separator(self):
        self.menu.append(Gtk.SeparatorMenuItem())

    def command(self, command, delay=False):
        def run():
            try:
                request(command)
            except OSError:
                subprocess.run(["notify-send", "WhisperTyper", "語音服務尚未就緒，請稍後再試。"])
            GLib.idle_add(lambda: (self.poll(), False)[1])
        def start():
            threading.Thread(target=run, daemon=True).start()
            return False
        if delay:
            GLib.timeout_add(300, start)
        else:
            start()

    def poll(self):
        if self.pending:
            return True
        self.pending = True
        def run():
            try:
                data = json.loads(request("status-json"))
            except (OSError, ValueError):
                data = {"state": "offline", "mode": "ai", "deepseek": False, "engine": "載入中…"}
            GLib.idle_add(self.refresh, data)
        threading.Thread(target=run, daemon=True).start()
        return True

    def set_icon(self, value):
        # 閃退排查的足跡：換圖示會經 D-Bus 進 gnome-shell（appindicator 擴充）。
        # journalctl -o short-precise 可對到毫秒，和 kernel 的 segfault 時間比對。
        print("tray icon ->", value[0], flush=True)
        self.indicator.set_icon_full(str(ROOT / "icons" / (value[0] + ".svg")), value[1])

    def apply(self, key, value, setter):
        """Call setter(value) only when value differs from what was last applied for key.

        Every call into the indicator or menu crosses into gnome-shell over D-Bus, so
        the 500 ms poll must not repeat calls whose result would be identical.
        """
        applied = self.__dict__.setdefault("applied", {})
        if key in applied and applied[key] == value:
            return
        applied[key] = value
        setter(value)

    @staticmethod
    def sync_toggle(widget, wanted):
        """Compare against the widget itself (local GTK read, no D-Bus), so a click whose
        backend command failed is pulled back to the backend value on the next poll."""
        if bool(widget.get_active()) != bool(wanted):
            widget.set_active(wanted)

    def refresh(self, data):
        self.pending = False
        self.syncing = True
        self.data = data
        state = data.get("state", "offline")
        label = LABELS.get(state, state)
        self.apply("status", "WhisperTyper · " + label, self.status.set_label)
        self.apply("engine", "辨識引擎：" + data.get("engine", "small · CPU int8"), self.engine.set_label)
        self.apply("last", "上一句：" + self.describe_last(data.get("last")), self.last.set_label)
        self.apply("icon", (state, label), self.set_icon)
        self.apply("indicator_label", label, lambda v: self.indicator.set_label(v, "錄音中"))
        self.apply("toggle_label", "結束錄音並辨識" if state == "recording" else "開始錄音", self.toggle.set_label)
        self.apply("toggle_sensitive", state in {"idle", "recording"}, self.toggle.set_sensitive)
        self.apply("cancel_sensitive", state == "recording", self.cancel.set_sensitive)
        self.apply("reload_sensitive", can_reload(state), self.reload_item.set_sensitive)
        self.sync_toggle(self.mode_items.get(data.get("mode"), self.mode_items["ai"]), True)
        self.sync_toggle(self.ai, data.get("deepseek", False))
        polish = "DeepSeek" if data.get("polish") == "deepseek" else "Groq"
        self.apply("ai_label", "允許 AI 潤飾（%s）" % polish, self.ai.set_label)
        self.apply("ai_mode_label", "AI 整理（%s）" % ("DeepSeek" if data.get("polish") == "deepseek" else "Groq Qwen"),
                   self.mode_items["ai"].set_label)
        verified = self.__dict__.setdefault("key_verified", {})
        for vendor in data.get("rejected") or ():
            verified[vendor] = False
        window = self.__dict__.get("providers_window")
        if window is not None:
            window.update(data, verified)
        self.syncing = False
        return False

    @staticmethod
    def describe_last(last):
        if not last:
            return "—"
        engines = {"groq:whisper-large-v3": "Groq", "groq:whisper-large-v3-turbo": "Groq", "local": "本機", "local(fallback)": "本機（Groq 失敗）",
                   "groq:qwen/qwen3.8-27b": "Groq", "deepseek": "DeepSeek", "rules": "規則（AI 未回應）", "none": "無"}
        asr = last.get("asr_engine", "")
        polish = last.get("polish_engine", "")
        return "%.1f 秒（辨識 %s · 潤飾 %s）" % (
            last.get("total", 0.0), engines.get(asr, asr or "?"), engines.get(polish, polish or "?"))

    def show_providers(self, *_):
        if self.providers_window is None:
            self.providers_window = ProvidersWindow(self)
        self.providers_window.update(self.data, self.key_verified)
        self.providers_window.present()
        self.poll()

    def open_vocabulary(self, *_):
        try:
            if not VOCAB_PATH.exists():
                CONFIG_DIR.mkdir(parents=True, exist_ok=True)
                fd = os.open(VOCAB_PATH, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(VOCAB_TEMPLATE)
            subprocess.Popen(["xdg-open", str(VOCAB_PATH)])
            subprocess.Popen(["notify-send", "WhisperTyper", "改完存檔，下一句就生效（不用重啟）。"])
        except OSError:
            subprocess.run(["notify-send", "WhisperTyper", "無法開啟詞彙檔：" + str(VOCAB_PATH)])

    def mode_changed(self, item, mode):
        if not self.syncing and item.get_active():
            self.command("mode " + mode)

    @staticmethod
    def autostart_enabled():
        return subprocess.run(["systemctl", "--user", "is-enabled", "voicetyper-tray.service"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0

    def change_autostart(self, item):
        action = "enable" if item.get_active() else "disable"
        result = subprocess.run(["systemctl", "--user", action, "voicetyper.service", "voicetyper-tray.service"],
                                capture_output=True)
        if result.returncode:
            subprocess.run(["notify-send", "WhisperTyper", "無法變更自動啟動設定。"])

    def ask_key(self, vendor="groq", parent=None):
        name = dict(KEY_VENDORS)[vendor]
        dialog = Gtk.Dialog(title="WhisperTyper · %s 金鑰" % name, transient_for=parent, modal=parent is not None)
        dialog.add_buttons("取消", Gtk.ResponseType.CANCEL, "儲存並驗證", Gtk.ResponseType.OK)
        dialog.set_default_size(460, -1)
        save_button = dialog.get_widget_for_response(Gtk.ResponseType.OK)
        save_button.set_sensitive(False)
        content = dialog.get_content_area()
        content.set_border_width(16)
        content.set_spacing(10)
        content.add(Gtk.Label(label="貼上 %s API Key（只存在這台電腦，權限 600）：" % name, xalign=0))
        entry = Gtk.Entry()
        entry.set_visibility(False)          # shows ● per character, never the text
        entry.set_invisible_char("●")
        content.add(entry)
        show = Gtk.CheckButton(label="顯示內容（核對用）")
        show.connect("toggled", lambda button: entry.set_visibility(button.get_active()))
        content.add(show)
        feedback = Gtk.Label(label="尚未輸入", xalign=0)
        content.add(feedback)
        state = {"key": None}

        def changed(*_):
            key, message = providers.validate_key(vendor, entry.get_text())
            state["key"] = key
            feedback.set_text(message)
            save_button.set_sensitive(key is not None)

        entry.connect("changed", changed)
        entry.connect("activate", lambda *_: state["key"] and dialog.response(Gtk.ResponseType.OK))
        dialog.show_all()
        response = dialog.run()
        key = state["key"]
        dialog.destroy()
        if response != Gtk.ResponseType.OK or not key:
            return
        try:
            cloud_asr.save_key(str(CONFIG_DIR / ("%s.key" % vendor)), key)
        except OSError:
            subprocess.run(["notify-send", "WhisperTyper", "無法儲存 %s 金鑰。" % name])
            return
        self.key_verified.pop(vendor, None)

        def verify():
            ok, message = providers.check_key(vendor, key)
            self.key_verified[vendor] = ok
            subprocess.run(["notify-send", "WhisperTyper", "%s 金鑰已儲存。%s" % (name, message)])
            GLib.idle_add(lambda: (self.poll(), False)[1])

        threading.Thread(target=verify, daemon=True).start()

    def show_logs(self, *_):
        logs = subprocess.run(["journalctl", "--user", "-u", "voicetyper", "-u", "voicetyper-tray", "-n", "100", "--no-pager"],
                              capture_output=True).stdout
        child = subprocess.Popen(["zenity", "--text-info", "--title=WhisperTyper · 記錄", "--width=800", "--height=500"], stdin=subprocess.PIPE)
        threading.Thread(target=child.communicate, args=(logs,), daemon=True).start()

    def reload_app(self, *_):
        if not can_reload(self.data.get("state", "idle")):
            return
        repo_dir = resolve_repo_dir(ROOT)
        if repo_dir is None:
            subprocess.run(["notify-send", "WhisperTyper",
                            "找不到專案原始碼目錄，請先在專案目錄執行 bash linux/install-ui.sh。"])
            return
        script = repo_dir / "linux/reload.sh"
        if not script.is_file():
            script = ROOT / "reload.sh"
        if not script.is_file():
            subprocess.run(["notify-send", "WhisperTyper", "找不到 linux/reload.sh，無法載入新程式。"])
            return
        cmd = ["systemd-run", "--user", "--collect"]
        for var in ("DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS"):
            if os.environ.get(var):
                cmd.append("--setenv=%s=%s" % (var, os.environ[var]))
        cmd.extend(["/usr/bin/env", "bash", str(script), str(repo_dir)])
        result = subprocess.run(cmd, capture_output=True)
        if result.returncode:
            subprocess.run(["notify-send", "WhisperTyper", "無法啟動重啟程序，請檢查 systemd 使用者服務狀態。"])

    def quit(self, *_):
        subprocess.Popen(["systemctl", "--user", "stop", "voicetyper.service", "voicetyper-tray.service"])
        Gtk.main_quit()


if __name__ == "__main__":
    Tray()
    Gtk.main()
