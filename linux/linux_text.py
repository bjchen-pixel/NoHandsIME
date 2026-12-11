"""Texts only the Linux UI shows, in two languages, and the UI language itself (S12 U3).

The Chinese text is the key, as in ui_text.py and the Mac Localizable.strings. The UI language follows the
system language: any zh* locale gives today's Chinese unchanged, everything else gives English.
Log lines, prompts and data are never translated.
"""
import contextlib
import os
from pathlib import Path

import ui_text

LOCALE_FILES = (Path.home() / ".config/locale.conf", Path("/etc/locale.conf"), Path("/etc/default/locale"))

EN = {
    "待命": "Idle",
    "錄音中": "Recording",
    "辨識中": "Recognizing",
    "服務啟動中": "Starting",
    "原文": "Original",
    "本機去贅詞": "On-device filler removal",
    "AI 整理": "AI polish",
    "AI 整理（%s）": "AI polish (%s)",
    "允許 AI 潤飾（%s）": "Allow AI polish (%s)",
    "說話語言：%s": "Spoken language: %s",
    "翻譯輸出：%s": "Translate output: %s",
    "翻成%s": "Translate to %s",
    "翻譯輸出（說%s時不適用）": "Translate output (not available when speaking %s)",
    "翻譯輸出（需選 AI 整理並允許 AI 潤飾）": "Translate output (choose \"AI polish\" and allow AI polishing first)",
    "可以使用 ✓": "Ready ✓",
    "尚未驗證": "Not verified",
    "被拒絕，請到後台重新產生": "Rejected; generate a new key in the provider's console",
    "⚠ 尚未設定金鑰": "⚠ No key set",
    "辨識引擎：%s": "Recognition engine: %s",
    "上一句：%s": "Last sentence: %s",
    "結束錄音並辨識": "Stop recording and recognize",
    "本機（Groq 失敗）": "on-device (Groq failed)",
    "規則（AI 未回應）": "rules (AI did not respond)",
    "無": "none",
    "自訂": "Custom",
    " · 已翻譯": " · translated",
    " · 翻譯失敗": " · translation failed",
    "%.1f 秒（辨識 %s · 潤飾 %s%s）": "%.1f s (recognition %s · polish %s%s)",
    "開始錄音": "Start recording",
    "（雲端）": " (cloud)",
    "（本機）": " (on-device)",
    "請求格式不正確": "The request is not valid",
    "已儲存": "Saved",
    "金鑰格式不正確": "The key format is not valid",
    "目前輸入框是安全輸入欄位": "The current field is a secure input field",
    "目前輸入框是唯讀欄位": "The current field is read-only",
    "無法確認可編輯欄位": "Could not confirm an editable field",
    "目前沒有可編輯的輸入欄位": "There is no editable input field right now",
    "文字已留在剪貼簿。點回要輸入的位置，按 Ctrl+V 即可貼上。\n這段文字可以選取複製。關閉視窗不會清除剪貼簿。": "The text is on the clipboard. Click back where you want to type and press Ctrl+V.\nYou can select and copy this text. Closing the window does not clear the clipboard.",
    "未能複製到剪貼簿。請選取上方文字，按 Ctrl+C 複製。": "Could not copy to the clipboard. Select the text above and press Ctrl+C to copy.",
    "未自動輸入：%s\n\n%s\n\n%s": "Not typed automatically: %s\n\n%s\n\n%s",
    "已複製到剪貼簿": "Copied to the clipboard",
    "未能複製，請選取文字": "Could not copy; select the text",
    "無法準備剪貼簿": "Could not prepare the clipboard",
    "自動貼上未成功": "Automatic paste did not work",
    "📋 已複製到剪貼簿": "📋 Copied to the clipboard",
    "📋 未能複製到剪貼簿": "📋 Could not copy to the clipboard",
    "\n（已複製到剪貼簿，請按 Ctrl+V 貼上）": "\n(Copied to the clipboard; press Ctrl+V to paste)",
    "錄音太短，已略過": "Recording too short; skipped",
    "未偵測到語音": "No speech detected",
    "沒有聽到內容": "Nothing was heard",
    "VoiceTyper 錯誤": "VoiceTyper error",
    "還在辨識上一段，請稍候": "Still recognizing the previous recording; please wait",
    "VoiceTyper AI 修正：%s": "VoiceTyper AI polish: %s",
    "開啟": "On",
    "會用 AI 去除贅詞、處理改口": "Uses AI to remove fillers and handle self-corrections",
    "只輸出原始辨識文字": "Outputs the raw recognized text only",
    "語音辨識": "Speech recognition",
    "Groq（雲端，較準）": "Groq (cloud, more accurate)",
    "本機（不送雲端）": "On this computer (nothing sent to the cloud)",
    "AI 整理用哪一家": "AI polish provider",
    "只在潤飾模式選「AI 整理」時使用；要不要用 AI 仍由選單的潤飾模式決定。": "Used only when the polish mode is \"AI polish\"; the polish mode in the menu still decides whether AI is used.",
    "金鑰": "Keys",
    "金鑰依廠商存放：Groq 一把同時給辨識與 AI 整理用。只存在這台電腦（~/.config/voicetyper/，權限 600），不會顯示或寫進紀錄。": "Keys are kept per provider: one Groq key serves both recognition and AI polish. They are stored only on this computer (~/.config/voicetyper/, permissions 600) and are never shown or written to the log.",
    "模型": "Model",
    "網址": "Address",
    "金鑰（可留空）": "Key (optional)",
    "測試": "Test",
    "儲存": "Save",
    "關閉": "Close",
    "清除金鑰": "Clear key",
    "⚠ 尚未設定金鑰，會改用本機辨識": "⚠ No key set; recognition will use this computer instead",
    "服務與金鑰": "Services and keys",
    "設定…": "Set…",
    "自訂（OpenAI 相容）": "Custom (OpenAI-compatible)",
    "更換…": "Replace…",
    "目前使用環境變數的 %s 金鑰，在這裡更換不會生效。": "The %s key currently comes from an environment variable; changing it here has no effect.",
    "金鑰儲存失敗，請再試一次": "The key could not be saved; please try again",
    "金鑰清除失敗，請手動刪除 %s": "The key could not be cleared; delete %s manually",
    "語音服務尚未就緒，請稍後再試。": "The speech service is not ready yet; please try again shortly.",
    "改完存檔，下一句就生效（不用重啟）。": "Save the file after editing; it takes effect from the next sentence (no restart needed).",
    "無法開啟詞彙檔：%s": "Cannot open the vocabulary file: %s",
    "無法變更自動啟動設定。": "Could not change the start-at-login setting.",
    "WhisperTyper · %s 金鑰": "WhisperTyper · %s key",
    "取消": "Cancel",
    "儲存並驗證": "Save and verify",
    "貼上 %s API Key（只存在這台電腦，權限 600）：": "Paste your %s API key (stored only on this computer, permissions 600):",
    "顯示內容（核對用）": "Show the key (to check it)",
    "無法儲存 %s 金鑰。": "Could not save the %s key.",
    "%s 金鑰已儲存。%s": "%s key saved. %s",
    "記錄": "Log",
    "找不到專案原始碼目錄，請先在專案目錄執行 bash linux/install-ui.sh。": "Cannot find the project source directory; run bash linux/install-ui.sh from it first.",
    "找不到 linux/reload.sh，無法載入新程式。": "Cannot find linux/reload.sh, so the new code cannot be loaded.",
    "無法啟動重啟程序，請檢查 systemd 使用者服務狀態。": "Could not start the restart; check the systemd user service status.",
    "取消錄音": "Cancel recording",
    "載入中…": "loading…",
    "変換：開始／結束錄音": "Henkan key: start / stop recording",
    "自訂詞彙…": "Custom vocabulary…",
    "服務與金鑰…": "Services and keys…",
    "登入後自動啟動": "Start at login",
    "查看記錄": "View log",
    "重啟並載入程式": "Restart and reload",
    "結束 WhisperTyper": "Quit WhisperTyper",
    "：": ": ",
    "語音服務沒有回應，請稍後再試。": "The speech service did not respond; please try again later.",
    "語音服務回應無法讀取。": "The speech service's reply could not be read.",
}

