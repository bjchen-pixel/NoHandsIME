import os
import socket
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import cloud_asr
import cloud_polish
import languages
import pipeline
import text_processing
import vocabulary
from unittest import mock


def upper(text):
    return text.strip().upper()


class FakePolisher:
    def __init__(self, name, result=None, warning=None):
        self.name = name
        self.result = result
        self.warning = None
        self._failure_warning = warning
        self.calls = []

    def polish(self, text, vocab):
        self.calls.append((text, vocab))
        if self.result is None:
            self.warning = self._failure_warning
            return None
        self.warning = None
        return self.result


def block_network(testcase):
    """Fail any socket connection. Patching urlopen is not enough: the Groq
    functions bind opener=urllib.request.urlopen as a default at definition time."""
    def no_network(*args, **kwargs):
        raise AssertionError("network access attempted")
    for target in ("socket.socket.connect", "socket.create_connection"):
        patcher = mock.patch(target, no_network)
        patcher.start()
        testcase.addCleanup(patcher.stop)


class NetworkGuardTest(unittest.TestCase):
    def test_block_network_stops_real_connections(self):
        block_network(self)
        with self.assertRaises(AssertionError):
            socket.create_connection(("127.0.0.1", 9))
        with self.assertRaises(AssertionError):
            socket.socket().connect(("127.0.0.1", 9))


class RawModeTest(unittest.TestCase):
    def test_raw_returns_text_as_is_and_calls_no_polisher(self):
        p = FakePolisher("p", "X")
        r = pipeline.process("hello", "raw", polishers=[p], normalize=upper)
        self.assertEqual((r.text, r.warning, r.polish_engine), ("hello", None, "none"))
        self.assertEqual(p.calls, [])


class CleanModeTest(unittest.TestCase):
    def test_clean_removes_fillers_without_polisher(self):
        p = FakePolisher("p", "X")
        r = pipeline.process("a b", "clean", polishers=[p], normalize=upper,
                             clean=lambda t: t.replace("a", "z"))
        self.assertEqual((r.text, r.warning, r.polish_engine), ("z b", None, "none"))
        self.assertEqual(p.calls, [])


def fragile(text):
    """A converter that damages already-converted text on a second pass (like OpenCC phrases)."""
    return text.replace("干擾", "幹擾").replace("干扰", "干擾")


class InputIsAlreadyNormalizedTest(unittest.TestCase):
    """transcribe() has normalized the text once; process() must not convert it again."""

    def test_raw_mode_leaves_input_untouched(self):
        self.assertEqual(pipeline.process("干擾", "raw", polishers=[], normalize=fragile).text, "干擾")

    def test_clean_mode_does_not_normalize_input_or_output(self):
        r = pipeline.process("干擾嗯", "clean", polishers=[], normalize=fragile,
                             clean=lambda t: t.replace("嗯", ""))
        self.assertEqual(r.text, "干擾")

    def test_short_text_is_not_normalized(self):
        self.assertEqual(pipeline.process("干擾", "ai", polishers=[], normalize=fragile).text, "干擾")

    def test_rules_fallback_is_not_normalized(self):
        a = FakePolisher("a", None, "failed")
        r = pipeline.process("干擾干擾", "ai", polishers=[a], normalize=fragile, clean=lambda t: t)
        self.assertEqual((r.text, r.polish_engine), ("干擾干擾", "rules"))

    def test_disabled_ai_rules_are_not_normalized(self):
        r = pipeline.process("干擾干擾", "ai", polishers=[], normalize=fragile,
                             clean=lambda t: t, disabled_warning="off")
        self.assertEqual(r.text, "干擾干擾")

    def test_polisher_receives_the_input_as_is(self):
        a = FakePolisher("a", "ok")
        pipeline.process("干擾干擾", "ai", polishers=[a], normalize=fragile)
        self.assertEqual(a.calls[0][0], "干擾干擾")

    def test_only_polisher_output_is_normalized_once(self):
        a = FakePolisher("a", "干扰干扰")
        r = pipeline.process("干擾干擾", "ai", polishers=[a], normalize=fragile)
        self.assertEqual(r.text, "干擾干擾")


