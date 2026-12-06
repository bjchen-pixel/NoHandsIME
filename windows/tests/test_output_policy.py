import unittest
import json
from pathlib import Path

from whispertyper_win.output_policy import after_paste, before_paste, classify_uia_control


class BeforePasteTest(unittest.TestCase):
    def test_uia_document_needs_editing_evidence(self):
        self.assertEqual(classify_uia_control("document"), "none")
        self.assertEqual(classify_uia_control("document", read_only=True), "readonly")
        self.assertEqual(classify_uia_control("document", read_only=False), "editable")
        self.assertEqual(classify_uia_control("document", text_edit=True), "editable")
        self.assertEqual(classify_uia_control("edit", read_only=True), "readonly")
        self.assertEqual(classify_uia_control("edit", password=True), "password")
        self.assertEqual(classify_uia_control("button"), "none")

    def test_shared_delivery_cases(self):
        cases = json.loads((Path(__file__).resolve().parents[2] / "shared/DELIVERY_CASES.json").read_text())
        for case in cases:
            self.assertEqual(before_paste(case["focus"]).action == "paste", case["paste"], case)

    def test_password_field_shows_window_without_pasting(self):
        d = before_paste("password")
        self.assertEqual((d.action, d.reason), ("window", "密碼欄位不自動貼上"))

    def test_no_focus_target_shows_window(self):
        d = before_paste("none")
        self.assertEqual((d.action, d.reason), ("window", "目前沒有可編輯的輸入欄位"))


class AfterPasteTest(unittest.TestCase):
    def test_successful_paste_is_done(self):
        self.assertEqual(after_paste(True).action, "done")

    def test_failed_paste_falls_back_to_window(self):
        d = after_paste(False)
        self.assertEqual((d.action, d.reason), ("window", "自動貼上未成功"))


if __name__ == "__main__":
    unittest.main()
