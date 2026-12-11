import os
os.environ["WHISPERTYPER_NO_CLOUD"] = "1"  # 測試不連 DeepSeek
import io
import json
import unittest
import languages
from unittest.mock import patch
from text_processing import clean_fillers, clean_filler_words, fix_punctuation, normalize_text, to_traditional


class ProcessingTests(unittest.TestCase):
    def test_clean_keeps_meaningful_words(self):
        text = '那個人就是說明文件的作者，預算 3.5 萬，不要改成 5 萬。'
        self.assertEqual(clean_filler_words(text), text)
        self.assertEqual(clean_filler_words('嗯，呃，那個，明天討論 API。'), '明天討論 API。')


class PunctuationStabilityTests(unittest.TestCase):
    def test_runs_of_ascii_punctuation_next_to_cjk_convert_in_one_pass(self):
        self.assertEqual(fix_punctuation("然後...我想"), "然後。。。我想")
        self.assertEqual(fix_punctuation("好,,a"), "好，，a")
        self.assertEqual(fix_punctuation("中!?"), "中！？")

    def test_fix_punctuation_is_idempotent_and_leaves_non_cjk_alone(self):
        for text in ("然後...我想", "好,,a", "中!?", "3.14", "a.b/c", "Hi, 你好", "OK!!", "!", "預算3.5萬,好"):
            once = fix_punctuation(text)
            self.assertEqual(fix_punctuation(once), once, text)
        for text in ("3.14", "a.b/c", "OK!!", "Hi, there."):
            self.assertEqual(fix_punctuation(text), text)
        self.assertEqual(fix_punctuation("Hi, 你好"), "Hi, 你好")


class PunctuationLoopBoundTests(unittest.TestCase):
    def test_a_broken_stop_condition_cannot_hang_fix_punctuation(self):
        calls = []

        def never_settles(pattern, repl, text, *a, **k):
            calls.append(1)
            if len(calls) > 1000:
                raise AssertionError("fix_punctuation kept looping")
            return text + "x"
        with patch("text_processing.re.sub", never_settles):
            try:
                fix_punctuation("好,好")
            except AssertionError as error:
                self.fail(str(error))


class TraditionalConversionTests(unittest.TestCase):
    def test_taiwan_phrases_are_used_except_for_the_exception_table(self):
        self.assertEqual(to_traditional("权限"), "權限")
        self.assertEqual(to_traditional("全局"), "全局")
        self.assertEqual(to_traditional("软件和网络"), "軟體和網路")
        self.assertEqual(to_traditional("设置"), "設定")
        self.assertEqual(to_traditional("台湾"), "台灣")

    def test_already_traditional_keep_words_are_preserved(self):
        for word in (
            "萬里長城", "千里之行", "十二公里", "五英里", "鄰里活動", "回到故里", "鄉里", "里程碑",
            "干擾", "干預", "干涉", "若干", "干貝", "化干戈為玉帛", "天干地支",
            "丑時", "濃郁", "咸豐", "演算法", "丑角", "毫不相干",
        ):
            with self.subTest(word=word):
                self.assertEqual(to_traditional(word), word)

    def test_simplified_and_mainland_terms_still_convert_to_taiwan_traditional(self):
        self.assertEqual(to_traditional("软件"), "軟體")
        self.assertEqual(to_traditional("设置"), "設定")
        self.assertEqual(to_traditional("网络"), "網路")
        self.assertEqual(to_traditional("万里长城"), "萬里長城")
        self.assertEqual(to_traditional("干扰"), "干擾")
        self.assertEqual(to_traditional("軟件設置"), "軟體設定")

    def test_mixed_traditional_and_simplified_preserves_keep_words_and_converts_rest(self):
        self.assertEqual(to_traditional("萬里長城真的很长"), "萬里長城真的很長")
        self.assertEqual(to_traditional("干擾很大，网络不好"), "干擾很大，網路不好")

    def test_homograph_typos_in_traditional_sentences_are_still_corrected(self):
        self.assertEqual(to_traditional("抽屜里"), "抽屜裡")
        self.assertEqual(to_traditional("你在干嘛"), "你在幹嘛")
        self.assertEqual(to_traditional("這湯太咸了"), "這湯太鹹了")
        self.assertEqual(to_traditional("心里"), "心裡")
        self.assertEqual(to_traditional("三公里面積"), "三公里面積")
        self.assertEqual(to_traditional("家里長輩"), "家裡長輩")

    def test_input_containing_private_use_area_characters_is_not_corrupted(self):
        pua_text = "\ue000软件\ue001萬里"
        result = to_traditional(pua_text)
        self.assertTrue(result.startswith("\ue000軟體\ue001"))
        self.assertNotIn("\ue002", result)

    def test_extra_keep_merges_with_builtin_and_longer_phrases_take_precedence(self):
        self.assertEqual(to_traditional("游錫堃"), "遊錫堃")
        self.assertEqual(to_traditional("萬里長征"), "萬里長徵")
        self.assertEqual(
            to_traditional("游錫堃討論萬里長征與网络建設", extra_keep=["游錫堃", "萬里長征"]),
            "游錫堃討論萬里長征與網路建設",
        )
        self.assertEqual(normalize_text("游錫堃.", extra_keep=["游錫堃"]), "游錫堃。")

    def test_empty_or_single_char_extra_keep_behaves_like_v1(self):
        self.assertEqual(to_traditional("萬里長城與抽屜里", extra_keep=()), "萬里長城與抽屜裡")
        self.assertEqual(to_traditional("抽屜里", extra_keep=["里", ""]), "抽屜裡")


