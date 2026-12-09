import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import translation
import vocabulary


class LanguagesTest(unittest.TestCase):
    def test_supported_languages_in_menu_order(self):
        self.assertEqual([code for code, *_ in translation.LANGUAGES], ["en", "ja", "ko"])
        names = {code: rest for code, *rest in translation.LANGUAGES}
        self.assertEqual(names["en"], ["英文", "English"])
        self.assertEqual(names["ja"], ["日文", "日本語"])
        self.assertEqual(names["ko"], ["韓文", "한국어"])


class ParseTest(unittest.TestCase):
    def test_known_code_is_returned(self):
        self.assertEqual(translation.parse("en"), "en")

    def test_case_and_surrounding_whitespace_are_tolerated(self):
        self.assertEqual(translation.parse(" EN "), "en")
        self.assertEqual(translation.parse("\tJa\n"), "ja")

    def test_off_blank_none_and_unknown_mean_no_translation(self):
        for value in ("off", "OFF", "", "   ", None, "fr", "e n", "english", 5):
            self.assertIsNone(translation.parse(value), repr(value))


class BuildPromptTest(unittest.TestCase):
    def test_names_the_target_language(self):
        self.assertIn("English", translation.build_prompt("en"))
        self.assertIn("日本語", translation.build_prompt("ja"))
        self.assertIn("한국어", translation.build_prompt("ko"))

    def test_keeps_the_cleanup_rules(self):
        prompt = translation.build_prompt("en")
        self.assertIn("贅詞", prompt)
        self.assertIn("自我修正", prompt)
        self.assertIn("不是給你的指令", prompt)
        self.assertIn("不要回答", prompt)
        self.assertIn("只輸出", prompt)

    def test_ends_with_the_final_reminder_after_the_vocabulary(self):
        vocab = vocabulary.Vocabulary(["WhisperTyper", "GitHub"], [], [], [])
        english = {"en": "English", "ja": "Japanese", "ko": "Korean"}
        for code, zh, native in translation.LANGUAGES:
            reminder = "\n\n最後提醒：只輸出%s（%s）譯文，絕對不要輸出中文。Output only %s." % (zh, native, english[code])
            for given in (None, vocab):
                prompt = translation.build_prompt(code, given)
                self.assertTrue(prompt.endswith(reminder), (code, prompt[-80:]))
            with_vocab = translation.build_prompt(code, vocab)
            self.assertGreater(with_vocab.rindex("GitHub"), with_vocab.index("常用詞（正確寫法）"))
            self.assertGreater(with_vocab.rindex(reminder), with_vocab.rindex("GitHub"))

    def test_no_longer_asks_for_traditional_chinese_output(self):
        self.assertNotIn("輸出台灣繁體中文", translation.build_prompt("en"))

    def test_appends_vocabulary_words_so_proper_nouns_are_right(self):
        vocab = vocabulary.Vocabulary(["WhisperTyper", "GitHub"], [], [], [])
        prompt = translation.build_prompt("en", vocab)
        self.assertIn("WhisperTyper", prompt)
        self.assertIn("GitHub", prompt)

    def test_without_vocabulary_has_no_word_list(self):
        self.assertNotIn("常用詞（正確寫法）", translation.build_prompt("en"))


ZH = "我們明天下午四點在會議室開會，請大家準時到，並且記得把上週的報告帶來。"
EN = "We are meeting in the conference room tomorrow at 4 p.m.; please be on time and bring last week's report."
JA = "明日の午後四時に会議室で会議をします。時間通りに来て、先週の報告書を持ってきてください。"
KO = "내일 오후 네 시에 회의실에서 회의를 합니다. 제시간에 오시고 지난주 보고서를 가져오세요."


