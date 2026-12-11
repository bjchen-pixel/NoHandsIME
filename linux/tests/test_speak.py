import json
import os
import tempfile
import unittest

import zh_ui  # noqa: F401  (fixes the UI language to Chinese for the wording pinned here)
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

from test_groq_asr import make_daemon, vt

import languages  # on sys.path once voicetyper is loaded

FAKE = languages.Spoken("xx-YY", "Fake", "xx")


class SpeakRoutingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        keyfile = os.path.join(self.tmp.name, "groq.key")
        Path(keyfile).write_text("gsk_test\n")
        self.conf = {}
        for p in (patch.object(vt, "GROQ_KEYFILE", keyfile),
                  patch.object(vt, "VOCAB_PATH", os.path.join(self.tmp.name, "vocabulary.txt")),
                  patch.object(vt, "read_conf", lambda: self.conf),
                  patch.object(languages, "SPOKEN", languages.SPOKEN + (FAKE,))):
            p.start()
            self.addCleanup(p.stop)
        self.daemon = make_daemon()

    def groq_language(self):
        seen = {}
        def fake(wav_path, key, **kwargs):
            seen.update(kwargs)
            return {"text": "好", "segments": []}
        with patch.object(vt.cloud_asr, "groq_transcribe", fake):
            self.daemon.transcribe("clip.wav")
        return seen.get("language")

    def local_language(self):
        seg = NS(text="好", avg_logprob=-0.2, compression_ratio=1.0, no_speech_prob=0.01, temperature=0.0)
        self.daemon.model.transcribe.return_value = ([seg], NS(duration=1.0, duration_after_vad=1.0))
        self.daemon.transcribe_local("clip.txt")
        return self.daemon.model.transcribe.call_args.kwargs["language"]

    def test_get_speak_reads_the_config_key_and_defaults_to_zh_tw(self):
        self.assertEqual(vt.get_speak().id, "zh-TW")
        self.conf["speak"] = " XX-yy "
        self.assertEqual(vt.get_speak().whisper, "xx")
        self.conf["speak"] = "nonsense"
        self.assertEqual(vt.get_speak().id, "zh-TW")

    def test_groq_gets_the_whisper_code_of_the_setting(self):
        self.assertEqual(self.groq_language(), "zh")
        self.conf["speak"] = "xx-YY"
        self.assertEqual(self.groq_language(), "xx")

    def test_local_decode_gets_the_whisper_code_of_the_setting(self):
        self.assertEqual(self.local_language(), "zh")
        self.conf["speak"] = "xx-YY"
        self.assertEqual(self.local_language(), "xx")


class EnglishTranscribeTests(SpeakRoutingTests):
    test_get_speak_reads_the_config_key_and_defaults_to_zh_tw = None  # inherited tests run once, above
    test_groq_gets_the_whisper_code_of_the_setting = None
    test_local_decode_gets_the_whisper_code_of_the_setting = None

    def groq_call(self, text="好", **kw):
        seen = {}
        def fake(wav_path, key, **kwargs):
            seen.update(kwargs)
            return {"text": text, "segments": [
                {"text": text, "avg_logprob": -0.2, "compression_ratio": 1.0, "no_speech_prob": 0.01}]}
        with patch.object(vt.cloud_asr, "groq_transcribe", fake):
            out = self.daemon.transcribe("clip.wav")
        return out, seen

    def test_english_prompt_uses_english_wording_and_ascii_builtin_words(self):
        self.conf["speak"] = "en"
        _, seen = self.groq_call()
        self.assertTrue(seen["prompt"].startswith("Vocabulary: "), seen["prompt"])
        self.assertTrue(seen["prompt"].isascii(), seen["prompt"])

    def test_english_with_a_vocabulary_file_gets_the_english_prompt_wording(self):
        Path(vt.VOCAB_PATH).write_text("# 常用詞\nGitHub\nPython\n", encoding="utf-8")
        self.conf["speak"] = "en"
        _, seen = self.groq_call()
        self.assertRegex(seen["prompt"], r"^Vocabulary: (GitHub, Python|Python, GitHub)\.$")

    def test_english_prompt_budget_is_counted_with_the_english_wording(self):
        # 30 one-token words: "Vocabulary: a, b, ... ." costs 3 per word + 4, so 25 fit in the budget of 80
        # (the Chinese wording costs 3 per word + 8 and would only fit 24)
        Path(vt.VOCAB_PATH).write_text("# 常用詞\n" + "".join("wd%02d\n" % i for i in range(30)), encoding="utf-8")
        self.conf["speak"] = "en"
        _, seen = self.groq_call()
        self.assertEqual(seen["prompt"].count(", ") + 1, 25)

    def test_zh_tw_with_a_vocabulary_file_keeps_the_chinese_prompt_wording(self):
        Path(vt.VOCAB_PATH).write_text("# 常用詞\nGitHub\nPython\n", encoding="utf-8")
        _, seen = self.groq_call()
        self.assertRegex(seen["prompt"], r"^常用詞：(GitHub、Python|Python、GitHub)。$")

    def test_zh_tw_prompt_is_unchanged(self):
        _, seen = self.groq_call()
        self.assertEqual(seen["prompt"], vt.cloud_asr.build_prompt(vt.cloud_asr.DEFAULT_VOCABULARY))

    def test_english_text_is_not_converted_or_given_full_width_punctuation(self):
        self.conf["speak"] = "en"
        out, _ = self.groq_call("Hello,世界. OK")
        self.assertEqual(out, "Hello,世界. OK")
        self.conf["speak"] = "zh-TW"
        out, _ = self.groq_call("Hello,世界. OK")
        self.assertEqual(out, "Hello，世界。 OK")


