"""Shared provider table and DeepSeek key helpers (stdlib only; see docs/v2/PROVIDERS-SPEC.md)."""
import copy
import json
import urllib.error
import urllib.parse
import urllib.request

import cloud_asr
from ui_text import tr


def validate_deepseek_key(raw):
    """Return (key or None, short live-feedback message). Never echoes the key."""
    key = "".join((raw or "").split())
    if not key:
        return None, tr("尚未輸入")
    typed = len(key)
    half = typed // 2
    if typed % 2 == 0 and key[:half] == key[half:]:
        return key[:half], tr("已輸入 %d 字元，看起來貼了兩次，已自動改成一份 ✓") % typed
    return key, tr("已輸入 %d 字元 ✓") % typed


DEEPSEEK_MODELS_URL = "https://api.deepseek.com/models"


def _clean_key(raw):
    """Trim a typed key: (key, typed_length, doubled, None), or (None, 0, False, message) when unusable.
    A key pasted twice in a row is cut back to one copy (doubled is True)."""
    key = (raw or "").strip()
    if not key:
        return None, 0, False, tr("尚未輸入")
    if any(c.isspace() for c in key):
        return None, 0, False, tr("金鑰中間不該有空格或換行，請重新貼上")
    if not key.isascii():
        return None, 0, False, tr("金鑰只會有英數字與符號，看起來貼到了其他文字")
    typed = len(key)
    half = typed // 2
    doubled = typed % 2 == 0 and key[:half] == key[half:]
    return (key[:half] if doubled else key), typed, doubled, None


def validate_openrouter_key(raw):
    """Return (key or None, short live-feedback message). Never echoes the key."""
    key, typed, doubled, problem = _clean_key(raw)
    if problem:
        return None, problem
    if not key.startswith("sk-or-v1-"):
        return None, tr("開頭應為 sk-or-v1-")
    if len(key) != 73:
        return None, tr("已輸入 %d 字元，OpenRouter 金鑰應為 73 字元") % typed
    if any(c not in "0123456789abcdef" for c in key[9:]):
        return None, tr("sk-or-v1- 後面應為 64 個小寫英數字（0-9、a-f）")
    if doubled:
        return key, tr("已輸入 %d 字元，看起來貼了兩次，已自動改成一份 ✓") % typed
    return key, tr("已輸入 %d 字元 ✓ 格式正確") % typed


def _loose_validator(vendor_label):
    """Format check for a vendor without a verified key format: only wrong-vendor keys and absurd lengths fail."""
    def validate(raw):
        key, typed, doubled, problem = _clean_key(raw)
        if problem:
            return None, problem
        if key.startswith("gsk_"):
            return None, tr("這是 Groq 的金鑰（gsk_ 開頭），請改貼到 Groq")
        if key.startswith("sk-or-"):
            return None, tr("這是 OpenRouter 的金鑰（sk-or- 開頭），請改貼到 OpenRouter")
        if len(key) < 20:
            return None, tr("已輸入 %d 字元，太短，金鑰至少約 20 字元") % typed
        if len(key) > 300:
            return None, tr("已輸入 %d 字元，太長，請確認只貼了金鑰") % typed
        if doubled:
            return key, tr("已輸入 %d 字元，看起來貼了兩次，已自動改成一份 ✓") % typed
        return key, tr("已輸入 %d 字元 ✓") % typed
    validate.__name__ = "validate_%s_key" % vendor_label
    return validate


def validate_custom_key(raw):
    """Key for a custom OpenAI-compatible service: optional, so empty is fine ("" means no key).
    No vendor format; only a trimmed, whitespace-free, ASCII string of at most 500 characters."""
    key = (raw or "").strip()
    if not key:
        return "", tr("未設定金鑰（本機服務通常不需要）")
    if any(c.isspace() for c in key):
        return None, tr("金鑰中間不該有空格或換行，請重新貼上")
    if not key.isascii():
        return None, tr("金鑰只會有英數字與符號，看起來貼到了其他文字")
    if len(key) > 500:
        return None, tr("已輸入 %d 字元，太長，請確認只貼了金鑰") % len(key)
    return key, tr("已輸入 %d 字元 ✓") % len(key)


