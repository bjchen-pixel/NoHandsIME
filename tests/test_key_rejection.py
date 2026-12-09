import io
import os
import sys
import unittest
import urllib.error

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import cloud_asr
import cloud_polish
import key_rejection
import pipeline
import providers
import text_processing
from unittest import mock


REAL_GROQ_POLISH = cloud_polish.groq_polish


def http_error(code):
    return urllib.error.HTTPError("https://example.invalid", code, "err", {}, io.BytesIO(b"{}"))


def raising(error):
    def opener(request, timeout=None):
        raise error
    return opener


class AsrRejectionTests(unittest.TestCase):
    def call(self, error):
        key_rejection.clear()
        out = cloud_asr.groq_transcribe(
            "unused.wav", "gsk_k", wav_bytes=b"RIFF", opener=raising(error))
        self.assertIsNone(out)
        return [True] if key_rejection.take() else []

    def test_401_and_403_report_rejection(self):
        for code in (401, 403):
            with self.subTest(code):
                self.assertEqual(self.call(http_error(code)), [True])

    def test_other_failures_do_not_report_rejection(self):
        for error in (http_error(429), http_error(500), http_error(503),
                      urllib.error.URLError("down"), TimeoutError("slow"), OSError("reset")):
            with self.subTest(repr(error)):
                self.assertEqual(self.call(error), [])


class GroqPolishRejectionTests(unittest.TestCase):
    TEXT = "今天天氣很好我們去公園走走吧"

    def call(self, error):
        key_rejection.clear()
        out = cloud_polish.groq_polish(self.TEXT, "gsk_k", opener=raising(error))
        self.assertIsNone(out)
        return [True] if key_rejection.take() else []

    def test_401_and_403_report_rejection(self):
        for code in (401, 403):
            with self.subTest(code):
                self.assertEqual(self.call(http_error(code)), [True])

    def test_other_failures_do_not_report_rejection(self):
        for error in (http_error(429), http_error(500),
                      urllib.error.URLError("down"), TimeoutError("slow")):
            with self.subTest(repr(error)):
                self.assertEqual(self.call(error), [])


class DeepSeekCleanRejectionTests(unittest.TestCase):
    TEXT = "今天天氣很好我們去公園走走吧"

    def call(self, error):
        with mock.patch.object(text_processing, "get_deepseek_key", return_value="sk-test"), \
                mock.patch.object(text_processing, "deepseek_enabled", return_value=True):
            return text_processing.deepseek_clean(self.TEXT, raising(error))

    def test_401_and_403_return_the_key_rejected_warning(self):
        for code in (401, 403):
            with self.subTest(code):
                text, warning = self.call(http_error(code))
                self.assertEqual(text, self.TEXT)
                self.assertEqual(warning, text_processing.DEEPSEEK_REJECTED_WARNING)

    def test_other_failures_keep_the_unreachable_warning(self):
        for error in (http_error(429), http_error(500), urllib.error.URLError("down"),
                      TimeoutError("slow")):
            with self.subTest(repr(error)):
                text, warning = self.call(error)
                self.assertIsNotNone(warning)
                self.assertNotEqual(warning, text_processing.DEEPSEEK_REJECTED_WARNING)


def fake_vocab_normalize(text):
    return text.strip()


class FakeLocal:
    name = "local"
    uses_prompt = False

    def transcribe(self, audio, prompt):
        return {"text": "local text"}


class PipelineTranscribeRejectionTests(unittest.TestCase):
    def run_asr(self, error):
        groq = pipeline.GroqTranscriber("gsk_k", wav_bytes=b"RIFF", opener=raising(error))
        return pipeline.transcribe("unused.wav", transcribers=[groq, FakeLocal()],
                                   prompt="", normalize=fake_vocab_normalize)

    def test_rejected_key_is_reported_with_vendor_id_and_still_falls_back(self):
        result = self.run_asr(http_error(401))
        self.assertEqual(result.key_rejected, ("groq",))
        self.assertTrue(result.fallback)
        self.assertEqual(result.text, "local text")

    def test_unreachable_is_not_reported_as_rejected(self):
        for error in (http_error(500), urllib.error.URLError("down"), TimeoutError("slow")):
            with self.subTest(repr(error)):
                result = self.run_asr(error)
                self.assertEqual(result.key_rejected, ())
                self.assertTrue(result.fallback)

    def test_success_reports_nothing(self):
        result = pipeline.transcribe("a.wav", transcribers=[FakeLocal()], prompt="",
                                     normalize=fake_vocab_normalize)
        self.assertEqual(result.key_rejected, ())

    def test_flag_does_not_stick_to_the_next_utterance(self):
        groq = pipeline.GroqTranscriber("gsk_k", wav_bytes=b"RIFF", opener=raising(http_error(401)))
        first = pipeline.transcribe("a.wav", transcribers=[groq, FakeLocal()], prompt="",
                                    normalize=fake_vocab_normalize)
        self.assertEqual(first.key_rejected, ("groq",))
        groq._options["opener"] = raising(TimeoutError("slow"))
        second = pipeline.transcribe("a.wav", transcribers=[groq, FakeLocal()], prompt="",
                                     normalize=fake_vocab_normalize)
        self.assertEqual(second.key_rejected, ())


