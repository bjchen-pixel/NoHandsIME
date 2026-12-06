import os
os.environ["WHISPERTYPER_NO_CLOUD"] = "1"  # 測試不連 DeepSeek
import io
import json
import unittest
from unittest.mock import patch
from text_processing import clean_filler_words


class ProcessingTests(unittest.TestCase):
    def test_clean_keeps_meaningful_words(self):
        text = '那個人就是說明文件的作者，預算 3.5 萬，不要改成 5 萬。'
        self.assertEqual(clean_filler_words(text), text)
        self.assertEqual(clean_filler_words('嗯，呃，那個，明天討論 API。'), '明天討論 API。')


if __name__ == '__main__':
    unittest.main()