class AiModeTest(unittest.TestCase):
    def test_short_text_skips_polishers(self):
        p = FakePolisher("p", "X")
        r = pipeline.process("a", "ai", polishers=[p], normalize=upper,
                             clean=lambda t: t + "!")
        self.assertEqual((r.text, r.warning, r.polish_engine), ("a", None, "none"))
        self.assertEqual(p.calls, [])

    def test_short_filler_is_kept_not_cleaned_and_not_polished(self):
        p = FakePolisher("p", "X")
        for text in ("嗯，", "嗯"):
            r = pipeline.process(text, "ai", polishers=[p], normalize=upper)
            self.assertEqual((r.text, r.warning, r.polish_engine), (text, None, "none"))
        self.assertEqual(p.calls, [])

    def test_first_successful_polisher_wins(self):
        a = FakePolisher("a", "polished")
        b = FakePolisher("b", "other")
        r = pipeline.process("hello", "ai", polishers=[a, b], normalize=upper)
        self.assertEqual((r.text, r.warning, r.polish_engine), ("POLISHED", None, "a"))
        self.assertEqual(b.calls, [])

    def test_falls_back_to_next_polisher_when_first_fails(self):
        a = FakePolisher("a", None, "a failed")
        b = FakePolisher("b", "second")
        r = pipeline.process("hello", "ai", polishers=[a, b], normalize=upper)
        self.assertEqual((r.text, r.warning, r.polish_engine), ("SECOND", None, "b"))

    def test_all_fail_uses_rules_and_last_failure_warning(self):
        a = FakePolisher("a", None, "a failed")
        b = FakePolisher("b", None, "b failed")
        r = pipeline.process("hello", "ai", polishers=[a, b], normalize=upper,
                             clean=lambda t: t + "!")
        self.assertEqual((r.text, r.warning, r.polish_engine), ("hello!", "b failed", "rules"))

    def test_polisher_receives_text_and_vocab(self):
        a = FakePolisher("a", "ok")
        pipeline.process("hello", "ai", polishers=[a], normalize=upper, vocab="V")
        self.assertEqual(a.calls, [("hello", "V")])

    def test_disabled_ai_uses_rules_with_warning_and_calls_no_polisher(self):
        a = FakePolisher("a", "ok")
        r = pipeline.process("hello", "ai", polishers=[a], normalize=upper,
                             clean=lambda t: t + "!", disabled_warning="off")
        self.assertEqual((r.text, r.warning, r.polish_engine), ("hello!", "off", "rules"))
        self.assertEqual(a.calls, [])

    def test_two_char_text_skips_polisher_but_three_char_text_calls_it(self):
        p = FakePolisher("p", "ok")
        pipeline.process(" ab ", "ai", polishers=[p], normalize=upper)
        self.assertEqual(p.calls, [])
        pipeline.process(" abc ", "ai", polishers=[p], normalize=upper)
        self.assertEqual(len(p.calls), 1)

    def test_short_text_wins_over_disabled_ai(self):
        p = FakePolisher("p", "ok")
        r = pipeline.process("a", "ai", polishers=[p], normalize=upper,
                             clean=lambda t: t + "!", disabled_warning="off")
        self.assertEqual((r.text, r.warning, r.polish_engine), ("a", None, "none"))

    def test_answer_like_output_is_rejected_by_safety_check(self):
        a = FakePolisher("a", "x" * 100)
        r = pipeline.process("hello", "ai", polishers=[a], normalize=upper,
                             clean=lambda t: t + "!")
        self.assertEqual((r.text, r.polish_engine), ("hello!", "rules"))
        self.assertEqual(r.warning, text_processing.deepseek_problem("hello", "x" * 100))
        self.assertIn("異常偏長", r.warning)

    def test_blocked_first_polisher_falls_through_to_second(self):
        a = FakePolisher("a", "x" * 100)
        b = FakePolisher("b", "fine")
        r = pipeline.process("hello", "ai", polishers=[a, b], normalize=upper)
        self.assertEqual((r.text, r.warning, r.polish_engine), ("FINE", None, "b"))


