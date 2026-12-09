import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import providers
import text_processing as tp
from test_polisher_factory import FAKE


class GroqKeyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.key_file = Path(self.temp.name) / "groq.key"
        env = {k: v for k, v in os.environ.items() if k not in ("GROQ_API_KEY", "WHISPERTYPER_NO_CLOUD")}
        patcher = patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(tp, "GROQ_KEY_FILE", str(self.key_file))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.keychain = patch.object(tp.subprocess, "run")
        self.run = self.keychain.start()
        self.addCleanup(self.keychain.stop)
        self.run.return_value.returncode = 1
        self.run.return_value.stdout = ""

    def test_environment_variable_wins_over_file(self):
        self.key_file.write_text("gsk_file\n")
        os.environ["GROQ_API_KEY"] = " gsk_env "
        self.assertEqual(tp.get_groq_key(), "gsk_env")

    def test_key_file_is_used_when_no_environment_variable(self):
        self.key_file.write_text("gsk_file\n")
        self.assertEqual(tp.get_groq_key(), "gsk_file")

    def test_keychain_is_last_resort(self):
        self.run.return_value.returncode = 0
        self.run.return_value.stdout = "gsk_chain\n"
        self.assertEqual(tp.get_groq_key(), "gsk_chain")
        self.assertIn("GROQ_API_KEY", self.run.call_args[0][0])

    def test_no_key_anywhere_returns_none(self):
        self.assertIsNone(tp.get_groq_key())

    def test_no_cloud_flag_returns_none_even_with_key(self):
        os.environ["GROQ_API_KEY"] = "gsk_env"
        os.environ["WHISPERTYPER_NO_CLOUD"] = "1"
        self.assertIsNone(tp.get_groq_key())
        self.run.assert_not_called()


class EngineSettingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name) / "config"
        patcher = patch.object(tp, "CONFIG_PATH", str(self.config))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_defaults_are_groq_when_config_missing(self):
        self.assertEqual(tp.asr_engine_setting(), "groq")
        self.assertEqual(tp.polish_engine_setting(), "groq")

    def test_config_can_select_local_asr_and_deepseek_polish(self):
        self.config.write_text("asr=local\npolish=deepseek\n")
        self.assertEqual(tp.asr_engine_setting(), "local")
        self.assertEqual(tp.polish_engine_setting(), "deepseek")

    def test_unknown_values_fall_back_to_groq(self):
        self.config.write_text("asr=banana\npolish=\n")
        self.assertEqual(tp.asr_engine_setting(), "groq")
        self.assertEqual(tp.polish_engine_setting(), "groq")

    def test_table_polish_vendor_is_selected_from_config(self):
        self.config.write_text("polish=fake\n")
        with patch.object(providers, "PROVIDERS", providers.PROVIDERS + [FAKE]):
            self.assertEqual(tp.polish_engine_setting(), "fake")
        self.assertEqual(tp.polish_engine_setting(), "groq")  # table restored: unknown again

    def test_polish_setting_is_case_insensitive(self):
        self.config.write_text("polish=DeepSeek\n")
        self.assertEqual(tp.polish_engine_setting(), "deepseek")

    def test_non_polish_vendor_in_config_falls_back_to_groq(self):
        self.config.write_text("polish=local\n")
        self.assertEqual(tp.polish_engine_setting(), "groq")


if __name__ == "__main__":
    unittest.main()
