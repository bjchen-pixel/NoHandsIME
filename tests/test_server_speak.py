"""Spoken language (speak=) on the Mac backend: every step of one dictation follows the table entry."""
import os
os.environ["WHISPERTYPER_NO_CLOUD"] = "1"
import json
import threading
import time
import tempfile
import urllib.request
from http.server import ThreadingHTTPServer
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np

import cloud_asr
import languages
import text_processing
import whisper_server as module


class SpeakDictationBase(unittest.TestCase):
    ASR_TEXT = "Um, I have a meeting at three, no wait, four."

    def setUp(self):
        self.previous = module.engine
        self.local_calls = []

        def local_decode(*args, **kwargs):
            self.local_calls.append(kwargs)
            return {"text": self.ASR_TEXT}
        module.engine = module.WhisperEngine(transcriber=local_decode)
        module.engine.warmed = True
        module.engine.speech_detector = lambda audio: [{"start": 0, "end": len(audio)}]
        self.temp = tempfile.TemporaryDirectory()
        self.config = Path(self.temp.name) / "config"
        self.config.write_text("asr=groq\npolish=groq\nspeak=en\n", encoding="utf-8")
        for p in (patch.object(text_processing, "CONFIG_PATH", str(self.config)),
                  patch.object(module, "VOCAB_PATH", str(Path(self.temp.name) / "vocabulary.txt")),
                  patch.object(module, "deepseek_enabled", lambda: True),
                  patch.object(module, "get_groq_key", lambda: "gsk_test")):
            p.start()
            self.addCleanup(p.stop)
        self.wav = Path(self.temp.name) / "sample.wav"
        audio = (np.sin(np.arange(16000) * .08) * 10000).astype(np.int16)
        with wave.open(str(self.wav), "wb") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            stream.writeframes(audio.tobytes())
        self.groq_asr_calls = []
        self.groq_polish_calls = []

    def tearDown(self):
        module.engine = self.previous
        self.temp.cleanup()

    def set_config(self, text):
        self.config.write_text(text, encoding="utf-8")

    def dictate(self, asr_text=None, polish_reply=None, mode="ai", **kwargs):
        def fake_asr(wav, key, **options):
            self.groq_asr_calls.append(options)
            return {"text": asr_text if asr_text is not None else self.ASR_TEXT}

        def fake_polish(text, key, **options):
            self.groq_polish_calls.append((text, options))
            return polish_reply
        with patch.object(module.cloud_asr, "groq_transcribe", fake_asr), \
                patch.object(module.cloud_polish, "groq_polish", fake_polish):
            return module.engine.transcribe_file(str(self.wav), mode=mode, **kwargs)


class AsrPromptTests(SpeakDictationBase):
    def test_english_sends_the_english_prompt_with_ascii_builtin_words_and_menu_words(self):
        self.dictate(vocabulary=["Kubernetes"])
        options = self.groq_asr_calls[0]
        self.assertEqual(options["language"], "en")
        self.assertTrue(options["prompt"].startswith("Vocabulary: Kubernetes, "), options["prompt"])
        self.assertTrue(options["prompt"].endswith("."))
        for chinese in ("視窗", "潤飾", "程式", "常用詞"):
            self.assertNotIn(chinese, options["prompt"])

    def test_traditional_chinese_prompt_is_unchanged(self):
        self.set_config("asr=groq\npolish=groq\n")
        self.dictate(asr_text="你好")
        prompt = self.groq_asr_calls[0]["prompt"]
        # the exact string the server sent before the language table existed (80-token budget cuts the list)
        self.assertEqual(prompt, "常用詞：ChatGPT、Claude、Claude Code、Codex、DeepSeek、Groq、Grok、Gemini、"
                                 "Typeless、WhisperTyper、VS Code、GitHub、Python、Linux、Mac mini、Tailscale、SSH。")
        self.assertEqual(self.groq_asr_calls[0]["language"], "zh")


class NormalizeTests(SpeakDictationBase):
    def test_english_text_is_not_converted_to_traditional_chinese(self):
        result = self.dictate(asr_text="Open the 软件 menu, please.", mode="raw")
        self.assertEqual(result["text"], "Open the 软件 menu, please.")

    def test_vocabulary_corrections_still_apply_in_english(self):
        Path(module.VOCAB_PATH).write_text("# 固定改正\ngroc => Groq\n", encoding="utf-8")
        result = self.dictate(asr_text="I use groc daily.", mode="raw")
        self.assertEqual(result["text"], "I use Groq daily.")

    def test_traditional_chinese_is_still_converted(self):
        self.set_config("asr=groq\n")
        result = self.dictate(asr_text="打开软件,谢谢.", mode="raw")
        self.assertEqual(result["text"], "開啟軟體，謝謝。")


