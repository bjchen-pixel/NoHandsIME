"""Tray settings window and menu labels take polish vendors from the PROVIDERS table.
The GTK widgets are not built here (no display); the decisions they make are pure functions."""
import unittest

import zh_ui  # noqa: F401  (fixes the UI language to Chinese for the wording pinned here)
from unittest.mock import patch

import providers
from test_tray_refresh import IDLE, make_tray, tray
from test_table_vendor_keys import FAKE


class TrayTableVendorTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(providers, "PROVIDERS", providers.PROVIDERS + [FAKE])
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_menu_labels_name_the_vendor_by_its_table_entry(self):
        self.assertEqual(tray.polish_mode_label("fake"), "AI 整理（Fake）")
        self.assertEqual(tray.polish_toggle_label("fake"), "允許 AI 潤飾（Fake）")

    def test_refresh_uses_those_labels(self):
        t = make_tray()
        t.refresh(dict(IDLE, polish="fake"))
        t.mode_items["ai"].set_label.assert_called_with("AI 整理（Fake）")
        t.ai.set_label.assert_called_with("允許 AI 潤飾（Fake）")

    def test_warning_appears_only_for_a_vendor_that_needs_a_key_and_has_none(self):
        option = {"id": "fake", "label": "Fake", "needs_key": True}
        self.assertEqual(tray.polish_warning(option, {}), "⚠ 尚未設定金鑰")
        self.assertEqual(tray.polish_warning(option, {"fake": {"present": True}}), "")
        keyless = {"id": "lan", "label": "LAN", "needs_key": False}
        self.assertEqual(tray.polish_warning(keyless, {}), "")

    def test_selected_polish_falls_back_to_groq_for_an_unknown_id(self):
        self.assertEqual(tray.selected_polish("fake"), "fake")
        self.assertEqual(tray.selected_polish("gone"), "groq")
        self.assertEqual(tray.selected_polish(None), "groq")


class RealTableLabelTests(unittest.TestCase):
    def test_labels_are_the_ones_the_window_always_showed(self):
        self.assertEqual(tray.polish_mode_label("groq"), "AI 整理（Groq Qwen）")
        self.assertEqual(tray.polish_mode_label("deepseek"), "AI 整理（DeepSeek）")
        self.assertEqual(tray.polish_toggle_label("groq"), "允許 AI 潤飾（Groq）")
        self.assertEqual(tray.polish_toggle_label("deepseek"), "允許 AI 潤飾（DeepSeek）")
        self.assertEqual(tray.polish_warning({"id": "groq", "label": "Groq Qwen", "needs_key": True}, {}),
                         "⚠ 尚未設定金鑰")


if __name__ == "__main__":
    unittest.main()
