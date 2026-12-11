import json
import unittest

import whispertyper_win  # noqa: F401
import languages
from whispertyper_win import pipeline

from tests.test_groq_pipeline import FakeHttpResponse, block_network

EN = languages.parse('en')
ZH = languages.parse(None)


class SpokenProcessTests(unittest.TestCase):
    def setUp(self):
        block_network(self)

    def process(self, text, mode, *, spoken=None, reply=None, key='gsk_test_key', **extra):
        requests = []

        def opener(req, timeout=None):
            requests.append(json.loads(req.data.decode('utf-8')))
            return FakeHttpResponse({'choices': [{'message': {'content': reply}}]})
        info = {}
        result = pipeline.process(
            text, mode, polish='groq', groq_key_provider=lambda: key, key_provider=lambda: None,
            deepseek_enabled=True, opener=opener, info=info, already_normalized=True,
            vocab=pipeline.shared_pipeline.vocab_or_builtin(None, spoken),
            **({'spoken': spoken} if spoken else {}), **extra)
        return result, info, requests

    def test_clean_mode_uses_the_english_filler_cleaner(self):
        (text, warning), _info, _req = self.process('um I think uh it works', 'clean', spoken=EN)
        self.assertEqual(text, 'I think it works')

    def test_clean_mode_default_still_uses_the_chinese_cleaner(self):
        (text, _w), _info, _req = self.process('um I think uh it works', 'clean')
        self.assertEqual(text, 'um I think uh it works')
        (text, _w), _info, _req = self.process('um I think uh it works', 'clean', spoken=ZH)
        self.assertEqual(text, 'um I think uh it works')

    def test_ai_mode_sends_the_english_instruction_and_keeps_the_english_result(self):
        (text, warning), info, reqs = self.process('um so we meet at three', 'ai', spoken=EN,
                                                  reply="We'll meet at three, okay?")
        self.assertEqual(text, "We'll meet at three, okay?")
        self.assertIsNone(warning)
        self.assertIn('speech-recognition', reqs[0]['messages'][0]['content'])
        self.assertNotIn('台灣繁體', reqs[0]['messages'][0]['content'])

    def test_ai_mode_default_sends_the_chinese_instruction(self):
        _res, _info, reqs = self.process('我們三點開會好不好', 'ai', reply='我們三點開會，好不好？')
        self.assertIn('台灣繁體中文', reqs[0]['messages'][0]['content'])
        _res, _info, reqs = self.process('我們三點開會好不好', 'ai', spoken=ZH, reply='我們三點開會，好不好？')
        self.assertIn('台灣繁體中文', reqs[0]['messages'][0]['content'])

    def test_ai_failure_falls_back_to_the_english_rule_cleaner(self):
        (text, warning), info, _req = self.process('um so we meet at three', 'ai', spoken=EN, key=None)
        self.assertEqual(text, 'so we meet at three')
        self.assertEqual(info['polish_engine'], 'rules')
        self.assertTrue(warning)

    def test_ai_result_that_turns_chinese_is_rejected_for_english_input(self):
        (text, warning), info, _req = self.process('um so we meet at three', 'ai', spoken=EN,
                                                  reply='我們三點見面')
        self.assertEqual(text, 'so we meet at three')
        self.assertEqual(info['polish_engine'], 'rules')


class SpokenDeepseekTableTests(unittest.TestCase):
    def setUp(self):
        block_network(self)

    def run_deepseek(self, spoken):
        requests = []

        def opener(req, timeout=None):
            requests.append((req.full_url, req.get_header('Authorization'), json.loads(req.data.decode('utf-8'))))
            return FakeHttpResponse({'choices': [{'message': {'content': "We'll meet at three."}}]})
        info = {}
        result = pipeline.process(
            'um so we meet at three', 'ai', polish='deepseek', key_provider=lambda: None,
            key_for=lambda vendor: 'sk-ds-test' if vendor == 'deepseek' else None,
            deepseek_enabled=True, opener=opener, info=info, already_normalized=True,
            vocab=pipeline.shared_pipeline.vocab_or_builtin(None, spoken), spoken=spoken)
        return result, info, requests

    def test_english_deepseek_uses_the_table_polisher_with_the_english_prompt(self):
        (text, warning), info, reqs = self.run_deepseek(EN)
        self.assertEqual((text, warning), ("We'll meet at three.", None))
        self.assertEqual(len(reqs), 1)
        self.assertEqual(reqs[0][1], 'Bearer sk-ds-test')
        self.assertIn('speech-recognition', reqs[0][2]['messages'][0]['content'])
        self.assertNotIn('rules', info['polish_engine'])
