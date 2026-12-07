import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import vocabulary
from vocabulary import parse_vocabulary


class SectionTests(unittest.TestCase):
    def test_lines_before_any_section_are_reported_with_line_number(self):
        v = parse_vocabulary("stray\n# 常用詞\nChatGPT\n")
        self.assertEqual(v.words, ["ChatGPT"])
        self.assertEqual(len(v.problems), 1)
        self.assertIn("1", v.problems[0])

    def test_other_hash_lines_and_blank_lines_are_ignored(self):
        v = parse_vocabulary("# 常用詞\n\n# 這是註解\nChatGPT\n   \nClaude\n")
        self.assertEqual(v.words, ["ChatGPT", "Claude"])
        self.assertEqual(v.problems, [])


class WordsTests(unittest.TestCase):
    def test_duplicate_words_are_dropped_keeping_first(self):
        v = parse_vocabulary("# 常用詞\n  ChatGPT \nClaude\nChatGPT\n")
        self.assertEqual(v.words, ["ChatGPT", "Claude"])


class GroupTests(unittest.TestCase):
    def test_group_splits_terms_and_separates_trailing_notes(self):
        v = parse_vocabulary(
            "# 易混淆詞組\nGroq（AI 推論服務） / Grok(X 的聊天機器人)\n視窗（電腦介面）／四川\n")
        self.assertEqual(v.groups, [
            [("Groq", "AI 推論服務"), ("Grok", "X 的聊天機器人")],
            [("視窗", "電腦介面"), ("四川", "")],
        ])
        self.assertEqual(v.problems, [])

    def test_group_with_fewer_than_two_terms_is_skipped_and_reported(self):
        v = parse_vocabulary("# 易混淆詞組\n孤單（只有一個）\n")
        self.assertEqual(v.groups, [])
        self.assertEqual(len(v.problems), 1)
        self.assertIn("line 2", v.problems[0])


class CorrectionTests(unittest.TestCase):
    def test_correction_pairs_with_count_suffix_stripped(self):
        v = parse_vocabulary(
            "# 固定改正\nCyberGPD => ChatGPT（3 次）\nDeepSek=>DeepSeek(2次)\n"
            "Cloud Code => Claude Code (4 次)\n甲 => 乙\n")
        self.assertEqual(v.corrections, [
            ("CyberGPD", "ChatGPT"), ("DeepSek", "DeepSeek"),
            ("Cloud Code", "Claude Code"), ("甲", "乙")])
        self.assertEqual(v.problems, [])

    def test_malformed_correction_line_is_skipped_and_reported(self):
        v = parse_vocabulary("# 固定改正\n沒有箭頭\nA ＝> B\n")
        self.assertEqual(v.corrections, [])
        self.assertEqual(len(v.problems), 2)
        self.assertIn("line 2", v.problems[0])


class CorrectionSafetyTests(unittest.TestCase):
    def test_identical_or_empty_sides_are_rejected(self):
        v = parse_vocabulary("# 固定改正\nA => A\n => B\nC => \n")
        self.assertEqual(v.corrections, [])
        self.assertEqual(len(v.problems), 3)

    def test_wrong_side_that_is_a_listed_word_is_rejected(self):
        v = parse_vocabulary("# 常用詞\nGrok\n# 固定改正\nGrok => Groq\n")
        self.assertEqual(v.corrections, [])
        self.assertEqual(len(v.problems), 1)

    def test_wrong_side_that_is_a_group_term_is_rejected_even_if_section_comes_later(self):
        v = parse_vocabulary(
            "# 固定改正\n四川 => 視窗\nCyberGPD => ChatGPT\n"
            "# 易混淆詞組\n視窗（電腦介面） / 四川（中國省名）\n")
        self.assertEqual(v.corrections, [("CyberGPD", "ChatGPT")])
        self.assertEqual(len(v.problems), 1)
        self.assertIn("四川", v.problems[0])


class LoadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_missing_file_returns_none(self):
        self.assertIsNone(vocabulary.load_vocabulary(os.path.join(self.tmp.name, "nope.txt")))

    def test_unreadable_file_returns_none(self):
        self.assertIsNone(vocabulary.load_vocabulary(self.tmp.name))  # a directory

    def test_invalid_utf8_returns_none(self):
        path = os.path.join(self.tmp.name, "v.txt")
        with open(path, "wb") as handle:
            handle.write(b"\xff\xfe\x00bad")
        self.assertIsNone(vocabulary.load_vocabulary(path))

    def test_loads_file_and_logs_each_problem_once(self):
        path = os.path.join(self.tmp.name, "v.txt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("stray\n# 常用詞\nChatGPT\n# 固定改正\n壞行\n")
        logged = []
        v = vocabulary.load_vocabulary(path, log=logged.append)
        self.assertEqual(v.words, ["ChatGPT"])
        self.assertEqual(logged, v.problems)
        self.assertEqual(len(logged), 2)


class EstimateTokensTests(unittest.TestCase):
    def test_conservative_estimates(self):
        cases = {
            "": 0,
            "ChatGPT": 2,        # 7 alnum chars -> ceil(7/4)
            "視窗": 4,            # 2 per non-ASCII char
            "VS Code": 3,        # 1 + 1 + 1
            "、": 2,
            "a-b": 3,
            "abcd1234": 2,
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(vocabulary.estimate_tokens(text), expected)


def vocab_of(text):
    return parse_vocabulary(text)


class AsrPromptTermsTests(unittest.TestCase):
    def test_order_is_listed_confusable_words_then_ascii_words_then_other_words(self):
        v = vocab_of("# 常用詞\n程式\nClaude\n潤飾\nGroq\nVS Code\nGrok\n視窗\n"
                     "# 易混淆詞組\nGroq（甲） / Grok（乙）\n視窗 / 四川\n")
        self.assertEqual(vocabulary.asr_prompt_terms(v, budget=1000),
                         ["Groq", "Grok", "視窗", "Claude", "VS Code", "程式", "潤飾"])

    def test_group_term_not_listed_in_words_never_enters_prompt(self):
        v = vocab_of("# 常用詞\n視窗\n# 易混淆詞組\n視窗（電腦介面） / 四川（中國省名）\n")
        self.assertEqual(vocabulary.asr_prompt_terms(v, budget=1000), ["視窗"])

    def test_prompt_never_exceeds_budget(self):
        v = vocab_of("# 常用詞\n" + "\n".join("word%d" % i for i in range(60)) + "\n")
        terms = vocabulary.asr_prompt_terms(v, budget=50)
        prompt = "常用詞：" + "、".join(terms) + "。"
        self.assertTrue(terms)
        self.assertLessEqual(vocabulary.estimate_tokens(prompt), 50)
        self.assertEqual(terms, ["word%d" % i for i in range(len(terms))])

    def test_term_that_does_not_fit_is_skipped_but_later_short_one_is_kept(self):
        v = vocab_of("# 常用詞\nA\nsupercalifragilisticexpialidocious\nB\n")
        # "常用詞：A、B。" = 8 + 1 + 2 + 1 + 2... budget chosen so the long term cannot fit
        terms = vocabulary.asr_prompt_terms(v, budget=20)
        self.assertEqual(terms, ["A", "B"])

    def test_custom_prefix_and_suffix_count_toward_budget(self):
        v = vocab_of("# 常用詞\nA\nB\n")
        self.assertEqual(vocabulary.asr_prompt_terms(v, budget=3, prefix="", suffix=""), ["A"])
        self.assertEqual(vocabulary.asr_prompt_terms(v, budget=5, prefix="", suffix=""), ["A", "B"])


class ApplyCorrectionsTests(unittest.TestCase):
    def test_replaces_and_reports_applied_pairs_once(self):
        text, applied = vocabulary.apply_corrections(
            "用 CyberGPD 寫，CyberGPD 很好", [("CyberGPD", "ChatGPT"), ("沒出現", "x")])
        self.assertEqual(text, "用 ChatGPT 寫，ChatGPT 很好")
        self.assertEqual(applied, [("CyberGPD", "ChatGPT")])

    def test_unchanged_text_reports_nothing(self):
        self.assertEqual(vocabulary.apply_corrections("你好", [("甲", "乙")]), ("你好", []))

    def test_ascii_wrong_form_matches_case_insensitively(self):
        text, _ = vocabulary.apply_corrections("cybergpd 與 CYBERGPD", [("CyberGPD", "ChatGPT")])
        self.assertEqual(text, "ChatGPT 與 ChatGPT")

    def test_ascii_wrong_form_does_not_match_inside_longer_ascii_word(self):
        text, applied = vocabulary.apply_corrections(
            "CyberGPDX 和 xCyberGPD 和 Cyber_GPD1", [("CyberGPD", "ChatGPT")])
        self.assertEqual(text, "CyberGPDX 和 xCyberGPD 和 Cyber_GPD1")
        self.assertEqual(applied, [])

    def test_ascii_wrong_form_matches_next_to_chinese(self):
        text, _ = vocabulary.apply_corrections("我用CyberGPD寫", [("CyberGPD", "ChatGPT")])
        self.assertEqual(text, "我用ChatGPT寫")

    def test_non_ascii_wrong_form_is_plain_substring(self):
        text, _ = vocabulary.apply_corrections("這個潤色功能", [("潤色", "潤飾")])
        self.assertEqual(text, "這個潤飾功能")

    def test_longer_wrong_forms_are_applied_first(self):
        text, applied = vocabulary.apply_corrections(
            "Cloud Code 好用", [("Cloud", "Claude"), ("Cloud Code", "Claude Code")])
        self.assertEqual(text, "Claude Code 好用")
        self.assertEqual(applied, [("Cloud Code", "Claude Code")])


class KeepWordsSectionTests(unittest.TestCase):
    def test_keep_words_section_parses_multi_char_terms_and_deduplicates(self):
        v = parse_vocabulary(
            "# 常用詞\nChatGPT\n\n# 保持原樣\n  李松仁 \n\n# 註解略過\n萬里長征\n李松仁\n")
        self.assertEqual(v.words, ["ChatGPT"])
        self.assertEqual(list(v.keep_words), ["李松仁", "萬里長征"])
        self.assertEqual(v.problems, [])

    def test_single_character_keep_word_is_rejected_and_recorded_in_problems(self):
        v = parse_vocabulary("# 保持原樣\n里\n李松仁\n干\n")
        self.assertEqual(list(v.keep_words), ["李松仁"])
        self.assertEqual(len(v.problems), 2)
        self.assertIn("line 2", v.problems[0])
        self.assertIn("line 4", v.problems[1])

    def test_four_arg_positional_vocabulary_defaults_keep_words_to_empty(self):
        legacy = vocabulary.Vocabulary(["Groq"], [], [("a", "b")], [])
        self.assertEqual(list(legacy.keep_words), [])


if __name__ == "__main__":
    unittest.main()
