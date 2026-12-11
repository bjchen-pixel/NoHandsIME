import unittest

import whispertyper_win  # noqa: F401
import languages
from whispertyper_win import pipeline

from tests.test_groq_pipeline import FakeHttpResponse, block_network

EN = languages.parse('en')


class SpokenTranscribeTests(unittest.TestCase):
    def setUp(self):
        block_network(self)

    def groq(self, **kwargs):
        requests = []

        def opener(req, timeout=None):
            requests.append(req)
            return FakeHttpResponse({'text': 'hello', 'segments': [
                {'text': 'ok 万里长城, 干扰', 'avg_logprob': -0.2, 'compression_ratio': 1.1, 'no_speech_prob': 0.02}]})
        result = pipeline.transcribe([0.1] * 3200, asr='groq', groq_key='gsk_fake_key',
                                     local_decode=lambda a: [], opener=opener, **kwargs)
        return result, requests[0]

    def test_english_prompt_uses_english_wording_and_ascii_builtin_words(self):
        _result, req = self.groq(spoken=EN, language='en')
        self.assertIn(b'Vocabulary: ', req.data)
        self.assertIn(b'GitHub', req.data)
        self.assertNotIn('常用詞'.encode('utf-8'), req.data)

    def test_english_text_is_not_converted_to_traditional(self):
        result, _req = self.groq(spoken=EN, language='en')
        self.assertEqual(result.text, 'ok 万里长城, 干扰')

    def test_default_spoken_is_identical_to_no_spoken(self):
        plain, plain_req = self.groq()
        zh, zh_req = self.groq(spoken=languages.parse(None))
        self.assertEqual(plain.text, 'ok 萬里長城， 干擾')
        self.assertEqual(zh.text, plain.text)
        self.assertIn('常用詞：'.encode('utf-8'), zh_req.data)
        self.assertEqual(len(plain_req.data), len(zh_req.data))


class SpokenVocabularyFileTests(unittest.TestCase):
    def setUp(self):
        block_network(self)

    def prompt_sent(self, vocab_text, **kwargs):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = None  # no vocabulary file: the built-in words
            if vocab_text is not None:
                path = os.path.join(tmp, 'vocabulary.txt')
                with open(path, 'w', encoding='utf-8') as handle:
                    handle.write(vocab_text)
            requests = []

            def opener(req, timeout=None):
                requests.append(req)
                return FakeHttpResponse({'text': 'hello', 'segments': [
                    {'text': 'hello', 'avg_logprob': -0.2, 'compression_ratio': 1.1, 'no_speech_prob': 0.02}]})
            pipeline.transcribe([0.1] * 3200, asr='groq', groq_key='gsk_fake_key', local_decode=lambda a: [],
                                opener=opener, vocab_path=path, **kwargs)
        return requests[0].data

    def test_english_with_a_vocabulary_file_gets_the_english_prompt_wording(self):
        body = self.prompt_sent('# 常用詞\nGitHub\nPython\n', spoken=EN, language='en')
        self.assertRegex(body.decode('utf-8', 'replace'), r'Vocabulary: (GitHub, Python|Python, GitHub)\.')
        self.assertNotIn('常用詞'.encode('utf-8'), body)
        self.assertNotIn('、'.encode('utf-8'), body)

    def test_english_prompt_budget_is_counted_with_the_english_wording(self):
        # 30 one-token words: the English wording costs 3 per word + 4, so 25 fit in the budget of 80
        # (the Chinese wording costs 3 per word + 8 and would only fit 24)
        body = self.prompt_sent('# 常用詞\n' + ''.join('wd%02d\n' % i for i in range(30)),
                                spoken=EN, language='en').decode('utf-8', 'replace')
        line = body[body.index('Vocabulary: '):].split('\r\n', 1)[0]
        self.assertEqual(line.count(', ') + 1, 25)

    def test_default_with_a_vocabulary_file_keeps_the_chinese_prompt_wording(self):
        body = self.prompt_sent('# 常用詞\nGitHub\nPython\n')
        self.assertIn('常用詞：'.encode('utf-8'), body)
        self.assertNotIn(b'Vocabulary: ', body)

    def test_english_builtin_prompt_terms_are_all_ascii(self):
        body = self.prompt_sent(None, spoken=EN, language='en')
        text = body.decode('utf-8', 'replace')
        start = text.index('Vocabulary: ')
        prompt_line = text[start:].split('\r\n', 1)[0]
        self.assertTrue(prompt_line.isascii(), prompt_line)
