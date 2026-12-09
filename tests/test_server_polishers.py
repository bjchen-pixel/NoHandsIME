import os
os.environ["WHISPERTYPER_NO_CLOUD"] = "1"
import json
import unittest
from unittest.mock import patch

import pipeline
import providers
import text_processing
import whisper_server as module

from test_openai_chat import Recorder
from test_polisher_factory import FAKE


class ServerPolisherSelectionTests(unittest.TestCase):
    def setUp(self):
        self.engine = module.WhisperEngine(transcriber=lambda *a, **k: {"text": ""})
        for p in (patch.object(module, "deepseek_enabled", lambda: True),
                  patch.object(providers, "PROVIDERS", providers.PROVIDERS + [FAKE])):
            p.start()
            self.addCleanup(p.stop)

    def select(self, vendor):
        patcher = patch.object(module, "polish_engine_setting", lambda: vendor)
        patcher.start()
        self.addCleanup(patcher.stop)
        return self.engine.polishers()

    def test_groq_selects_groq_polisher(self):
        polishers, warning = self.select("groq")
        self.assertIsNone(warning)
        self.assertEqual([type(p) for p in polishers], [pipeline.GroqPolisher])

    def test_deepseek_selects_deepseek_polisher(self):
        polishers, _ = self.select("deepseek")
        self.assertEqual([type(p) for p in polishers], [pipeline.DeepSeekPolisher])

    def test_disabled_ai_returns_no_polishers(self):
        with patch.object(module, "deepseek_enabled", lambda: False):
            polishers, warning = self.engine.polishers()
        self.assertEqual(polishers, [])
        self.assertTrue(warning)

    def test_table_vendor_is_selectable_and_uses_its_key_and_endpoint(self):
        rec = Recorder("今天開會。")
        with patch.object(text_processing, "get_provider_key", lambda vendor: "key-for-" + vendor), \
                patch("urllib.request.urlopen", rec):
            polishers, _ = self.select("fake")
            self.assertEqual([type(p) for p in polishers], [pipeline.OpenAIChatPolisher])
            self.assertEqual(polishers[0].polish("今天開會", None), "今天開會。")
        self.assertEqual(rec.request.full_url, "https://fake.test/v1/chat/completions")
        self.assertEqual(json.loads(rec.request.data.decode())["model"], "fake-1")
        self.assertEqual(rec.request.get_header("Authorization"), "Bearer key-for-fake")


class ServerReadsSettingsFileTests(unittest.TestCase):
    """No patching of polish_engine_setting: the choice travels settings file -> engine."""

    def test_fake_vendor_in_settings_file_is_used_with_its_key_and_endpoint(self):
        import tempfile
        from pathlib import Path
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        config = Path(tmp.name) / "config"
        config.write_text("polish=fake\n", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k != "WHISPERTYPER_NO_CLOUD"}
        env["FAKE_KEY"] = "fk-from-env"
        rec = Recorder("今天開會。")
        for p in (patch.object(text_processing, "CONFIG_PATH", str(config)),
                  patch.object(module, "deepseek_enabled", lambda: True),
                  patch.dict(os.environ, env, clear=True),
                  patch.object(providers, "PROVIDERS", providers.PROVIDERS + [FAKE]),
                  patch("urllib.request.urlopen", rec)):
            p.start()
            self.addCleanup(p.stop)
        engine = module.WhisperEngine(transcriber=lambda *a, **k: {"text": ""})
        polishers, warning = engine.polishers()
        self.assertIsNone(warning)
        self.assertEqual([type(p) for p in polishers], [pipeline.OpenAIChatPolisher])
        self.assertEqual(polishers[0].polish("今天開會", None), "今天開會。")
        self.assertEqual(rec.request.full_url, "https://fake.test/v1/chat/completions")
        self.assertEqual(rec.request.get_header("Authorization"), "Bearer fk-from-env")
