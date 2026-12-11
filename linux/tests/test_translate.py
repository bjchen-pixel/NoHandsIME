import json
import os
import unittest
from unittest.mock import MagicMock, patch

import test_key_rejected
from test_tray_refresh import tray
from test_status_asr import SocketBase, vt

import translation  # on sys.path once voicetyper is loaded


class TranslateSettingTests(SocketBase):
    def test_reads_language_codes_and_treats_everything_else_as_off(self):
        self.assertIsNone(vt.get_translate())
        for code in ("en", "ja", "ko"):
            vt.write_conf({"translate": code})
            self.assertEqual(vt.get_translate(), code)
        vt.write_conf({"translate": " EN "})
        self.assertEqual(vt.get_translate(), "en")
        for value in ("off", "fr", ""):
            vt.write_conf({"translate": value})
            self.assertIsNone(vt.get_translate(), value)


class TranslateCommandTests(SocketBase):
    def test_valid_values_are_written_and_keep_other_keys(self):
        vt.write_conf({"mode": "raw", "asr": "local"})
        for value in ("en", "ja", "ko", "off"):
            self.assertEqual(self.daemon.handle("translate " + value), "ok")
            self.assertEqual(vt.read_conf()["translate"], value)
        self.assertEqual(vt.read_conf()["mode"], "raw")
        self.assertEqual(vt.read_conf()["asr"], "local")

    def test_other_values_are_an_error_and_change_nothing(self):
        vt.write_conf({"translate": "ja"})
        for bad in ("translate fr", "translate ", "translate EN", "translate en ja"):
            self.assertEqual(self.daemon.handle(bad), "error", bad)
        self.assertEqual(vt.read_conf(), {"translate": "ja"})


class StatusJsonTranslateTests(SocketBase):
    def test_status_reports_current_language_and_menu_list(self):
        self.assertEqual(self.status()["translate"], "off")
        self.daemon.handle("translate ko")
        status = self.status()
        self.assertEqual(status["translate"], "ko")
        self.assertEqual(status["translate_languages"], [
            {"id": "en", "label": "英文"}, {"id": "ja", "label": "日文"}, {"id": "ko", "label": "韓文"}])

    def test_hand_edited_unknown_value_is_reported_as_off(self):
        vt.write_conf({"translate": "fr"})
        self.assertEqual(self.status()["translate"], "off")


ZH = "我明天開會討論預算"
EN = "I have a meeting tomorrow to discuss the budget."


class ProcessTextTranslateTests(SocketBase):
    def setUp(self):
        super().setUp()
        with open(self.keyfile, "w") as handle:
            handle.write("gsk_test\n")
        self.calls = []

    def run_text(self, text, reply, mode="ai", **kwargs):
        def fake_groq(sent, key, **kw):
            self.calls.append((sent, kw))
            return reply
        info = {}
        with patch.object(vt.cloud_polish, "groq_polish", fake_groq):
            out = vt.process_text(text, mode, lambda t: t.strip(), info=info, **kwargs)
        return out, info

    def test_translate_sends_the_translation_and_reports_it(self):
        (text, warning), info = self.run_text(ZH, EN, translate="en")
        self.assertEqual((text, warning), (EN, None))
        self.assertEqual(self.calls[0][1].get("translate"), "en")
        self.assertEqual((info["translate"], info["translated"]), ("en", True))

    def test_failed_translation_returns_chinese_with_the_failed_warning(self):
        (text, warning), info = self.run_text(ZH, None, translate="en")
        self.assertEqual((text, warning), (ZH, translation.FAILED_WARNING))
        self.assertEqual((info["translate"], info["translated"]), ("en", False))

    def test_short_input_is_translated_too(self):
        (text, _), info = self.run_text("好的", "OK", translate="en")
        self.assertEqual((text, info["translated"]), ("OK", True))

    def test_without_translate_nothing_changes(self):
        (text, warning), info = self.run_text(ZH, "我明天開會討論預算。")
        self.assertEqual((text, warning), ("我明天開會討論預算。", None))
        self.assertNotIn("translate", self.calls[0][1])
        self.assertEqual((info["translate"], info["translated"]), (None, False))
        (short, _), _ = self.run_text("好的", "OK")
        self.assertEqual(short, "好的")

    def test_ai_switched_off_sends_chinese_announces_failure_and_is_not_translated(self):
        vt.write_conf({"deepseek": "off"})
        (text, warning), info = self.run_text(ZH, EN, translate="en")
        self.assertEqual((text, warning), (ZH, translation.FAILED_WARNING))
        self.assertEqual((info["translate"], info["translated"]), ("en", False))
        self.assertEqual(self.calls, [])

    def test_deepseek_translates_through_the_table_entry_not_the_legacy_wrapper(self):
        from test_polish_factory import Recorder
        vt.write_conf({"polish": "deepseek"})
        with open(os.path.join(os.path.dirname(self.keyfile), "deepseek.key"), "w") as handle:
            handle.write("sk-ds-test\n")
        rec = Recorder(EN)
        info = {}
        with patch.object(vt, "ai_clean", side_effect=AssertionError("legacy wrapper used")), \
                patch("urllib.request.urlopen", rec):
            text, warning = vt.process_text(ZH, "ai", lambda t: t.strip(), info=info, translate="en")
        self.assertEqual((text, warning, info["translated"]), (EN, None, True))
        self.assertEqual(rec.request.get_header("Authorization"), "Bearer sk-ds-test")
        sent = json.loads(rec.request.data.decode())["messages"][0]["content"]
        self.assertEqual(sent, translation.build_prompt("en", None))

    def test_raw_and_clean_never_translate(self):
        for mode in ("raw", "clean"):
            (text, warning), info = self.run_text(ZH, EN, mode=mode, translate="en")
            self.assertEqual(info["translated"], False, mode)
            self.assertNotEqual(text, EN)
        self.assertEqual(self.calls, [])