EN = languages.parse("en")


class ProcessTextSpokenTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        keyfile = os.path.join(self.tmp.name, "groq.key")
        Path(keyfile).write_text("gsk_test\n")
        self.conf = {}
        self.logged = []
        for p in (patch.object(vt, "GROQ_KEYFILE", keyfile),
                  patch.object(vt, "read_conf", lambda: self.conf),
                  patch.object(vt, "log", lambda *a: self.logged.append(" ".join(str(x) for x in a)))):
            p.start()
            self.addCleanup(p.stop)

    def run_text(self, text, mode="ai", reply="Done.", **kwargs):
        calls = []
        def fake_groq(sent, key, **kw):
            calls.append(kw)
            return reply
        with patch.object(vt.cloud_polish, "groq_polish", fake_groq):
            out = vt.process_text(text, mode, lambda t: t.strip(), **kwargs)
        return out, calls

    def test_english_clean_mode_removes_english_fillers_only(self):
        (text, _), _ = self.run_text("um so uh we meet at four", mode="clean", spoken=EN)
        self.assertEqual(text, "so we meet at four")

    def test_zh_tw_clean_mode_is_the_chinese_cleaner(self):
        (text, _), _ = self.run_text("呃，um 我們開會", mode="clean")
        self.assertEqual(text, "um 我們開會")

    def test_english_polish_receives_the_spoken_entry(self):
        _, calls = self.run_text("um so we meet at four", spoken=EN)
        self.assertIs(calls[0].get("spoken"), EN)

    def test_zh_tw_polish_passes_nothing_extra(self):
        _, calls = self.run_text("我們四點開會", spoken=languages.parse(None))
        self.assertNotIn("spoken", calls[0])
        _, calls = self.run_text("我們四點開會")
        self.assertNotIn("spoken", calls[0])

    def test_english_ai_failure_falls_back_to_english_rule_cleanup(self):
        (text, warning), _ = self.run_text("um so we meet at four", reply=None, spoken=EN)
        self.assertEqual(text, "so we meet at four")
        self.assertTrue(warning)

    def test_english_deepseek_goes_through_the_table_polisher_not_the_legacy_wrapper(self):
        from test_polish_factory import Recorder
        self.conf["polish"] = "deepseek"
        Path(self.tmp.name, "deepseek.key").write_text("sk-ds-test\n")
        rec = Recorder("We'll meet at four.")
        info = {}
        with patch.object(vt, "ai_clean", side_effect=AssertionError("legacy wrapper used")), \
                patch("urllib.request.urlopen", rec):
            (text, warning), _ = (vt.process_text("um so we meet at four", "ai", lambda t: t.strip(),
                                                  info=info, spoken=EN), None)
        self.assertEqual((text, warning), ("We'll meet at four.", None))
        self.assertNotEqual(info["polish_engine"], "rules")
        self.assertEqual(rec.request.get_header("Authorization"), "Bearer sk-ds-test")
        sent = json.loads(rec.request.data.decode())["messages"][0]["content"]
        self.assertIn("speech-recognition", sent)

    def test_translate_is_skipped_and_logged_when_not_speaking_zh_tw(self):
        info = {}
        (text, warning), calls = self.run_text("so we meet at four", translate="ja", spoken=EN, info=info)
        self.assertNotIn("translate", calls[0])
        self.assertEqual((info["translate"], info["translated"]), (None, False))
        self.assertTrue(any("translate=ja skipped: speak=en" in line for line in self.logged), self.logged)


class WorkSpeakTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.logs, self.saved, self.delivered, self.conf = [], [], [], {}
        saved = self.saved

        class FakeArchive:
            def __init__(self, *a, **k):
                pass

            def save(self, wav, meta):
                saved.append(meta)

        self.daemon = make_daemon()
        self.daemon.stop_seconds = 0.1
        self.daemon.early_focus = self.daemon.early_focus_thread = None
        self.daemon.transcribe_engine = lambda path, prompt: "so we meet at four"
        self.daemon.output = lambda text, warning=None: self.delivered.append(text) or "done"
        for p in (patch.object(vt, "VOCAB_PATH", os.path.join(tmp.name, "vocabulary.txt")),
                  patch.object(vt, "log", lambda *a: self.logs.append(" ".join(str(x) for x in a))),
                  patch.object(vt, "get_mode", lambda: "raw"),
                  patch.object(vt, "RecordingArchive", FakeArchive),
                  patch.object(vt, "read_conf", lambda: self.conf),
                  patch.object(vt, "WAV", os.path.join(tmp.name, "absent.wav"))):
            p.start()
            self.addCleanup(p.stop)

    def test_english_delivery_gets_the_sentence_end_but_the_archive_stays_bare(self):
        self.conf["speak"] = "en"
        self.daemon.work()
        self.assertEqual(self.delivered, ["so we meet at four "])
        self.assertEqual(self.saved[0]["final_text"], "so we meet at four")

    def test_zh_tw_delivery_is_unchanged(self):
        self.daemon.work()
        self.assertEqual(self.delivered, ["so we meet at four"])

    def test_each_sentence_logs_its_spoken_language(self):
        self.conf["speak"] = "en"
        self.daemon.work()
        self.assertTrue(any(m.startswith("processed ") and m.endswith(" speak=en") for m in self.logs), self.logs)

    def test_setting_is_read_once_per_sentence(self):
        reads = []
        def get_speak():
            reads.append(1)
            return EN
        with patch.object(vt, "get_speak", get_speak):
            self.daemon.work()
        self.assertEqual(len(reads), 1)

    def test_zh_tw_process_text_is_called_without_a_spoken_argument(self):
        seen = {}
        def fake(text, mode, norm, vocab=None, info=None):
            seen["ok"] = True
            return text, None
        with patch.object(vt, "process_text", fake):
            self.daemon.work()
        self.assertTrue(seen["ok"])

    def test_empty_text_gets_no_sentence_end(self):
        self.assertEqual(vt.with_sentence_end("", EN), "")
        self.assertEqual(vt.with_sentence_end("done. ", EN), "done. ")


from test_status_asr import SocketBase, vt as status_vt


class SpeakCommandTests(SocketBase):
    def test_status_reports_current_speak_and_menu_list(self):
        status = self.status()
        self.assertEqual(status["speak"], "zh-TW")
        self.assertEqual(status["speak_languages"], [
            {"id": "zh-TW", "label": "繁體中文"}, {"id": "en", "label": "English"}])
        self.daemon.handle("speak en")
        self.assertEqual(self.status()["speak"], "en")

    def test_valid_ids_are_written_and_keep_other_keys(self):
        status_vt.write_conf({"mode": "raw"})
        for value in ("en", "zh-TW"):
            self.assertEqual(self.daemon.handle("speak " + value), "ok")
            self.assertEqual(status_vt.read_conf()["speak"], value)
        self.assertEqual(status_vt.read_conf()["mode"], "raw")

    def test_ids_not_in_the_table_are_an_error_and_change_nothing(self):
        status_vt.write_conf({"speak": "en"})
        for bad in ("speak fr", "speak ", "speak EN", "speak en zh-TW"):
            self.assertEqual(self.daemon.handle(bad), "error", bad)
        self.assertEqual(status_vt.read_conf(), {"speak": "en"})

    def test_hand_edited_unknown_value_is_reported_as_zh_tw(self):
        status_vt.write_conf({"speak": "fr"})
        self.assertEqual(self.status()["speak"], "zh-TW")
