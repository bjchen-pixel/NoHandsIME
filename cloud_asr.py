"""Groq cloud ASR client (stdlib only, shared across platforms)."""
import json
import os
import urllib.error
import urllib.request
import uuid

import key_rejection
import languages
from ui_text import tr

GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
DEFAULT_MODEL = "whisper-large-v3"
# Temporary until S3 adds a vocabulary file. Groq and Grok are both listed on
# purpose (homophones; see PLAN 雷區) and must not be auto-corrected to each other.
DEFAULT_VOCABULARY = [
    "ChatGPT", "Claude", "Claude Code", "Codex", "DeepSeek", "Groq", "Grok", "Gemini",
    "Typeless", "WhisperTyper", "VS Code", "GitHub", "Python", "Linux", "Mac mini",
    "Tailscale", "SSH", "API", "視窗", "潤飾", "程式",
]


def read_key(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().strip() or None
    except OSError:
        return None


def build_prompt(words, spoken=None):
    """The Whisper vocabulary prompt in the spoken language's wording (default: the zh-TW one)."""
    if spoken is None:
        spoken = languages.parse(None)
    seen = []
    for word in words or []:
        word = word.strip()
        if word and word not in seen:
            seen.append(word)
    if not seen:
        return ""
    return spoken.asr_prefix + spoken.asr_sep.join(seen) + spoken.asr_suffix


def _squeeze(text):
    return "".join(ch for ch in text if ch.isalnum())


def drop_prompt_echo(text, prompt):
    """Whisper sometimes reads the vocabulary prompt back on silence; drop that."""
    squeezed = _squeeze(text)
    if squeezed and squeezed in _squeeze(prompt or ""):
        return ""
    return text


def _multipart(fields, filename, audio):
    boundary = "----WhisperTyper" + uuid.uuid4().hex
    out = []
    for name, value in fields:
        out.append(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n'
                    % (boundary, name, value)).encode("utf-8"))
    out.append(('--%s\r\nContent-Disposition: form-data; name="file"; filename="%s"\r\n'
                'Content-Type: audio/wav\r\n\r\n' % (boundary, filename)).encode("utf-8"))
    out.append(audio)
    out.append(("\r\n--%s--\r\n" % boundary).encode("utf-8"))
    return b"".join(out), boundary


def groq_transcribe(wav_path, key, prompt=None, model=DEFAULT_MODEL, language="zh",
                    timeout=10, opener=urllib.request.urlopen, log=None, wav_bytes=None):
    """Return {"text", "segments"?} or None on any failure (never raises).

    Failure reasons go to log() as short fixed strings; the key is never logged.
    """
    def fail(reason):
        if log:
            log("groq asr failed: " + reason)
        return None

    opener = keyed_opener(opener)
    if not key:
        return fail("no key")
    if wav_bytes is not None:
        audio, filename = wav_bytes, "audio.wav"
    else:
        try:
            with open(wav_path, "rb") as handle:
                audio = handle.read()
        except OSError:
            return fail("cannot read audio")
        filename = os.path.basename(wav_path) or "audio.wav"
    fields = [("model", model), ("language", language), ("temperature", "0"),
              ("response_format", "verbose_json")]
    if prompt:
        fields.append(("prompt", prompt))
    body, boundary = _multipart(fields, filename, audio)
    request = urllib.request.Request(GROQ_URL, data=body, method="POST", headers={
        "Authorization": "Bearer " + key,
        "Content-Type": "multipart/form-data; boundary=" + boundary,
        "User-Agent": "WhisperTyper",
    })
    try:
        with opener(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            key_rejection.note()
        return fail("HTTP %d" % e.code)
    except Exception as e:  # URLError, timeout, socket errors
        return fail(type(e).__name__)
    try:
        data = json.loads(raw.decode("utf-8"))
        text = data["text"]
        if not isinstance(text, str):
            raise TypeError
    except (ValueError, KeyError, TypeError, AttributeError):
        return fail("invalid response")
    result = {"text": text}
    if isinstance(data.get("segments"), list):
        result["segments"] = [
            {k: seg.get(k) for k in ("text", "avg_logprob", "compression_ratio", "no_speech_prob")}
            for seg in data["segments"] if isinstance(seg, dict)]
    return result


def validate_groq_key(raw):
    """Return (key or None, short live-feedback message). Never echoes the key."""
    key = "".join((raw or "").split())
    if not key:
        return None, tr("尚未輸入")
    typed = len(key)
    half = typed // 2
    doubled = typed % 2 == 0 and key[:half] == key[half:] and key.startswith("gsk_")
    if doubled:
        key = key[:half]
    if not key.startswith("gsk_"):
        return None, tr("開頭應為 gsk_")
    if len(key) != 56:
        return None, tr("已輸入 %d 字元，Groq 金鑰應為 56 字元") % typed
    if doubled:
        return key, tr("已輸入 %d 字元，看起來貼了兩次，已自動改成一份 ✓") % typed
    return key, tr("已輸入 %d 字元 ✓ 格式正確") % typed


MODELS_URL = "https://api.groq.com/openai/v1/models"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse every redirect: urllib would resend the Authorization header to the new address
    (and may downgrade https to http). The 3xx surfaces as an HTTPError instead."""

    def redirect_request(self, *args, **kwargs):
        return None


_REAL_URLOPEN = urllib.request.urlopen
_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirect)


def safe_urlopen(request, timeout=None):
    """urlopen that never follows redirects. If something replaced urllib.request.urlopen (tests),
    that replacement is used so existing fakes keep working."""
    if urllib.request.urlopen is not _REAL_URLOPEN:
        return urllib.request.urlopen(request, timeout=timeout)
    return _NO_REDIRECT_OPENER.open(request, timeout=timeout)


def keyed_opener(opener):
    """The opener to use for a request that carries a key: the default (None or the real urlopen)
    becomes safe_urlopen; an injected opener (tests, platform hooks) is kept."""
    return safe_urlopen if opener is None or opener is _REAL_URLOPEN else opener


def check_groq_key(key, opener=urllib.request.urlopen, timeout=8):
    """Verify the key with a cheap authenticated call. Never raises; never echoes the key."""
    opener = keyed_opener(opener)
    request = urllib.request.Request(MODELS_URL, method="GET", headers={
        "Authorization": "Bearer " + key, "User-Agent": "WhisperTyper"})
    try:
        with opener(request, timeout=timeout) as response:
            response.read()
        return True, tr("金鑰可用 ✓")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return False, tr("金鑰被拒絕，請到 Groq 後台重新產生")
        if e.code == 429:
            return True, tr("金鑰可用（目前達到用量上限）")
    except Exception:
        pass
    return None, tr("無法連線到 Groq，金鑰已存但尚未驗證")


def save_key(path, key):
    """Atomically write the key (0600); create the parent dir (0700) if missing."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, mode=0o700, exist_ok=True)
    temporary = "%s.tmp.%d" % (path, os.getpid())
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(key + "\n")
        os.replace(temporary, path)
    except BaseException:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise
