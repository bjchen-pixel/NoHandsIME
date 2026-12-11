"""S12 U3: the GTK settings pages (services and keys, custom service, local model) show English under an
English UI and today's Chinese under a Chinese one. GTK is a recording stub, so the pages are built for real
and every text handed to a widget is read back."""
import importlib.util
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import zh_ui  # noqa: F401

TRAY = Path(__file__).resolve().parents[1] / "voicetyper-tray.py"
CJK = re.compile("[　-〿㐀-鿿＀-￯]")


class FakeWindow:
    """Gtk.Window stand-in: remembers the title, answers any other call with a mock."""
    def __init__(self, title="", **_):
        self.title = title

    def __getattr__(self, name):
        return MagicMock()


def load_tray():
    gi = MagicMock()
    gi.repository.Gtk.Window = FakeWindow
    with patch.dict(sys.modules, {"gi": gi, "gi.repository": gi.repository}):
        spec = importlib.util.spec_from_file_location("voicetyper_tray_pages", TRAY)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


tray = load_tray()
linux_text = tray.linux_text


def shown_texts(gtk, title=None):
    """Every user-visible text given to a widget of the stub (labels, buttons, titles, placeholders)."""
    texts = [title] if title else []
    for widget in (gtk.Label, gtk.Button, gtk.CheckButton, gtk.Entry):
        for call in widget.call_args_list:
            texts += [v for k, v in call.kwargs.items() if k in ("label", "placeholder_text") and isinstance(v, str)]
    texts += [call.args[1] for call in gtk.RadioButton.new_with_label_from_widget.call_args_list]
    for mock in gtk.mock_calls:
        name = str(mock[0])
        if name.endswith(("set_markup", "set_text", "set_label", "set_placeholder_text", "set_title")) and mock[1] \
                and isinstance(mock[1][0], str):
            texts.append(re.sub(r"</?b>", "", mock[1][0]))
    for call in gtk.Dialog.call_args_list:
        texts.append(call.kwargs.get("title", ""))
    return [x for x in texts if x]


def build(page, lang):
    gtk = MagicMock()
    gtk.ComboBoxText.return_value.get_active.return_value = -1
    saved = {"base_url": "", "model": "", "has_key": False}
    with linux_text.forced(lang), patch.object(tray, "Gtk", gtk), patch.object(tray, "GLib", MagicMock()), \
            patch.object(tray, "custom_page_state", return_value=saved), \
            patch.object(tray.threading, "Thread", MagicMock()):
        window = tray.ProvidersWindow(MagicMock(data={}, key_verified={}))
        if page == "providers":
            return shown_texts(gtk, window.title)
        gtk.reset_mock()
        if page == "custom":
            window.open_custom_page()
        else:
            window.open_local_page("ollama")
        return shown_texts(gtk)


class EnglishPagesTests(unittest.TestCase):
    def check(self, page, expected):
        texts = build(page, "en")
        self.assertEqual([x for x in texts if CJK.search(x)], [])
        for text in expected:
            self.assertIn(text, texts)

    def test_the_services_and_keys_page_is_english(self):
        self.check("providers", ["WhisperTyper · Services and keys", "Speech recognition", "Keys", "Close",
                                 "Groq (cloud, more accurate)", "AI polish provider", "Not set up"])

    def test_the_custom_service_page_is_english(self):
        self.check("custom", ["WhisperTyper · Custom (OpenAI-compatible)", "Address", "Key (optional)", "Clear key",
                              "Model", "Test", "Cancel", "Save"])

    def test_the_local_model_page_is_english(self):
        self.check("local", ["Model", "Test", "Cancel", "Save"])


class ChinesePagesTests(unittest.TestCase):
    def test_the_chinese_pages_are_unchanged(self):
        self.assertTrue({"WhisperTyper · 服務與金鑰", "語音辨識", "金鑰", "關閉"} <= set(build("providers", "zh")))
        self.assertTrue({"網址", "金鑰（可留空）", "清除金鑰", "模型", "測試", "取消", "儲存"} <= set(build("custom", "zh")))
        self.assertTrue({"模型", "測試", "取消", "儲存"} <= set(build("local", "zh")))


if __name__ == "__main__":
    unittest.main()
