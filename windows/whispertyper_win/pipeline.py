"""Transcript -> output text (raw / clean / ai)."""
import json
import urllib.request

import whispertyper_win  # noqa: F401  (puts repo root on sys.path)
from text_processing import (DEEPSEEK_MODEL, DEEPSEEK_PROMPT, DEEPSEEK_TIMEOUT,
                             DEEPSEEK_URL, clean_filler_words, deepseek_problem,
                             normalize_text)


def _call_deepseek(transcript, key, opener):
    payload = {'model': DEEPSEEK_MODEL, 'temperature': 0.1, 'max_tokens': 1024,
               'stream': False,
               'messages': [{'role': 'system', 'content': DEEPSEEK_PROMPT},
                            {'role': 'user', 'content': transcript}]}
    request = urllib.request.Request(
        DEEPSEEK_URL, data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json',
                 'Authorization': 'Bearer ' + key})
    with opener(request, timeout=DEEPSEEK_TIMEOUT) as response:
        return json.loads(response.read().decode('utf-8'))['choices'][0]['message']['content'].strip()


def process(transcript, mode, *, key_provider, deepseek_enabled,
            opener=urllib.request.urlopen):
    """Return (text, warning)."""
    if not transcript:
        return '', None
    if mode == 'raw':
        return normalize_text(transcript), None
    # Convert to Traditional first: the filler patterns are Traditional-only.
    normalized = normalize_text(transcript)
    cleaned = normalize_text(clean_filler_words(normalized))
    if mode != 'ai' or len(transcript.strip()) < 3:
        return cleaned, None
    if not deepseek_enabled:
        return cleaned, 'DeepSeek 已在設定中關閉，只做規則整理。'
    key = key_provider()
    if not key:
        return cleaned, '找不到 DeepSeek 金鑰，已改用規則整理。'
    try:
        result = _call_deepseek(normalized, key, opener)
    except Exception:
        return cleaned, 'DeepSeek 未回應，已改用規則整理。'
    problem = deepseek_problem(normalized, result)
    if problem:
        return cleaned, problem
    return normalize_text(result), None
