import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import providers
import text_processing as tp

FAKE = {"id": "fake", "label": "Fake", "polish": True, "needs_key": True,
        "key_file": "fake.key", "env_var": "FAKE_API_KEY", "keychain_service": "FAKE_KEYCHAIN"}


class ProviderKeyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        env = {k: v for k, v in os.environ.items() if k not in ("FAKE_API_KEY", "WHISPERTYPER_NO_CLOUD")}
        for p in (patch.dict(os.environ, env, clear=True),
                  patch.object(tp, "KEY_DIR", str(self.dir)),
                  patch.object(providers, "PROVIDERS", providers.PROVIDERS + [FAKE]),
                  patch.object(tp.subprocess, "run")):
            started = p.start()
            self.addCleanup(p.stop)
        self.run = started
        self.run.return_value.returncode = 1
        self.run.return_value.stdout = ""

    def test_environment_variable_named_by_the_table_wins(self):
        (self.dir / "fake.key").write_text("from_file\n")
        os.environ["FAKE_API_KEY"] = " from_env "
        self.assertEqual(tp.get_provider_key("fake"), "from_env")

    def test_key_file_named_by_the_table(self):
        (self.dir / "fake.key").write_text("from_file\n")
        self.assertEqual(tp.get_provider_key("fake"), "from_file")

    def test_keychain_service_named_by_the_table_is_last_resort(self):
        self.run.return_value.returncode = 0
        self.run.return_value.stdout = "from_chain\n"
        self.assertEqual(tp.get_provider_key("fake"), "from_chain")
        self.assertIn("FAKE_KEYCHAIN", self.run.call_args[0][0])

    def test_no_key_anywhere_and_unknown_vendor_return_none(self):
        self.assertIsNone(tp.get_provider_key("fake"))
        self.assertIsNone(tp.get_provider_key("nope"))

    def test_no_cloud_flag_returns_none_without_touching_anything(self):
        os.environ["FAKE_API_KEY"] = "from_env"
        os.environ["WHISPERTYPER_NO_CLOUD"] = "1"
        self.assertIsNone(tp.get_provider_key("fake"))
        self.run.assert_not_called()
