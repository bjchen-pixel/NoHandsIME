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
sys.path.append(str(ROOT))
sys.path.append(str(ROOT.parent))  # repo checkout: shared modules live one level up
import cloud_asr  # noqa: E402  (installed next to this file by install-ui.sh)
import linux_text  # noqa: E402
import providers  # noqa: E402
import translation  # noqa: E402
from linux_text import N_, t, t_state  # noqa: E402

CONFIG_DIR = Path.home() / ".config/voicetyper"
VOCAB_PATH = CONFIG_DIR / "vocabulary.txt"
GROQ_KEY_PATH = CONFIG_DIR / "groq.key"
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
LABELS = {"idle": N_("待命"), "recording": N_("錄音中"), "busy": N_("辨識中"), "offline": N_("服務啟動中")}
MODES = {"raw": N_("原文"), "clean": N_("去贅字"), "ai": N_("AI 整理")}
MODE_ORDER = ("clean", "ai", "raw")   # the menu's radio order, the same as the Mac's


def state_label(state):
    """The status word of a daemon state in the UI language (an unknown state shows as it is)."""
    return t(LABELS[state]) if state in LABELS else state


def toggle_label(state):
    """The start/stop row: the hotkey that does the same is part of its title."""
    return (t("停止錄音（%s）") if state == "recording" else t("開始錄音（%s）")) % t("変換")


def status_line(state, engine):
    """The grey first row of the menu: state and recognition engine in one line."""
    return "● %s · %s" % (state_label(state), engine)


def mode_label(mode):
    return t(MODES[mode])


def request(command, timeout=1):
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(timeout)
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
        return t("尚未設定")
    return {True: t("可以使用 ✓"), False: t("被拒絕，請到後台重新產生")}.get(verified, t("尚未驗證"))


def _polish_label(vendor):
    entry = next((o for o in providers.polish_options(linux_text.lang()) if o["id"] == vendor), None)
    return entry["label"] if entry else "Groq Qwen"


def polish_mode_label(vendor):
    """Menu text of the AI polish mode: names the vendor from the table (Groq Qwen if unknown)."""
    return t("AI 整理（%s）") % _polish_label(vendor)


def translate_menu_label(setting):
    """Menu text of the translate switch from status-json's "translate" (en/ja/ko/off)."""
    code = translation.parse(setting)
    if code is None:
        return t("翻譯輸出：%s") % t_state("關閉")
    zh_name = next(name for c, name, _ in translation.LANGUAGES if c == code)
    return t("翻譯輸出：%s") % (t("翻成%s") % linux_text.tr(zh_name, linux_text.lang()))


def translate_badge(setting):
    """EN/JA/KO beside the tray status text; empty when translation is off."""
    return translation.badge(setting)


def speak_menu_label(setting, languages):
    """Menu text of the spoken-language submenu: 「說話語言：English」; unknown ids show as they are."""
    return t("說話語言：%s") % spoken_label(setting, languages)


def spoken_label(setting, languages):
    """Name of a spoken language: from the backend's table, else the id (zh-TW is always known)."""
    setting = setting or "zh-TW"
    label = next((lang.get("label") for lang in languages or () if lang.get("id") == setting), None)
    if label is None and setting == "zh-TW":
        label = t("繁體中文")
    return label or setting


def speak_badge(setting):
    """EN style mark (id before '-', upper-cased) beside the tray text; empty for the default zh-TW."""
    if not setting or setting == "zh-TW":
        return ""
    return setting.split("-")[0].upper()


def indicator_badge(data):
    """The mark beside the tray status: the spoken language when it is not zh-TW (translation does not
    apply then), else the translate language."""
    return speak_badge(data.get("speak")) or translate_badge(data.get("translate"))


def translate_item_state(data):
    """(menu text, sensitive) of 「翻譯輸出」: unusable when speaking another language, and outside AI mode
    with AI polishing allowed (translation rides on it)."""
    speak = data.get("speak") or "zh-TW"
    if speak != "zh-TW":
        return t("翻譯輸出（說%s時不適用）") % spoken_label(speak, data.get("speak_languages")), False
    if data.get("mode") == "ai" and bool(data.get("deepseek")):
        return translate_menu_label(data.get("translate") or "off"), True
    return t("翻譯輸出（需選 AI 整理並允許 AI 潤飾）"), False


def polish_toggle_label(vendor):
    """Menu text of the cloud-polish switch: the vendor's plain table label (Groq if unknown)."""
    entry = providers.provider(vendor)
    return t("允許 AI 潤飾（%s）") % (linux_text.tr(entry["label"], linux_text.lang()) if entry else "Groq")


