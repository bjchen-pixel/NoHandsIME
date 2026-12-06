import json
import unittest

import whispertyper_win  # noqa: F401
from whispertyper_win import pipeline
from text_processing import (DEEPSEEK_MODEL, DEEPSEEK_PROMPT, DEEPSEEK_TIMEOUT,
                             DEEPSEEK_URL)


def no_key():
    return None


class RecordingOpener:
    """Counts calls and fails them; asserting calls == [] proves no request was made."""
    def __init__(self):
        self.calls = []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        raise AssertionError('network must not be used')


forbidden_opener = RecordingOpener()


class LocalModeTests(unittest.TestCase):
    def run_mode(self, transcript, mode):
        return pipeline.process(transcript, mode, key_provider=no_key,
                                deepseek_enabled=True, opener=forbidden_opener)

    def test_raw_only_normalizes_punctuation_and_keeps_fillers(self):
        self.assertEqual(self.run_mode('嗯，明天開會.', 'raw'), ('嗯，明天開會。', None))

    def test_clean_removes_filler_words(self):
        self.assertEqual(self.run_mode('嗯，明天開會.', 'clean'), ('明天開會。', None))

    def test_raw_converts_simplified_to_traditional(self):
        self.assertEqual(self.run_mode('软件', 'raw'), ('軟體', None))

    def test_clean_removes_fillers_from_simplified_input(self):
        self.assertEqual(self.run_mode('嗯，那个，明天开会。', 'clean'), ('明天開會。', None))
        self.assertEqual(self.run_mode('就是说，我们明天开会', 'clean'), ('我們明天開會', None))

    def test_empty_transcript_returns_empty_text_no_warning(self):
        for mode in ('raw', 'clean', 'ai'):
            self.assertEqual(self.run_mode('', mode), ('', None))


class FakeResponse:
    def __init__(self, content):
        self.body = json.dumps({'choices': [{'message': {'content': content}}]}).encode()

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class CapturingOpener:
    def __init__(self, content='明天四點開會.'):
        self.content = content
        self.calls = []

    def __call__(self, request, timeout=None):
        self.calls.append((request, timeout))
        return FakeResponse(self.content)


class AiModeTests(unittest.TestCase):
    def test_sends_normalized_transcript_to_deepseek(self):
        opener = CapturingOpener('明天開會。')
        pipeline.process('明天开会.', 'ai', key_provider=lambda: 'k',
                         deepseek_enabled=True, opener=opener)
        payload = json.loads(opener.calls[0][0].data.decode('utf-8'))
        self.assertEqual(payload['messages'][1]['content'], '明天開會。')

    def test_length_check_compares_against_sent_text(self):
        # s2twp grows 内存 (2) -> 記憶體 (3): 20 raw chars are sent as 30.
        # A 50-char reply is "too long" vs 20 (limit 40) but fine vs 30 (limit 55).
        opener = CapturingOpener('好' * 50)
        text, warning = pipeline.process('内存' * 10, 'ai', key_provider=lambda: 'k',
                                         deepseek_enabled=True, opener=opener)
        self.assertIsNone(warning)
        self.assertEqual(text, '好' * 50)

    TRANSCRIPT = '明天三點，欸不是，四點開會'

    def run_ai(self, opener, transcript=None):
        return pipeline.process(transcript or self.TRANSCRIPT, 'ai',
                                key_provider=lambda: 'sk-test',
                                deepseek_enabled=True, opener=opener)

    def test_ai_returns_normalized_deepseek_result(self):
        opener = CapturingOpener('明天四點開會.')
        self.assertEqual(self.run_ai(opener), ('明天四點開會。', None))

    def test_request_matches_shared_rules(self):
        opener = CapturingOpener()
        self.run_ai(opener)
        (request, timeout), = opener.calls
        self.assertEqual(request.full_url, DEEPSEEK_URL)
        self.assertEqual(request.get_method(), 'POST')
        self.assertEqual(request.get_header('Authorization'), 'Bearer sk-test')
        self.assertEqual(timeout, DEEPSEEK_TIMEOUT)
        self.assertEqual(DEEPSEEK_TIMEOUT, 6)
        payload = json.loads(request.data.decode('utf-8'))
        self.assertEqual(payload['model'], DEEPSEEK_MODEL)
        self.assertEqual(payload['model'], 'deepseek-chat')
        self.assertEqual(payload['temperature'], 0.1)
        self.assertIs(payload['stream'], False)
        self.assertEqual(payload['messages'], [
            {'role': 'system', 'content': DEEPSEEK_PROMPT},
            {'role': 'user', 'content': self.TRANSCRIPT}])


