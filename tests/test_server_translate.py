import os
os.environ["WHISPERTYPER_NO_CLOUD"] = "1"
import json
import threading
import time
import tempfile
import urllib.request
from http.server import ThreadingHTTPServer
import wave
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

import cloud_polish
import languages
import translation
import text_processing
import whisper_server as module
from test_server_settings import SettingsServerBase


class TranslateSettingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name) / "config"
        patcher = patch.object(text_processing, "CONFIG_PATH", str(self.config))
        patcher.start()
        self.addCleanup(patcher.stop)

    def setting(self, text=None):
        if text is not None:
            self.config.write_text(text, encoding="utf-8")
        return text_processing.translate_setting()

    def test_language_codes_are_read_from_the_config_file(self):
        for code in ("en", "ja", "ko"):
            self.assertEqual(self.setting("translate=%s\n" % code), code)

    def test_missing_file_missing_key_off_and_unknown_values_mean_none(self):
        self.assertIsNone(self.setting())
        for text in ("asr=local\n", "translate=off\n", "translate=\n", "translate=fr\n", "translate=zzz\n"):
            self.assertIsNone(self.setting(text), text)

    def test_case_and_spacing_are_tolerated(self):
        self.assertEqual(self.setting("translate = EN \n"), "en")


class SpeakSettingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name) / "config"
        patcher = patch.object(text_processing, "CONFIG_PATH", str(self.config))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_speak_is_read_from_the_config_file_and_defaults_to_zh_tw(self):
        self.assertEqual(text_processing.speak_setting().whisper, "zh")
        for text in ("speak=zh-TW\n", "speak = ZH-tw \n", "speak=xx\n", "speak=\n", "asr=local\n"):
            self.config.write_text(text, encoding="utf-8")
            self.assertEqual(text_processing.speak_setting().id, "zh-TW", text)

    def test_a_known_id_from_the_table_selects_that_entry(self):
        fake = languages.Spoken("xx-YY", "Fake", "xx")
        with patch.object(languages, "SPOKEN", languages.SPOKEN + (fake,)):
            self.config.write_text("speak=xx-yy\n", encoding="utf-8")
            self.assertEqual(text_processing.speak_setting().whisper, "xx")


class TranslateEndpointTests(SettingsServerBase):
    def test_valid_values_are_written_and_setting_follows(self):
        for value, expected in (("en", "en"), ("ja", "ja"), ("ko", "ko"), ("off", None)):
            status, data = self.request('/translate', {'translate': value})
            self.assertEqual((status, data), (200, {'success': True, 'translate': value}))
            self.assertEqual(text_processing.translate_setting(), expected)
        self.assertIn("translate=off", self.config_path.read_text(encoding="utf-8"))

    def test_other_values_get_400_and_leave_the_file_untouched(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("translate=ja\n", encoding="utf-8")
        for value in (None, "fr", 5, "EN", "", ["en"]):
            status, data = self.request('/translate', {'translate': value})
            self.assertEqual(status, 400, repr(value))
            self.assertFalse(data['success'])
        status, _ = self.request('/translate', {})
        self.assertEqual(status, 400)
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), "translate=ja\n")

    def test_request_with_an_origin_header_is_refused_and_nothing_is_written(self):
        status, _ = self.request('/translate', {'translate': 'en'}, origin='https://evil.example')
        self.assertEqual(status, 403)
        self.assertFalse(self.config_path.exists())


class SpeakEndpointTests(SettingsServerBase):
    def test_health_reports_current_speak_language_and_the_menu_list(self):
        status, data = self.request('/health')
        self.assertEqual(data['speak'], 'zh-TW')
        self.assertEqual(data['speak_languages'], [
            {'id': 'zh-TW', 'label': '繁體中文'}, {'id': 'en', 'label': 'English'}])
        self.request('/speak', {'speak': 'en'})
        self.assertEqual(self.request('/health')[1]['speak'], 'en')

    def test_valid_values_are_written_and_setting_follows(self):
        for value in ('en', 'zh-TW'):
            status, data = self.request('/speak', {'speak': value})
            self.assertEqual((status, data), (200, {'success': True, 'speak': value}))
            self.assertEqual(text_processing.speak_setting().id, value)
        self.assertIn("speak=zh-TW", self.config_path.read_text(encoding="utf-8"))

    def test_other_values_get_400_and_leave_the_file_untouched(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("speak=en\n", encoding="utf-8")
        for value in (None, "fr", 5, "EN", "", ["en"]):
            status, data = self.request('/speak', {'speak': value})
            self.assertEqual(status, 400, repr(value))
            self.assertFalse(data['success'])
        status, _ = self.request('/speak', {})
        self.assertEqual(status, 400)
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), "speak=en\n")

    def test_request_with_an_origin_header_is_refused_and_nothing_is_written(self):
        status, _ = self.request('/speak', {'speak': 'en'}, origin='https://evil.example')
        self.assertEqual(status, 403)
        self.assertFalse(self.config_path.exists())