_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")  # urlsplit().hostname drops the [] around ::1
_URL_SCHEME_MESSAGE = tr("網址要以 https:// 開頭；http:// 只能用在本機（localhost）。")


def validate_custom_url(raw):
    """Check the base URL of a custom service: (url without trailing "/" or None, message)."""
    url = (raw or "").strip() if isinstance(raw, str) or raw is None else ""
    if not url:
        return None, tr("請輸入網址")
    try:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname
        parts.port  # raises ValueError for a non-numeric or out-of-range port
    except ValueError:
        return None, tr("網址格式不正確（連接埠要在 1 到 65535 之間）")
    if parts.netloc.endswith(":"):
        return None, tr("網址格式不正確（冒號後面缺連接埠）")
    if len(url) > 500:
        return None, tr("網址太長（上限 500 字元）")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        return None, tr("網址不能含帳號密碼（user:pass@）；金鑰請填在金鑰欄。")
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url):
        return None, tr("網址不能含空格或換行")
    if parts.fragment or "#" in url or parts.query or "?" in url:
        return None, tr("網址不能含 # 或 ? 後面的內容，只填到 /v1 這一層")
    local = parts.scheme == "http" and host in _LOCAL_HOSTS
    if not (parts.scheme == "https" or local) or not host:
        return None, _URL_SCHEME_MESSAGE
    return url.rstrip("/"), tr("網址格式正確 ✓")


def validate_custom_model(raw):
    """Check the model name of a custom service: (name or None, message)."""
    model = raw.strip() if isinstance(raw, str) else ""
    if not model:
        return None, tr("請輸入模型名稱")
    if len(model) > 200:
        return None, tr("模型名稱太長（上限 200 字元）")
    if any(ord(c) < 32 or ord(c) == 127 for c in model):
        return None, tr("模型名稱不能含換行或控制字元")
    return model, tr("模型名稱 ✓")


def stored_key_for_test(requested_url, stored_url, stored_key):
    """Which key the custom 「測試」 may send when the request carries no key: (key or None, note or None).
    The stored key goes only to the stored URL (compared after normalization); any other address gets no
    key, with a note when a stored key was withheld. Keeps a saved key from being sent to an arbitrary host."""
    if not stored_key:
        return None, None
    requested = validate_custom_url(requested_url)[0]
    if requested is not None and requested == validate_custom_url(stored_url)[0]:
        return stored_key, None
    return None, tr("網址和已存的不同，這次測試沒有帶已存的金鑰。")


validate_openai_key = _loose_validator("openai")
validate_gemini_key = _loose_validator("gemini")


def _bearer_get_check(url, label, accepted=None):
    """Build check(key, opener, timeout): GET url with a bearer key. 200 means usable, 401/403 means
    rejected, anything else (network, timeout, 5xx) means unknown. `accepted` maps extra HTTP codes to
    "usable" messages (e.g. DeepSeek answers 402/429 for a valid key). Never raises; never echoes the key."""
    def check(key, opener=urllib.request.urlopen, timeout=8):
        opener = cloud_asr.keyed_opener(opener)
        request = urllib.request.Request(url, method="GET", headers={
            "Authorization": "Bearer " + key, "User-Agent": "WhisperTyper"})
        try:
            with opener(request, timeout=timeout) as response:
                response.read()
            return True, tr("金鑰可用 ✓")
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                return False, tr("金鑰被拒絕，請到 %s 後台重新產生") % label
            if e.code in (accepted or {}):
                return True, accepted[e.code]
        except Exception:
            pass
        return None, tr("無法連線到 %s，金鑰已存但尚未驗證") % label
    return check


