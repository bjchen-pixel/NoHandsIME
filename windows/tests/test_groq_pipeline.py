import io
import json
import socket
import unittest
import urllib.error
import wave
from types import SimpleNamespace
from unittest import mock

import whispertyper_win  # noqa: F401
import cloud_asr
import cloud_polish
import key_rejection
from whispertyper_win import pipeline


def block_network(testcase):
    def deny(*args, **kwargs):
        raise AssertionError('unexpected real socket connection')
    for target in ('socket.socket.connect', 'socket.create_connection'):
        patcher = mock.patch(target, deny)
        patcher.start()
        testcase.addCleanup(patcher.stop)


class FakeHttpResponse:
    def __init__(self, payload):
        self.body = json.dumps(payload, ensure_ascii=False).encode('utf-8')

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeSegment:
    def __init__(self, text, avg_logprob=-0.2, compression_ratio=1.2, no_speech_prob=0.05):
        self.text = text
        self.avg_logprob = avg_logprob
        self.compression_ratio = compression_ratio
        self.no_speech_prob = no_speech_prob


class AudioWavEncodingTests(unittest.TestCase):
    def test_audio_to_wav_bytes_produces_valid_16khz_mono_pcm16_and_clamps(self):
        raw = pipeline.audio_to_wav_bytes([-1.5, -1.0, 0.0, 0.5, 1.5])
        with wave.open(io.BytesIO(raw), 'rb') as wav_file:
            self.assertEqual(wav_file.getnchannels(), 1)
            self.assertEqual(wav_file.getsampwidth(), 2)
            self.assertEqual(wav_file.getframerate(), 16000)
            self.assertEqual(wav_file.getnframes(), 5)
            frames = wav_file.readframes(5)
        import struct
        samples = struct.unpack('<5h', frames)
        self.assertEqual(samples[0], -32767)
        self.assertEqual(samples[1], -32767)
        self.assertEqual(samples[2], 0)
        self.assertAlmostEqual(samples[3], 16383, delta=1)
        self.assertEqual(samples[4], 32767)


class TranscribePipelineTests(unittest.TestCase):
    def setUp(self):
        block_network(self)

    def test_local_whisper_transcriber_returns_unfiltered_segments_dict(self):
        segs = [
            FakeSegment('第一段', avg_logprob=-0.2),
            FakeSegment('低信心雜訊', avg_logprob=-1.8),
        ]
        decode = lambda audio: segs
        normal = pipeline.LocalWhisperTranscriber(decode)
        fallback = pipeline.LocalWhisperTranscriber(decode, after_groq_failure=True)
        self.assertEqual(normal.name, 'local')
        self.assertEqual(fallback.name, 'local(fallback)')
        self.assertFalse(normal.uses_prompt)
        raw = normal.transcribe([0.0] * 1600, '常用詞：GitHub。')
        self.assertEqual(len(raw['segments']), 2)
        self.assertEqual(raw['segments'][1]['text'], '低信心雜訊')

    def test_dropped_segments_log_scores_exactly_once(self):
        lines = []
        decode = lambda audio: [FakeSegment('丟掉的句子', avg_logprob=-1.14),
                                FakeSegment('留下', avg_logprob=-0.2)]
        res = pipeline.transcribe([0.0] * 1600, asr='local', local_decode=decode,
                                  log=lines.append)
        self.assertEqual((res.raw_segments, res.dropped_segments), (2, 1))
        scores = [l for l in lines if l.startswith('asr segment scores |')]
        self.assertEqual(len(scores), 1)
        self.assertIn('[lp=-1.14', scores[0])
        self.assertNotIn('丟掉', scores[0])

    def test_groq_asr_default_sends_memory_wav_and_builtin_prompt_and_counts_segments(self):
        requests = []

        def opener(req, timeout=None):
            requests.append((req, timeout))
            return FakeHttpResponse({
                'text': '打开软件设置垃圾段',
                'segments': [
                    {'text': '打开软件设置', 'avg_logprob': -0.2, 'compression_ratio': 1.1, 'no_speech_prob': 0.02},
                    {'text': '垃圾段', 'avg_logprob': -1.5, 'compression_ratio': 1.1, 'no_speech_prob': 0.02},
                ],
            })

        local_called = []
        res = pipeline.transcribe(
            [0.1] * 3200,
            asr='groq',
            groq_key='gsk_fake_key',
            local_decode=lambda a: (local_called.append(a) or []),
            opener=opener,
        )
        self.assertEqual(local_called, [])
        self.assertEqual(len(requests), 1)
        req, _timeout = requests[0]
        self.assertEqual(req.full_url, cloud_asr.GROQ_URL)
        self.assertIn(b'RIFF', req.data)
        self.assertIn('常用詞：'.encode('utf-8'), req.data)
        self.assertIn(b'GitHub', req.data)
        self.assertEqual(res.engine, 'groq:' + cloud_asr.DEFAULT_MODEL)
        self.assertFalse(res.fallback)
        self.assertEqual(res.raw_segments, 2)
        self.assertEqual(res.dropped_segments, 1)
        self.assertEqual(res.text, '開啟軟體設定')

    def test_groq_simplified_prompt_echo_is_dropped(self):
        def opener(req, timeout=None):
            return FakeHttpResponse({
                'text': '常用词：ChatGPT、Claude。',
                'segments': [
                    {'text': '常用词：ChatGPT、Claude。', 'avg_logprob': -0.2,
                     'compression_ratio': 1.1, 'no_speech_prob': 0.1},
                ],
            })

        res = pipeline.transcribe(
            [0.0] * 3200, asr='groq', groq_key='gsk_fake_key',
            local_decode=lambda a: [FakeSegment('不應執行')], opener=opener,
        )
        self.assertEqual(res.text, '')
        self.assertEqual(res.engine, 'groq:' + cloud_asr.DEFAULT_MODEL)
        self.assertFalse(res.fallback)

    def test_groq_failure_falls_back_to_local_and_counts_dropped_segments(self):
        def failing_opener(req, timeout=None):
            raise OSError('network down')

        local_segs = [
            FakeSegment('万里长城', avg_logprob=-0.3),
            FakeSegment('幻覺片段', no_speech_prob=0.85),
            FakeSegment('干扰很大.', avg_logprob=-0.2),
        ]
        res = pipeline.transcribe(
            [0.1] * 3200, asr='groq', groq_key='gsk_fake_key',
            local_decode=lambda a: local_segs, opener=failing_opener,
        )
        self.assertEqual(res.engine, 'local(fallback)')
        self.assertTrue(res.fallback)
        self.assertEqual(res.raw_segments, 3)
        self.assertEqual(res.dropped_segments, 1)
        self.assertEqual(res.text, '萬里長城干擾很大。')

    def test_local_asr_setting_skips_groq_completely(self):
        def forbidden(req, timeout=None):
            raise AssertionError('Groq must not be called when asr=local')

        res = pipeline.transcribe(
            [0.1] * 3200, asr='local', groq_key='gsk_fake_key',
            local_decode=lambda a: [FakeSegment('软件网络')], opener=forbidden,
        )
        self.assertEqual(res.engine, 'local')
        self.assertFalse(res.fallback)
        self.assertEqual(res.raw_segments, 1)
        self.assertEqual(res.dropped_segments, 0)
        self.assertEqual(res.text, '軟體網路')