# Chinese texts whose English depends on where they are used (the Mac's State.strings): 關閉 is Close on a
# button and Off for a setting.
STATE = {"關閉": "Off"}



def _locale_conf_lang(files):
    """LANG= from the first locale.conf-style file that sets it (a systemd service may not inherit it)."""
    for path in files:
        try:
            lines = Path(path).read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            name, _, value = line.strip().partition("=")
            if name == "LANG" and value.strip().strip("\"'"):
                return value.strip().strip("\"'")
    return ""


def detect_lang(env=None, files=LOCALE_FILES):
    """"zh" or "en" from the environment the way gettext reads it: the first non-empty of LC_ALL, LC_MESSAGES,
    LANG (then the locale.conf files); LANGUAGE's first entry overrides it unless the locale is C/POSIX.
    C, POSIX and nothing at all mean no preference, which is English."""
    env = os.environ if env is None else env
    value = next((env[name].strip() for name in ("LC_ALL", "LC_MESSAGES", "LANG") if env.get(name, "").strip()), "")
    value = value or _locale_conf_lang(files)
    if not value or value.split(".")[0] in ("C", "POSIX"):
        return "en"
    first = next((item.strip() for item in env.get("LANGUAGE", "").split(":") if item.strip()), "")
    return ui_text.ui_lang(first or value)


_forced = []  # tests (and nothing else) push a language here
_detected = None


def lang():
    """The UI language of this process: detected once from the environment."""
    global _detected
    if _forced:
        return _forced[-1]
    if _detected is None:
        _detected = detect_lang()
    return _detected


@contextlib.contextmanager
def forced(value):
    """Use `value` as the UI language inside the block (for tests)."""
    _forced.append(value)
    try:
        yield
    finally:
        _forced.pop()


def tr(zh, lang_tag):
    """The text in `lang_tag` ("zh"/"en"/any tag): the Linux table first, then the shared ui_text table;
    a text with no English entry stays as written."""
    if ui_text.ui_lang(lang_tag) != "en":
        return zh
    return EN[zh] if zh in EN else ui_text.tr(zh, "en")


def t(zh):
    """`zh` in this process's UI language."""
    return tr(zh, lang())


def N_(zh):
    """Marks a Chinese text that is translated later (a table value); returns it unchanged."""
    return zh


def t_state(zh):
    """`zh` as a setting's state in this process's UI language (關閉 is Off here, Close on a button)."""
    return STATE.get(zh, zh) if lang() == "en" else zh
