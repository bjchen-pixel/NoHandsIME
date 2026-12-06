"""Transcript -> output text (raw / clean / ai): thin adapter over the shared pipeline."""
import importlib.util
import json
import os
import urllib.request

import whispertyper_win  # noqa: F401  (puts repo root on sys.path)
from text_processing import (DEEPSEEK_MODEL, DEEPSEEK_PROMPT, DEEPSEEK_TIMEOUT,
                             DEEPSEEK_URL, clean_filler_words,
                             normalize_text)


def _load_shared():
    # This module is also called "pipeline"; load the repo-root one by path so the
    # two never shadow each other regardless of sys.path order.
    path = os.path.join(whispertyper_win.REPO_ROOT, 'pipeline.py')
    spec = importlib.util.spec_from_file_location('_whispertyper_shared_pipeline', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


shared_pipeline = _load_shared()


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
    # app.transcribe only filters; convert once here (the shared process does not
    # convert its input, since OpenCC is not idempotent).
    text = normalize_text(transcript)

    def clean_fn(sent):
        key = key_provider()
        if not key:
            return sent, '找不到 DeepSeek 金鑰，已改用規則整理。'
        try:
            return _call_deepseek(sent, key, opener), None
        except Exception:
            return sent, 'DeepSeek 未回應，已改用規則整理。'

    result = shared_pipeline.process(
        text, mode, polishers=[shared_pipeline.DeepSeekPolisher(clean_fn)],
        normalize=normalize_text, clean=clean_filler_words,
        disabled_warning=None if deepseek_enabled else 'DeepSeek 已在設定中關閉，只做規則整理。')
    return result.text, result.warning
