"""S12 U4: the Tk windows (status pill, copy-fallback window, providers, custom and local pages, key dialogs)
in English and (pinned) Chinese. ui.py needs Win32 and a display, so it is loaded with the Win32 call stubbed
and tkinter replaced by a recorder: every string handed to a widget or a dialog is collected and checked."""
import ctypes
import importlib.util
import os
import re
import sys
import unittest
from unittest import mock

import whispertyper_win  # noqa: F401
from whispertyper_win import text_en

CJK = re.compile("[　-〿㐀-鿿＀-￯]")
UI_PATH = os.path.join(os.path.dirname(whispertyper_win.__file__), "ui.py")


def load_real_ui():
    """The real ui.py (other tests put a stub under whispertyper_win.ui), with Win32 and tkinter stand-ins."""
    spec = importlib.util.spec_from_file_location("whispertyper_win.ui_under_test", UI_PATH)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.object(ctypes, "WinDLL", create=True, return_value=mock.MagicMock()), \
            mock.patch.dict(sys.modules, {"tkinter": mock.MagicMock(), "tkinter.simpledialog": mock.MagicMock()}):
        spec.loader.exec_module(module)
    return module


def strings_in(value, found):
    if isinstance(value, str):
        found.append(value)
    elif isinstance(value, (list, tuple, set)):
        for item in value:
            strings_in(item, found)
    elif isinstance(value, dict):
        for item in value.values():
            strings_in(item, found)


def shown_texts(*recorders):
    """Every string passed to a widget constructor, config()/title()/insert() call or dialog."""
    found = []
    for recorder in recorders:
        for call in recorder.mock_calls:
            strings_in(list(call.args), found)
            strings_in(call.kwargs, found)
    return found


class FakeAdapter:
    def __init__(self, polish="groq", keys=None):
        self._keys = keys if keys is not None else {}
        self.polish = polish

    def state(self):
        import providers
        return {"asr": "groq", "polish": self.polish, "keys": self._keys, "verified": {"groq": True, "openai": False},
                "polish_options": providers.polish_options(text_en.language()),
                "key_options": providers.key_options(text_en.language()),
                "custom": {"configured": False, "model": "", "base_url": "", "has_key": False},
                "ollama": {"configured": False, "model": ""}, "lmstudio": {"configured": True, "model": "qwen3"}}

    def custom_settings(self):
        return {"base_url": "", "model": "", "has_key": True}

    def local_models(self, vendor):
        return {"running": False, "models": [], "model": ""}

    def key_hint(self, vendor):
        return ""

    def validate_key(self, vendor, raw):
        return None, "尚未輸入"

    def save_and_verify_key(self, vendor, raw, done):
        self.saving = (vendor, raw)  # never calls back: the dialog stays on its "saving" text


class _UiCase(unittest.TestCase):
    LANG = "en"

    @classmethod
    def setUpClass(cls):
        cls.ui_module = load_real_ui()

    def setUp(self):
        text_en.set_language(self.LANG)
        self.addCleanup(text_en.set_language, "zh")
        self.tk = mock.MagicMock(name="tk")
        self.dialogs = mock.MagicMock(name="simpledialog")
        patcher = mock.patch.multiple(self.ui_module, tk=self.tk, simpledialog=self.dialogs)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.ui = self.ui_module.UI.__new__(self.ui_module.UI)
        self.ui.root = mock.MagicMock(name="root")
        self.ui._result = None
        self.ui._providers_adapter = FakeAdapter()
        self.ui.call = lambda fn, *args: None

    def texts(self):
        return shown_texts(self.tk, self.dialogs, self.ui.root)

    def with_providers_window(self):
        """The pages hang off the providers window."""
        self.ui._providers = mock.MagicMock(name="providers_window")

    def submit_vendor_key_dialog(self):
        """Open the key dialog, type a key and press Save; return the texts the feedback label was given."""
        self.tk.Button.return_value.__getitem__.return_value = "normal"
        self.with_providers_window()
        self.ui._ask_vendor_key("openai", "OpenAI")
        entry = self.tk.Entry.return_value
        entry.get.return_value = "sk-test"
        save = [c for c in self.tk.Button.return_value.config.call_args_list if "command" in c.kwargs][0]
        save.kwargs["command"]()
        return [c.kwargs["text"] for c in self.tk.Label.return_value.config.call_args_list if "text" in c.kwargs]

    def assertNoChinese(self, texts):
        self.assertEqual([t for t in texts if CJK.search(t)], [])