def polish_warning(option, keys):
    """Warning beside a polish choice: only for a vendor that needs a key and has none."""
    if option["needs_key"] and not keys.get(option["id"], {}).get("present", False):
        return t("⚠ 尚未設定金鑰")
    return ""


def vendor_key_path(vendor):
    """Where the tray saves a table vendor's key: CONFIG_DIR plus the table's key_file."""
    return str(CONFIG_DIR / providers.provider(vendor)["key_file"])


def selected_polish(value):
    """The polish choice to show as selected: the daemon's value if the table knows it, else groq."""
    return value if providers.is_valid_polish(value) else "groq"


def custom_page_state(send=None):
    """Saved custom-service settings for the page: base_url, model, has_key (never the key), configured."""
    send = send or request  # looked up at call time so a screenshot helper can swap request
    try:
        data = json.loads(send("custom-get"))
    except (OSError, ValueError):
        data = {}
    state = {"base_url": data.get("base_url") or "", "model": data.get("model") or "",
             "has_key": bool(data.get("has_key"))}
    state["configured"] = bool(state["base_url"] and state["model"])
    return state


CUSTOM_TEST_TIMEOUT = 20  # the daemon's own network limit is about 15 s


def custom_test(base_url, model, typed_key, cleared, send=None):
    """The page's 「測試」: (ok, message). The key is sent only when typed (or "" after clearing);
    an untouched field omits it so the daemon may apply the stored key to the stored URL."""
    send = send or request
    body = {"base_url": base_url, "model": model}
    key = providers.custom_test_key(typed_key, cleared)
    if key is not None:
        body["key"] = key
    try:
        reply = json.loads(send("custom-test " + json.dumps(body, ensure_ascii=False), CUSTOM_TEST_TIMEOUT))
        return bool(reply["ok"]), t(str(reply.get("message", "")))
    except OSError:
        return False, t("語音服務沒有回應，請稍後再試。")
    except (ValueError, KeyError, TypeError, AttributeError):
        return False, t("語音服務回應無法讀取。")


def custom_save(base_url, model, typed_key, cleared, send=None):
    """The page's 「儲存」: (ok, message). Validate everything first, then write the key file (0600)
    or delete it, then send the address to the daemon, then select custom as the polish vendor.
    A failure leaves everything after it untouched."""
    send = send or request
    action, key = providers.custom_key_action(typed_key, cleared)
    for checked, problem in (providers.validate_custom_url(base_url), providers.validate_custom_model(model)):
        if checked is None:
            return False, t(problem)
    if action == "set":
        key, message = providers.validate_key("custom", key)
        if key is None:
            return False, t(message)
    path = vendor_key_path("custom")
    try:
        if action == "set":
            cloud_asr.save_key(path, key)
        elif action == "clear":
            try:
                os.remove(path)
            except FileNotFoundError:
                pass
    except OSError:
        return False, t("金鑰儲存失敗，請再試一次") if action == "set" else t("金鑰清除失敗，請手動刪除 %s") % path
    try:
        reply = json.loads(send("custom-set " + json.dumps({"base_url": base_url, "model": model}, ensure_ascii=False)))
        if not reply["ok"]:
            return False, t(str(reply.get("message", "")))
        send("polish custom")
    except OSError:
        return False, t("語音服務沒有回應，請稍後再試。")
    except (ValueError, KeyError, TypeError, AttributeError):
        return False, t("語音服務回應無法讀取。")
    return True, ""


LOCAL_DETECT_TIMEOUT = 30  # the daemon probes every model, about a second each at most
LOCAL_TEST_TIMEOUT = 45    # the local polish limit is 30 s


def local_page_detect(vendor, send=None):
    """What the daemon sees on this vendor's localhost address: {"running", "models", "model"}
    (model is the saved choice, "" if none). Anything unreadable reads as not running."""
    send = send or request
    nothing = {"running": False, "models": [], "model": ""}
    try:
        data = json.loads(send("local-models " + vendor, LOCAL_DETECT_TIMEOUT))
        models = [m for m in data["models"] if isinstance(m, str)]
        return {"running": bool(data["running"]), "models": models, "model": str(data.get("model") or "")}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return nothing


def _local_reply(send, command, timeout):
    """(ok, message) of a local-set / local-test reply."""
    try:
        reply = json.loads(send(command, timeout))
        return bool(reply["ok"]), t(str(reply.get("message", "")))
    except OSError:
        return False, t("語音服務沒有回應，請稍後再試。")
    except (ValueError, KeyError, TypeError, AttributeError):
        return False, t("語音服務回應無法讀取。")


def local_test(vendor, model, send=None):
    """The local page's 「測試」: (ok, message)."""
    return _local_reply(send or request, "local-test %s %s" % (vendor, json.dumps({"model": model}, ensure_ascii=False)),
                        LOCAL_TEST_TIMEOUT)


