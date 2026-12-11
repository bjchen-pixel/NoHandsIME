"""Cloud text polishing through Groq chat (stdlib only, platform-neutral)."""
import json
import re
import urllib.error
import urllib.request

import cloud_asr
import key_rejection
import languages
import providers
import translation
from text_processing import deepseek_problem
from ui_text import tr


GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
POLISH_MODEL = "qwen/qwen3.8-27b"
DEFAULT_POLISH_TIMEOUT = 6
BASE_PROMPT = languages.parse(None).polish_prompt  # the zh-TW prompt; other languages: languages.SPOKEN

_THINK = re.compile(r"^\s*<think>.*?</think>", re.DOTALL)


def build_system_prompt(vocab=None, spoken=None):
    spoken = spoken or languages.parse(None)
    prompt = spoken.polish_prompt
    if vocab is not None and vocab.words:
        prompt += "\n" + spoken.polish_words_head + spoken.asr_sep.join(vocab.words)
    if vocab is not None and vocab.groups:
        lines = [" / ".join(term + (spoken.polish_note % note if note else "") for term, note in group)
                 for group in vocab.groups]
        prompt += "\n" + spoken.polish_groups_head + "\n" + "\n".join(lines)
    return prompt


def openai_chat(base_url, key, model, system_prompt, user_text, *, extra=None, temperature=0.1, max_tokens=1024,
                headers=None, timeout, opener=urllib.request.urlopen):
    """Send one OpenAI-compatible chat completion; return the stripped reply text.
    The default opener never follows redirects (the request carries the key)."""
    opener = cloud_asr.keyed_opener(opener)
    payload = {"model": model, "temperature": temperature, "max_tokens": max_tokens, "stream": False,
               **(extra or {}),
               "messages": [{"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_text}]}
    request = urllib.request.Request(base_url.rstrip("/") + "/chat/completions",
                                     data=json.dumps(payload).encode(), headers={
        "Content-Type": "application/json", **({"Authorization": "Bearer " + key} if key else {}),
        **(headers or {})})
    with opener(request, timeout=timeout) as response:
        return json.loads(response.read().decode())["choices"][0]["message"]["content"].strip()


def _note(log, message):
    if log:
        log(message)


def _attempt(text, key, entry, vocab, model, timeout, opener, translate=None, spoken=None):
    """One polish request. Returns (result, None) or (None, (kind, log_detail, http_code)); never raises.
    kind: rejected (401/403), http, timeout, unreachable, format, unsafe. log_detail never holds the key."""
    try:
        result = openai_chat(entry["base_url"], key, model or entry["polish_model"],
                             translation.build_prompt(translate, vocab) if translate
                             else build_system_prompt(vocab, spoken), text,
                             extra=entry["polish_extra"], headers={"User-Agent": "WhisperTyper"},
                             timeout=timeout, opener=opener)
        result = _THINK.sub("", result, count=1).strip()
    except urllib.error.HTTPError as error:
        kind = "rejected" if error.code in (401, 403) else "redirect" if 300 <= error.code < 400 else "http"
        return None, (kind, "failed: HTTP %s" % error.code, error.code)
    except Exception as error:
        return None, (_kind_of(error), "failed: %s" % type(error).__name__, None)
    if (translation.problem(text, result, translate) if translate else deepseek_problem(text, result, spoken)):
        return None, ("unsafe", "rejected by safety check", None)
    return result, None


def _kind_of(error):
    if isinstance(error, TimeoutError) or isinstance(getattr(error, "reason", None), TimeoutError):
        return "timeout"
    if isinstance(error, (ValueError, KeyError, IndexError, TypeError, AttributeError)):
        return "format"
    return "unreachable"


def chat_polish(text, key, entry, vocab=None, model=None, timeout=None, opener=None, log=None,
                translate=None, spoken=None):
    """Polish through the OpenAI-compatible endpoint a provider-table entry describes.
    The timeout defaults to the entry's "polish_timeout" (a local vendor may be loading its model), else 6 s.
    `spoken` (a languages.SPOKEN entry; default zh-TW) picks the prompt wording and the safety check.
    `translate` (a code from translation.LANGUAGES) cleans up and translates instead, with the
    translation prompt and check. Return the polished text, or None on any failure (never raises, never logs the key)."""
    opener = opener or urllib.request.urlopen
    name = entry["id"]
    if timeout is None:
        timeout = entry.get("polish_timeout", DEFAULT_POLISH_TIMEOUT)
    if entry.get("needs_key", True) and (not key or not key.strip()):
        _note(log, "%s polish skipped: no key" % name)
        return None
    result, failure = _attempt(text, key, entry, vocab, model, timeout, opener, translate, spoken)
    if failure:
        if failure[0] == "rejected":
            key_rejection.note()
        _note(log, "%s polish %s" % (name, failure[1]))
    return result


def groq_polish(text, key, vocab=None, model=POLISH_MODEL, timeout=6,
                opener=urllib.request.urlopen, log=None, translate=None, spoken=None):
    """Return the polished text, or None on any failure (never raises, never logs the key)."""
    return chat_polish(text, key, providers.provider("groq"), vocab=vocab, model=model,
                       timeout=timeout, opener=opener, log=log, translate=translate, spoken=spoken)


TEST_SENTENCE = "呃我們明天下午三點不對四點開會"


_TEST_FAILURES = {
    "rejected": tr("金鑰被拒（%s），請確認金鑰是否正確。"),
    "http": tr("服務有回應但回報錯誤（%s），請確認網址與模型名稱。"),
    "redirect": tr("服務要求轉址，為了保護金鑰沒有跟過去（HTTP %s）。請改填最後的網址。"),
    "timeout": tr("逾時，服務太久沒有回應。"),
    "unreachable": tr("連不上，請確認網址與服務是否已啟動。"),
    "format": tr("回應格式不對，這個網址可能不是 OpenAI 相容的服務。"),
    "unsafe": tr("安全檢查退回：模型回的內容和原句差太多，這個模型可能不適合做整理。"),
}


def test_custom(url, key, model, opener=None, timeout=15):
    """The 「測試」 button of the custom service: validate, then polish one fixed sentence through
    chat_polish. Returns (True, polished text) or (False, reason). Never raises; the key is never
    part of a message."""
    url, message = providers.validate_custom_url(url)
    if url is None:
        return False, message
    model, message = providers.validate_custom_model(model)
    if model is None:
        return False, message
    entry = {**providers.provider("custom"), "base_url": url, "polish_model": model}
    return _run_test(entry, key, model, opener, timeout)


def _run_test(entry, key, model, opener, timeout):
    result, failure = _attempt(TEST_SENTENCE, key, entry, None, model, timeout, opener or urllib.request.urlopen)
    if failure:
        return False, _TEST_FAILURES[failure[0]].replace("%s", str(failure[2]))
    return True, result


def test_local(vendor, model, opener=None, timeout=None):
    """The 「測試」 button of a local vendor (Ollama, LM Studio): the same fixed sentence and messages as
    test_custom, sent to the table's localhost address with the chosen model and the vendor's extra
    parameters, no key. The timeout defaults to the entry's polish_timeout (a cold model may be loading)."""
    entry = providers.provider(vendor)
    if entry is None or not entry.get("local_detect"):
        return False, tr("不支援的服務")
    model, message = providers.validate_custom_model(model)
    if model is None:
        return False, message
    entry["polish_model"] = model
    return _run_test(entry, None, model, opener, timeout or entry["polish_timeout"])


def test_custom_stored(url, model, stored_url, stored_key, opener=None, timeout=15):
    """test_custom for a request that carries no key: the stored key is sent only to the stored URL
    (providers.stored_key_for_test); returns (ok, message, note) where note is None or the withheld-key sentence."""
    key, note = providers.stored_key_for_test(url, stored_url, stored_key)
    ok, message = test_custom(url, key, model, opener=opener, timeout=timeout)
    return ok, message, note
