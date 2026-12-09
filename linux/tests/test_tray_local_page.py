"""E8b: what the Linux local-model page asks the daemon (local-models / local-set / local-test).
GTK widgets are not built; these are the plain functions behind them."""
import json
import unittest

from test_tray_refresh import tray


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
        return [json.loads(c.split(" ", 2)[2]) for c, _ in self.sent if c.startswith(name + " ")]


class DetectTests(unittest.TestCase):
    def test_detection_asks_for_the_vendor_and_returns_what_is_running_and_saved(self):
        daemon = FakeDaemon(**{"local-models": {"running": True, "models": ["a", "b"], "model": "b"}})
        self.assertEqual(tray.local_page_detect("ollama", daemon),
                         {"running": True, "models": ["a", "b"], "model": "b"})
        self.assertEqual(daemon.sent[0][0], "local-models ollama")
        self.assertGreater(daemon.sent[0][1], 5)  # the daemon probes every model; allow it time

    def test_an_unreachable_or_garbled_daemon_reads_as_not_running(self):
        nothing = {"running": False, "models": [], "model": ""}

        def down(command, timeout=1):
            raise OSError("no socket")
        self.assertEqual(tray.local_page_detect("lmstudio", down), nothing)
        self.assertEqual(tray.local_page_detect("lmstudio", FakeDaemon(**{"local-models": "not json"})), nothing)
        self.assertEqual(tray.local_page_detect("lmstudio", FakeDaemon(**{"local-models": {"running": True}})), nothing)


class DetectFilterTests(unittest.TestCase):
    def test_model_ids_that_are_not_text_are_dropped(self):
        daemon = FakeDaemon(**{"local-models": {"running": True, "models": ["a", 5, None, ["x"], "b"], "model": "a"}})
        self.assertEqual(tray.local_page_detect("ollama", daemon)["models"], ["a", "b"])


class TestButtonTests(unittest.TestCase):
    def test_the_test_sends_the_chosen_model_and_waits_longer_than_the_30_second_polish_limit(self):
        daemon = FakeDaemon(**{"local-test": {"ok": True, "message": "我們明天開會。"}})
        self.assertEqual(tray.local_test("ollama", "llama3", daemon), (True, "我們明天開會。"))
        self.assertEqual(daemon.bodies("local-test"), [{"model": "llama3"}])
        self.assertEqual(daemon.sent[0][0].split(" ")[:2], ["local-test", "ollama"])
        self.assertGreater(daemon.sent[0][1], 30)

    def test_failures_come_back_as_they_are_and_a_silent_daemon_is_a_message(self):
        daemon = FakeDaemon(**{"local-test": {"ok": False, "message": "模型沒有回應"}})
        self.assertEqual(tray.local_test("ollama", "m", daemon), (False, "模型沒有回應"))

        def down(command, timeout=1):
            raise OSError("no socket")
        self.assertEqual(tray.local_test("ollama", "m", down), (False, "語音服務沒有回應，請稍後再試。"))
        self.assertEqual(tray.local_test("ollama", "m", FakeDaemon(**{"local-test": "oops"})),
                         (False, "語音服務回應無法讀取。"))


class SaveTests(unittest.TestCase):
    def test_a_successful_save_stores_the_model_then_selects_the_vendor_as_polish(self):
        daemon = FakeDaemon()
        self.assertEqual(tray.local_save("lmstudio", "qwen3", daemon), (True, ""))
        self.assertEqual([c for c, _ in daemon.sent], ['local-set lmstudio {"model": "qwen3"}', "polish lmstudio"])

    def test_a_refused_model_selects_nothing_and_shows_the_daemons_message(self):
        daemon = FakeDaemon(**{"local-set": {"ok": False, "message": "模型名稱不可為空"}})
        self.assertEqual(tray.local_save("ollama", "", daemon), (False, "模型名稱不可為空"))
        self.assertEqual([c.split(" ")[0] for c, _ in daemon.sent], ["local-set"])

    def test_a_silent_daemon_is_a_message_not_an_exception(self):
        def down(command, timeout=1):
            raise OSError("no socket")
        self.assertEqual(tray.local_save("ollama", "m", down), (False, "語音服務沒有回應，請稍後再試。"))


if __name__ == "__main__":
    unittest.main()
