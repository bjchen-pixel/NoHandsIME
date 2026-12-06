import unittest


class PackageTests(unittest.TestCase):
    def test_shared_rules_importable(self):
        import whispertyper_win  # noqa: F401  (adds repo root to sys.path)
        from text_processing import clean_filler_words
        self.assertEqual(clean_filler_words('嗯，明天開會。'), '明天開會。')


if __name__ == '__main__':
    unittest.main()