def local_save(vendor, model, send=None):
    """The local page's 「儲存」: (ok, message). Save the model, then select the vendor as polish;
    when the save fails nothing is selected."""
    send = send or request
    ok, message = _local_reply(send, "local-set %s %s" % (vendor, json.dumps({"model": model}, ensure_ascii=False)), 1)
    if not ok:
        return False, message
    try:
        send("polish " + vendor)
    except OSError:
        return False, t("語音服務沒有回應，請稍後再試。")
    return True, ""


class ProvidersWindow(Gtk.Window):
    """「服務與金鑰…」 (docs/v2/PROVIDERS-SPEC.md). Choices apply at once; keys go through ask_key."""

    def __init__(self, tray):
        super().__init__(title="WhisperTyper · " + t("服務與金鑰"))
        self.tray = tray
        self.syncing = False
        self.custom_model = ""      # saved model name, fetched from the daemon (never the key)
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

        header(t("語音辨識"))
        self.asr_groq, self.asr_warn = radio_row(None, t("Groq（雲端，較準）"))
        self.asr_local, _ = radio_row(self.asr_groq, t("本機（不送雲端）"))
        header(t("AI 整理用哪一家"))
        note(t("只在潤飾模式選「AI 整理」時使用；要不要用 AI 仍由選單的潤飾模式決定。"))
        self.polish_options = providers.polish_options(linux_text.lang())  # rows come from the provider table
        self.polish_buttons, self.polish_warns, first = {}, {}, None
        for option in self.polish_options:
            button, warn = radio_row(first, option["label"])
            first = first or button
            self.polish_buttons[option["id"]], self.polish_warns[option["id"]] = button, warn
            if option["id"] == "custom":  # 「設定…」 next to the radio reopens the custom page
                settings = Gtk.Button(label=t("設定…"))
                settings.connect("clicked", lambda *_: self.open_custom_page())
                warn.get_parent().pack_start(settings, False, False, 0)
            if option["id"] in providers.local_vendors():  # 「選模型…」 next to a local radio opens its page
                pick = Gtk.Button(label=t(providers.LOCAL_PICK_BUTTON))
                pick.connect("clicked", lambda _b, vendor=option["id"]: self.open_local_page(vendor))
                warn.get_parent().pack_start(pick, False, False, 0)
            button.connect("toggled", self.on_choice, "polish " + option["id"])
        for button, command in ((self.asr_groq, "asr groq"), (self.asr_local, "asr local")):
            button.connect("toggled", self.on_choice, command)

        header(t("金鑰"))
        note(t("金鑰依廠商存放：Groq 一把同時給辨識與 AI 整理用。只存在這台電腦（~/.config/voicetyper/，權限 600），不會顯示或寫進紀錄。"))
        self.key_rows = {}
        self.key_options = providers.key_options(linux_text.lang())
        for option in self.key_options:
            vendor, name = option["id"], option["label"]
            row = Gtk.Box(spacing=10, margin_start=16)
            label = Gtk.Label(label=name, xalign=0)
            label.set_size_request(90, -1)
            status = Gtk.Label(label=t("尚未設定"), xalign=0)
            status.set_size_request(220, -1)
            button = Gtk.Button(label=t("設定…"))
            button.connect("clicked", lambda _b, v=vendor: self.tray.ask_key(v, parent=self))
            for widget, expand in ((label, False), (status, True), (button, False)):
                row.pack_start(widget, expand, expand, 0)
            box.pack_start(row, False, False, 0)
            env = note("")
            env.set_margin_start(16)
            env.set_no_show_all(True)
            self.key_rows[vendor] = (status, button, env)

        close = Gtk.Button(label=t("關閉"))
        close.connect("clicked", lambda *_: self.hide())
        bottom = Gtk.Box()
        bottom.pack_end(close, False, False, 0)
        box.pack_start(bottom, False, False, 8)
        box.show_all()

    def on_close(self, *_):
        self.hide()
        return True  # keep the window object; reopened from the menu

    def on_choice(self, button, command):
        if self.syncing or not button.get_active():
            return
        if command == "polish custom":
            configured = bool((self.tray.data.get("custom") or {}).get("configured"))
            if providers.custom_choice_action(configured) == "open_page":
                self.update(self.tray.data, self.tray.key_verified)  # keep the previous vendor selected
                self.open_custom_page()
                return
        for vendor in providers.local_vendors():
            if command == "polish " + vendor:
                configured = bool((self.tray.data.get(vendor) or {}).get("configured"))
                if providers.local_choice_action(configured) == "open_page":
                    self.update(self.tray.data, self.tray.key_verified)  # keep the previous vendor selected
                    self.open_local_page(vendor)
                    return
        self.tray.command(command)

    def open_local_page(self, vendor):
        """Local model page (Ollama, LM Studio): detection status, model dropdown, 重新偵測, 測試／取消／儲存."""
        dialog = Gtk.Dialog(title=providers.local_page_title(vendor, linux_text.lang()), transient_for=self, modal=True)
        dialog.set_default_size(480, -1)
        content = dialog.get_content_area()
        content.set_border_width(16)
        content.set_spacing(6)

        def caption(text, dim=False):
            label = Gtk.Label(label=text, xalign=0)
            label.set_line_wrap(True)
            if dim:
                label.get_style_context().add_class("dim-label")
            content.add(label)
            return label

        status = caption(t(providers.LOCAL_DETECTING_TEXT))
        caption(t("模型"))
        row = Gtk.Box(spacing=8)
        combo = Gtk.ComboBoxText()
        redetect = Gtk.Button(label=t(providers.LOCAL_REDETECT_BUTTON))
        row.pack_start(combo, True, True, 0)
        row.pack_start(redetect, False, False, 0)
        content.add(row)
        result = caption("")
        caption(t(providers.LOCAL_PRIVACY_NOTE), dim=True)
        test = Gtk.Button(label=t("測試"))
        cancel = Gtk.Button(label=t("取消"))
        save = Gtk.Button(label=t("儲存"))
        save.get_style_context().add_class("suggested-action")
        actions = Gtk.Box(spacing=8)
        for widget in (save, cancel, test):  # left to right: 測試 取消 儲存
            actions.pack_end(widget, False, False, 0)
        content.add(actions)
        state = {"ids": [], "generation": 0, "testing": False, "saving": False, "closed": False}
        dialog.connect("destroy", lambda *_: state.update(closed=True))  # late idle_add callbacks check this

        def selected():
            index = combo.get_active()
            return state["ids"][index] if 0 <= index < len(state["ids"]) else None

        def update_buttons(*_):
            ready = providers.local_can_submit(selected())
            test.set_sensitive(providers.local_can_test(selected(), state["testing"]))
            save.set_sensitive(ready and not state["saving"])

        def show(detection, saved):
            status.set_text(providers.local_status_text(vendor, detection, linux_text.lang()))
            redetect.set_sensitive(detection is not None)
            items, index = providers.local_model_items(detection["models"] if detection else [], saved, linux_text.lang())
            state["ids"] = [model_id for model_id, _label in items]
            combo.remove_all()
            for _model_id, label in items:
                combo.append_text(label)
            if index is not None:
                combo.set_active(index)
            combo.set_sensitive(bool(items))
            update_buttons()

        def detect(*_):
            state["generation"] += 1
            generation = state["generation"]
            show(None, "")

            def run():
                found = local_page_detect(vendor)

                def apply():
                    if not state["closed"] and generation == state["generation"]:
                        show({"running": found["running"], "models": found["models"]}, found["model"])
                    return False
                GLib.idle_add(apply)
            threading.Thread(target=run, daemon=True).start()

        def finish_test(ok, message):
            if state["closed"]:
                return False
            state["testing"] = False
            test.set_label(t("測試"))
            update_buttons()
            result.set_text(providers.custom_result_text(ok, message, linux_text.lang()))
            return False

        def on_test(*_):
            model = selected()
            state["testing"] = True
            test.set_sensitive(False)
            test.set_label(t(providers.CUSTOM_TESTING_TEXT))
            result.set_text("")

            def run():
                ok, message = local_test(vendor, model)
                GLib.idle_add(finish_test, ok, message)
            threading.Thread(target=run, daemon=True).start()

        def finish_save(ok, message):
            if state["closed"]:
                return False
            state["saving"] = False
            update_buttons()
            if not ok:
                result.set_text(providers.custom_result_text(False, message, linux_text.lang()))
                return False
            dialog.destroy()
            self.tray.poll()
            return False

        def on_save(*_):
            model = selected()
            state["saving"] = True
            update_buttons()

            def run():  # two socket round-trips: never on the GTK thread
                ok, message = local_save(vendor, model)
                GLib.idle_add(finish_save, ok, message)
            threading.Thread(target=run, daemon=True).start()

        combo.connect("changed", update_buttons)
        redetect.connect("clicked", detect)
        test.connect("clicked", on_test)
        cancel.connect("clicked", lambda *_: dialog.destroy())
        save.connect("clicked", on_save)
        dialog.show_all()
        show(None, "")
        detect()

    def refresh_custom(self):
        """Fetch the saved model name off the GTK thread, then redraw the side text."""
        def run():
            state = custom_page_state()
            def apply():
                self.custom_model = state["model"]
                self.update(self.tray.data, self.tray.key_verified)
                return False
            GLib.idle_add(apply)
        threading.Thread(target=run, daemon=True).start()

    def open_custom_page(self):
        """「自訂（OpenAI 相容）…」: address, optional key, model, 測試／儲存／取消."""
        saved = custom_page_state()
        dialog = Gtk.Dialog(title="WhisperTyper · " + t("自訂（OpenAI 相容）"), transient_for=self, modal=True)
        dialog.set_default_size(480, -1)
        content = dialog.get_content_area()
        content.set_border_width(16)
        content.set_spacing(6)

        def caption(text, dim=False):
            label = Gtk.Label(label=text, xalign=0)
            label.set_line_wrap(True)
            if dim:
                label.get_style_context().add_class("dim-label")
            content.add(label)
            return label

        caption(t("網址"))
        url = Gtk.Entry(text=saved["base_url"], placeholder_text="https://…/v1")
        content.add(url)
        caption(t(providers.CUSTOM_URL_NOTE), dim=True)
        caption(t("金鑰（可留空）"))
        key_row = Gtk.Box(spacing=8)
        key = Gtk.Entry()
        key.set_visibility(False)           # never shows the text
        key.set_invisible_char("●")
        key.set_placeholder_text(providers.custom_key_placeholder(saved["has_key"], False, linux_text.lang()))
        clear = Gtk.Button(label=t("清除金鑰"))
        key_row.pack_start(key, True, True, 0)
        key_row.pack_start(clear, False, False, 0)
        content.add(key_row)
        caption(t("模型"))
        model = Gtk.Entry(text=saved["model"], placeholder_text="gpt-4o-mini / llama3")
        content.add(model)
        result = caption("")
        caption(t(providers.CUSTOM_PRIVACY_NOTE), dim=True)
        test = Gtk.Button(label=t("測試"))
        cancel = Gtk.Button(label=t("取消"))
        save = Gtk.Button(label=t("儲存"))
        save.get_style_context().add_class("suggested-action")
        actions = Gtk.Box(spacing=8)
        for widget in (save, cancel, test):  # left to right: 測試 取消 儲存
            actions.pack_end(widget, False, False, 0)
        content.add(actions)
        state = {"cleared": False}

        def on_clear(*_):
            key.set_text("")
            state["cleared"] = True
            key.set_placeholder_text(providers.custom_key_placeholder(saved["has_key"], True, linux_text.lang()))

        def finish_test(ok, message):
            test.set_sensitive(True)
            test.set_label(t("測試"))
            result.set_text(providers.custom_result_text(ok, message, linux_text.lang()))
            return False

        def on_test(*_):
            test.set_sensitive(False)
            test.set_label(t(providers.CUSTOM_TESTING_TEXT))
            result.set_text("")
            args = (url.get_text(), model.get_text(), key.get_text(), state["cleared"])

            def run():
                ok, message = custom_test(*args)
                GLib.idle_add(finish_test, ok, message)
            threading.Thread(target=run, daemon=True).start()

        def on_save(*_):
            ok, message = custom_save(url.get_text(), model.get_text(), key.get_text(), state["cleared"])
            if not ok:
                result.set_text(providers.custom_result_text(False, message, linux_text.lang()))
                return
            dialog.destroy()
            self.refresh_custom()
            self.tray.poll()

        clear.connect("clicked", on_clear)
        test.connect("clicked", on_test)
        cancel.connect("clicked", lambda *_: dialog.destroy())
        save.connect("clicked", on_save)
        dialog.show_all()

    def update(self, data, verified):
        self.syncing = True
        asr = data.get("asr", "groq")
        polish = selected_polish(data.get("polish", "groq"))
        (self.asr_local if asr == "local" else self.asr_groq).set_active(True)
        self.polish_buttons[polish].set_active(True)
        keys = data.get("keys") or {}
        groq = keys.get("groq", {}).get("present", bool(data.get("groq_key")))
        self.asr_warn.set_text("" if groq else t("⚠ 尚未設定金鑰，會改用本機辨識"))
        for option in self.polish_options:
            self.polish_warns[option["id"]].set_text(polish_warning(option, keys))
        custom = data.get("custom")
        if custom is not None and "custom" in self.polish_warns:
            self.polish_warns["custom"].set_text(
                providers.custom_side_text(bool(custom.get("configured")), self.custom_model, linux_text.lang()))
            self.polish_warns["custom"].get_style_context().add_class("dim-label")
        for vendor in providers.local_vendors():
            local = data.get(vendor)
            if local is not None and vendor in self.polish_warns:
                self.polish_warns[vendor].set_text(
                    providers.local_side_text(bool(local.get("configured")), str(local.get("model") or ""), linux_text.lang()))
                self.polish_warns[vendor].get_style_context().add_class("dim-label")
        for option in self.key_options:
            vendor, name = option["id"], option["label"]
            info = keys.get(vendor, {})
            present = info.get("present", groq if vendor == "groq" else False)
            status, button, env = self.key_rows[vendor]
            status.set_text(key_status_text(present, verified.get(vendor)))
            button.set_label(t("更換…") if present else t("設定…"))
            env.set_text(t("目前使用環境變數的 %s 金鑰，在這裡更換不會生效。") % name)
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
        self.status = self.item(status_line("idle", t("載入中…")), sensitive=False)
        self.last = self.item(t("上一句：%s") % "—", lambda *_: self.copy_last(), sensitive=False)
        self.separator()
        self.toggle = self.item(toggle_label("idle"), lambda *_: self.command("toggle", delay=True))
        self.cancel = self.item(t("取消錄音"), lambda *_: self.command("cancel"))
        self.cancel.set_no_show_all(True)   # shown only while recording / recognizing
        self.cancel.set_visible(False)
        self.separator()
        self.mode_items = {}
        group = None
        for mode in MODE_ORDER:
            item = Gtk.RadioMenuItem.new_with_label_from_widget(group, mode_label(mode))
            if group is None:
                group = item
            item.connect("toggled", self.mode_changed, mode)
            self.mode_items[mode] = item
            self.menu.append(item)
        # 「說話語言」：the backend owns speak= (config); rows are rebuilt from status-json.
        self.speak = Gtk.MenuItem(label=speak_menu_label("zh-TW", None))
        self.speak_menu = Gtk.Menu()
        self.speak.set_submenu(self.speak_menu)
        self.speak_items = {}
        self.menu.append(self.speak)
        self.build_speak_rows([{"id": "zh-TW", "label": t("繁體中文")}, {"id": "en", "label": "English"}])
        # 「翻譯輸出」：the backend owns translate= (config); rows are rebuilt from status-json.
        self.translate = Gtk.MenuItem(label=translate_menu_label("off"))
        self.translate_menu = Gtk.Menu()
        self.translate.set_submenu(self.translate_menu)
        self.translate_items = {}
        self.menu.append(self.translate)
        self.build_translate_rows([{"id": code, "label": t(zh_name)} for code, zh_name, _ in translation.LANGUAGES])
        self.separator()
        settings = self.submenu(t("設定"))
        self.item(t("服務與金鑰…"), self.show_providers, menu=settings)
        self.item(t("自訂詞彙…"), self.open_vocabulary, menu=settings)
        self.separator(settings)
        self.ai = Gtk.CheckMenuItem(label=polish_toggle_label("groq"))
        self.ai.connect("toggled", lambda *_: None if self.syncing else self.command("ai"))
        settings.append(self.ai)
        self.autostart = Gtk.CheckMenuItem(label=t("登入後自動啟動"))
        self.autostart.set_active(self.autostart_enabled())
        self.autostart.connect("toggled", self.change_autostart)
        settings.append(self.autostart)
        trouble = self.submenu(t("疑難排解"))
        self.item(t("查看記錄"), self.show_logs, menu=trouble)
        self.separator(trouble)
        self.reload_item = self.item(t("重啟並載入程式"), self.reload_app, menu=trouble)
        self.separator()
        self.item(t("結束 WhisperTyper"), self.quit)
        self.menu.show_all()
        self.indicator.set_menu(self.menu)
        GLib.timeout_add(500, self.poll)
        self.poll()

    def build_speak_rows(self, languages):
        for row in self.speak_menu.get_children():
            self.speak_menu.remove(row)
        self.speak_items = {}
        group = None
        for lang in languages:
            row = Gtk.RadioMenuItem.new_with_label_from_widget(group, lang["label"])
            if group is None:
                group = row
            row.connect("toggled", self.speak_changed, lang["id"])
            self.speak_items[lang["id"]] = row
            self.speak_menu.append(row)
        self.speak_menu.show_all()

    def speak_changed(self, item, value):
        if self.syncing or not item.get_active():
            return
        self.command("speak " + value)

    def build_translate_rows(self, languages):
        for row in self.translate_menu.get_children():
            self.translate_menu.remove(row)
        self.translate_items = {}
        group = None
        for value, label in [("off", t_state("關閉"))] + [(lang["id"], t("翻成%s") % lang["label"]) for lang in languages]:
            row = Gtk.RadioMenuItem.new_with_label_from_widget(group, label)
            if group is None:
                group = row
            row.connect("toggled", self.translate_changed, value)
            self.translate_items[value] = row
            self.translate_menu.append(row)
        self.translate_menu.show_all()

    def translate_changed(self, item, value):
        if self.syncing or not item.get_active():
            return
        self.command("translate " + value)

    def item(self, label, callback=None, sensitive=True, menu=None):
        item = Gtk.MenuItem(label=label)
        item.set_sensitive(sensitive)
        if callback:
            item.connect("activate", callback)
        (menu or self.menu).append(item)
        return item

    def separator(self, menu=None):
        (menu or self.menu).append(Gtk.SeparatorMenuItem())

    def submenu(self, label):
        """A row of the main menu that opens a submenu; returns the submenu."""
        row, sub = Gtk.MenuItem(label=label), Gtk.Menu()
        row.set_submenu(sub)
        self.menu.append(row)
        return sub

    def command(self, command, delay=False):
        def run():
            try:
                request(command)
            except OSError:
                subprocess.run(["notify-send", "WhisperTyper", t("語音服務尚未就緒，請稍後再試。")])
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
                data = {"state": "offline", "mode": "ai", "deepseek": False, "engine": t("載入中…")}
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
        label = state_label(state)
        self.apply("status", status_line(state, data.get("engine", "small · CPU int8")), self.status.set_label)
        self.apply("last", self.last_row_label(data.get("last")), self.last.set_label)
        self.apply("last_sensitive", self.last_row_clickable(data.get("last")), self.last.set_sensitive)
        self.apply("icon", (state, label), self.set_icon)
        badge = indicator_badge(data)
        self.apply("indicator_label", label + (" · " + badge if badge else ""),
                   lambda v: self.indicator.set_label(v, t("錄音中") + " · EN"))
        self.apply("toggle_label", toggle_label(state), self.toggle.set_label)
        self.apply("toggle_sensitive", state in {"idle", "recording"}, self.toggle.set_sensitive)
        self.apply("cancel_visible", state in {"recording", "busy"}, self.cancel.set_visible)
        self.apply("cancel_sensitive", state == "recording", self.cancel.set_sensitive)
        self.apply("reload_sensitive", can_reload(state), self.reload_item.set_sensitive)
        self.sync_toggle(self.mode_items.get(data.get("mode"), self.mode_items["ai"]), True)
        self.sync_toggle(self.ai, data.get("deepseek", False))
        self.apply("ai_label", polish_toggle_label(data.get("polish")), self.ai.set_label)
        self.apply("ai_mode_label", polish_mode_label(data.get("polish")), self.mode_items["ai"].set_label)
        if "speak" in self.__dict__:
            self.refresh_speak(data)
        if "translate" in self.__dict__:
            self.refresh_translate(data)
        verified = self.__dict__.setdefault("key_verified", {})
        for vendor in data.get("rejected") or ():
            verified[vendor] = False
        window = self.__dict__.get("providers_window")
        if window is not None:
            window.update(data, verified)
        self.syncing = False
        return False

    def refresh_speak(self, data):
        """The 「說話語言」 submenu: rows from the backend's table, the saved language checked."""
        languages = data.get("speak_languages")
        if languages:
            self.apply("speak_languages", tuple((lang.get("id"), lang.get("label")) for lang in languages),
                       lambda _: self.build_speak_rows(languages))
        setting = data.get("speak") or "zh-TW"
        self.apply("speak_label", speak_menu_label(setting, languages), self.speak.set_label)
        if setting in self.speak_items:
            self.sync_toggle(self.speak_items[setting], True)

    def refresh_translate(self, data):
        """The 「翻譯輸出」 submenu: usable only in AI mode with AI polishing allowed (translation rides on it)."""
        languages = data.get("translate_languages")
        if languages:
            self.apply("translate_languages", tuple((lang.get("id"), lang.get("label")) for lang in languages),
                       lambda _: self.build_translate_rows(languages))
        setting = data.get("translate") or "off"
        label, usable = translate_item_state(data)
        self.apply("translate_label", label, self.translate.set_label)
        self.apply("translate_sensitive", usable, self.translate.set_sensitive)
        if setting in self.translate_items:
            self.sync_toggle(self.translate_items[setting], True)

    LAST_SHOWN = 24  # characters of the last sentence shown in the row

    @staticmethod
    def last_row_label(last):
        """The row shows the start of the sentence itself; a password field shows a fixed hidden label instead."""
        last = last or {}
        if last.get("secure"):
            return t("上一句：（密碼欄，不顯示）")
        text = " ".join((last.get("text") or "").split())
        if not text:
            return t("上一句：%s") % "—"
        if len(text) > Tray.LAST_SHOWN:
            text = text[:Tray.LAST_SHOWN] + "…"
        return t("上一句：%s") % text

    @staticmethod
    def last_row_clickable(last):
        last = last or {}
        return bool(last.get("text")) and not last.get("secure")

    def copy_last(self):
        """Click on the last-sentence row: the whole sentence to the clipboard (wl-copy, as the daemon does)."""
        last = self.data.get("last") or {}
        text = last.get("text")
        if not text or last.get("secure"):
            return
        try:
            copied = subprocess.run(["wl-copy"], input=text.encode(), check=False).returncode == 0
        except OSError:
            copied = False
        subprocess.run(["notify-send", "WhisperTyper", t("已複製到剪貼簿") if copied else t("無法準備剪貼簿")])

    def show_providers(self, *_):
        if self.providers_window is None:
            self.providers_window = ProvidersWindow(self)
        self.providers_window.update(self.data, self.key_verified)
        self.providers_window.refresh_custom()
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
            subprocess.Popen(["notify-send", "WhisperTyper", t("改完存檔，下一句就生效（不用重啟）。")])
        except OSError:
            subprocess.run(["notify-send", "WhisperTyper", t("無法開啟詞彙檔：%s") % VOCAB_PATH])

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
            subprocess.run(["notify-send", "WhisperTyper", t("無法變更自動啟動設定。")])

    def ask_key(self, vendor="groq", parent=None):
        name = providers.provider(vendor)["label"]
        dialog = Gtk.Dialog(title=t("WhisperTyper · %s 金鑰") % name, transient_for=parent, modal=parent is not None)
        dialog.add_buttons(t("取消"), Gtk.ResponseType.CANCEL, t("儲存並驗證"), Gtk.ResponseType.OK)
        dialog.set_default_size(460, -1)
        save_button = dialog.get_widget_for_response(Gtk.ResponseType.OK)
        save_button.set_sensitive(False)
        content = dialog.get_content_area()
        content.set_border_width(16)
        content.set_spacing(10)
        content.add(Gtk.Label(label=t("貼上 %s API Key（只存在這台電腦，權限 600）：") % name, xalign=0))
        entry = Gtk.Entry()
        entry.set_visibility(False)          # shows ● per character, never the text
        entry.set_invisible_char("●")
        content.add(entry)
        show = Gtk.CheckButton(label=t("顯示內容（核對用）"))
        show.connect("toggled", lambda button: entry.set_visibility(button.get_active()))
        content.add(show)
        feedback = Gtk.Label(label=t("尚未輸入"), xalign=0)
        content.add(feedback)
        state = {"key": None}

        def changed(*_):
            key, message = providers.validate_key(vendor, entry.get_text())
            state["key"] = key
            feedback.set_text(t(message))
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
            cloud_asr.save_key(vendor_key_path(vendor), key)
        except OSError:
            subprocess.run(["notify-send", "WhisperTyper", t("無法儲存 %s 金鑰。") % name])
            return
        self.key_verified.pop(vendor, None)

        def verify():
            ok, message = providers.check_key(vendor, key)
            self.key_verified[vendor] = ok
            subprocess.run(["notify-send", "WhisperTyper", t("%s 金鑰已儲存。%s") % (name, t(message))])
            GLib.idle_add(lambda: (self.poll(), False)[1])

        threading.Thread(target=verify, daemon=True).start()

    def show_logs(self, *_):
        logs = subprocess.run(["journalctl", "--user", "-u", "voicetyper", "-u", "voicetyper-tray", "-n", "100", "--no-pager"],
                              capture_output=True).stdout
        child = subprocess.Popen(["zenity", "--text-info", "--title=WhisperTyper · " + t("記錄"), "--width=800", "--height=500"], stdin=subprocess.PIPE)
        threading.Thread(target=child.communicate, args=(logs,), daemon=True).start()

    def reload_app(self, *_):
        if not can_reload(self.data.get("state", "idle")):
            return
        repo_dir = resolve_repo_dir(ROOT)
        if repo_dir is None:
            subprocess.run(["notify-send", "WhisperTyper",
                            t("找不到專案原始碼目錄，請先在專案目錄執行 bash linux/install-ui.sh。")])
            return
        script = repo_dir / "linux/reload.sh"
        if not script.is_file():
            script = ROOT / "reload.sh"
        if not script.is_file():
            subprocess.run(["notify-send", "WhisperTyper", t("找不到 linux/reload.sh，無法載入新程式。")])
            return
        cmd = ["systemd-run", "--user", "--collect"]
        for var in ("DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS"):
            if os.environ.get(var):
                cmd.append("--setenv=%s=%s" % (var, os.environ[var]))
        cmd.extend(["/usr/bin/env", "bash", str(script), str(repo_dir)])
        result = subprocess.run(cmd, capture_output=True)
        if result.returncode:
            subprocess.run(["notify-send", "WhisperTyper", t("無法啟動重啟程序，請檢查 systemd 使用者服務狀態。")])

    def quit(self, *_):
        subprocess.Popen(["systemctl", "--user", "stop", "voicetyper.service", "voicetyper-tray.service"])
        Gtk.main_quit()


if __name__ == "__main__":
    Tray()
    Gtk.main()