class PolishTests(SpeakDictationBase):
    def test_english_ai_polish_is_asked_in_english_and_returned(self):
        result = self.dictate(polish_reply="I have a meeting at four.")
        self.assertEqual(result["text"], "I have a meeting at four.")
        self.assertEqual(result["polish_engine"], "groq:" + module.cloud_polish.POLISH_MODEL)
        text, options = self.groq_polish_calls[0]
        self.assertEqual(options["spoken"], languages.parse("en"))
        self.assertEqual(text, self.ASR_TEXT)

    def test_english_polish_through_the_deepseek_table_entry_sends_the_english_prompt(self):
        import json
        from test_openai_chat import Recorder
        self.set_config("asr=groq\npolish=deepseek\nspeak=en\n")
        rec = Recorder("I have a meeting at four.")
        with patch.object(text_processing, "get_provider_key", lambda vendor: "key-for-" + vendor), \
                patch("urllib.request.urlopen", rec):
            result = self.dictate(polish_reply="unused")
        self.assertEqual(result["text"], "I have a meeting at four.")
        self.assertEqual(rec.request.get_header("Authorization"), "Bearer key-for-deepseek")
        self.assertEqual(json.loads(rec.request.data.decode())["messages"][0]["content"],
                         module.cloud_polish.build_system_prompt(module.load_vocab(None, languages.parse("en")),
                                                                 languages.parse("en")))

    def test_a_polish_that_came_back_in_chinese_falls_back_to_the_rule_cleanup(self):
        result = self.dictate(polish_reply="我三點開會，不對，四點，謝謝你。")
        self.assertEqual((result["text"], result["polish_engine"]), ("I have a meeting at three, no wait, four.", "rules"))
        self.assertTrue(result["refinement_warning"])

    def test_traditional_chinese_polisher_call_has_no_spoken_argument(self):
        self.set_config("asr=groq\npolish=groq\n")
        self.dictate(asr_text="嗯我明天開會討論預算", polish_reply="我明天開會討論預算。")
        self.assertNotIn("spoken", self.groq_polish_calls[0][1])


class TranslateIgnoredTests(SpeakDictationBase):
    def test_translate_setting_is_ignored_and_logged_when_speaking_english(self):
        self.set_config("asr=groq\npolish=groq\nspeak=en\ntranslate=ja\n")
        with self.assertLogs("WhisperServer", level="INFO") as logs:
            result = self.dictate(polish_reply="I have a meeting at four.")
        self.assertNotIn("translate", self.groq_polish_calls[0][1])
        self.assertEqual((result["translate"], result["translated"]), (None, False))
        self.assertEqual(result["text"], "I have a meeting at four.")
        self.assertTrue(any("translate=ja skipped" in line and "speak=en" in line for line in logs.output),
                        logs.output)

    def test_translate_still_works_when_speaking_traditional_chinese(self):
        self.set_config("asr=groq\npolish=groq\ntranslate=en\n")
        self.dictate(asr_text="我明天開會討論預算", polish_reply="I meet tomorrow to discuss the budget.")
        self.assertEqual(self.groq_polish_calls[0][1].get("translate"), "en")


class SentenceLogTests(SpeakDictationBase):
    def completion_line(self, config, **kwargs):
        self.set_config(config)
        with self.assertLogs("WhisperServer", level="INFO") as logs:
            self.dictate(mode="raw", **kwargs)
        return [line for line in logs.output if "Transcription complete" in line][0]

    def test_the_per_sentence_log_line_names_the_spoken_language(self):
        self.assertIn("speak=en", self.completion_line("asr=groq\nspeak=en\n"))
        self.assertIn("speak=zh-TW", self.completion_line("asr=groq\n", asr_text="你好"))