class HealthTranslateTests(SettingsServerBase):
    def test_health_reports_current_language_and_the_menu_list(self):
        self.assertEqual(self.request('/health')[1]['translate'], 'off')
        self.request('/translate', {'translate': 'ja'})
        status, data = self.request('/health')
        self.assertEqual(data['translate'], 'ja')
        self.assertEqual(data['translate_languages'], [
            {'id': 'en', 'label': '英文'}, {'id': 'ja', 'label': '日文'}, {'id': 'ko', 'label': '韓文'}])

    def test_hand_edited_unknown_value_is_reported_as_off(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("translate=fr\n", encoding="utf-8")
        self.assertEqual(self.request('/health')[1]['translate'], 'off')


ASR_TEXT = "我明天開會討論預算"
ENGLISH = "I have a meeting tomorrow to discuss the budget."


class TranslatingDictationBase(unittest.TestCase):
    def setUp(self):
        self.previous = module.engine
        module.engine = module.WhisperEngine(transcriber=lambda *a, **k: {"text": ASR_TEXT})
        module.engine.warmed = True
        module.engine.speech_detector = lambda audio: [{"start": 0, "end": len(audio)}]
        self.temp = tempfile.TemporaryDirectory()
        self.config = Path(self.temp.name) / "config"
        self.config.write_text("asr=local\npolish=groq\n", encoding="utf-8")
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
        self.groq_calls = []

    def tearDown(self):
        module.engine = self.previous
        self.temp.cleanup()

    def set_config(self, extra):
        self.config.write_text("asr=local\npolish=groq\n" + extra, encoding="utf-8")

    def dictate(self, reply, mode="ai"):
        def fake_groq(text, key, **kwargs):
            self.groq_calls.append(kwargs)
            return reply
        with patch.object(module.cloud_polish, "groq_polish", fake_groq):
            return module.engine.transcribe_file(str(self.wav), mode=mode)


class TranslatingDictationTests(TranslatingDictationBase):
    def test_translation_on_sends_the_translation_to_the_polisher_and_reports_it(self):
        self.set_config("translate=en\n")
        result = self.dictate(ENGLISH)
        self.assertEqual(self.groq_calls[0].get("translate"), "en")
        self.assertEqual(result["text"], ENGLISH)
        self.assertEqual((result["translate"], result["translated"], result["refinement_warning"]),
                         ("en", True, None))

    def test_failed_translation_sends_chinese_with_the_failed_warning(self):
        self.set_config("translate=en\n")
        result = self.dictate(None)
        self.assertEqual(result["text"], ASR_TEXT)
        self.assertEqual((result["translate"], result["translated"], result["refinement_warning"]),
                         ("en", False, translation.FAILED_WARNING))

    def test_blocked_translation_also_falls_back(self):
        self.set_config("translate=en\n")
        result = self.dictate(ASR_TEXT)
        self.assertEqual((result["text"], result["translated"], result["refinement_warning"]),
                         (ASR_TEXT, False, translation.FAILED_WARNING))

    def test_changing_the_setting_applies_to_the_next_sentence(self):
        self.set_config("translate=en\n")
        self.assertEqual(self.dictate(ENGLISH)["translate"], "en")
        self.set_config("translate=off\n")
        result = self.dictate("我明天開會討論預算。")
        self.assertEqual((result["translate"], result["translated"]), (None, False))
        self.assertEqual(result["text"], "我明天開會討論預算。")

    def test_translation_off_leaves_the_polisher_call_and_old_fields_alone(self):
        result = self.dictate("我明天開會討論預算。")
        self.assertNotIn("translate", self.groq_calls[0])
        self.assertEqual((result["translate"], result["translated"], result["refinement_warning"]),
                         (None, False, None))
        self.assertEqual(result["polish_engine"], "groq:" + cloud_polish.POLISH_MODEL)

    def test_non_ai_modes_never_report_a_translation(self):
        self.set_config("translate=en\n")
        for mode in ("raw", "clean"):
            result = self.dictate(ENGLISH, mode=mode)
            self.assertEqual((result["translated"], result["text"]), (False, ASR_TEXT), mode)
        self.assertEqual(self.groq_calls, [])

    def test_ai_disabled_in_settings_reports_not_translated(self):
        self.set_config("translate=en\n")
        with patch.object(module, "deepseek_enabled", lambda: False):
            result = self.dictate(ENGLISH)
        self.assertEqual((result["text"], result["translated"]), (ASR_TEXT, False))
        self.assertEqual(result["refinement_warning"], translation.FAILED_WARNING)

    def test_deepseek_translates_through_the_table_entry(self):
        from test_openai_chat import Recorder
        self.config.write_text("asr=local\npolish=deepseek\ntranslate=en\n", encoding="utf-8")
        rec = Recorder(ENGLISH)
        with patch.object(text_processing, "get_provider_key", lambda vendor: "key-for-" + vendor), \
                patch("urllib.request.urlopen", rec):
            result = module.engine.transcribe_file(str(self.wav), mode="ai")
        self.assertEqual((result["text"], result["translated"]), (ENGLISH, True))
        self.assertEqual(rec.request.get_header("Authorization"), "Bearer key-for-deepseek")
        self.assertIn("English", json.loads(rec.request.data.decode())["messages"][0]["content"])

class EarlyReturnTests(TranslatingDictationBase):
    def test_too_short_recording_still_carries_the_translate_fields(self):
        self.set_config("translate=en\n")
        short = Path(self.temp.name) / "short.wav"
        with wave.open(str(short), "wb") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            stream.writeframes(np.zeros(1600, dtype=np.int16).tobytes())
        result = module.engine.transcribe_file(str(short), mode="ai")
        self.assertEqual(result["text"], "")
        self.assertEqual((result["translate"], result["translated"]), (None, False))

    def test_empty_asr_text_still_carries_the_translate_fields(self):
        self.set_config("translate=en\n")
        module.engine = module.WhisperEngine(transcriber=lambda *a, **k: {"text": ""})
        module.engine.warmed = True
        module.engine.speech_detector = lambda audio: [{"start": 0, "end": len(audio)}]
        result = module.engine.transcribe_file(str(self.wav), mode="ai")
        self.assertEqual(result["text"], "")
        self.assertEqual((result["translate"], result["translated"]), (None, False))


class SidecarTests(TranslatingDictationBase):
    def setUp(self):
        super().setUp()
        archived = Path(self.temp.name) / "WhisperTyper_000001.wav"
        self.wav.rename(archived)
        self.wav = archived
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), module.RequestHandler)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def sidecar_after_dictation(self, reply):
        def fake_groq(text, key, **kwargs):
            return reply
        request = urllib.request.Request(
            "http://127.0.0.1:%d/transcribe" % self.server.server_port,
            data=json.dumps({"wav_path": str(self.wav), "mode": "ai"}).encode(),
            headers={"Content-Type": "application/json"})
        with patch.object(module.cloud_polish, "groq_polish", fake_groq):
            with urllib.request.urlopen(request, timeout=10) as response:
                reply_body = json.load(response)
        path = self.wav.with_suffix(".json")
        for _ in range(100):
            if path.exists():
                break
            time.sleep(0.05)
        return reply_body, json.loads(path.read_text(encoding="utf-8"))

    def test_sidecar_records_translate_and_translated(self):
        self.set_config("translate=en\n")
        body, sidecar = self.sidecar_after_dictation(ENGLISH)
        self.assertEqual((body["translate"], body["translated"]), ("en", True))
        self.assertEqual((sidecar["translate"], sidecar["translated"], sidecar["final_text"]),
                         ("en", True, ENGLISH))

    def test_sidecar_of_a_failed_translation_says_not_translated(self):
        self.set_config("translate=en\n")
        _, sidecar = self.sidecar_after_dictation(None)
        self.assertEqual((sidecar["translate"], sidecar["translated"]), ("en", False))

    def test_sidecar_with_translation_off_has_null_and_false(self):
        _, sidecar = self.sidecar_after_dictation("我明天開會討論預算。")
        self.assertEqual((sidecar["translate"], sidecar["translated"]), (None, False))


if __name__ == "__main__":
    unittest.main()