class AiRequestShapeTests(unittest.TestCase):
    def sent_request(self, transcript):
        opener = CapturingOpener('明天開會討論預算。')
        pipeline.process(transcript, 'ai', key_provider=lambda: 'k',
                         deepseek_enabled=True, opener=opener)
        return opener.calls[0][0]

    def test_sends_converted_but_not_filler_cleaned_text(self):
        request = self.sent_request('嗯，明天开会讨论预算.')
        payload = json.loads(request.data.decode('utf-8'))
        self.assertEqual(payload['messages'][1]['content'], '嗯，明天開會討論預算。')

    def test_request_limits_tokens_and_declares_json(self):
        request = self.sent_request('明天开会讨论预算.')
        payload = json.loads(request.data.decode('utf-8'))
        self.assertEqual(payload['max_tokens'], 1024)
        self.assertEqual(request.get_header('Content-type'), 'application/json')

    def test_short_filler_input_is_kept_without_request_or_warning(self):
        opener = RecordingOpener()
        for transcript, expected in (('嗯，', '嗯，'), ('嗯', '嗯')):
            self.assertEqual(
                pipeline.process(transcript, 'ai', key_provider=lambda: 'k',
                                 deepseek_enabled=True, opener=opener),
                (expected, None))
        self.assertEqual(opener.calls, [])


class AiFallbackTests(unittest.TestCase):
    TRANSCRIPT = '嗯，明天三點開會討論預算.'
    CLEAN = '明天三點開會討論預算。'

    def run_ai(self, opener, *, key='sk-test', enabled=True, transcript=None):
        return pipeline.process(transcript or self.TRANSCRIPT, 'ai',
                                key_provider=lambda: key,
                                deepseek_enabled=enabled, opener=opener)

    def assert_fallback(self, outcome):
        text, warning = outcome
        self.assertEqual(text, self.CLEAN)
        self.assertTrue(warning)

    def test_deepseek_disabled_returns_clean_with_warning_and_no_request(self):
        opener = RecordingOpener()
        text, warning = self.run_ai(opener, enabled=False)
        self.assertEqual(opener.calls, [])
        self.assertEqual(text, self.CLEAN)
        self.assertEqual(warning, 'DeepSeek 已在設定中關閉，只做規則整理。')

    def test_missing_key_returns_clean_with_warning_and_no_request(self):
        opener = RecordingOpener()
        text, warning = self.run_ai(opener, key=None)
        self.assertEqual(opener.calls, [])
        self.assertEqual(text, self.CLEAN)
        self.assertEqual(warning, '找不到 DeepSeek 金鑰，已改用規則整理。')

    def test_network_exception_returns_clean_with_warning(self):
        def failing(request, timeout=None):
            raise OSError('unreachable')
        self.assert_fallback(self.run_ai(failing))

    def test_timeout_returns_clean_with_warning(self):
        def slow(request, timeout=None):
            raise TimeoutError('timed out')
        self.assert_fallback(self.run_ai(slow))

    def test_malformed_response_returns_clean_with_warning(self):
        class Bad(FakeResponse):
            def __init__(self):
                self.body = b'not json'
        self.assert_fallback(self.run_ai(lambda request, timeout=None: Bad()))

    def test_empty_result_returns_clean_with_warning(self):
        self.assert_fallback(self.run_ai(CapturingOpener('  ')))

    def test_too_long_result_returns_clean_with_warning(self):
        self.assert_fallback(self.run_ai(CapturingOpener('答' * 200)))

    def test_too_short_result_returns_clean_with_warning(self):
        transcript = '嗯，' + '今天要討論的預算項目很多' * 3 + '.'
        text, warning = self.run_ai(CapturingOpener('好'), transcript=transcript)
        self.assertEqual(text, pipeline.normalize_text(pipeline.clean_filler_words(transcript)))
        self.assertTrue(warning)

    def test_very_short_input_skips_deepseek_without_warning(self):
        opener = RecordingOpener()
        self.assertEqual(self.run_ai(opener, transcript='嗯 '), ('嗯', None))
        self.assertEqual(self.run_ai(opener, transcript='好.'), ('好。', None))
        self.assertEqual(opener.calls, [])

    def test_warning_does_not_contain_key(self):
        def failing(request, timeout=None):
            raise OSError('Bearer sk-test rejected')
        _, warning = self.run_ai(failing)
        self.assertNotIn('sk-test', warning)