class GroqPolisherTest(unittest.TestCase):
    def setUp(self):
        block_network(self)

    def test_same_object_recovers_after_missing_key(self):
        keys = iter([None, "k"])
        with mock.patch.object(cloud_polish, "groq_polish", return_value="done"):
            g = pipeline.GroqPolisher(lambda: next(keys))
            self.assertIsNone(g.polish("hello", None))
            self.assertIsNotNone(g.warning)
            self.assertEqual(g.polish("hello", None), "done")
        self.assertIsNone(g.warning)

    def test_key_is_read_at_call_time(self):
        box = {"key": None}
        with mock.patch.object(cloud_polish, "groq_polish", return_value="done"):
            g = pipeline.GroqPolisher(lambda: box["key"])
            box["key"] = "k"
            self.assertEqual(g.polish("hello", None), "done")
            box["key"] = None
            self.assertIsNone(g.polish("hello", None))

    def test_no_key_fails_with_warning_and_never_calls_api(self):
        with mock.patch.object(cloud_polish, "groq_polish") as api:
            g = pipeline.GroqPolisher(lambda: None)
            self.assertIsNone(g.polish("hello", None))
        self.assertEqual(g.warning, "找不到 Groq 金鑰，已改用規則整理。")
        api.assert_not_called()

    def test_api_none_fails_with_no_response_warning(self):
        with mock.patch.object(cloud_polish, "groq_polish", return_value=None):
            g = pipeline.GroqPolisher(lambda: "k")
            self.assertIsNone(g.polish("hello", None))
        self.assertEqual(g.warning, "Groq 潤飾未回應，已改用規則整理。")

    def test_success_passes_text_key_vocab_and_log_and_clears_warning(self):
        log = lambda m: None
        with mock.patch.object(cloud_polish, "groq_polish", return_value="done") as api:
            g = pipeline.GroqPolisher(lambda: "k", log=log)
            self.assertEqual(g.polish("hello", "V"), "done")
        api.assert_called_once_with("hello", "k", vocab="V", log=log)
        self.assertIsNone(g.warning)

    def test_name_includes_model(self):
        self.assertEqual(pipeline.GroqPolisher(lambda: "k").name,
                         "groq:" + cloud_polish.POLISH_MODEL)


class DeepSeekPolisherTest(unittest.TestCase):
    def test_success(self):
        d = pipeline.DeepSeekPolisher(lambda t: (t + "!", None))
        self.assertEqual(d.name, "deepseek")
        self.assertEqual(d.polish("hi", None), "hi!")
        self.assertIsNone(d.warning)

    def test_warning_means_failure_and_keeps_warning(self):
        d = pipeline.DeepSeekPolisher(lambda t: (t, "bad"))
        self.assertIsNone(d.polish("hi", None))
        self.assertEqual(d.warning, "bad")


class VocabOrBuiltinTest(unittest.TestCase):
    def test_missing_vocabulary_falls_back_to_builtin_words_only(self):
        v = pipeline.vocab_or_builtin(None)
        self.assertEqual(v.words, list(cloud_asr.DEFAULT_VOCABULARY))
        self.assertEqual((v.groups, v.corrections, v.problems), ([], [], []))

    def test_loaded_vocabulary_is_returned_unchanged(self):
        loaded = vocabulary.Vocabulary(["Groq"], [], [("a", "b")], [])
        self.assertIs(pipeline.vocab_or_builtin(loaded), loaded)


class VocabOrBuiltinSpokenTest(unittest.TestCase):
    def test_english_builtin_words_are_the_ascii_ones_only(self):
        v = pipeline.vocab_or_builtin(None, languages.parse("en"))
        self.assertEqual(v.words, [w for w in cloud_asr.DEFAULT_VOCABULARY if w.isascii()])
        for chinese in ("視窗", "潤飾", "程式"):
            self.assertNotIn(chinese, v.words)
        self.assertIn("Claude Code", v.words)

    def test_traditional_chinese_builtin_words_are_all_of_them(self):
        v = pipeline.vocab_or_builtin(None, languages.parse("zh-TW"))
        self.assertEqual(v.words, list(cloud_asr.DEFAULT_VOCABULARY))

    def test_a_loaded_vocabulary_is_kept_whatever_the_language(self):
        loaded = vocabulary.Vocabulary(["視窗"], [], [], [])
        self.assertIs(pipeline.vocab_or_builtin(loaded, languages.parse("en")), loaded)


