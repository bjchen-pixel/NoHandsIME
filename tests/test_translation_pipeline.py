import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import cloud_polish
import pipeline
import translation

from test_openai_chat import Recorder
from test_polisher_factory import FAKE

ORIGINAL = "我們明天下午四點在會議室開會，請大家準時到。"
POLISHED = "我們明天下午四點在會議室開會，請大家準時到。"
ENGLISH = "We meet in the conference room tomorrow at 4 p.m.; please be on time."


def sent_prompt(recorder):
    return json.loads(recorder.request.data.decode())["messages"][0]["content"]


class OpenAIChatPolisherTranslateTests(unittest.TestCase):
    def test_translates_with_the_translation_prompt(self):
        rec = Recorder(ENGLISH)
        p = pipeline.OpenAIChatPolisher(FAKE, lambda: "k", opener=rec)
        self.assertEqual(p.polish(ORIGINAL, None, translate="en"), ENGLISH)
        self.assertEqual(sent_prompt(rec), translation.build_prompt("en", None))

    def test_without_translate_it_still_polishes(self):
        rec = Recorder("今天開會。")
        p = pipeline.OpenAIChatPolisher(FAKE, lambda: "k", opener=rec)
        self.assertEqual(p.polish("今天開會", None), "今天開會。")
        self.assertEqual(sent_prompt(rec), cloud_polish.build_system_prompt(None))

    def test_untranslated_reply_fails_with_a_warning(self):
        p = pipeline.OpenAIChatPolisher(FAKE, lambda: "k", opener=Recorder(ORIGINAL))
        self.assertIsNone(p.polish(ORIGINAL, None, translate="en"))
        self.assertTrue(p.warning)


class GroqPolisherTranslateTests(unittest.TestCase):
    def through_recorder(self, rec):
        real = cloud_polish.groq_polish
        return mock.patch.object(cloud_polish, "groq_polish",
                                 lambda *a, **kw: real(*a, opener=rec, **kw))

    def test_translates_with_the_translation_prompt(self):
        rec = Recorder(ENGLISH)
        with self.through_recorder(rec):
            self.assertEqual(pipeline.GroqPolisher(lambda: "gsk_k").polish(ORIGINAL, None, translate="en"),
                             ENGLISH)
        self.assertEqual(sent_prompt(rec), translation.build_prompt("en", None))

    def test_without_translate_it_still_polishes(self):
        rec = Recorder("今天開會。")
        with self.through_recorder(rec):
            self.assertEqual(pipeline.GroqPolisher(lambda: "gsk_k").polish("今天開會", None), "今天開會。")
        self.assertEqual(sent_prompt(rec), cloud_polish.build_system_prompt(None))


class TranslatingFake:
    name = "fake:model"

    def __init__(self, result):
        self.result, self.warning, self.calls = result, None, []

    def polish(self, text, vocab, translate=None):
        self.calls.append((text, translate))
        if self.result is None:
            self.warning = "Fake 潤飾未回應，已改用規則整理。"
        return self.result


def mark_normalized(text):
    return "NORMALIZED:" + text


def run(polisher, mode="polish", **kwargs):
    return pipeline.process(ORIGINAL, mode, polishers=[polisher], normalize=mark_normalized,
                            clean=lambda t: "CLEAN:" + t, **kwargs)


