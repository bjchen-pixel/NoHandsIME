"""Texts the backend sends to a user interface, in two languages (stdlib only, shared by every platform).

The Chinese text is the key, as in the Mac app's Localizable.strings: `tr("尚未輸入", lang)` gives the Chinese
text unchanged unless `lang` resolves to English. `lang` is a language tag ("en", "zh-Hant", ...) or None.
Log lines are never translated.
"""
import re

EN = {
    # key format checks (the key dialog's live hint and the save result)
    "尚未輸入": "Nothing entered yet",
    "已輸入 %d 字元 ✓": "%d characters entered ✓",
    "已輸入 %d 字元 ✓ 格式正確": "%d characters entered ✓ format is correct",
    "已輸入 %d 字元，看起來貼了兩次，已自動改成一份 ✓": "%d characters entered; it looks pasted twice, so it was cut to one copy ✓",
    "已輸入 %d 字元，Groq 金鑰應為 56 字元": "%d characters entered; a Groq key has 56 characters",
    "已輸入 %d 字元，OpenRouter 金鑰應為 73 字元": "%d characters entered; an OpenRouter key has 73 characters",
    "已輸入 %d 字元，太短，金鑰至少約 20 字元": "%d characters entered, too short; a key has at least about 20 characters",
    "已輸入 %d 字元，太長，請確認只貼了金鑰": "%d characters entered, too long; make sure you pasted only the key",
    "開頭應為 gsk_": "Should start with gsk_",
    "開頭應為 sk-or-v1-": "Should start with sk-or-v1-",
    "sk-or-v1- 後面應為 64 個小寫英數字（0-9、a-f）": "After sk-or-v1- there should be 64 lowercase letters or digits (0-9, a-f)",
    "這是 Groq 的金鑰（gsk_ 開頭），請改貼到 Groq": "This is a Groq key (starts with gsk_); paste it under Groq instead",
    "這是 OpenRouter 的金鑰（sk-or- 開頭），請改貼到 OpenRouter": "This is an OpenRouter key (starts with sk-or-); paste it under OpenRouter instead",
    "金鑰中間不該有空格或換行，請重新貼上": "A key must not contain spaces or line breaks; paste it again",
    "金鑰只會有英數字與符號，看起來貼到了其他文字": "A key has only letters, digits and symbols; it looks like other text was pasted",
    "未設定金鑰（本機服務通常不需要）": "No key set (local services usually need none)",
    "金鑰格式不正確。": "The key format is not valid.",
    # online key checks
    "金鑰可用 ✓": "Key works ✓",
    "金鑰可用（目前達到用量上限）": "Key works (usage limit reached for now)",
    "金鑰可用（帳戶餘額不足，請儲值）": "Key works (account balance is too low; please top up)",
    "金鑰被拒絕，請到 Groq 後台重新產生": "The key was rejected; generate a new one in the Groq console",
    "金鑰被拒絕，請到 %s 後台重新產生": "The key was rejected; generate a new one in the %s console",
    "無法連線到 Groq，金鑰已存但尚未驗證": "Cannot reach Groq; the key is saved but not verified yet",
    "無法連線到 %s，金鑰已存但尚未驗證": "Cannot reach %s; the key is saved but not verified yet",
    "已清除金鑰": "Key cleared",
    "金鑰已儲存（這項服務沒有線上驗證，請用「測試」確認）": "Key saved (this service has no online check; use \"Test\" to confirm)",
    "金鑰處理失敗，請稍後重試。": "The key could not be processed; please try again later.",
    "鑰匙圈裡的金鑰刪除失敗，請到「鑰匙圈存取」手動刪除 %s。": "The key could not be deleted from the keychain; delete %s manually in Keychain Access.",
    "不支援的服務": "Unsupported service",
    # custom service and local model pages
    "網址要以 https:// 開頭；http:// 只能用在本機（localhost）。": "The address must start with https://; http:// is only allowed for this computer (localhost).",
    "請輸入網址": "Enter an address",
    "網址格式正確 ✓": "Address format is correct ✓",
    "網址格式不正確（連接埠要在 1 到 65535 之間）": "The address is not valid (the port must be between 1 and 65535)",
    "網址格式不正確（冒號後面缺連接埠）": "The address is not valid (a port is missing after the colon)",
    "網址太長（上限 500 字元）": "The address is too long (limit 500 characters)",
    "網址不能含帳號密碼（user:pass@）；金鑰請填在金鑰欄。": "The address must not contain a user name or password (user:pass@); enter the key in the key field.",
    "網址不能含空格或換行": "The address must not contain spaces or line breaks",
    "網址不能含 # 或 ? 後面的內容，只填到 /v1 這一層": "The address must not contain # or anything after ?; stop at the /v1 level",
    "請輸入模型名稱": "Enter a model name",
    "模型名稱 ✓": "Model name ✓",
    "模型名稱太長（上限 200 字元）": "The model name is too long (limit 200 characters)",
    "模型名稱不能含換行或控制字元": "The model name must not contain line breaks or control characters",
    "網址和已存的不同，這次測試沒有帶已存的金鑰。": "The address differs from the saved one, so this test did not send the saved key.",
    "https://；本機服務可用 http://localhost": "https:// (local services may use http://localhost)",
    "自訂服務的隱私條款與效果，請自行確認。": "Check the custom service's privacy terms and quality yourself.",
    "測試中…": "Testing…",
    "偵測中…": "Detecting…",
    "選模型…": "Choose model…",
    "重新偵測": "Detect again",
    "模型在這台電腦上執行，文字不會送到雲端。": "The model runs on this computer; your text is not sent to the cloud.",
    "✓ 可以使用：": "✓ Works: ",
    "測試成功，整理結果：": "Test succeeded. Polished result: ",
    "找到 %d 個模型": "Found %d model(s)",
    "（未偵測到）": " (not detected)",
    "尚未設定": "Not set up",
    "尚未選模型": "No model chosen",
    "已存金鑰": "Key saved",
    "Ollama 已開啟，但沒有可用的聊天模型。請先用 ollama pull 下載模型。": "Ollama is running but has no usable chat model. Download one first with ollama pull.",
    "偵測不到 Ollama（localhost:11434），請先開啟 Ollama。": "Cannot detect Ollama (localhost:11434). Please open Ollama first.",
    "LM Studio 已開啟，但沒有可用的聊天模型。請先在 LM Studio 下載模型。": "LM Studio is running but has no usable chat model. Download one in LM Studio first.",
    "偵測不到 LM Studio（localhost:1234），請先開啟 LM Studio 並啟動本機伺服器。": "Cannot detect LM Studio (localhost:1234). Please open LM Studio and start its local server.",
    # the test button's failures
    "金鑰被拒（%s），請確認金鑰是否正確。": "The key was rejected (%s); check that the key is correct.",
    "服務有回應但回報錯誤（%s），請確認網址與模型名稱。": "The service answered with an error (%s); check the address and the model name.",
    "服務要求轉址，為了保護金鑰沒有跟過去（HTTP %s）。請改填最後的網址。": "The service asked to redirect; to protect the key it was not followed (HTTP %s). Enter the final address instead.",
    "逾時，服務太久沒有回應。": "Timed out; the service took too long to answer.",
    "連不上，請確認網址與服務是否已啟動。": "Cannot connect; check the address and that the service is running.",
    "回應格式不對，這個網址可能不是 OpenAI 相容的服務。": "The reply has the wrong format; this address may not be an OpenAI-compatible service.",
    "安全檢查退回：模型回的內容和原句差太多，這個模型可能不適合做整理。": "Rejected by the safety check: the model's reply differs too much from the sentence, so it may not suit polishing.",
    # provider labels, hints and wording
    "Ollama（本機）": "Ollama (local)",
    "LM Studio（本機）": "LM Studio (local)",
    "自訂（OpenAI 相容）…": "Custom (OpenAI-compatible)…",
    "本機": "on-device",
    "gsk_ 開頭、56 字元": "starts with gsk_, 56 characters",
    "sk-or-v1- 開頭、73 字元": "starts with sk-or-v1-, 73 characters",
    # fallback warnings (the sentence is still delivered, cleaned up by rules)
    "本機辨識": "on-device recognition",
    "規則整理": "rule-based cleanup",
    "%s 金鑰失效，已改用%s。請到「服務與金鑰…」更換。": "The %s key is invalid; fell back to %s. Replace it in \"Services and keys…\".",
    "找不到 Groq 金鑰，已改用規則整理。": "No Groq key found; fell back to rule-based cleanup.",
    "找不到 %s 金鑰，已改用規則整理。": "No %s key found; fell back to rule-based cleanup.",
    "找不到 DeepSeek 金鑰，已改用規則整理。": "No DeepSeek key found; fell back to rule-based cleanup.",
    "Groq 金鑰失效，已改用規則整理。": "The Groq key is invalid; fell back to rule-based cleanup.",
    "%s 金鑰失效，已改用規則整理。": "The %s key is invalid; fell back to rule-based cleanup.",
    "Groq 潤飾未回應，已改用規則整理。": "Groq polish did not answer; fell back to rule-based cleanup.",
    "%s 潤飾未回應，已改用規則整理。": "%s polish did not answer; fell back to rule-based cleanup.",
    "%s 還沒選模型，已改用規則整理。": "No model chosen for %s yet; fell back to rule-based cleanup.",
    "自訂服務還沒設定網址或模型，已改用規則整理。": "The custom service has no address or model yet; fell back to rule-based cleanup.",
    "DeepSeek 舊式整理不支援翻譯。": "The legacy DeepSeek cleanup does not support translation.",
    "DeepSeek 舊式整理只支援繁體中文。": "The legacy DeepSeek cleanup supports Traditional Chinese only.",
    "DeepSeek 金鑰失效，已改用規則整理。請到「服務與金鑰…」更換。": "The DeepSeek key is invalid; fell back to rule-based cleanup. Replace it in \"Services and keys…\".",
    "DeepSeek 回傳空白，已改用規則整理。": "DeepSeek returned nothing; fell back to rule-based cleanup.",
    "DeepSeek 結果異常偏長（疑似回答內容），已改用規則整理。": "The DeepSeek result is unusually long (it may be an answer); fell back to rule-based cleanup.",
    "DeepSeek 結果異常偏短，已改用規則整理。": "The DeepSeek result is unusually short; fell back to rule-based cleanup.",
    "DeepSeek 未回應，已改用規則整理。": "DeepSeek did not answer; fell back to rule-based cleanup.",
    "整理結果出現中文（疑似被翻譯），已改用規則整理。": "The result contains Chinese (it may have been translated); fell back to rule-based cleanup.",
    "AI 潤飾已在設定中關閉，只做規則整理。": "AI polish is turned off in the settings; only rule-based cleanup is done.",
    # translation
    "英文": "English",
    "日文": "Japanese",
    "韓文": "Korean",
    "繁體中文": "Traditional Chinese",
    "翻譯輸出：關閉": "Translate output: off",
    "翻譯輸出：翻成%s": "Translate output: translate to %s",
    "翻譯失敗，已送出中文。": "Translation failed; the Chinese text was sent.",
    "翻譯結果是空白。": "The translation is empty.",
    "翻譯結果和原文相同，沒有翻譯。": "The translation is the same as the original, so nothing was translated.",
    "翻譯結果異常偏長（疑似回答內容）。": "The translation is unusually long (it may be an answer).",
    "翻譯結果異常偏短。": "The translation is unusually short.",
    "翻譯結果還是中日韓文字，沒有翻成英文。": "The translation is still Chinese/Japanese/Korean text, not English.",
    "翻譯結果沒有日文假名，不像日文。": "The translation has no Japanese kana, so it does not look like Japanese.",
    "翻譯結果沒有韓文字母，不像韓文。": "The translation has no Korean letters, so it does not look like Korean.",
    # the local server's replies
    "模型載入失敗，請檢查本機模型與 Python 環境。": "The model failed to load; check the local model and the Python environment.",
    "模型仍在準備中，請稍後重試。": "The model is still getting ready; please try again shortly.",
    "找不到這段錄音，請重新錄製。": "This recording cannot be found; please record again.",
    "錄音過大，請分段輸入。": "The recording is too large; please dictate in shorter parts.",
    "錄音未完整儲存，請重新錄製。": "The recording was not saved completely; please record again.",
    "請使用 16／44.1／48 kHz、16／24／32-bit PCM WAV 錄音。": "Use a 16/44.1/48 kHz, 16/24/32-bit PCM WAV recording.",
    "語音偵測區段無效。": "The detected speech segment is not valid.",
    "僅接受本機原生客戶端。": "Only the native client on this computer is accepted.",
    "請求大小不正確。": "The request size is not valid.",
    "請求必須是 JSON 物件。": "The request must be a JSON object.",
    "request_id 格式不正確。": "The request_id format is not valid.",
    "缺少 request_id。": "request_id is missing.",
    "無效模式。": "Invalid mode.",
    "辨識引擎只能是 groq 或 local。": "The recognition engine must be groq or local.",
    "輸出語言只能是 off 或 %s。": "The output language must be off or %s.",
    "說話語言只能是 %s。": "The speaking language must be %s.",
    "潤飾服務只能是 %s。": "The polish service must be %s.",
    "錄音路徑或模式不正確。": "The recording path or mode is not valid.",
    "自訂詞彙格式不正確。": "The custom vocabulary format is not valid.",
    "提示內容過長或格式不正確。": "The prompt is too long or its format is not valid.",
    "語言格式不正確。": "The language format is not valid.",
    "本次輸入已取消。": "This dictation was cancelled.",
    "辨識失敗，錄音仍可重試。": "Recognition failed; the recording is kept and can be retried.",
}