class PipelineProcessRejectionTests(unittest.TestCase):
    TEXT = "今天天氣很好我們去公園走走吧"

    def process(self, polishers):
        return pipeline.process(self.TEXT, "ai", polishers=polishers, normalize=fake_vocab_normalize)

    def _groq_with(self, error):
        polisher = pipeline.GroqPolisher(lambda: "gsk_k")

        def patched(text, key, **kwargs):
            return REAL_GROQ_POLISH(text, key, opener=raising(error), **kwargs)
        patch = mock.patch.object(cloud_polish, "groq_polish", patched)
        patch.start()
        self.addCleanup(patch.stop)
        return polisher

    def test_groq_polish_rejection_is_reported_and_falls_back_to_rules(self):
        result = self.process([self._groq_with(http_error(401))])
        self.assertEqual(result.key_rejected, ("groq",))
        self.assertEqual(result.polish_engine, "rules")
        self.assertIn("金鑰失效", result.warning)

    def test_groq_polish_unreachable_is_not_rejection(self):
        for error in (http_error(500), urllib.error.URLError("down"), TimeoutError("slow")):
            with self.subTest(repr(error)):
                result = self.process([self._groq_with(error)])
                self.assertEqual(result.key_rejected, ())
                self.assertIn("未回應", result.warning)

    def test_deepseek_rejection_is_reported(self):
        def clean_fn(text):
            with mock.patch.object(text_processing, "get_deepseek_key", return_value="sk"), \
                    mock.patch.object(text_processing, "deepseek_enabled", return_value=True):
                return text_processing.deepseek_clean(text, raising(http_error(403)))
        result = self.process([pipeline.DeepSeekPolisher(clean_fn)])
        self.assertEqual(result.key_rejected, ("deepseek",))
        self.assertEqual(result.polish_engine, "rules")

    def test_deepseek_unreachable_is_not_rejection(self):
        def clean_fn(text):
            with mock.patch.object(text_processing, "get_deepseek_key", return_value="sk"), \
                    mock.patch.object(text_processing, "deepseek_enabled", return_value=True):
                return text_processing.deepseek_clean(text, raising(TimeoutError("slow")))
        result = self.process([pipeline.DeepSeekPolisher(clean_fn)])
        self.assertEqual(result.key_rejected, ())

    def test_modes_without_a_polisher_report_nothing(self):
        for mode in ("raw", "clean"):
            result = pipeline.process(self.TEXT, mode, polishers=[], normalize=fake_vocab_normalize)
            self.assertEqual(result.key_rejected, ())


class NoticesTests(unittest.TestCase):
    def test_notifies_once_per_vendor_per_run(self):
        notices = key_rejection.KeyRejectionNotices()
        self.assertTrue(notices.should_notify("groq"))
        self.assertFalse(notices.should_notify("groq"))
        self.assertTrue(notices.should_notify("deepseek"))
        self.assertFalse(notices.should_notify("deepseek"))

    def test_reset_re_arms_only_that_vendor(self):
        notices = key_rejection.KeyRejectionNotices()
        notices.should_notify("groq")
        notices.should_notify("deepseek")
        notices.reset("groq")
        self.assertTrue(notices.should_notify("groq"))
        self.assertFalse(notices.should_notify("deepseek"))

    def test_reset_of_unknown_vendor_is_harmless(self):
        notices = key_rejection.KeyRejectionNotices()
        notices.reset("groq")
        self.assertTrue(notices.should_notify("groq"))


class MessageTests(unittest.TestCase):
    def test_asr_message(self):
        self.assertEqual(key_rejection.message("groq", "asr"),
                         "Groq 金鑰失效，已改用本機辨識。請到「服務與金鑰…」更換。")

    def test_polish_message_names_the_vendor(self):
        self.assertEqual(key_rejection.message("groq", "polish"),
                         "Groq 金鑰失效，已改用規則整理。請到「服務與金鑰…」更換。")
        self.assertEqual(key_rejection.message("deepseek", "polish"),
                         "DeepSeek 金鑰失效，已改用規則整理。請到「服務與金鑰…」更換。")

    def test_log_line_has_ids_only(self):
        self.assertEqual(key_rejection.log_line("groq", "asr"), "key rejected: groq (asr)")


class Exploding:
    name = "local"
    uses_prompt = False

    def transcribe(self, audio, prompt):
        raise RuntimeError("decoder crashed")