class ProcessTranslateTests(unittest.TestCase):
    def test_translated_text_is_returned_with_the_polisher_name(self):
        fake = TranslatingFake(ENGLISH)
        result = run(fake, translate="en")
        self.assertEqual(fake.calls, [(ORIGINAL, "en")])
        self.assertEqual((result.text, result.warning, result.polish_engine), (ENGLISH, None, "fake:model"))

    def test_translation_is_not_run_through_normalize(self):
        self.assertEqual(run(TranslatingFake(ENGLISH), translate="en").text, ENGLISH)
        ja = "明日の午後四時に会議室で会議をします。時間通りに来てください。"
        self.assertEqual(run(TranslatingFake(ja), translate="ja").text, ja)

    def test_translation_uses_its_own_safety_check(self):
        long_english = ENGLISH + " Thank you very much for your time and attention today."
        self.assertEqual(run(TranslatingFake(long_english), translate="en").text, long_english)

    def test_check_failure_falls_back_to_rule_cleaned_chinese_with_failed_warning(self):
        result = run(TranslatingFake(ORIGINAL), translate="en")
        self.assertEqual((result.text, result.warning, result.polish_engine),
                         ("CLEAN:" + ORIGINAL, translation.FAILED_WARNING, "rules"))

    def test_polisher_failure_falls_back_with_failed_warning(self):
        result = run(TranslatingFake(None), translate="en")
        self.assertEqual((result.text, result.warning, result.polish_engine),
                         ("CLEAN:" + ORIGINAL, translation.FAILED_WARNING, "rules"))

    def test_without_translate_polishers_are_called_as_before(self):
        fake = TranslatingFake(POLISHED)
        result = run(fake)
        self.assertEqual(fake.calls, [(ORIGINAL, None)])
        self.assertEqual(result.text, "NORMALIZED:" + POLISHED)

    def test_unknown_translate_value_means_no_translation(self):
        fake = TranslatingFake(POLISHED)
        self.assertEqual(run(fake, translate="fr").text, "NORMALIZED:" + POLISHED)

    def test_raw_clean_and_disabled_modes_do_not_translate(self):
        fake = TranslatingFake(ENGLISH)
        self.assertEqual(run(fake, "raw", translate="en"), pipeline.Result(ORIGINAL, None, "none"))
        self.assertEqual(run(fake, "clean", translate="en").text, "CLEAN:" + ORIGINAL)
        self.assertEqual(fake.calls, [])

    def test_ai_polish_switched_off_sends_chinese_and_announces_the_failed_translation(self):
        fake = TranslatingFake(ENGLISH)
        result = run(fake, translate="en", disabled_warning="AI 潤飾已關閉")
        self.assertEqual((result.text, result.warning, result.polish_engine),
                         ("CLEAN:" + ORIGINAL, translation.FAILED_WARNING, "rules"))
        self.assertEqual(fake.calls, [])

    def test_ai_polish_switched_off_without_translate_keeps_its_own_warning(self):
        result = run(TranslatingFake(ENGLISH), disabled_warning="AI 潤飾已關閉")
        self.assertEqual((result.text, result.warning), ("CLEAN:" + ORIGINAL, "AI 潤飾已關閉"))


def unused_builder(label):
    def build():
        raise AssertionError(label + " builder must not be used")
    return build


class BuildPolishersTranslateTests(unittest.TestCase):
    def test_deepseek_translation_uses_the_table_entry_and_its_key(self):
        keys = []
        rec = Recorder(ENGLISH)
        polishers = pipeline.build_polishers(
            "deepseek", builders={"groq": unused_builder("groq"), "deepseek": unused_builder("deepseek")},
            key_for=lambda vendor: keys.append(vendor) or "ds-key", opener=rec, translate="en")
        self.assertEqual(len(polishers), 1)
        self.assertIsInstance(polishers[0], pipeline.OpenAIChatPolisher)
        self.assertEqual(polishers[0].vendor, "deepseek")
        self.assertEqual(polishers[0].polish(ORIGINAL, None, translate="en"), ENGLISH)
        self.assertEqual(keys, ["deepseek"])
        self.assertEqual(rec.request.get_header("Authorization"), "Bearer ds-key")

    def test_deepseek_without_translate_still_uses_the_builder(self):
        sentinel = object()
        polishers = pipeline.build_polishers(
            "deepseek", builders={"groq": unused_builder("groq"), "deepseek": lambda: sentinel},
            key_for=lambda vendor: None)
        self.assertEqual(polishers, [sentinel])

    def test_groq_translation_still_uses_the_platform_builder(self):
        sentinel = object()
        polishers = pipeline.build_polishers(
            "groq", builders={"groq": lambda: sentinel, "deepseek": unused_builder("deepseek")},
            key_for=lambda vendor: None, translate="en")
        self.assertEqual(polishers, [sentinel])

    def test_unknown_translate_value_changes_nothing(self):
        sentinel = object()
        polishers = pipeline.build_polishers(
            "deepseek", builders={"groq": unused_builder("groq"), "deepseek": lambda: sentinel},
            key_for=lambda vendor: None, translate="fr")
        self.assertEqual(polishers, [sentinel])


