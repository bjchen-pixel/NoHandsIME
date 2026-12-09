import io
import json
import unittest

import whispertyper_win  # noqa: F401
import translation
from whispertyper_win import pipeline

ORIGINAL = '我們明天下午四點在會議室開會，請大家準時到。'
ENGLISH = 'We meet in the conference room tomorrow at 4 p.m.; please be on time.'


class Recorder:
    def __init__(self, content):
        self.content = content
        self.request = None

    def __call__(self, request, timeout=None):
        self.request = request
        return io.BytesIO(json.dumps({'choices': [{'message': {'content': self.content}}]}).encode())


class WindowsGroqPolisherTranslateTests(unittest.TestCase):
    def test_translates_through_the_injected_opener_with_the_translation_prompt(self):
        rec = Recorder(ENGLISH)
        polisher = pipeline._GroqPolisher(lambda: 'gsk_k', opener=rec)
        self.assertEqual(polisher.polish(ORIGINAL, None, translate='en'), ENGLISH)
        sent = json.loads(rec.request.data.decode())['messages'][0]['content']
        self.assertEqual(sent, translation.build_prompt('en', None))


    def test_default_urlopen_path_forwards_translate(self):
        from unittest import mock
        import cloud_polish
        calls = []
        with mock.patch.object(cloud_polish, 'groq_polish',
                               lambda *a, **kw: calls.append(kw) or ENGLISH):
            polisher = pipeline._GroqPolisher(lambda: 'gsk_k')
            self.assertEqual(polisher.polish(ORIGINAL, None, translate='en'), ENGLISH)
        self.assertEqual(calls[0].get('translate'), 'en')


class WindowsProcessTranslateTests(unittest.TestCase):
    def run_process(self, reply, text=ORIGINAL, polish='groq', mode='ai', deepseek_enabled=True, **kwargs):
        rec = Recorder(reply)
        info = {}
        out = pipeline.process(
            text, mode, polish=polish, groq_key_provider=lambda: 'gsk_k', key_for=lambda v: 'key-' + v,
            key_provider=lambda: 'sk_unused', deepseek_enabled=deepseek_enabled, opener=rec, info=info,
            already_normalized=True, **kwargs)
        return out, info, rec

    def test_translation_is_delivered_and_reported(self):
        (text, warning), info, rec = self.run_process(ENGLISH, translate='en')
        self.assertEqual((text, warning), (ENGLISH, None))
        self.assertEqual((info['translate'], info['translated']), ('en', True))
        sent = json.loads(rec.request.data.decode())['messages'][0]['content']
        self.assertEqual(sent, translation.build_prompt('en', None))

    def test_failed_translation_returns_chinese_with_the_failed_warning(self):
        (text, warning), info, _ = self.run_process(ORIGINAL, translate='en')
        self.assertEqual((text, warning), (ORIGINAL, translation.FAILED_WARNING))
        self.assertEqual((info['translate'], info['translated']), ('en', False))

    def test_deepseek_translates_through_the_table_entry_and_its_key(self):
        (text, _), info, rec = self.run_process(ENGLISH, polish='deepseek', translate='en')
        self.assertEqual((text, info['translated']), (ENGLISH, True))
        self.assertEqual(rec.request.get_header('Authorization'), 'Bearer key-deepseek')

    def test_short_input_is_translated(self):
        (text, _), info, _ = self.run_process('OK', text='好的', translate='en')
        self.assertEqual((text, info['translated']), ('OK', True))

    def test_without_translate_nothing_changes(self):
        (text, warning), info, rec = self.run_process('我們明天下午四點在會議室開會，請大家準時到。')
        self.assertIsNone(warning)
        self.assertEqual((info['translate'], info['translated']), (None, False))
        self.assertEqual(json.loads(rec.request.data.decode())['messages'][0]['content'][:5], '你是語音輸')

    def test_ai_switched_off_sends_chinese_announces_failure_and_is_not_translated(self):
        (text, warning), info, rec = self.run_process(ENGLISH, translate='en', deepseek_enabled=False)
        self.assertEqual((text, warning), (ORIGINAL, translation.FAILED_WARNING))
        self.assertEqual((info['translate'], info['translated'], rec.request), ('en', False, None))

    def test_empty_transcript_reports_no_translation(self):
        info = {}
        self.assertEqual(pipeline.process('', 'ai', translate='en', info=info), ('', None))
        self.assertEqual((info['translate'], info['translated']), (None, False))

    def test_raw_mode_never_translates(self):
        (text, _), info, rec = self.run_process(ENGLISH, mode='raw', translate='en')
        self.assertEqual((text, info['translated'], rec.request), (ORIGINAL, False, None))


if __name__ == '__main__':
    unittest.main()
