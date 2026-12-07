"""Shared provider table and DeepSeek key helpers (stdlib only; see docs/v2/PROVIDERS-SPEC.md)."""
import urllib.error
import urllib.request

import cloud_asr


def validate_deepseek_key(raw):
    """Return (key or None, short live-feedback message). Never echoes the key."""
    key = "".join((raw or "").split())
    if not key:
        return None, "尚未輸入"
    typed = len(key)
    half = typed // 2
    if typed % 2 == 0 and key[:half] == key[half:]:
        return key[:half], "已輸入 %d 字元，看起來貼了兩次，已自動改成一份 ✓" % typed
    return key, "已輸入 %d 字元 ✓" % typed


DEEPSEEK_MODELS_URL = "https://api.deepseek.com/models"


def check_deepseek_key(key, opener=urllib.request.urlopen, timeout=8):
    """Verify the key with a free authenticated call. Never raises; never echoes the key."""
    request = urllib.request.Request(DEEPSEEK_MODELS_URL, method="GET", headers={
        "Authorization": "Bearer " + key, "User-Agent": "WhisperTyper"})
    try:
        with opener(request, timeout=timeout) as response:
            response.read()
        return True, "金鑰可用 ✓"
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return False, "金鑰被拒絕，請到 DeepSeek 後台重新產生"
        if e.code == 402:
            return True, "金鑰可用（帳戶餘額不足，請儲值）"
        if e.code == 429:
            return True, "金鑰可用（目前達到用量上限）"
    except Exception:
        pass
    return None, "無法連線到 DeepSeek，金鑰已存但尚未驗證"


# One entry per vendor; "validate"/"check" are the format check and the verify call (spec 5.1).
PROVIDERS = [
    {"id": "groq", "label": "Groq", "asr": True, "polish": True, "needs_key": True,
     "key_file": "groq.key", "env_var": "GROQ_API_KEY", "keychain_service": "GROQ_API_KEY",
     "validate": cloud_asr.validate_groq_key, "check": cloud_asr.check_groq_key},
    {"id": "deepseek", "label": "DeepSeek", "asr": False, "polish": True, "needs_key": True,
     "key_file": "deepseek.key", "env_var": "DEEPSEEK_API_KEY", "keychain_service": "DEEPSEEK_API_KEY",
     "validate": validate_deepseek_key, "check": check_deepseek_key},
    {"id": "local", "label": "本機", "asr": True, "polish": False, "needs_key": False,
     "key_file": None, "env_var": None, "keychain_service": None},
]


_NO_SUCH_VENDOR = "不支援的服務"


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
