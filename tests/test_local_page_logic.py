"""E8b: the decisions behind the local-model page (Ollama, LM Studio), shared by the Linux and Windows UIs
(the Mac has the same rules in mac/LocalPolish.swift). The widgets only display these."""
import unittest

import providers


class SideTextTests(unittest.TestCase):
    def test_a_chosen_model_shows_in_grey_and_an_unchosen_one_says_so_without_a_key_warning(self):
        self.assertEqual(providers.local_side_text(True, "llama3"), "· llama3")
        self.assertEqual(providers.local_side_text(False, ""), "尚未選模型")
        self.assertEqual(providers.local_side_text(False, "llama3"), "尚未選模型")
        self.assertEqual(providers.local_side_text(True, ""), "")


class SelectionTests(unittest.TestCase):
    def test_choosing_a_local_vendor_selects_it_only_when_a_model_is_saved_otherwise_opens_the_page(self):
        self.assertEqual(providers.local_choice_action(True), "select")
        self.assertEqual(providers.local_choice_action(False), "open_page")


class StatusTextTests(unittest.TestCase):
    def test_while_detection_runs_the_page_says_so(self):
        self.assertEqual(providers.local_status_text("ollama", None), "偵測中…")
        self.assertEqual(providers.local_status_text("lmstudio", None), "偵測中…")

    def test_a_running_service_with_models_counts_them(self):
        self.assertEqual(providers.local_status_text("ollama", {"running": True, "models": ["a", "b"]}), "找到 2 個模型")
        self.assertEqual(providers.local_status_text("lmstudio", {"running": True, "models": ["a"]}), "找到 1 個模型")

    def test_a_running_service_without_chat_models_says_how_to_get_one(self):
        empty = {"running": True, "models": []}
        self.assertEqual(providers.local_status_text("ollama", empty),
                         "Ollama 已開啟，但沒有可用的聊天模型。請先用 ollama pull 下載模型。")
        self.assertEqual(providers.local_status_text("lmstudio", empty),
                         "LM Studio 已開啟，但沒有可用的聊天模型。請先在 LM Studio 下載模型。")

    def test_a_service_that_is_not_running_says_where_it_looked(self):
        down = {"running": False, "models": []}
        self.assertEqual(providers.local_status_text("ollama", down),
                         "偵測不到 Ollama（localhost:11434），請先開啟 Ollama。")
        self.assertEqual(providers.local_status_text("lmstudio", down),
                         "偵測不到 LM Studio（localhost:1234），請先開啟 LM Studio 並啟動本機伺服器。")


class ModelItemsTests(unittest.TestCase):
    def test_the_saved_model_is_preselected_when_it_was_detected(self):
        items, selected = providers.local_model_items(["a", "b", "c"], "b")
        self.assertEqual(items, [("a", "a"), ("b", "b"), ("c", "c")])
        self.assertEqual(selected, 1)

    def test_without_a_saved_model_the_first_detected_one_is_selected(self):
        self.assertEqual(providers.local_model_items(["a", "b"], ""), ([("a", "a"), ("b", "b")], 0))

    def test_a_saved_model_that_was_not_detected_is_still_shown_selected_with_a_note(self):
        items, selected = providers.local_model_items(["a", "b"], "gone")
        self.assertEqual(items, [("a", "a"), ("b", "b"), ("gone", "gone（未偵測到）")])
        self.assertEqual(selected, 2)

    def test_with_nothing_detected_the_list_is_empty_and_nothing_is_selected(self):
        self.assertEqual(providers.local_model_items([], ""), ([], None))
        self.assertEqual(providers.local_model_items([], "gone"), ([], None))


class ButtonTests(unittest.TestCase):
    def test_test_and_save_need_a_selected_model(self):
        self.assertTrue(providers.local_can_submit("llama3"))
        self.assertFalse(providers.local_can_submit(""))
        self.assertFalse(providers.local_can_submit(None))

    def test_test_is_also_off_while_a_test_is_running_but_save_is_not_affected(self):
        self.assertTrue(providers.local_can_test("llama3", False))
        self.assertFalse(providers.local_can_test("llama3", True))
        self.assertFalse(providers.local_can_test("", False))
        self.assertFalse(providers.local_can_test(None, False))


class WordingTests(unittest.TestCase):
    def test_page_wording_is_the_same_on_every_platform(self):
        self.assertEqual(providers.local_page_title("ollama"), "WhisperTyper · Ollama（本機）")
        self.assertEqual(providers.local_page_title("lmstudio"), "WhisperTyper · LM Studio（本機）")
        self.assertEqual(providers.LOCAL_PICK_BUTTON, "選模型…")
        self.assertEqual(providers.LOCAL_REDETECT_BUTTON, "重新偵測")
        self.assertEqual(providers.LOCAL_PRIVACY_NOTE, "模型在這台電腦上執行，文字不會送到雲端。")
        self.assertEqual(providers.LOCAL_DETECTING_TEXT, "偵測中…")


if __name__ == "__main__":
    unittest.main()