check_deepseek_key = _bearer_get_check(DEEPSEEK_MODELS_URL, "DeepSeek", accepted={
    402: tr("金鑰可用（帳戶餘額不足，請儲值）"), 429: tr("金鑰可用（目前達到用量上限）")})
check_openai_key = _bearer_get_check("https://api.openai.com/v1/models", "OpenAI")
check_gemini_key = _bearer_get_check("https://generativelanguage.googleapis.com/v1beta/openai/models", "Gemini")
check_openrouter_key = _bearer_get_check("https://openrouter.ai/api/v1/key", "OpenRouter")


# Model names are literals: text_processing/cloud_polish import this module (cycle); tests keep them in sync.
# One entry per vendor; "validate"/"check" are the format check and the verify call (spec 5.1).
PROVIDERS = [
    {"id": "groq", "label": "Groq", "asr": True, "polish": True, "needs_key": True,
     "key_file": "groq.key", "env_var": "GROQ_API_KEY", "keychain_service": "GROQ_API_KEY",
     "validate": cloud_asr.validate_groq_key, "check": cloud_asr.check_groq_key,
     "polish_api": "openai_chat", "base_url": "https://api.groq.com/openai/v1",
     "polish_model": "qwen/qwen3.8-27b", "polish_extra": {"reasoning_effort": "none"},
     "asr_prompt": True, "polish_label": "Groq Qwen",
     "key_hint": tr("gsk_ 開頭、56 字元"), "key_placeholder": "gsk_…"},
    {"id": "deepseek", "label": "DeepSeek", "asr": False, "polish": True, "needs_key": True,
     "key_file": "deepseek.key", "env_var": "DEEPSEEK_API_KEY", "keychain_service": "DEEPSEEK_API_KEY",
     "validate": validate_deepseek_key, "check": check_deepseek_key,
     "polish_api": "openai_chat", "base_url": "https://api.deepseek.com",
     "polish_model": "deepseek-chat", "polish_extra": {}, "asr_prompt": False,
     "key_placeholder": "sk-…"},
    {"id": "openai", "label": "OpenAI", "asr": False, "polish": True, "needs_key": True,
     "key_file": "openai.key", "env_var": "OPENAI_API_KEY", "keychain_service": "OPENAI_API_KEY",
     "validate": validate_openai_key, "check": check_openai_key,
     "polish_api": "openai_chat", "base_url": "https://api.openai.com/v1",
     "polish_model": "gpt-6-luna", "polish_extra": {"reasoning_effort": "none"}, "asr_prompt": False},
    {"id": "gemini", "label": "Gemini", "asr": False, "polish": True, "needs_key": True,
     "key_file": "gemini.key", "env_var": "GEMINI_API_KEY", "keychain_service": "GEMINI_API_KEY",
     "validate": validate_gemini_key, "check": check_gemini_key,
     "polish_api": "openai_chat", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
     "polish_model": "gemini-3.5-flash-lite", "polish_extra": {}, "asr_prompt": False},
    {"id": "openrouter", "label": "OpenRouter", "asr": False, "polish": True, "needs_key": True,
     "key_file": "openrouter.key", "env_var": "OPENROUTER_API_KEY", "keychain_service": "OPENROUTER_API_KEY",
     "validate": validate_openrouter_key, "check": check_openrouter_key,
     "polish_api": "openai_chat", "base_url": "https://openrouter.ai/api/v1",
     "polish_model": "qwen/qwen3.8-27b", "polish_extra": {"reasoning": {"effort": "none"}},
     "asr_prompt": False, "key_hint": tr("sk-or-v1- 開頭、73 字元"), "key_placeholder": "sk-or-v1-…"},
    # Local vendors: no key, fixed localhost address; the model is the one the user picked from detection
    # and is saved under "model_key" in the config file. "polish_timeout" leaves room for a cold model load.
    {"id": "ollama", "label": tr("Ollama（本機）"), "asr": False, "polish": True, "needs_key": False,
     "key_file": None, "env_var": None, "keychain_service": None,
     "polish_api": "openai_chat", "base_url": "http://localhost:11434/v1",
     "polish_model": None, "polish_extra": {"reasoning_effort": "none"}, "asr_prompt": False,
     "local_detect": "ollama", "model_key": "ollama_model", "polish_timeout": 30},
    {"id": "lmstudio", "label": tr("LM Studio（本機）"), "asr": False, "polish": True, "needs_key": False,
     "key_file": None, "env_var": None, "keychain_service": None,
     "polish_api": "openai_chat", "base_url": "http://localhost:1234/v1",
     "polish_model": None, "polish_extra": {}, "asr_prompt": False,
     "local_detect": "lmstudio", "model_key": "lmstudio_model", "polish_timeout": 30},
    # base_url and polish_model are None on purpose: the real values come from the user's custom settings.
    {"id": "custom", "label": tr("自訂（OpenAI 相容）…"), "asr": False, "polish": True, "needs_key": False,
     "key_file": "custom.key", "env_var": None, "keychain_service": "WHISPERTYPER_CUSTOM_KEY",
     "validate": validate_custom_key,
     "polish_api": "openai_chat", "base_url": None,
     "polish_model": None, "polish_extra": {}, "asr_prompt": False},
    {"id": "local", "label": tr("本機"), "asr": True, "polish": False, "needs_key": False,
     "key_file": None, "env_var": None, "keychain_service": None,
     "polish_api": None, "base_url": None,
     "polish_model": None, "polish_extra": {}, "asr_prompt": False},
]


