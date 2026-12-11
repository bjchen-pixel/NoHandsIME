import unittest
from unittest.mock import MagicMock

from test_tray_refresh import FakeToggle, IDLE, make_tray, tray

LANGS = [{"id": "zh-TW", "label": "繁體中文"}, {"id": "en", "label": "English"}]
AI = dict(IDLE, mode="ai", deepseek=True, translate="en", translate_languages=[{"id": "en", "label": "英文"}],
          speak_languages=LANGS)


class SpeakLabelTests(unittest.TestCase):
    def test_menu_label_names_the_current_language(self):
        self.assertEqual(tray.speak_menu_label("en", LANGS), "說話語言：English")
        self.assertEqual(tray.speak_menu_label("zh-TW", LANGS), "說話語言：繁體中文")

    def test_unknown_or_missing_setting_shows_the_id_or_the_default(self):
        self.assertEqual(tray.speak_menu_label("fr", LANGS), "說話語言：fr")
        self.assertEqual(tray.speak_menu_label(None, LANGS), "說話語言：繁體中文")

    def test_badge_is_empty_for_zh_tw_and_the_upper_cased_id_head_otherwise(self):
        self.assertEqual(tray.speak_badge("zh-TW"), "")
        self.assertEqual(tray.speak_badge(None), "")
        self.assertEqual(tray.speak_badge("en"), "EN")
        self.assertEqual(tray.speak_badge("pt-BR"), "PT")

    def test_indicator_badge_prefers_the_spoken_language_over_translation(self):
        self.assertEqual(tray.indicator_badge({"speak": "en", "translate": "ja"}), "EN")
        self.assertEqual(tray.indicator_badge({"speak": "zh-TW", "translate": "ja"}), "JA")
        self.assertEqual(tray.indicator_badge({"translate": "ko"}), "KO")  # older backend: no speak key
        self.assertEqual(tray.indicator_badge({"speak": "zh-TW", "translate": "off"}), "")

    def test_translate_item_is_off_limits_when_not_speaking_zh_tw(self):
        data = dict(AI, speak="en")
        self.assertEqual(tray.translate_item_state(data), ("翻譯輸出（說English時不適用）", False))

    def test_translate_item_is_unchanged_when_speaking_zh_tw_or_unreported(self):
        self.assertEqual(tray.translate_item_state(dict(AI, speak="zh-TW")), ("翻譯輸出：翻成英文", True))
        self.assertEqual(tray.translate_item_state(AI), ("翻譯輸出：翻成英文", True))
        self.assertEqual(tray.translate_item_state(dict(AI, mode="raw")),
                         ("翻譯輸出（需選 AI 整理並允許 AI 潤飾）", False))


class SpeakRefreshTests(unittest.TestCase):
    def make(self):
        t = make_tray()
        t.speak = MagicMock()
        t.translate = MagicMock()
        t.speak_items = {"zh-TW": FakeToggle(), "en": FakeToggle()}
        t.translate_items = {"en": FakeToggle(), "off": FakeToggle()}
        t.build_speak_rows = MagicMock()
        t.build_translate_rows = MagicMock()
        return t

    def test_refresh_labels_and_checks_the_current_language(self):
        t = self.make()
        t.refresh(dict(AI, speak="en"))
        t.speak.set_label.assert_called_with("說話語言：English")
        self.assertTrue(t.speak_items["en"].active)
        t.build_speak_rows.assert_called_once_with(LANGS)

    def test_refresh_greys_the_translate_item_for_another_spoken_language(self):
        t = self.make()
        t.refresh(dict(AI, speak="en", translate="ja"))
        t.translate.set_label.assert_called_with("翻譯輸出（說English時不適用）")
        t.translate.set_sensitive.assert_called_with(False)
        self.assertTrue(t.indicator.set_label.call_args[0][0].endswith(" · EN"))

    def test_zh_tw_refresh_keeps_the_translate_item_and_badge(self):
        t = self.make()
        t.refresh(dict(AI, speak="zh-TW"))
        t.translate.set_label.assert_called_with("翻譯輸出：翻成英文")
        t.translate.set_sensitive.assert_called_with(True)
        self.assertTrue(t.indicator.set_label.call_args[0][0].endswith(" · EN"))  # the translate badge, as before

    def test_selecting_a_language_sends_the_command(self):
        t = self.make()
        t.command = MagicMock()
        t.syncing = False
        t.speak_changed(FakeToggle(True), "en")
        t.command.assert_called_once_with("speak en")
        t.command.reset_mock()
        t.speak_changed(FakeToggle(False), "zh-TW")  # the row being un-checked
        t.syncing = True
        t.speak_changed(FakeToggle(True), "en")  # a refresh moving the radio
        t.command.assert_not_called()


if __name__ == "__main__":
    unittest.main()