class FakeTranscriber:
    def __init__(self, name, result=None, uses_prompt=True):
        self.name = name
        self.result = result
        self.uses_prompt = uses_prompt
        self.calls = []

    def transcribe(self, audio, prompt):
        self.calls.append((audio, prompt))
        return self.result


def run_transcribe(transcribers, prompt="", normalize=upper, **kw):
    return pipeline.transcribe("clip", transcribers=transcribers, prompt=prompt,
                               normalize=normalize, **kw)


class DroppedSegmentLogTest(unittest.TestCase):
    def test_logs_scores_once_when_a_segment_is_dropped(self):
        t = FakeTranscriber("a", {"segments": [
            {"text": "keep", "avg_logprob": -0.2, "no_speech_prob": 0.01, "compression_ratio": 1.1},
            {"text": "lost words", "avg_logprob": -1.14, "no_speech_prob": 0.05, "compression_ratio": 1.5}]})
        lines = []
        run_transcribe([t], log=lines.append)
        self.assertEqual(lines, ["asr segment scores | "
                                 "[lp=-0.20 ns=0.01 cr=1.10 len=4] "
                                 "[lp=-1.14 ns=0.05 cr=1.50 len=10]"])

    def test_no_log_when_nothing_is_dropped(self):
        t = FakeTranscriber("a", {"segments": [{"text": "ok", "avg_logprob": -0.3}]})
        lines = []
        run_transcribe([t], log=lines.append)
        self.assertEqual(lines, [])

    def test_no_log_when_raw_has_no_segments_list(self):
        t = FakeTranscriber("a", {"text": "plain"})
        lines = []
        run_transcribe([t], log=lines.append)
        self.assertEqual(lines, [])

    def test_dropped_segments_without_a_log_function_is_fine(self):
        t = FakeTranscriber("a", {"segments": [{"text": "x", "avg_logprob": -2.0}]})
        self.assertEqual(run_transcribe([t]).text, "")

    def test_segment_text_never_appears_in_the_log(self):
        t = FakeTranscriber("a", {"segments": [
            {"text": "secret dictation", "avg_logprob": -1.5},
            {"text": "also private", "avg_logprob": -0.1}]})
        lines = []
        run_transcribe([t], log=lines.append)
        self.assertEqual(len(lines), 1)
        self.assertNotIn("secret", lines[0])
        self.assertNotIn("private", lines[0])