class RejectionSurvivesCrashTests(unittest.TestCase):
    def test_transcribe_exception_carries_rejected_vendors(self):
        groq = pipeline.GroqTranscriber("gsk_k", wav_bytes=b"RIFF", opener=raising(http_error(401)))
        with self.assertRaises(RuntimeError) as ctx:
            pipeline.transcribe("a.wav", transcribers=[groq, Exploding()], prompt="",
                                normalize=fake_vocab_normalize)
        self.assertEqual(ctx.exception.key_rejected, ("groq",))

    def test_transcribe_exception_without_rejection_carries_empty_tuple(self):
        groq = pipeline.GroqTranscriber("gsk_k", wav_bytes=b"RIFF", opener=raising(TimeoutError("slow")))
        with self.assertRaises(RuntimeError) as ctx:
            pipeline.transcribe("a.wav", transcribers=[groq, Exploding()], prompt="",
                                normalize=fake_vocab_normalize)
        self.assertEqual(ctx.exception.key_rejected, ())

    def test_process_exception_carries_rejected_vendors(self):
        class Rejecting:
            name = "x"
            vendor = "deepseek"
            key_rejected = False
            warning = None

            def polish(self, text, vocab):
                self.key_rejected = True
                return None

        class Crashing:
            name = "y"
            warning = None

            def polish(self, text, vocab):
                raise RuntimeError("boom")
        with self.assertRaises(RuntimeError) as ctx:
            pipeline.process("今天天氣很好我們去公園走走吧", "ai", polishers=[Rejecting(), Crashing()],
                             normalize=fake_vocab_normalize)
        self.assertEqual(ctx.exception.key_rejected, ("deepseek",))


class StaleFlagGuardTests(unittest.TestCase):
    """Each reset guard must hold on its own."""

    def test_transcriber_ignores_a_flag_set_before_the_call(self):
        groq = pipeline.GroqTranscriber("gsk_k", wav_bytes=b"RIFF", opener=raising(TimeoutError("slow")))
        key_rejection.note()  # stale, from some earlier call on this thread
        groq.transcribe("a.wav", "")
        self.assertFalse(groq.key_rejected)

    def test_transcriber_leaves_the_thread_flag_empty_after_the_call(self):
        groq = pipeline.GroqTranscriber("gsk_k", wav_bytes=b"RIFF", opener=raising(http_error(401)))
        groq.transcribe("a.wav", "")
        self.assertTrue(groq.key_rejected)
        self.assertFalse(key_rejection.take())

    def test_take_resets_the_flag(self):
        key_rejection.note()
        self.assertTrue(key_rejection.take())
        self.assertFalse(key_rejection.take())

    def test_polisher_ignores_a_flag_set_before_the_call(self):
        key_rejection.note()
        polisher = pipeline.GroqPolisher(lambda: "gsk_k")
        with mock.patch.object(cloud_polish, "groq_polish", return_value="好"):
            polisher.polish("今天天氣很好我們去公園走走吧", None)
        self.assertFalse(polisher.key_rejected)

    def test_polisher_leaves_the_thread_flag_empty_after_the_call(self):
        polisher = pipeline.GroqPolisher(lambda: "gsk_k")

        def fake(*args, **kwargs):
            key_rejection.note()
            return None
        with mock.patch.object(cloud_polish, "groq_polish", fake):
            polisher.polish("今天天氣很好我們去公園走走吧", None)
        self.assertTrue(polisher.key_rejected)
        self.assertFalse(key_rejection.take())

    def test_polisher_forgets_a_previous_rejection_when_there_is_no_key(self):
        keys = iter(["gsk_k", None])
        polisher = pipeline.GroqPolisher(lambda: next(keys))

        def fake(*args, **kwargs):
            key_rejection.note()
            return None
        with mock.patch.object(cloud_polish, "groq_polish", fake):
            polisher.polish("今天天氣很好我們去公園走走吧", None)
            self.assertTrue(polisher.key_rejected)
            polisher.polish("今天天氣很好我們去公園走走吧", None)
        self.assertFalse(polisher.key_rejected)


class DisplayNameFromTableTests(unittest.TestCase):
    def test_any_table_vendor_is_named_by_its_label(self):
        from test_polisher_factory import FAKE
        with mock.patch.object(providers, "PROVIDERS", providers.PROVIDERS + [FAKE]):
            self.assertEqual(key_rejection.message("fake", "polish"),
                             "Fake 金鑰失效，已改用規則整理。請到「服務與金鑰…」更換。")

    def test_groq_and_deepseek_names_are_unchanged(self):
        self.assertEqual(key_rejection.message("groq", "asr"),
                         "Groq 金鑰失效，已改用本機辨識。請到「服務與金鑰…」更換。")
        self.assertEqual(key_rejection.message("deepseek", "polish"),
                         "DeepSeek 金鑰失效，已改用規則整理。請到「服務與金鑰…」更換。")

    def test_vendor_missing_from_the_table_is_named_by_its_id(self):
        self.assertEqual(key_rejection.message("ghost", "polish"),
                         "ghost 金鑰失效，已改用規則整理。請到「服務與金鑰…」更換。")


if __name__ == "__main__":
    unittest.main()