class EnglishWindowTests(_UiCase):
    def test_the_status_pill_is_english(self):
        self.assertEqual(self.ui_module.status_style("recording")[0], "●  Recording…  Right Alt to finish · Esc to cancel")
        self.assertEqual(self.ui_module.status_style("busy")[0], "⏳  Recognizing…")

    def test_the_copy_fallback_window_is_english(self):
        self.ui.show_result("some text", "Not typed automatically into a password or private field",
                            "No Groq key found; fell back to rule-based cleanup.")
        texts = self.texts()
        self.assertNoChinese(texts)
        for expected in ("WhisperTyper · Copied to the clipboard",
                         "Not typed automatically: Not typed automatically into a password or private field",
                         "No Groq key found; fell back to rule-based cleanup.\nThe text is on the clipboard. "
                         "Click back where you want to type and press Ctrl+V to paste. "
                         "Closing this window does not clear the clipboard.",
                         "Close", "Copy again"):
            self.assertIn(expected, texts)

    def test_the_key_prompts_are_english(self):
        self.ui.ask_key(lambda key: None)
        self.ui.ask_groq_key(lambda key: None)
        calls = [call.args[:2] for call in self.dialogs.askstring.call_args_list]
        self.assertEqual(calls, [
            ("WhisperTyper · DeepSeek key",
             "Paste your own DeepSeek API key (it is stored in Windows Credential Manager, never written to a file):"),
            ("WhisperTyper · Groq key",
             "Paste your own Groq API key (starts with gsk_; stored in Windows Credential Manager, "
             "never written to a file):")])

    def test_the_key_dialog_says_it_is_saving_and_verifying_in_english(self):
        texts = self.submit_vendor_key_dialog()
        self.assertEqual(texts[-1], "Saving and verifying…")

    def test_the_providers_window_is_english(self):
        self.ui.show_providers(FakeAdapter(keys={"groq": {"present": True}, "openai": {"present": True, "from_env": True}}))
        texts = self.texts()
        self.assertNoChinese(texts)
        for expected in ("WhisperTyper · Services and keys", "Speech recognition", "Groq (cloud, more accurate)",
                         "AI polish provider", "Keys", "Close", "Ready ✓", "Replace…", "Set…"):
            self.assertIn(expected, texts)

    def test_key_status_words_are_english(self):
        status = self.ui_module.UI.key_status_text
        self.assertEqual([status(False, None), status(True, True), status(True, False), status(True, None)],
                         ["Not set up", "Ready ✓", "Rejected; generate a new key in the provider's console",
                          "Not verified"])

    def test_the_custom_service_page_is_english(self):
        self.with_providers_window()
        self.ui._open_custom_page()
        texts = self.texts()
        self.assertNoChinese(texts)
        for expected in ("WhisperTyper · Custom (OpenAI-compatible)", "Address", "Key (optional)", "Clear key", "Model",
                         "Save", "Cancel", "Test", "e.g. gpt-4o-mini / llama3"):
            self.assertIn(expected, texts)

    def test_the_local_model_page_is_english(self):
        self.with_providers_window()
        self.ui._open_local_page("ollama")
        texts = self.texts()
        self.assertNoChinese(texts)
        for expected in ("Model", "Save", "Cancel", "Test"):
            self.assertIn(expected, texts)

    def test_the_vendor_key_dialog_is_english(self):
        self.with_providers_window()
        self.ui._ask_vendor_key("openai", "OpenAI")
        texts = self.texts()
        self.assertNoChinese(texts)
        for expected in ("WhisperTyper · OpenAI key", "Nothing entered yet", "Save and verify", "Cancel",
                         "Paste your OpenAI API key, to be stored in Windows Credential Manager:"):
            self.assertIn(expected, texts)


class ChineseWindowTests(_UiCase):
    LANG = "zh"

    def test_the_chinese_windows_are_unchanged(self):
        self.assertEqual(self.ui_module.status_style("recording")[0], "●  錄音中…  右 Alt 結束 · Esc 取消")
        self.assertEqual(self.ui_module.status_style("busy")[0], "⏳  辨識中…")
        self.ui.show_result("some text", "密碼或私密欄位不自動輸入", "警告")
        texts = self.texts()
        for expected in ("WhisperTyper · 已複製到剪貼簿", "未自動輸入：密碼或私密欄位不自動輸入",
                         "警告\n文字已在剪貼簿。點回要輸入的位置，按 Ctrl+V 即可貼上。關閉視窗不會清除剪貼簿。",
                         "關閉", "再複製一次"):
            self.assertIn(expected, texts)

    def test_the_chinese_key_dialog_still_says_saving_and_verifying(self):
        self.assertEqual(self.submit_vendor_key_dialog()[-1], "正在儲存並驗證…")

    def test_the_chinese_providers_window_is_unchanged(self):
        self.ui.show_providers(FakeAdapter(keys={"groq": {"present": True}}))
        texts = self.texts()
        for expected in ("WhisperTyper · 服務與金鑰", "語音辨識", "Groq（雲端，較準）", "本機（不送雲端）",
                         "AI 整理用哪一家", "金鑰", "可以使用 ✓", "更換…", "設定…", "尚未設定", "關閉",
                         "只在潤飾模式選「AI 整理」時使用；要不要用 AI 仍由選單的潤飾模式決定。",
                         "金鑰依廠商存放：Groq 一把同時給辨識與 AI 整理用。存在 Windows 認證管理員，不會顯示或寫進紀錄。"):
            self.assertIn(expected, texts)

    def test_the_chinese_dialogs_are_unchanged(self):
        self.ui.ask_key(lambda key: None)
        self.assertEqual(self.dialogs.askstring.call_args.args[:2], (
            "WhisperTyper · DeepSeek 金鑰", "貼上你自己的 DeepSeek API Key（會存進 Windows 認證管理員，不會寫進檔案）："))
        self.with_providers_window()
        self.ui._ask_vendor_key("openai", "OpenAI")
        self.ui._open_custom_page()
        texts = self.texts()
        for expected in ("WhisperTyper · OpenAI 金鑰", "貼上 OpenAI API Key，存進 Windows 認證管理員：", "儲存並驗證",
                         "WhisperTyper · 自訂（OpenAI 相容）", "網址", "金鑰（可留空）", "清除金鑰", "模型",
                         "例：gpt-4o-mini / llama3", "例：https://…/v1　"):
            self.assertIn(expected, [t for t in texts] + [t.split("　")[0] + "　" for t in texts])


if __name__ == "__main__":
    unittest.main()