class TranscribeTest(unittest.TestCase):
    def test_winner_text_is_filtered_and_normalized(self):
        t = FakeTranscriber("a", {"segments": [
            {"text": "keep", "avg_logprob": -0.2},
            {"text": "garbage", "avg_logprob": -3.0},
            {"text": " it  ", "avg_logprob": -0.2}]})
        r = run_transcribe([t])
        self.assertEqual((r.text, r.engine, r.fallback), ("KEEP IT", "a", False))
        self.assertEqual(t.calls, [("clip", "")])

    def test_failure_falls_through_and_sets_fallback(self):
        a = FakeTranscriber("a", None)
        b = FakeTranscriber("b", {"text": "ok"})
        r = run_transcribe([a, b])
        self.assertEqual((r.text, r.engine, r.fallback), ("OK", "b", True))

    def test_all_failing_gives_empty_text_and_no_engine(self):
        r = run_transcribe([FakeTranscriber("a", None), FakeTranscriber("b", None)])
        self.assertEqual((r.text, r.engine, r.fallback, r.raw), ("", None, True, None))
        self.assertEqual(r.corrections_applied, [])

    def test_empty_result_is_final_and_does_not_fall_through(self):
        a = FakeTranscriber("a", {})
        b = FakeTranscriber("b", {"text": "x"})
        r = run_transcribe([a, b])
        self.assertEqual((r.text, r.engine, r.fallback), ("", "a", False))
        self.assertEqual(b.calls, [])

    def test_simplified_prompt_echo_is_dropped_after_conversion_to_traditional(self):
        s2t = lambda t: t.replace("软", "軟")
        t = FakeTranscriber("a", {"text": "软體"})
        r = run_transcribe([t], prompt="軟體、潤飾", normalize=s2t)
        self.assertEqual(r.text, "")

    def test_echo_check_skipped_when_transcriber_does_not_use_prompt(self):
        t = FakeTranscriber("local", {"text": "軟體"}, uses_prompt=False)
        r = run_transcribe([t], prompt="軟體、潤飾")
        self.assertEqual(r.text, "軟體".upper())

    def test_fixed_corrections_are_applied_and_reported(self):
        t = FakeTranscriber("a", {"text": "foo bar"})
        r = run_transcribe([t], normalize=lambda s: s.strip(), corrections=[("foo", "baz")])
        self.assertEqual(r.text, "baz bar")
        self.assertEqual(r.corrections_applied, [("foo", "baz")])

    def test_transcriber_without_uses_prompt_attribute_is_echo_checked(self):
        class Bare:
            name = "bare"

            def transcribe(self, audio, prompt):
                return {"text": "軟體"}
        r = run_transcribe([Bare()], prompt="軟體、潤飾", normalize=lambda s: s)
        self.assertEqual(r.text, "")

    def test_echo_dropped_even_when_normalize_rewrites_characters_in_the_prompt(self):
        tw = lambda t: t.replace("臺", "台")
        t = FakeTranscriber("a", {"text": "臺灣、潤飾"})
        r = run_transcribe([t], prompt="臺灣、潤飾", normalize=tw)
        self.assertEqual(r.text, "")


    def test_echo_is_compared_against_the_transcribers_own_echo_prompt(self):
        t = FakeTranscriber("local", {"text": "軟體"})
        t.echo_prompt = "軟體、潤飾"
        self.assertEqual(run_transcribe([t], prompt="別的提示").text, "")

    def test_echo_prompt_is_normalized_before_comparing(self):
        s2t = lambda x: x.replace("软", "軟")
        t = FakeTranscriber("local", {"text": "软體"})
        t.echo_prompt = "软體、潤飾"  # simplified: only matches after the prompt itself is converted
        self.assertEqual(run_transcribe([t], prompt="別的提示", normalize=s2t).text, "")

    def test_shared_prompt_is_ignored_for_echo_when_echo_prompt_is_set(self):
        t = FakeTranscriber("local", {"text": "軟體"})
        t.echo_prompt = "完全不同的提示詞"
        self.assertEqual(run_transcribe([t], prompt="軟體、潤飾", normalize=lambda s: s).text, "軟體")


class GroqTranscriberTest(unittest.TestCase):
    def setUp(self):
        block_network(self)

    def test_identity_and_exact_linux_call_shape(self):
        log = lambda *a: None
        t = pipeline.GroqTranscriber("k", log=log)
        self.assertEqual(t.name, "groq:" + cloud_asr.DEFAULT_MODEL)
        self.assertTrue(t.uses_prompt)
        with mock.patch.object(cloud_asr, "groq_transcribe", return_value={"text": "x"}) as g:
            self.assertEqual(t.transcribe("clip.wav", "P"), {"text": "x"})
        g.assert_called_once_with("clip.wav", "k", prompt="P", log=log)

    def test_failure_is_passed_through_as_none(self):
        with mock.patch.object(cloud_asr, "groq_transcribe", return_value=None):
            self.assertIsNone(pipeline.GroqTranscriber("k").transcribe("clip.wav", "P"))

    def test_extra_options_are_forwarded_for_the_mac_in_memory_wav(self):
        t = pipeline.GroqTranscriber("k", wav_bytes=b"RIFF", language="en")
        with mock.patch.object(cloud_asr, "groq_transcribe", return_value={}) as g:
            t.transcribe("clip.wav", "P")
        g.assert_called_once_with("clip.wav", "k", prompt="P", log=None,
                                  wav_bytes=b"RIFF", language="en")


if __name__ == "__main__":
    unittest.main()