class _WorkTranslate(test_key_rejected.WorkKeyRejectedTests):
    """Daemon.work() end to end; Groq polish is faked (the base class' tests are not inherited)."""

    def groq_polish(self, reply):
        def fake(text, key, **kwargs):
            self.polish_calls.append(kwargs)
            return reply
        return patch.object(vt.cloud_polish, "groq_polish", fake)

    def setUp(self):
        super().setUp()
        self.polish_calls = []
        self.daemon.transcribe_local = MagicMock(return_value={"text": ZH})
        self.conf["asr"] = "local"


for _name in [n for n in dir(test_key_rejected.WorkKeyRejectedTests) if n.startswith("test_")]:
    setattr(_WorkTranslate, _name, None)


class WorkTranslateTests(_WorkTranslate):
    def test_setting_is_read_each_sentence_and_the_translation_is_delivered(self):
        self.conf["translate"] = "en"
        with self.groq_polish(EN):
            self.daemon.work()
            self.conf["translate"] = "off"
        self.daemon.output.assert_called_with(EN, warning=None)
        self.assertEqual(self.polish_calls[0].get("translate"), "en")
        self.assertEqual(self.daemon.last_summary["translated"], True)
        with self.groq_polish("我明天開會討論預算。"):
            self.daemon.work()
        self.daemon.output.assert_called_with("我明天開會討論預算。", warning=None)
        self.assertNotIn("translated", self.daemon.last_summary)

    def test_the_last_summary_carries_the_delivered_text_for_the_tray_copy_row(self):
        self.conf["translate"] = "en"
        with self.groq_polish(EN):
            self.daemon.work()
        self.assertEqual(self.daemon.last_summary["text"], self.daemon.output.call_args.args[0])

    def test_failed_translation_delivers_chinese_then_notifies(self):
        self.conf["translate"] = "en"
        order = []
        self.daemon.output = MagicMock(side_effect=lambda *a, **k: order.append("output") or "done")
        self.notify.side_effect = lambda *a, **k: order.append("notify")
        with self.groq_polish(None):
            self.daemon.work()
        self.daemon.output.assert_called_with(ZH, warning=translation.FAILED_WARNING)
        self.assertEqual(order, ["output", "notify"])
        title, body = self.notify.call_args.args[:2]
        self.assertIn("翻譯失敗，已送出中文", title + body)
        self.assertEqual(self.daemon.last_summary["translated"], False)

    def test_other_warnings_still_do_not_notify(self):
        self.conf["translate"] = "off"
        with self.groq_polish(None):
            self.daemon.work()
        self.assertEqual(self.notify.call_count, 0)


class TrayLabelTests(unittest.TestCase):
    def test_tray_text_comes_from_the_status_json_value(self):
        self.assertEqual(tray.translate_menu_label("en"), "翻譯輸出：翻成英文")
        self.assertEqual(tray.translate_menu_label("off"), "翻譯輸出：關閉")
        self.assertEqual(tray.translate_badge("ja"), "JA")
        self.assertEqual(tray.translate_badge("off"), "")
        self.assertEqual(tray.translate_badge(None), "")


if __name__ == "__main__":
    unittest.main()
