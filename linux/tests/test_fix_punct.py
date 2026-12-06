import importlib.util
import unittest
from unittest.mock import patch
from pathlib import Path

spec = importlib.util.spec_from_file_location("voicetyper", Path(__file__).resolve().parents[1] / "voicetyper.py")
vt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vt)


class FixPunctStabilityTests(unittest.TestCase):
    def test_runs_of_ascii_punctuation_next_to_cjk_convert_in_one_pass(self):
        self.assertEqual(vt.fix_punct("然後...我想"), "然後。。。我想")
        self.assertEqual(vt.fix_punct("好,,a"), "好，，a")
        self.assertEqual(vt.fix_punct("中!?"), "中！？")

    def test_idempotent_and_leaves_non_cjk_alone(self):
        for text in ("然後...我想", "好,,a", "中!?", "3.14", "a.b/c", "Hi, 你好", "OK!!", "!", "預算3.5萬,好"):
            once = vt.fix_punct(text)
            self.assertEqual(vt.fix_punct(once), once, text)
        for text in ("3.14", "a.b/c", "OK!!", "Hi, there."):
            self.assertEqual(vt.fix_punct(text), text)
        self.assertEqual(vt.fix_punct("Hi, 你好"), "Hi, 你好")


    def test_a_broken_stop_condition_cannot_hang_fix_punct(self):
        calls = []

        def never_settles(pattern, repl, text, *a, **k):
            calls.append(1)
            if len(calls) > 1000:
                raise AssertionError("fix_punct kept looping")
            return text + "x"
        with patch.object(vt.re, "sub", never_settles):
            try:
                vt.fix_punct("好,好")
            except AssertionError as error:
                self.fail(str(error))


if __name__ == "__main__":
    unittest.main()
