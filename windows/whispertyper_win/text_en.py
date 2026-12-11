"""English for the Windows UI (S12 U4): the Chinese text is the key, as in ui_text.py and the Mac app.

`tr("說話語言")` returns the Chinese text unchanged on a Chinese Windows and the English text on any other.
"""
import ctypes
import os

import ui_text  # repo-root shared

CHINESE_PRIMARY_LANGID = 0x04


def _windows_langid():
    """The Windows display language id (e.g. 0x0404 zh-TW); None where there is no Windows API (tests on macOS/Linux)."""
    windll = getattr(ctypes, "windll", None)
    return windll.kernel32.GetUserDefaultUILanguage() if windll else None


def ui_language():
    """"zh" when the Windows display language is any Chinese, "en" otherwise.
    WHISPERTYPER_UI_LANG (a language tag such as "en" or "zh-Hant") overrides it, for testing."""
    override = os.environ.get("WHISPERTYPER_UI_LANG")
    if override:
        return ui_text.ui_lang(override)
    langid = _windows_langid()
    if langid is None:  # not Windows: keep today's Chinese
        return "zh"
    return "zh" if langid & 0x3FF == CHINESE_PRIMARY_LANGID else "en"


# English for the Windows-only texts; anything not listed here is looked up in the shared ui_text table.
EN = {
    "載入中…": "loading…",
    "待命": "Idle",
    "錄音中": "Recording",
    "辨識中": "Recognizing",
    "右 Alt": "Right Alt",
    "開始錄音（%s）": "Start recording (%s)",
    "停止錄音（%s）": "Stop recording (%s)",
    "取消本次輸入（Esc）": "Cancel this input (Esc)",
    "設定": "Settings",
    "疑難排解": "Troubleshooting",
    "上一句：%s": "Last sentence: %s",
    "上一句：尚無": "Last sentence: none yet",
    "上一句：（密碼欄，不顯示）": "Last sentence: (password field, hidden)",
    "已複製到剪貼簿": "Copied to the clipboard",
    "未能複製到剪貼簿": "Could not copy to the clipboard",
    "顯示卡": "GPU",
    "Groq %s（雲端）": "Groq %s (cloud)",
    "原文": "Original",
    "去贅字": "Clean up",
    "AI 整理": "AI polish",
    "AI 整理（%s）": "AI polish (%s)",
    "說話語言：%s": "Spoken language: %s",
    "翻譯輸出（說%s時不適用）": "Translate output (not available when speaking %s)",
    "翻譯輸出（需選 AI 整理並允許雲端 AI 潤飾）": "Translate output (choose \"AI polish\" and allow cloud AI polishing first)",
    "翻譯輸出：%s": "Translate output: %s",
    "翻成%s": "Translate to %s",
    "允許雲端 AI 潤飾": "Allow cloud AI polishing",
    "服務與金鑰…": "Services and keys…",
    "自訂詞彙…": "Custom vocabulary…",
    "開機自動啟動": "Start with Windows",
    "開啟記錄檔": "Open log file",
    "重啟並載入程式": "Restart and reload",
    "結束": "Quit",
    "WhisperTyper · 右 Alt 開始／結束": "WhisperTyper · Right Alt to start/stop",
    " · 說 %s": " · speaking %s",
    " · 翻譯 %s": " · translate %s",
    "WhisperTyper 已經在執行（看右下角系統匣）。": "WhisperTyper is already running (look in the system tray at the bottom right).",
    "（%s）": " (%s)",
    "%s 金鑰已儲存，可以使用": "%s key saved and ready to use",
    "%s 金鑰沒有生效": "%s key is not working",
    "%s 金鑰已儲存，尚未驗證": "%s key saved, not verified yet",
    "設定寫入失敗，請確認設定資料夾可以寫入。": "Could not write the settings; make sure the settings folder is writable.",
    "已儲存": "Saved",
    "自訂設定寫入失敗，請確認設定資料夾可以寫入。": "Could not write the custom settings; make sure the settings folder is writable.",
    "金鑰清除失敗，請到 Windows 認證管理員或設定資料夾手動刪除": "The key could not be cleared; delete it manually in Windows Credential Manager or the settings folder",
    "金鑰儲存失敗，請再試一次": "The key could not be saved; please try again",
    "正在下載辨識模型": "Downloading the recognition model",
    "%s，第一次需要幾分鐘。": "%s; the first time takes a few minutes.",
    "顯示卡無法使用": "The graphics card cannot be used",
    "辨識模型無法載入": "The recognition model could not be loaded",
    "已改用 %s 辨識。": "Switched to %s for recognition.",
    "辨識模型載入失敗": "The recognition model failed to load",
    "無法開啟麥克風": "Cannot open the microphone",
    "錄音結束失敗": "Could not stop the recording",
    "還在辨識上一段，請稍候": "Still recognizing the previous recording; please wait",
    "沒有錄到聲音，請檢查麥克風": "No sound was recorded; check the microphone",
    "辨識模型無法使用": "The recognition model cannot be used",
    "未偵測到語音": "No speech detected",
    "雲端與本機辨識皆失敗": "Both cloud and on-device recognition failed",
    "沒有聽到內容": "Nothing was heard",
    "Groq 雲端辨識未回應，已改用本機辨識。": "Groq cloud recognition did not answer; fell back to on-device recognition.",
    "WhisperTyper 錯誤": "WhisperTyper error",
    "系統輸入法送字失敗": "Sending the text through the system input method failed",
    "已貼上中文（翻譯失敗）": "Pasted in Chinese (translation failed)",
    "已貼上（規則整理）": "Pasted (rule-based cleanup)",
    "（剪貼簿也寫入失敗，請在視窗內手動複製）": " (the clipboard could not be written either; copy manually in the window)",
    "自訂詞彙": "Custom vocabulary",
    "改完存檔，下一句就生效（不用重啟）。": "Save the file after editing; it takes effect from the next sentence (no restart needed).",
    "無法開啟詞彙檔": "Cannot open the vocabulary file",
    "%s 金鑰已儲存": "%s key saved",
    "存在 Windows 認證管理員（WhisperTyper）。": "Stored in Windows Credential Manager (WhisperTyper).",
    "金鑰儲存失敗": "The key could not be saved",
    "無法重新啟動": "Cannot restart",
    "文字太長，請手動貼上": "The text is too long; please paste it manually",
    "目前沒有可輸入的位置": "There is nowhere to type right now",
    "這個程式沒有載入 WhisperTyper 輸入法": "This program has not loaded the WhisperTyper input method",
    "密碼或私密欄位不自動輸入": "Not typed automatically into a password or private field",
    "輸入法沒有回應": "The input method did not respond",
    "以系統管理員身分執行的程式無法自動輸入": "Programs running as administrator cannot be typed into automatically",
    "●  錄音中…  右 Alt 結束 · Esc 取消": "●  Recording…  Right Alt to finish · Esc to cancel",
    "⏳  辨識中…": "⏳  Recognizing…",
    "WhisperTyper · 已複製到剪貼簿": "WhisperTyper · Copied to the clipboard",
    "未自動輸入：": "Not typed automatically: ",
    "文字已在剪貼簿。點回要輸入的位置，按 Ctrl+V 即可貼上。關閉視窗不會清除剪貼簿。": "The text is on the clipboard. Click back where you want to type and press Ctrl+V to paste. Closing this window does not clear the clipboard.",
    "關閉": "Close",
    "再複製一次": "Copy again",
    "WhisperTyper · %s 金鑰": "WhisperTyper · %s key",
    "貼上你自己的 %s API Key（會存進 Windows 認證管理員，不會寫進檔案）：": "Paste your own %s API key (it is stored in Windows Credential Manager, never written to a file):",
    "貼上你自己的 Groq API Key（gsk_ 開頭，會存進 Windows 認證管理員，不會寫進檔案）：": "Paste your own Groq API key (starts with gsk_; stored in Windows Credential Manager, never written to a file):",
    "WhisperTyper · 服務與金鑰": "WhisperTyper · Services and keys",
    "語音辨識": "Speech recognition",
    "Groq（雲端，較準）": "Groq (cloud, more accurate)",
    "本機（不送雲端）": "On this PC (nothing sent to the cloud)",
    "AI 整理用哪一家": "AI polish provider",
    "只在潤飾模式選「AI 整理」時使用；要不要用 AI 仍由選單的潤飾模式決定。": "Used only when the polish mode is \"AI polish\"; the polish mode in the menu still decides whether AI is used.",
    "設定…": "Set…",
    "金鑰": "Keys",
    "金鑰依廠商存放：Groq 一把同時給辨識與 AI 整理用。存在 Windows 認證管理員，不會顯示或寫進紀錄。": "Keys are kept per provider: one Groq key serves both recognition and AI polish. They are stored in Windows Credential Manager and are never shown or written to the log.",
    "可以使用 ✓": "Ready ✓",
    "被拒絕，請到後台重新產生": "Rejected; generate a new key in the provider's console",
    "尚未驗證": "Not verified",
    "⚠ 尚未設定金鑰，會改用本機辨識": "⚠ No key set; recognition will use this PC instead",
    "⚠ 尚未設定金鑰": "⚠ No key set",
    "更換…": "Replace…",
    "目前使用環境變數的 %s 金鑰，在這裡更換不會生效。": "The %s key currently comes from an environment variable; changing it here has no effect.",
    "模型": "Model",
    "儲存": "Save",
    "取消": "Cancel",
    "測試": "Test",
    "WhisperTyper · 自訂（OpenAI 相容）": "WhisperTyper · Custom (OpenAI-compatible)",
    "網址": "Address",
    "例：https://…/v1　": "e.g. https://…/v1  ",
    "金鑰（可留空）": "Key (optional)",
    "清除金鑰": "Clear key",
    "例：gpt-4o-mini / llama3": "e.g. gpt-4o-mini / llama3",
    "貼上 %s API Key%s，存進 Windows 認證管理員：": "Paste your %s API key%s, to be stored in Windows Credential Manager:",
    "儲存並驗證": "Save and verify",
    "正在儲存並驗證…": "Saving and verifying…",
}

# Words that mean something else as a switch state than as a button (as the Mac's State.strings): 關閉 is Off here, Close on a button.
EN_STATE = {
    "關閉": "Off",
}

_language = None


def language():
    """The UI language of this run ("zh" or "en"), read once: the display language does not change under a running app."""
    global _language
    if _language is None:
        _language = ui_language()
    return _language


def set_language(value):
    """Force the UI language ("zh" or "en"); None forgets it so the next call reads Windows again (tests)."""
    global _language
    _language = value


def tr(zh, lang=None):
    """The text in the UI language. `zh` is the Chinese text (or a "%s"/"%d" template); a text with no English
    entry in this table or in ui_text stays as written."""
    lang = lang or language()
    if ui_text.ui_lang(lang) != "en":
        return zh
    return EN.get(zh) or ui_text.tr(zh, "en")


def tr_state(zh, lang=None):
    """Like tr() for a word shown as the state of a switch (關閉 = Off), not as a button (關閉 = Close)."""
    lang = lang or language()
    return EN_STATE.get(zh, zh) if ui_text.ui_lang(lang) == "en" else zh