class PolishSelectionAndSingleConversionTests(unittest.TestCase):
    def setUp(self):
        block_network(self)

    def test_transcribe_then_process_does_not_double_convert_traditional_text(self):
        res = pipeline.transcribe(
            [0.1] * 3200, asr='local', groq_key=None,
            local_decode=lambda a: [FakeSegment('万里长城，干扰很大')],
        )
        self.assertEqual(res.text, '萬里長城，干擾很大')
        for mode in ('raw', 'clean'):
            info = {}
            text, warning = pipeline.process(
                res.text, mode, polish='groq', groq_key_provider=lambda: None,
                key_provider=lambda: None, deepseek_enabled=True, info=info)
            self.assertEqual(text, '萬里長城，干擾很大')
            self.assertIsNone(warning)
            self.assertEqual(info['polish_engine'], 'none')
        # AI fallback when key missing also preserves single-converted text
        info = {}
        text, warning = pipeline.process(
            res.text, 'ai', polish='groq', groq_key_provider=lambda: None,
            key_provider=lambda: None, deepseek_enabled=True, info=info)
        self.assertEqual(text, '萬里長城，干擾很大')
        self.assertEqual(warning, '找不到 Groq 金鑰，已改用規則整理。')
        self.assertEqual(info['polish_engine'], 'rules')

    def test_polish_groq_calls_groq_chat_and_normalizes_llm_output(self):
        requests = []

        def opener(req, timeout=None):
            requests.append((req, timeout))
            return FakeHttpResponse({'choices': [{'message': {'content': '明天四点打开软件.'}}]})

        vocab = pipeline.shared_pipeline.vocab_or_builtin(None)
        info = {}
        text, warning = pipeline.process(
            '嗯，明天三點，不是，四點開啟軟體。', 'ai',
            polish='groq', groq_key_provider=lambda: 'gsk_test_key',
            key_provider=lambda: 'sk_unused', deepseek_enabled=True,
            vocab=vocab, opener=opener, info=info)
        self.assertIsNone(warning)
        self.assertEqual(text, '明天四點開啟軟體。')
        self.assertEqual(info['polish_engine'], 'groq:' + cloud_polish.POLISH_MODEL)
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0][0].full_url, cloud_polish.GROQ_CHAT_URL)
        body = json.loads(requests[0][0].data.decode('utf-8'))
        self.assertIn('GitHub', body['messages'][0]['content'])

    def test_polish_deepseek_uses_deepseek_and_records_engine(self):
        requests = []

        def opener(req, timeout=None):
            requests.append((req, timeout))
            return FakeHttpResponse({'choices': [{'message': {'content': '明天四點開會。'}}]})

        info = {}
        text, warning = pipeline.process(
            '嗯，明天四點開會。', 'ai',
            polish='deepseek', groq_key_provider=lambda: 'gsk_unused',
            key_provider=lambda: 'sk_deepseek', deepseek_enabled=True,
            opener=opener, info=info)
        self.assertIsNone(warning)
        self.assertEqual(text, '明天四點開會。')
        self.assertEqual(info['polish_engine'], 'deepseek')
        self.assertEqual(len(requests), 1)

    def test_deepseek_disabled_switch_turns_off_both_groq_and_deepseek(self):
        def forbidden(req, timeout=None):
            raise AssertionError('no network allowed when disabled')

        for provider in ('groq', 'deepseek'):
            info = {}
            text, warning = pipeline.process(
                '嗯，明天四點開會。', 'ai',
                polish=provider, groq_key_provider=lambda: 'gsk_k',
                key_provider=lambda: 'sk_k', deepseek_enabled=False,
                opener=forbidden, info=info)
            self.assertEqual(text, '明天四點開會。')
            self.assertEqual(warning, 'AI 潤飾已在設定中關閉，只做規則整理。')
            self.assertEqual(info['polish_engine'], 'rules')

    def test_vocab_keep_words_apply_on_next_utterance_in_transcribe_and_process(self):
        import os
        import tempfile

        def polish_opener(req, timeout=None):
            return FakeHttpResponse({'choices': [{'message': {'content': '游錫堃討論萬里長征與网络'}}]})

        with tempfile.TemporaryDirectory() as tmp:
            vpath = os.path.join(tmp, 'vocabulary.txt')
            res1 = pipeline.transcribe(
                [0.1] * 3200, asr='local', groq_key=None,
                local_decode=lambda a: [FakeSegment('游錫堃與软件')],
                vocab_path=vpath)
            out1, _ = pipeline.process(
                res1.text, 'ai', polish='groq', groq_key_provider=lambda: 'gsk_k',
                vocab=res1.vocab, opener=polish_opener)
            self.assertEqual(res1.text, '遊錫堃與軟體')
            self.assertEqual(out1, '遊錫堃討論萬里長徵與網路')

            with open(vpath, 'w', encoding='utf-8') as f:
                f.write('# 保持原樣\n游錫堃\n萬里長征\n')
            res2 = pipeline.transcribe(
                [0.1] * 3200, asr='local', groq_key=None,
                local_decode=lambda a: [FakeSegment('游錫堃與软件')],
                vocab_path=vpath)
            out2, _ = pipeline.process(
                res2.text, 'ai', polish='groq', groq_key_provider=lambda: 'gsk_k',
                vocab=res2.vocab, opener=polish_opener)
            self.assertEqual(res2.text, '游錫堃與軟體')
            self.assertEqual(out2, '游錫堃討論萬里長征與網路')


