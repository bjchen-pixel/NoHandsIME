import unittest
from unittest.mock import patch

import languages


class SpokenLanguageTests(unittest.TestCase):
    def test_default_is_traditional_chinese_with_whisper_code_zh(self):
        self.assertEqual(languages.DEFAULT, "zh-TW")
        entry = languages.parse(None)
        self.assertEqual((entry.id, entry.label, entry.whisper), ("zh-TW", "繁體中文", "zh"))

    def test_english_entry_is_found_with_whisper_code_en(self):
        for value in ("en", " EN "):
            entry = languages.parse(value)
            self.assertEqual((entry.id, entry.label, entry.whisper), ("en", "English", "en"))

    def test_known_id_is_found_ignoring_case_and_spaces(self):
        fake = languages.Spoken("xx-YY", "Fake", "xx")
        with patch.object(languages, "SPOKEN", languages.SPOKEN + (fake,)):
            for value in ("xx-YY", "xx-yy", " XX-yy \n"):
                self.assertEqual(languages.parse(value).whisper, "xx", repr(value))

    def test_missing_empty_and_unknown_values_fall_back_to_default(self):
        for value in (None, "", "   ", "xx", "fr", 5, ["zh-TW"]):
            self.assertEqual(languages.parse(value).id, languages.DEFAULT, repr(value))