if __name__ == '__main__':
    unittest.main()


class SpokenNormalizeTests(unittest.TestCase):
    EN = languages.parse("en")
    ZH = languages.parse("zh-TW")

    def test_english_is_not_converted_to_traditional_chinese(self):
        self.assertEqual(normalize_text("open 软件 now", spoken=self.EN), "open 软件 now")

    def test_english_punctuation_stays_halfwidth_and_untouched(self):
        for text in ("Hello, world.", "Wait... what?!", "It costs $3.50; really: yes.", "e.g. a.m. 10:30"):
            self.assertEqual(normalize_text(text, spoken=self.EN), text)

    def test_english_surrounding_whitespace_is_trimmed_and_empty_stays_empty(self):
        self.assertEqual(normalize_text("  Hello.\n", spoken=self.EN), "Hello.")
        self.assertEqual(normalize_text("", spoken=self.EN), "")

    def test_traditional_chinese_entry_normalizes_exactly_as_before(self):
        for text in ("软件,你好.", "游錫堃.", "萬里长征!"):
            self.assertEqual(normalize_text(text, spoken=self.ZH), normalize_text(text))
        self.assertEqual(normalize_text("软件,你好.", spoken=self.ZH), "軟體，你好。")


class EnglishFillerTests(unittest.TestCase):
    EN = languages.parse("en")

    def clean(self, text):
        return clean_fillers(text, self.EN)

    def test_filler_at_the_start_and_in_the_middle_is_removed_with_its_commas(self):
        self.assertEqual(self.clean("Um, I have a meeting at four."), "I have a meeting at four.")
        self.assertEqual(self.clean("I wanted, um, to say thanks."), "I wanted to say thanks.")
        self.assertEqual(self.clean("I think um the plan works."), "I think the plan works.")
        self.assertEqual(self.clean("It works, uh."), "It works.")

    def test_every_listed_filler_goes_in_any_letter_case(self):
        for word in ("um", "uh", "er", "erm", "ah", "hmm", "Um", "UH", "Hmm", "ERM"):
            self.assertEqual(self.clean("So %s we start." % word), "So we start.", word)

    def test_traditional_chinese_entry_cleans_exactly_like_the_chinese_cleaner(self):
        for text in ("嗯，呃，那個，明天討論 API。", "那個人就是說明文件的作者，預算 3.5 萬。", "um, hello"):
            self.assertEqual(clean_fillers(text, languages.parse("zh-TW")), clean_filler_words(text))
            self.assertEqual(clean_fillers(text), clean_filler_words(text))

    def test_words_that_merely_contain_a_filler_and_risky_words_are_kept(self):
        for text in ("The umbrella is in the hummus shop.", "Ahmed said uh-huh and uh-oh.", "Her error was minor.",
                     "To err is human.", "It was like, you know, so well done.", "Wait... what? 3.5, ok!"):
            self.assertEqual(self.clean(text), text)

    def test_a_filler_that_is_a_sentence_of_its_own_disappears_and_the_next_one_stays_capitalized(self):
        self.assertEqual(self.clean("Yes. Um. Then we ship."), "Yes. Then we ship.")
        self.assertEqual(self.clean("Yes. Um, then we ship."), "Yes. Then we ship.")
        self.assertEqual(self.clean("Um, the plan works."), "The plan works.")
        self.assertEqual(self.clean("um the plan works."), "the plan works.")

    def test_only_fillers_leaves_nothing(self):
        self.assertEqual(self.clean("Um, uh."), "")