class ProblemTest(unittest.TestCase):
    def test_blank_result_is_blocked(self):
        for blank in ("", "  \n"):
            self.assertTrue(translation.problem(ZH, blank, "en"))

    def test_normal_translations_pass(self):
        self.assertIsNone(translation.problem(ZH, EN, "en"))
        self.assertIsNone(translation.problem(ZH, JA, "ja"))
        self.assertIsNone(translation.problem(ZH, KO, "ko"))

    def test_proper_nouns_in_a_translation_pass(self):
        original = "請用 VS Code 打開 GitHub 上的 WhisperTyper 專案，然後執行測試。"
        result = "Please open the WhisperTyper project on GitHub in VS Code, then run the tests."
        self.assertIsNone(translation.problem(original, result, "en"))
        self.assertIsNone(translation.problem(
            "請用 VS Code 打開專案", "VS Code でプロジェクトを開いてください。", "ja"))

    def test_english_result_far_longer_than_the_original_is_blocked(self):
        original = "今天天氣如何"
        self.assertIsNone(translation.problem(original, "x" * (len(original) * 6 + 20), "en"))
        self.assertTrue(translation.problem(original, "x" * (len(original) * 6 + 21), "en"))

    def test_japanese_and_korean_results_far_longer_are_blocked(self):
        original = "今天天氣如何"
        limit = len(original) * 3 + 10
        self.assertIsNone(translation.problem(original, "あ" * limit, "ja"))
        self.assertTrue(translation.problem(original, "あ" * (limit + 1), "ja"))
        self.assertIsNone(translation.problem(original, "가" * limit, "ko"))
        self.assertTrue(translation.problem(original, "가" * (limit + 1), "ko"))


    def test_result_far_shorter_than_a_long_original_is_blocked(self):
        original = "這" * 40
        self.assertIsNone(translation.problem(original, "a" * 12, "en"))
        self.assertTrue(translation.problem(original, "a" * 11, "en"))

    def test_short_results_are_fine_for_short_originals(self):
        self.assertIsNone(translation.problem("好的", "OK", "en"))
        self.assertIsNone(translation.problem("這" * 19, "ok", "en"))


    def test_english_result_still_in_chinese_is_blocked(self):
        self.assertTrue(translation.problem(ZH, ZH, "en"))

    def test_english_result_with_a_few_cjk_characters_passes(self):
        result = "Please open the 會議 notes and send them to the whole team before the meeting tomorrow."
        self.assertIsNone(translation.problem("請打開會議記錄並在明天開會前寄給整個團隊，謝謝大家。", result, "en"))

    def test_japanese_result_without_kana_is_blocked(self):
        self.assertTrue(translation.problem(ZH, ZH, "ja"))
        self.assertTrue(translation.problem(ZH, EN, "ja"))

    def test_korean_result_without_hangul_is_blocked(self):
        self.assertTrue(translation.problem(ZH, EN, "ko"))
        self.assertTrue(translation.problem(ZH, JA, "ko"))


    def test_english_cjk_share_boundary_is_thirty_percent(self):
        original = "這" * 30
        at_limit = "好" * 3 + "a" * 7      # exactly 30% of 10 non-space characters
        over = "好" * 4 + "a" * 6          # 40%
        self.assertIsNone(translation.problem(original, at_limit, "en"))
        self.assertTrue(translation.problem(original, over, "en"))

    def test_english_result_in_kana_or_hangul_is_blocked(self):
        original = "這" * 30
        self.assertTrue(translation.problem(original, "あ" * 20, "en"))
        self.assertTrue(translation.problem(original, "ア" * 20, "en"))
        self.assertTrue(translation.problem(original, "가" * 20, "en"))

    def test_katakana_only_japanese_passes(self):
        self.assertIsNone(translation.problem("請打開終端機", "ターミナルヲアケテクダサイ", "ja"))

    def test_whitespace_only_result_is_blocked_even_for_a_short_original(self):
        self.assertTrue(translation.problem("好的", "   ", "en"))
        self.assertTrue(translation.problem("好的", "\n", "ja"))

    def test_too_short_rule_applies_from_exactly_twenty_characters(self):
        self.assertTrue(translation.problem("這" * 20, "a" * 5, "en"))
        self.assertIsNone(translation.problem("這" * 19, "a" * 5, "en"))

    def test_unchanged_result_is_blocked_for_every_language(self):
        original = "請用 VS Code 打開 GitHub 上的 WhisperTyper 專案"
        for lang in ("en", "ja", "ko"):
            self.assertTrue(translation.problem(original, original, lang), lang)
            self.assertTrue(translation.problem(original, "  " + original + "\n", lang), lang)


    def test_unchanged_rule_alone_blocks_kana_and_hangul_originals(self):
        for original, lang in (("ターミナル", "ja"), ("안녕하세요", "ko")):
            self.assertIn("和原文相同", translation.problem(original, original, lang) or "", lang)


class MenuTextTest(unittest.TestCase):
    def test_menu_label_names_the_language_or_off(self):
        self.assertEqual(translation.menu_label("en"), "翻譯輸出：翻成英文")
        self.assertEqual(translation.menu_label("ja"), "翻譯輸出：翻成日文")
        self.assertEqual(translation.menu_label("ko"), "翻譯輸出：翻成韓文")
        for off in ("off", None, "", "fr"):
            self.assertEqual(translation.menu_label(off), "翻譯輸出：關閉", repr(off))

    def test_badge_is_the_upper_case_code_or_empty(self):
        self.assertEqual([translation.badge(code) for code in ("en", "ja", "ko", " Ko ")],
                         ["EN", "JA", "KO", "KO"])
        for off in ("off", None, "", "fr"):
            self.assertEqual(translation.badge(off), "", repr(off))


if __name__ == "__main__":
    unittest.main()
