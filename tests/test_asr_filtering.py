import unittest
from text_processing import limit_repetition, filter_asr_result


class ASRFilteringTests(unittest.TestCase):
    def test_long_runs_are_capped_without_erasing_following_content(self):
        self.assertEqual(limit_repetition('前文。' + '呃，' * 12 + '後文。'), '前文。' + '呃，' * 4 + '後文。')
        self.assertEqual(limit_repetition('同一句話。' * 12 + '一大堆亂碼。'), '同一句話。' * 4 + '一大堆亂碼。')
        self.assertEqual(limit_repetition('Python, ' * 10), 'Python, ' * 4)
        self.assertEqual(limit_repetition('呃呃呃呃呃呃'), '呃呃呃呃')

    def test_repeated_words_without_a_final_separator_are_still_capped(self):
        self.assertEqual(limit_repetition('呃，' * 11 + '呃'), '呃，' * 3 + '呃')
        self.assertEqual(limit_repetition('API ' * 7 + 'API'), 'API ' * 3 + 'API')

    def test_normal_repetition_numbers_and_mixed_language_survive(self):
        for text in ['不要，不要改。', '哈哈哈哈', 'API API API API', '編號 1111111111，金額 1000000。', 'Python Python，這是實際辨識結果。', '明天上午 10 點討論 API。']:
            self.assertEqual(limit_repetition(text), text)

    def test_each_unreliable_segment_is_removed_before_joining(self):
        base = {'avg_logprob': -.2, 'compression_ratio': 1.1, 'no_speech_prob': .01}
        def segment(text, **kwargs):
            return {**base, 'text': text, **kwargs}
        result = {'text': 'should not bypass segments', 'segments': [
            segment('繁體中文內容。'), segment('low', avg_logprob=-1.01),
            segment('loop', compression_ratio=2.41), segment('noise', no_speech_prob=.61),
            segment('invalid�tail'), segment('一大堆亂碼。')]}
        self.assertEqual(filter_asr_result(result), '繁體中文內容。一大堆亂碼。')
        self.assertEqual(filter_asr_result({'text': '原文', 'segments': []}), '')

    def test_missing_segment_metadata_is_not_a_reason_to_erase_text(self):
        self.assertEqual(filter_asr_result({'text': '原文'}), '原文')
        self.assertEqual(filter_asr_result({'segments': [{'text': '邊界。', 'avg_logprob': -1.0, 'compression_ratio': 2.4, 'no_speech_prob': .6}]}), '邊界。')
        self.assertEqual(filter_asr_result({'text': '呃，' * 12}), '呃，' * 4)


if __name__ == '__main__':
    unittest.main()