class LegacyDeepSeekPolisherTranslateTests(unittest.TestCase):
    def test_it_cannot_translate_and_says_so_without_calling_its_clean_function(self):
        calls = []
        p = pipeline.DeepSeekPolisher(lambda text: calls.append(text) or (text, None))
        self.assertIsNone(p.polish(ORIGINAL, None, translate="en"))
        self.assertTrue(p.warning)
        self.assertEqual(calls, [])


class ProcessShortInputTests(unittest.TestCase):
    def short(self, text, polisher, **kwargs):
        return pipeline.process(text, "polish", polishers=[polisher], normalize=mark_normalized,
                                clean=lambda t: "CLEAN:" + t, **kwargs)

    def test_short_input_is_still_translated(self):
        fake = TranslatingFake("OK")
        result = self.short("好的", fake, translate="en")
        self.assertEqual(fake.calls, [("好的", "en")])
        self.assertEqual(result.text, "OK")

    def test_short_input_without_translate_keeps_the_old_shortcut(self):
        fake = TranslatingFake("X")
        self.assertEqual(self.short("好的", fake), pipeline.Result("好的", None, "none"))
        self.assertEqual(fake.calls, [])

    def test_unparseable_translate_with_short_input_keeps_the_old_shortcut(self):
        fake = TranslatingFake("X")
        self.assertEqual(self.short("好的", fake, translate="fr"), pipeline.Result("好的", None, "none"))
        self.assertEqual(fake.calls, [])

    def test_blank_input_is_not_translated(self):
        fake = TranslatingFake("X")
        self.assertEqual(self.short("  ", fake, translate="en"), pipeline.Result("  ", None, "none"))
        self.assertEqual(fake.calls, [])


class KeySecrecyTests(unittest.TestCase):
    SECRET = "sk-SECRET-translate-key"

    def test_key_never_reaches_logs_warnings_or_results_on_failures(self):
        import io
        import urllib.error
        lines = []
        def failing(code):
            def opener(request, timeout=None):
                raise urllib.error.HTTPError(request.full_url, code, "x", {}, io.BytesIO())
            return opener
        def unreachable(request, timeout=None):
            raise OSError("connection refused")
        for opener in (failing(401), failing(500), unreachable, Recorder(ORIGINAL), Recorder("")):
            p = pipeline.OpenAIChatPolisher(FAKE, lambda: self.SECRET, opener=opener, log=lines.append)
            result = pipeline.process(ORIGINAL, "polish", polishers=[p], normalize=lambda t: t,
                                      translate="en")
            self.assertEqual(result.warning, translation.FAILED_WARNING)
            self.assertNotIn(self.SECRET, repr(result) + p.warning + " ".join(lines))
        self.assertTrue(lines)

    def test_key_is_only_in_the_authorization_header(self):
        rec = Recorder(ENGLISH)
        pipeline.OpenAIChatPolisher(FAKE, lambda: self.SECRET, opener=rec).polish(ORIGINAL, None, translate="en")
        self.assertNotIn(self.SECRET, rec.request.data.decode())
        self.assertNotIn(self.SECRET, rec.request.full_url)


if __name__ == "__main__":
    unittest.main()
