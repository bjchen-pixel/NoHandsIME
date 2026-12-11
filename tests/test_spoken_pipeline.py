"""The spoken-language entry is threaded through the pipeline polishers the way `translate` is."""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import cloud_polish
import languages
import pipeline
import text_processing

from test_openai_chat import Recorder
from test_polisher_factory import FAKE

EN = languages.parse("en")
SAID = "um I have a meeting at three no wait four"
POLISHED = "I have a meeting at four."


def sent_prompt(recorder):
    return json.loads(recorder.request.data.decode())["messages"][0]["content"]


def unused_builder(label):
    def build():
        raise AssertionError(label + " builder must not be used")
    return build


class PolisherSpokenTests(unittest.TestCase):
    def test_openai_chat_polisher_sends_the_english_prompt(self):
        rec = Recorder(POLISHED)
        p = pipeline.OpenAIChatPolisher(FAKE, lambda: "k", opener=rec)
        self.assertEqual(p.polish(SAID, None, spoken=EN), POLISHED)
        self.assertEqual(sent_prompt(rec), cloud_polish.build_system_prompt(None, EN))

    def test_openai_chat_polisher_rejects_a_reply_in_chinese(self):
        p = pipeline.OpenAIChatPolisher(FAKE, lambda: "k", opener=Recorder("我四點開會。"))
        self.assertIsNone(p.polish(SAID, None, spoken=EN))
        self.assertTrue(p.warning)

    def test_groq_polisher_sends_the_english_prompt(self):
        rec = Recorder(POLISHED)
        real = cloud_polish.groq_polish
        with mock.patch.object(cloud_polish, "groq_polish", lambda *a, **kw: real(*a, opener=rec, **kw)):
            self.assertEqual(pipeline.GroqPolisher(lambda: "gsk_k").polish(SAID, None, spoken=EN), POLISHED)
        self.assertEqual(sent_prompt(rec), cloud_polish.build_system_prompt(None, EN))

    def test_groq_polisher_without_spoken_passes_no_spoken_argument(self):
        seen = {}
        with mock.patch.object(cloud_polish, "groq_polish", lambda text, key, **kw: seen.update(kw) or "好"):
            pipeline.GroqPolisher(lambda: "gsk_k").polish("好", None)
        self.assertNotIn("spoken", seen)

    def test_legacy_deepseek_polisher_is_chinese_only_and_says_so(self):
        calls = []
        p = pipeline.DeepSeekPolisher(lambda text: calls.append(text) or (text, None))
        self.assertIsNone(p.polish(SAID, None, spoken=EN))
        self.assertEqual(calls, [])
        self.assertTrue(p.warning)
        self.assertFalse(p.key_rejected)


class BuildPolishersSpokenTests(unittest.TestCase):
    def test_deepseek_in_english_uses_the_table_entry_with_the_english_prompt(self):
        rec = Recorder(POLISHED)
        polishers = pipeline.build_polishers(
            "deepseek", builders={"groq": unused_builder("groq"), "deepseek": unused_builder("deepseek")},
            key_for=lambda vendor: "ds-key", opener=rec, spoken=EN)
        self.assertIsInstance(polishers[0], pipeline.OpenAIChatPolisher)
        self.assertEqual(polishers[0].polish(SAID, None, spoken=EN), POLISHED)
        self.assertEqual(sent_prompt(rec), cloud_polish.build_system_prompt(None, EN))

    def test_deepseek_in_traditional_chinese_keeps_the_legacy_builder(self):
        sentinel = object()
        for spoken in (None, languages.parse("zh-TW")):
            polishers = pipeline.build_polishers(
                "deepseek", builders={"groq": unused_builder("groq"), "deepseek": lambda: sentinel},
                key_for=lambda vendor: None, spoken=spoken)
            self.assertEqual(polishers, [sentinel])


class RecordingPolisher:
    name = "rec"
    warning = None

    def __init__(self, reply):
        self.reply = reply
        self.kwargs = None

    def polish(self, text, vocab, **kwargs):
        self.kwargs = kwargs
        return self.reply


class ProcessSpokenTests(unittest.TestCase):
    def run_process(self, polisher, spoken):
        return pipeline.process(SAID, "ai", polishers=[polisher], normalize=lambda t: t.strip(),
                                clean=lambda t: "CLEANED", spoken=spoken)

    def test_the_polisher_is_given_the_spoken_entry(self):
        polisher = RecordingPolisher(POLISHED)
        result = self.run_process(polisher, EN)
        self.assertEqual(polisher.kwargs, {"spoken": EN})
        self.assertEqual((result.text, result.polish_engine), (POLISHED, "rec"))

    def test_a_chinese_reply_to_english_input_falls_back_to_the_rule_cleanup(self):
        result = self.run_process(RecordingPolisher("我四點開會。"), EN)
        self.assertEqual((result.text, result.polish_engine), ("CLEANED", "rules"))
        self.assertEqual(result.warning, text_processing.deepseek_problem(SAID, "我四點開會。", EN))

    def test_without_spoken_the_polisher_call_has_no_extra_argument(self):
        polisher = RecordingPolisher("好")
        self.run_process(polisher, None)
        self.assertEqual(polisher.kwargs, {})
        self.run_process(polisher, languages.parse("zh-TW"))
        self.assertEqual(polisher.kwargs, {})


if __name__ == "__main__":
    unittest.main()
