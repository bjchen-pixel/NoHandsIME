"""E7b: what the Linux custom page asks the daemon (custom-get / custom-set / custom-test) and how it
handles the key file. GTK widgets are not built; these are the plain functions behind them."""
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import zh_ui  # noqa: F401
from test_tray_refresh import tray

import providers  # noqa: E402  (the tray module puts the repo root on sys.path)

URL = "https://api.example.com/v1"
KEY = "sk-custom-secret-123"


class FakeDaemon:
    """Records (command, timeout) and answers from a table keyed by command name."""
    def __init__(self, **replies):
        self.replies, self.sent = replies, []

    def __call__(self, command, timeout=1):
        self.sent.append((command, timeout))
        name = command.split(" ", 1)[0]
        reply = self.replies.get(name, {"ok": True, "message": ""})
        return reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)

    def bodies(self, name):
        return [json.loads(c.split(" ", 1)[1]) for c, _ in self.sent if c.startswith(name + " ")]


class StateTests(unittest.TestCase):
    def test_page_state_marks_custom_configured_only_with_both_url_and_model(self):
        daemon = FakeDaemon(**{"custom-get": {"base_url": URL, "model": "llama3", "has_key": True}})
        self.assertEqual(tray.custom_page_state(daemon),
                         {"base_url": URL, "model": "llama3", "has_key": True, "configured": True})
        daemon = FakeDaemon(**{"custom-get": {"base_url": URL, "model": "", "has_key": False}})
        self.assertFalse(tray.custom_page_state(daemon)["configured"])

    def test_an_unreachable_daemon_reads_as_unset(self):
        def down(command, timeout=1):
            raise OSError("no socket")
        self.assertEqual(tray.custom_page_state(down),
                         {"base_url": "", "model": "", "has_key": False, "configured": False})


class TestButtonTests(unittest.TestCase):
    def test_the_test_waits_longer_than_the_daemons_15_second_network_limit(self):
        daemon = FakeDaemon(**{"custom-test": {"ok": True, "message": "我們明天開會。"}})
        self.assertEqual(tray.custom_test(URL, "m", "", False, daemon), (True, "我們明天開會。"))
        self.assertGreater(daemon.sent[0][1], 15)

    def test_an_untouched_key_field_omits_the_key_a_typed_one_is_sent_and_a_cleared_one_is_empty(self):
        daemon = FakeDaemon()
        tray.custom_test(URL, "m", "", False, daemon)
        tray.custom_test(URL, "m", " " + KEY + " ", False, daemon)
        tray.custom_test(URL, "m", "", True, daemon)
        first, second, third = daemon.bodies("custom-test")
        self.assertNotIn("key", first)
        self.assertEqual(second["key"], KEY)
        self.assertEqual(third["key"], "")
        self.assertEqual(first["base_url"], URL)
        self.assertEqual(first["model"], "m")

    def test_the_daemons_note_and_failures_come_back_as_they_are(self):
        daemon = FakeDaemon(**{"custom-test": {"ok": False, "message": "401 金鑰被拒絕"}})
        self.assertEqual(tray.custom_test(URL, "m", "", False, daemon), (False, "401 金鑰被拒絕"))

    def test_a_missing_daemon_or_garbage_reply_is_a_failure_message_not_a_crash(self):
        def down(command, timeout=1):
            raise OSError("no socket")
        ok, message = tray.custom_test(URL, "m", "", False, down)
        self.assertFalse(ok)
        self.assertTrue(message)
        ok, message = tray.custom_test(URL, "m", "", False, FakeDaemon(**{"custom-test": "not json"}))
        self.assertFalse(ok)


class SaveTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        patcher = patch.object(tray, "CONFIG_DIR", Path(directory.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.key_file = Path(directory.name) / "custom.key"

    def test_a_save_sends_the_address_then_selects_custom_as_the_polish_vendor(self):
        daemon = FakeDaemon(**{"custom-set": {"ok": True, "message": "已儲存"}, "polish": "ok"})
        self.assertEqual(tray.custom_save(URL, "llama3", "", False, daemon), (True, ""))
        self.assertEqual(daemon.bodies("custom-set"), [{"base_url": URL, "model": "llama3"}])
        self.assertEqual([c for c, _ in daemon.sent], [daemon.sent[0][0], "polish custom"])

    def test_a_refused_address_shows_the_shared_message_and_changes_nothing_else(self):
        daemon = FakeDaemon()
        ok, message = tray.custom_save("http://x.com/v1", "m", KEY, False, daemon)
        self.assertEqual((ok, message), (False, providers.validate_custom_url("http://x.com/v1")[1]))
        self.assertEqual(daemon.sent, [])
        self.assertFalse(self.key_file.exists())
        self.key_file.write_text(KEY + "\n")
        self.assertFalse(tray.custom_save(URL, " ", "", True, daemon)[0])  # clearing must not go through
        self.assertTrue(self.key_file.exists())
        self.assertEqual(daemon.sent, [])

    def test_a_key_write_failure_changes_nothing_else(self):
        daemon = FakeDaemon()
        with patch.object(tray.cloud_asr, "save_key", side_effect=OSError("disk full")):
            ok, message = tray.custom_save(URL, "m", KEY, False, daemon)
        self.assertFalse(ok)
        self.assertNotIn(KEY, message)
        self.assertEqual(daemon.sent, [])  # no custom-set, no polish switch

    def test_the_key_is_written_before_the_address_is_sent(self):
        seen = []
        def daemon(command, timeout=1):
            seen.append((command.split(" ", 1)[0], self.key_file.exists()))
            return json.dumps({"ok": True, "message": ""})
        tray.custom_save(URL, "m", KEY, False, daemon)
        self.assertEqual(seen[0], ("custom-set", True))

    def test_a_typed_key_is_written_to_the_key_file_with_owner_only_permission(self):
        tray.custom_save(URL, "m", " " + KEY + " ", False, FakeDaemon())
        self.assertEqual(self.key_file.read_text().strip(), KEY)
        self.assertEqual(stat.S_IMODE(self.key_file.stat().st_mode), 0o600)

    def test_an_untouched_field_keeps_the_key_and_the_clear_button_deletes_it(self):
        self.key_file.write_text(KEY + "\n")
        tray.custom_save(URL, "m", "", False, FakeDaemon())
        self.assertEqual(self.key_file.read_text().strip(), KEY)
        tray.custom_save(URL, "m", "", True, FakeDaemon())
        self.assertFalse(self.key_file.exists())

    def test_clearing_when_there_is_no_key_file_is_fine(self):
        self.assertEqual(tray.custom_save(URL, "m", "", True, FakeDaemon()), (True, ""))

    def test_a_malformed_key_refuses_the_whole_save_without_echoing_it(self):
        daemon = FakeDaemon()
        ok, message = tray.custom_save(URL, "m", "has space", False, daemon)
        self.assertFalse(ok)
        self.assertNotIn("has space", message)
        self.assertEqual(daemon.sent, [])
        self.assertFalse(self.key_file.exists())

    def test_a_key_file_that_cannot_be_deleted_is_reported_not_swallowed(self):
        self.key_file.write_text(KEY + "\n")
        with patch.object(os, "remove", side_effect=OSError("locked")):
            ok, message = tray.custom_save(URL, "m", "", True, FakeDaemon())
        self.assertFalse(ok)
        self.assertNotIn(KEY, message)
        self.assertIn("金鑰", message)

    def test_an_unreachable_daemon_is_a_message(self):
        def down(command, timeout=1):
            raise OSError("no socket")
        ok, message = tray.custom_save(URL, "m", KEY, False, down)
        self.assertFalse(ok)
        self.assertTrue(message)

    def test_the_daemons_own_refusal_is_shown_as_it_is(self):
        daemon = FakeDaemon(**{"custom-set": {"ok": False, "message": "不接受"}})
        self.assertEqual(tray.custom_save(URL, "m", "", False, daemon), (False, "不接受"))


class LastSentenceLabelTests(unittest.TestCase):
    def describe(self, polish_engine):
        return tray.Tray.describe_last({"total": 1.2, "asr_engine": "local", "polish_engine": polish_engine})

    def test_a_custom_polish_engine_reads_as_the_service_and_its_model_only(self):
        self.assertEqual(self.describe("custom:llama3"), "1.2 秒（辨識 本機 · 潤飾 自訂：llama3）")
        self.assertEqual(self.describe("custom:qwen3:8b"), "1.2 秒（辨識 本機 · 潤飾 自訂：qwen3:8b）")
        self.assertEqual(self.describe("custom"), "1.2 秒（辨識 本機 · 潤飾 自訂）")

    def test_a_local_polish_engine_reads_as_the_vendor_and_its_model_only(self):
        self.assertEqual(self.describe("ollama:qwen3.5:4b"), "1.2 秒（辨識 本機 · 潤飾 Ollama：qwen3.5:4b）")
        self.assertEqual(self.describe("ollama"), "1.2 秒（辨識 本機 · 潤飾 Ollama）")
        self.assertEqual(self.describe("lmstudio:qwen3-4b"), "1.2 秒（辨識 本機 · 潤飾 LM Studio：qwen3-4b）")
        self.assertEqual(self.describe("lmstudio"), "1.2 秒（辨識 本機 · 潤飾 LM Studio）")
        self.assertEqual(self.describe("ollamax"), "1.2 秒（辨識 本機 · 潤飾 ollamax）")


if __name__ == "__main__":
    unittest.main()
