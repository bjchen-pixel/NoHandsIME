import os
os.environ["WHISPERTYPER_NO_CLOUD"] = "1"  # 測試不連 DeepSeek
import io
import json
import unittest
from unittest.mock import patch
from text_processing import clean_filler_words, fix_punctuation, to_traditional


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


if __name__ == '__main__':
    unittest.main()