_PLACEHOLDER = re.compile(r"%[sd]")


def _compile_templates(table):
    """(pattern, English template, placeholder kinds) for every key with a placeholder, to read back an already filled-in text."""
    compiled = []
    for key, english in table.items():
        kinds = _PLACEHOLDER.findall(key)
        if kinds:
            parts = _PLACEHOLDER.split(key)
            body = "".join(re.escape(part) + {"%s": "(.+?)", "%d": r"(\d+)", "": ""}[kind]
                           for part, kind in zip(parts, kinds + [""]))
            compiled.append((re.compile("^" + body + "$", re.S), english, kinds))
    return compiled


def ui_lang(value):
    """"zh" for no tag or any Chinese tag, "en" for everything else (the same rule the Mac app uses)."""
    tag = (value or "").strip().lower()
    return "zh" if not tag or tag.startswith("zh") else "en"


def _english(zh):
    if zh in EN:
        return EN[zh]
    for pattern, english, kinds in _TEMPLATES:
        found = pattern.match(zh)
        if found:  # an already filled-in message: translate the filled-in words, keep the numbers
            return english % tuple(int(arg) if kind == "%d" else " or ".join(_english(item) for item in arg.split(" 或 "))
                                   for arg, kind in zip(found.groups(), kinds))
    return zh


_TEMPLATES = _compile_templates(EN)


def tr(zh, lang=None):
    """The text in the UI language; a text with no English entry stays as written.
    `zh` may be a template ("已輸入 %d 字元") or the same text already filled in ("已輸入 12 字元")."""
    return _english(zh) if ui_lang(lang) == "en" else zh