_NO_SUCH_VENDOR = tr("不支援的服務")


def _entry(vendor):
    return next((p for p in PROVIDERS if p["id"] == vendor), None)


def validate_key(vendor, raw):
    """Format-check a typed key for a vendor: (key or None, message). Never raises."""
    entry = _entry(vendor)
    if entry is None or not entry.get("validate"):
        return None, _NO_SUCH_VENDOR
    return entry["validate"](raw)


def check_key(vendor, key, opener=urllib.request.urlopen):
    """Verify a key online: (True/False/None, message). Never raises."""
    entry = _entry(vendor)
    if entry is None or not entry.get("check"):
        return None, _NO_SUCH_VENDOR
    return entry["check"](key, opener=opener)


def provider(vendor_id):
    """Return a deep copy of the table entry for an id, or None when unknown."""
    entry = _entry(vendor_id)
    return copy.deepcopy(entry) if entry is not None else None


def polish_vendors():
    """Ids of vendors that can polish text, in table order."""
    return [p["id"] for p in PROVIDERS if p["polish"]]


def polish_options(lang=None):
    """What a settings window lists for polish: [{"id", "label", "needs_key"}], in table order.
    The label is the entry's optional "polish_label" (e.g. "Groq Qwen"), else its "label", in `lang`."""
    return [{"id": p["id"], "label": tr(p.get("polish_label") or p["label"], lang), "needs_key": p["needs_key"]}
            for p in PROVIDERS if p["polish"]]


def key_options(lang=None):
    """The key rows of a settings window: [{"id", "label"}] for vendors that need a key, in table order."""
    return [{"id": p["id"], "label": tr(p["label"], lang)} for p in PROVIDERS if p["needs_key"]]


def key_details(lang=None):
    """What a key dialog shows per vendor that needs a key: {id: {"key_file", "key_hint", "key_placeholder"}}.
    Hint (the text inside the parentheses, e.g. "gsk_ 開頭、56 字元") defaults to empty, placeholder to "API Key"."""
    return {p["id"]: {"key_file": p["key_file"], "key_hint": tr(p.get("key_hint", ""), lang),
                      "key_placeholder": p.get("key_placeholder", "API Key")}
            for p in PROVIDERS if p["needs_key"]}


def asr_vendors():
    """Ids of vendors that can transcribe speech, in table order."""
    return [p["id"] for p in PROVIDERS if p["asr"]]


