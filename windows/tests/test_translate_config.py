import unittest

import whispertyper_win  # noqa: F401
from whispertyper_win import config

from tests.test_config import HomeTestCase


class TranslateConfigTests(HomeTestCase):
    def test_default_and_unknown_values_mean_no_translation(self):
        self.assertIsNone(config.get_translate())
        for text in ('translate=off\n', 'translate=fr\n', 'translate=\n', 'mode=raw\n'):
            self.write_config(text)
            self.assertIsNone(config.get_translate(), text)

    def test_language_codes_are_read_case_insensitively(self):
        for raw, expected in (('en', 'en'), ('JA', 'ja'), (' ko ', 'ko')):
            self.write_config('translate=%s\n' % raw)
            self.assertEqual(config.get_translate(), expected)

    def test_set_translate_persists_and_preserves_other_settings(self):
        self.write_config('mode=clean\n')
        for value, expected in (('en', 'en'), ('ja', 'ja'), ('ko', 'ko'), ('off', None)):
            config.set_translate(value)
            self.assertEqual(config.get_translate(), expected)
        self.assertEqual(config.get_mode(), 'clean')

    def test_set_translate_rejects_unknown_values_and_changes_nothing(self):
        self.write_config('translate=ja\n')
        for bad in ('fr', 'EN', '', None, 5):
            with self.assertRaises(ValueError):
                config.set_translate(bad)
        self.assertEqual(config.get_translate(), 'ja')


class TranslateMenuTextTests(unittest.TestCase):
    def test_menu_label_and_tooltip_badge_follow_the_setting(self):
        self.assertEqual(config.translate_menu_label('en'), '翻譯輸出：翻成英文')
        self.assertEqual(config.translate_menu_label(None), '翻譯輸出：關閉')
        self.assertEqual(config.translate_menu_label('off'), '翻譯輸出：關閉')
        self.assertEqual(config.translate_badge('ja'), 'JA')
        self.assertEqual(config.translate_badge(None), '')


if __name__ == '__main__':
    unittest.main()