class SingleConversionTests(unittest.TestCase):
    """OpenCC is not idempotent: simplified input must be converted exactly once."""
    def run_mode(self, transcript, mode):
        return pipeline.process(transcript, mode, key_provider=no_key,
                                deepseek_enabled=True, opener=forbidden_opener)

    def test_clean_converts_simplified_input_only_once(self):
        self.assertEqual(self.run_mode('万里长城', 'clean'), ('萬里長城', None))
        self.assertEqual(self.run_mode('干扰很大', 'clean'), ('干擾很大', None))

    def test_ai_fallback_converts_simplified_input_only_once(self):
        self.assertEqual(self.run_mode('万里长城', 'ai'), ('萬里長城', '找不到 DeepSeek 金鑰，已改用規則整理。'))
        self.assertEqual(self.run_mode('干扰很大', 'ai'), ('干擾很大', '找不到 DeepSeek 金鑰，已改用規則整理。'))


class SharedPipelineDelegationTests(unittest.TestCase):
    def test_ai_mode_hands_converted_text_and_deepseek_polisher_to_shared_process(self):
        from unittest import mock
        calls = []

        def fake_process(text, mode, **kwargs):
            calls.append((text, mode, kwargs))
            return pipeline.shared_pipeline.Result('X', 'W', 'none')

        with mock.patch.object(pipeline.shared_pipeline, 'process', fake_process):
            result = pipeline.process('万里长城', 'ai', key_provider=no_key,
                                      deepseek_enabled=True, opener=forbidden_opener)
        self.assertEqual(result, ('X', 'W'))
        text, mode, kwargs = calls[0]
        self.assertEqual((text, mode), ('萬里長城', 'ai'))
        self.assertEqual(kwargs['normalize']('万里长城.'), pipeline.normalize_text('万里长城.'))
        self.assertEqual([p.name for p in kwargs['polishers']], ['deepseek'])
        self.assertTrue(all(isinstance(p, pipeline.shared_pipeline.DeepSeekPolisher)
                            for p in kwargs['polishers']))

    def test_disabled_or_keyless_ai_makes_no_request(self):
        opener = RecordingOpener()
        for enabled, key, warning in (
                (False, lambda: 'k', 'DeepSeek 已在設定中關閉，只做規則整理。'),
                (True, no_key, '找不到 DeepSeek 金鑰，已改用規則整理。')):
            self.assertEqual(
                pipeline.process('嗯，明天开会.', 'ai', key_provider=key,
                                 deepseek_enabled=enabled, opener=opener),
                ('明天開會。', warning))
        self.assertEqual(opener.calls, [])


if __name__ == '__main__':
    unittest.main()