def is_valid_polish(value):
    """True only for an exact id of a polish-capable vendor."""
    return isinstance(value, str) and value in polish_vendors()


def is_valid_asr(value):
    """True only for an exact id of an ASR-capable vendor."""
    return isinstance(value, str) and value in asr_vendors()


# ---- the 「自訂（OpenAI 相容）…」 page: decisions the UIs only display ----

def custom_side_text(configured, model, lang=None):
    """Grey text beside the custom radio: 「· <model>」 when configured, else 「尚未設定」."""
    if not configured:
        return tr("尚未設定", lang)
    return "· " + model if model else ""


def custom_choice_action(configured):
    """Choosing the custom radio: select it at once if set up, else open the page first."""
    return "select" if configured else "open_page"


def custom_key_action(typed, cleared):
    """What 「儲存」 does with the key: ("keep", None) | ("set", key) | ("clear", None).
    typed is the key field's text, cleared whether 「清除金鑰」 was pressed."""
    text = (typed or "").strip()
    if text:
        return "set", text
    return ("clear", None) if cleared else ("keep", None)


def custom_test_key(typed, cleared):
    """The key a 「測試」 sends: the typed one, "" after 「清除金鑰」 (no key), None when the
    field is untouched (omit it, so the backend may apply the stored key to the stored URL)."""
    text = (typed or "").strip()
    if text:
        return text
    return "" if cleared else None


def custom_key_placeholder(has_key, cleared, lang=None):
    """Placeholder of the key field: 「已存金鑰」 while a stored key is kept."""
    return tr("已存金鑰", lang) if has_key and not cleared else ""


def custom_result_text(ok, message, lang=None):
    """Inline result of 「測試」."""
    return (tr("✓ 可以使用：", lang) if ok else "✗ ") + message


CUSTOM_URL_NOTE = tr("https://；本機服務可用 http://localhost")
CUSTOM_PRIVACY_NOTE = tr("自訂服務的隱私條款與效果，請自行確認。")
CUSTOM_TESTING_TEXT = tr("測試中…")


# ---- local model detection (Ollama, LM Studio): what is running and which models can polish ----

_NOT_RUNNING = {"running": False, "models": []}


def _local_json(opener, url, timeout, body=None):
    """GET (or POST a JSON body to) a localhost url through the opener; the parsed JSON, or raises."""
    request = urllib.request.Request(
        url, data=None if body is None else json.dumps(body).encode(),
        method="GET" if body is None else "POST",
        headers={"User-Agent": "WhisperTyper", **({} if body is None else {"Content-Type": "application/json"})})
    with opener(request, timeout=timeout) as response:
        return json.loads(response.read().decode())


def detect_local_models(vendor, *, opener=None, timeout=1.0):
    """What a local vendor (a table entry with "local_detect") offers right now:
    {"running": bool, "models": [ids]}. Never raises; sends no key; only talks to the entry's own
    localhost address, without following redirects. Ids keep the server's order, duplicates dropped."""
    entry = _entry(vendor)
    if entry is None or not entry.get("local_detect"):
        return dict(_NOT_RUNNING, models=[])
    opener = cloud_asr.keyed_opener(opener)  # default and the real urlopen never follow redirects; fakes stay
    base = entry["base_url"]
    try:
        listed = _local_json(opener, base + "/models", timeout)["data"]
        ids = list(dict.fromkeys(item["id"] for item in listed))
        if not all(isinstance(i, str) for i in ids):
            raise ValueError("model id is not text")
    except Exception:
        return dict(_NOT_RUNNING, models=[])
    if entry["local_detect"] == "ollama":
        ids = [i for i in ids if _ollama_can_complete(opener, base[:-len("/v1")], i, timeout)]
    if entry["local_detect"] == "lmstudio":
        ids = _lmstudio_without_embeddings(opener, base[:-len("/v1")], ids, timeout)
    return {"running": True, "models": ids}


