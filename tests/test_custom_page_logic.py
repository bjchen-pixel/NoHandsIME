"""E7b: the decisions behind the custom-service page, shared by the Linux and Windows UIs
(the Mac has the same rules in mac/CustomPolish.swift). The widgets only display these."""
import unittest

import providers


class SideTextTests(unittest.TestCase):
    def test_a_configured_service_shows_its_model_and_an_unset_one_says_so(self):
        self.assertEqual(providers.custom_side_text(True, "llama3"), "· llama3")
        self.assertEqual(providers.custom_side_text(False, ""), "尚未設定")
        self.assertEqual(providers.custom_side_text(False, "llama3"), "尚未設定")
        self.assertEqual(providers.custom_side_text(True, ""), "")


class SelectionTests(unittest.TestCase):
    def test_choosing_custom_selects_it_only_when_configured_otherwise_opens_the_page(self):
        self.assertEqual(providers.custom_choice_action(True), "select")
        self.assertEqual(providers.custom_choice_action(False), "open_page")


class KeyActionTests(unittest.TestCase):
    def test_an_untouched_key_field_keeps_the_stored_key(self):
        self.assertEqual(providers.custom_key_action("", False), ("keep", None))
        self.assertEqual(providers.custom_key_action("   ", False), ("keep", None))

    def test_typed_text_replaces_the_key_even_after_clearing(self):
        self.assertEqual(providers.custom_key_action(" sk-new ", False), ("set", "sk-new"))
        self.assertEqual(providers.custom_key_action("sk-new", True), ("set", "sk-new"))

    def test_the_clear_button_with_nothing_typed_clears_the_stored_key(self):
        self.assertEqual(providers.custom_key_action("", True), ("clear", None))


class TestKeyTests(unittest.TestCase):
    def test_test_sends_the_typed_key_omits_it_when_untouched_and_sends_empty_after_clearing(self):
        self.assertEqual(providers.custom_test_key("sk-x ", False), "sk-x")
        self.assertIsNone(providers.custom_test_key("", False))
        self.assertEqual(providers.custom_test_key("", True), "")


class PageTextTests(unittest.TestCase):
    def test_the_key_field_hints_at_a_stored_key_until_it_is_cleared(self):
        self.assertEqual(providers.custom_key_placeholder(True, False), "已存金鑰")
        self.assertEqual(providers.custom_key_placeholder(True, True), "")
        self.assertEqual(providers.custom_key_placeholder(False, False), "")

    def test_test_results_read_as_a_tick_with_the_sample_or_a_cross_with_the_reason(self):
        self.assertEqual(providers.custom_result_text(True, "我們明天開會。"), "✓ 可以使用：我們明天開會。")
        self.assertEqual(providers.custom_result_text(False, "401 金鑰被拒絕"), "✗ 401 金鑰被拒絕")


class WordingTests(unittest.TestCase):
    def test_page_wording_is_the_same_on_every_platform(self):
        self.assertEqual(providers.CUSTOM_URL_NOTE, "https://；本機服務可用 http://localhost")
        self.assertEqual(providers.CUSTOM_PRIVACY_NOTE, "自訂服務的隱私條款與效果，請自行確認。")
        self.assertEqual(providers.CUSTOM_TESTING_TEXT, "測試中…")


if __name__ == "__main__":
    unittest.main()