class SentenceEndTests(SpeakDictationBase):
    """The /transcribe reply text ends with the entry's sentence_end; the archive sidecar keeps the bare text."""

    def setUp(self):
        super().setUp()
        archived = Path(self.temp.name) / "WhisperTyper_000001.wav"
        self.wav.rename(archived)
        self.wav = archived
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), module.RequestHandler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def reply_and_sidecar(self, asr_text, polish_reply=None, mode="raw"):
        self.wav.with_suffix(".json").unlink(missing_ok=True)
        def fake_asr(wav, key, **options):
            return {"text": asr_text}
        request = urllib.request.Request(
            "http://127.0.0.1:%d/transcribe" % self.server.server_port,
            data=json.dumps({"wav_path": str(self.wav), "mode": mode}).encode(),
            headers={"Content-Type": "application/json"})
        with patch.object(module.cloud_asr, "groq_transcribe", fake_asr), \
                patch.object(module.cloud_polish, "groq_polish", lambda *a, **k: polish_reply):
            with urllib.request.urlopen(request, timeout=10) as response:
                body = json.load(response)
        path = self.wav.with_suffix(".json")
        for _ in range(100 if body["raw_text"] else 0):
            if path.exists():
                break
            time.sleep(0.05)
        return body, json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def test_english_reply_text_gets_one_trailing_space_but_archive_fields_do_not(self):
        body, sidecar = self.reply_and_sidecar("I meet at four.")
        self.assertEqual(body["text"], "I meet at four. ")
        self.assertEqual(body["raw_text"], "I meet at four.")
        self.assertEqual(sidecar["final_text"], "I meet at four.")
        self.assertEqual(sidecar["asr_text"], "I meet at four.")

    def test_english_polished_and_cleaned_text_also_get_it(self):
        body, _ = self.reply_and_sidecar("Um, I meet at four.", polish_reply="I meet at four.", mode="ai")
        self.assertEqual(body["text"], "I meet at four. ")
        body, _ = self.reply_and_sidecar("Um, I meet at four.", mode="clean")
        self.assertEqual(body["text"], "I meet at four. ")

    def test_empty_text_stays_empty(self):
        body, _ = self.reply_and_sidecar("")
        self.assertEqual(body["text"], "")

    def test_traditional_chinese_reply_is_unchanged(self):
        self.set_config("asr=groq\n")
        body, sidecar = self.reply_and_sidecar("你好,世界.")
        self.assertEqual(body["text"], "你好，世界。")
        self.assertEqual(sidecar["final_text"], "你好，世界。")

    def test_text_that_already_ends_with_whitespace_is_not_padded(self):
        self.assertEqual(module.with_sentence_end("Hi.\n", languages.parse("en")), "Hi.\n")
        self.assertEqual(module.with_sentence_end("Hi.", languages.parse("en")), "Hi. ")
        self.assertEqual(module.with_sentence_end("", languages.parse("en")), "")


class RuleCleanupTests(SpeakDictationBase):
    def test_clean_mode_removes_english_fillers(self):
        result = self.dictate(mode="clean")
        self.assertEqual(result["text"], "I have a meeting at three, no wait, four.")

    def test_failed_ai_polish_falls_back_to_the_english_rule_cleanup(self):
        result = self.dictate(mode="ai", polish_reply=None)
        self.assertEqual(result["text"], "I have a meeting at three, no wait, four.")
        self.assertEqual(result["polish_engine"], "rules")

    def test_raw_mode_keeps_fillers(self):
        self.assertEqual(self.dictate(mode="raw")["text"], self.ASR_TEXT)

    def test_traditional_chinese_clean_mode_uses_the_chinese_cleaner(self):
        self.set_config("asr=groq\n")
        self.assertEqual(self.dictate(asr_text="嗯，呃，明天開會。", mode="clean")["text"], "明天開會。")


class LocalDecodeTests(SpeakDictationBase):
    def test_english_local_decoding_gets_an_english_initial_prompt_and_vocabulary_label(self):
        self.set_config("asr=local\nspeak=en\n")
        self.dictate(mode="raw", vocabulary=["Kubernetes", "Groq"])
        options = self.local_calls[0]
        self.assertEqual(options["language"], "en")
        self.assertEqual(options["initial_prompt"], languages.parse("en").local_prompt
                         + " Custom vocabulary: Kubernetes, Groq")
        self.assertNotRegex(options["initial_prompt"], "[\u3400-\u9fff]")

    def test_traditional_chinese_local_prompt_is_unchanged(self):
        self.set_config("asr=local\n")
        self.dictate(mode="raw", vocabulary=["軟體", "Groq"])
        self.assertEqual(self.local_calls[0]["initial_prompt"],
                         "這是一段台灣繁體中文與英文夾雜的語音，請依照實際語音內容轉寫，保留原意與數字。"
                         " 自訂詞彙：軟體、Groq")

    def test_a_prompt_sent_by_the_client_still_wins(self):
        self.set_config("asr=local\nspeak=en\n")
        self.dictate(mode="raw", prompt="Mine.")
        self.assertEqual(self.local_calls[0]["initial_prompt"], "Mine.")


if __name__ == "__main__":
    unittest.main()