def _lmstudio_without_embeddings(opener, native_base, ids, timeout):
    """Drop the ids LM Studio's v0 listing types as "embeddings"; when v0 cannot be read, keep them all."""
    try:
        embeddings = {item["id"] for item in _local_json(opener, native_base + "/api/v0/models", timeout)["data"]
                      if item["type"] == "embeddings"}
    except Exception:
        return ids
    return [i for i in ids if i not in embeddings]


def _ollama_can_complete(opener, native_base, model, timeout):
    """False only when Ollama says the model lacks "completion" (e.g. embedding-only); unknown means keep."""
    try:
        return "completion" in _local_json(opener, native_base + "/api/show", timeout, {"model": model})["capabilities"]
    except Exception:
        return True


def local_vendors():
    """Ids of the local polish vendors (Ollama, LM Studio), in table order."""
    return [p["id"] for p in PROVIDERS if p.get("local_detect")]


def saved_local_model(vendor, values):
    """The model the user chose for a local vendor, from a config dict ({key: text}); None when it is
    missing or not a valid model name (a hand-edited bad value reads as unset)."""
    entry = _entry(vendor)
    if entry is None or not entry.get("model_key"):
        return None
    return validate_custom_model(values.get(entry["model_key"]))[0]


# ---- the local-model page (Ollama, LM Studio): decisions the UIs only display ----

def local_side_text(configured, model, lang=None):
    """Grey text beside a local vendor's radio: 「· <model>」 once a model is chosen, else 「尚未選模型」."""
    if not configured:
        return tr("尚未選模型", lang)
    return "· " + model if model else ""


def local_choice_action(configured):
    """Choosing a local vendor's radio: select it at once if a model is saved, else open the page first."""
    return "select" if configured else "open_page"


_LOCAL_STATUS = {
    "ollama": (tr("Ollama 已開啟，但沒有可用的聊天模型。請先用 ollama pull 下載模型。"),
               tr("偵測不到 Ollama（localhost:11434），請先開啟 Ollama。")),
    "lmstudio": (tr("LM Studio 已開啟，但沒有可用的聊天模型。請先在 LM Studio 下載模型。"),
                 tr("偵測不到 LM Studio（localhost:1234），請先開啟 LM Studio 並啟動本機伺服器。")),
}
LOCAL_DETECTING_TEXT = tr("偵測中…")


def local_status_text(vendor, detection, lang=None):
    """Status line of the local page. detection is {"running", "models"}, or None while it is still running."""
    if detection is None:
        return tr(LOCAL_DETECTING_TEXT, lang)
    no_models, not_running = _LOCAL_STATUS[vendor]
    if not detection["running"]:
        return tr(not_running, lang)
    models = detection["models"]
    return tr("找到 %d 個模型", lang) % len(models) if models else tr(no_models, lang)


def local_model_items(models, saved, lang=None):
    """Dropdown of the local page: ([(model id, shown text)], selected index or None).
    The saved model is preselected; if it was not detected it is appended as 「<id>（未偵測到）」 and
    selected, so the user sees what is saved. No detected models means an empty list (disabled)."""
    if not models:
        return [], None
    items = [(m, m) for m in models]
    if saved in models:
        return items, models.index(saved)
    if saved:
        items.append((saved, saved + tr("（未偵測到）", lang)))
        return items, len(items) - 1
    return items, 0


def local_can_submit(model):
    """「測試」 and 「儲存」 are enabled only while a model is selected."""
    return bool(model)


def local_page_title(vendor, lang=None):
    return "WhisperTyper · " + tr(_entry(vendor)["label"], lang)


LOCAL_PICK_BUTTON = tr("選模型…")
LOCAL_REDETECT_BUTTON = tr("重新偵測")
LOCAL_PRIVACY_NOTE = tr("模型在這台電腦上執行，文字不會送到雲端。")


def local_can_test(model, testing):
    """「測試」 needs a selected model and no test already running."""
    return local_can_submit(model) and not testing