class WindowsPolishKeyRejectionTests(unittest.TestCase):
    TEXT = '今天天氣很好我們去公園走走吧'

    def http_error(self, code):
        return urllib.error.HTTPError('https://example.invalid', code, 'err', {}, io.BytesIO(b'{}'))

    def opener(self, error):
        def opener(request, timeout=None):
            raise error
        return opener

    def process(self, polish, error):
        info = {}
        kwargs = dict(polish=polish, deepseek_enabled=True, info=info,
                      opener=self.opener(error), already_normalized=True,
                      key_provider=lambda: 'sk-test', groq_key_provider=lambda: 'gsk_k')
        text, warning = pipeline.process(self.TEXT, 'ai', **kwargs)
        return text, warning, info

    def test_deepseek_401_and_403_are_rejections(self):
        for code in (401, 403):
            with self.subTest(code):
                text, warning, info = self.process('deepseek', self.http_error(code))
                self.assertEqual(info['key_rejected'], ('deepseek',))
                self.assertEqual(text, self.TEXT)

    def test_deepseek_429_500_and_timeout_are_not_rejections(self):
        for error in (self.http_error(429), self.http_error(500), TimeoutError('slow'),
                      urllib.error.URLError('down')):
            with self.subTest(repr(error)):
                text, warning, info = self.process('deepseek', error)
                self.assertEqual(info['key_rejected'], ())
                self.assertIn('未回應', warning)

    def test_groq_polish_through_an_injected_opener_reports_rejection(self):
        text, warning, info = self.process('groq', self.http_error(401))
        self.assertEqual(info['key_rejected'], ('groq',))
        self.assertIn('金鑰失效', warning)

    def test_groq_polish_injected_opener_timeout_is_not_rejection(self):
        text, warning, info = self.process('groq', TimeoutError('slow'))
        self.assertEqual(info['key_rejected'], ())
        self.assertIn('未回應', warning)

    def test_injected_opener_branch_leaves_no_stale_flag_behind(self):
        self.process('groq', self.http_error(401))
        self.assertFalse(key_rejection.take())

    def test_injected_opener_branch_ignores_a_stale_flag(self):
        key_rejection.note()
        text, warning, info = self.process('groq', TimeoutError('slow'))
        self.assertEqual(info['key_rejected'], ())


if __name__ == '__main__':
    unittest.main()
