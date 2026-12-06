import unittest

from whispertyper_win.hotkey_policy import RightAltPolicy

VK_RMENU = 0xA5
VK_LCONTROL = 0xA2
VK_ESCAPE = 0x1B
VK_LMENU = 0xA4
VK_Q = 0x51


class RightAltTapTest(unittest.TestCase):
    def setUp(self):
        self.p = RightAltPolicy()

    def test_lone_tap_toggles_on_release_with_mask(self):
        d = self.p.on_key(VK_RMENU, True, False, False)
        self.assertIsNone(d.action)
        self.assertFalse(d.suppress)
        d = self.p.on_key(VK_RMENU, False, False, False)
        self.assertEqual(d.action, "toggle")
        self.assertTrue(d.send_mask)
        self.assertFalse(d.suppress)

    def test_other_key_while_held_means_no_action_on_release(self):
        self.p.on_key(VK_RMENU, True, False, False)
        self.p.on_key(VK_Q, True, False, False)
        self.p.on_key(VK_Q, False, False, False)
        d = self.p.on_key(VK_RMENU, False, False, False)
        self.assertIsNone(d.action)
        self.assertFalse(d.send_mask)

    def test_tap_after_a_combo_works_again(self):
        self.p.on_key(VK_RMENU, True, False, False)
        self.p.on_key(VK_Q, True, False, False)
        self.p.on_key(VK_RMENU, False, False, False)
        self.p.on_key(VK_RMENU, True, False, False)
        d = self.p.on_key(VK_RMENU, False, False, False)
        self.assertEqual(d.action, "toggle")

    def test_altgr_fake_lctrl_does_not_count_as_another_key(self):
        self.p.on_key(VK_LCONTROL, True, False, False)
        self.p.on_key(VK_RMENU, True, False, False)
        self.p.on_key(VK_LCONTROL, False, False, False)
        d = self.p.on_key(VK_RMENU, False, False, False)
        self.assertEqual(d.action, "toggle")

    def test_injected_events_are_ignored_entirely(self):
        self.p.on_key(VK_RMENU, True, False, False)
        d = self.p.on_key(VK_Q, True, True, False)  # our own mask key
        self.assertIsNone(d.action)
        self.assertFalse(d.suppress)
        d = self.p.on_key(VK_RMENU, False, False, False)
        self.assertEqual(d.action, "toggle")

    def test_injected_ralt_does_not_start_or_finish_a_tap(self):
        d = self.p.on_key(VK_RMENU, True, True, False)
        self.assertEqual((d.action, d.suppress, d.send_mask), (None, False, False))
        d = self.p.on_key(VK_RMENU, False, True, False)
        self.assertEqual((d.action, d.suppress, d.send_mask), (None, False, False))

    def test_autorepeat_downs_do_not_break_the_tap(self):
        for _ in range(5):
            self.p.on_key(VK_RMENU, True, False, False)
        d = self.p.on_key(VK_RMENU, False, False, False)
        self.assertEqual(d.action, "toggle")

    def test_autorepeat_ralt_down_after_other_key_keeps_taint(self):
        self.p.on_key(VK_RMENU, True, False, False)
        self.p.on_key(VK_Q, True, False, False)
        for _ in range(3):
            self.p.on_key(VK_RMENU, True, False, False)
        d = self.p.on_key(VK_RMENU, False, False, False)
        self.assertEqual((d.action, d.suppress, d.send_mask), (None, False, False))

    def test_left_alt_never_triggers(self):
        d1 = self.p.on_key(VK_LMENU, True, False, False)
        d2 = self.p.on_key(VK_LMENU, False, False, False)
        for d in (d1, d2):
            self.assertEqual((d.action, d.suppress, d.send_mask), (None, False, False))


class EscapeCancelTest(unittest.TestCase):
    def setUp(self):
        self.p = RightAltPolicy()

    def test_esc_while_recording_cancels_and_is_swallowed_down_and_up(self):
        d = self.p.on_key(VK_ESCAPE, True, False, True)
        self.assertEqual((d.action, d.suppress), ("cancel", True))
        d = self.p.on_key(VK_ESCAPE, False, False, False)  # state already idle
        self.assertEqual((d.action, d.suppress), (None, True))

    def test_esc_while_not_recording_passes_through(self):
        for down in (True, False):
            d = self.p.on_key(VK_ESCAPE, down, False, False)
            self.assertEqual((d.action, d.suppress), (None, False))

    def test_esc_while_ralt_held_counts_as_another_key(self):
        self.p.on_key(VK_RMENU, True, False, False)
        self.p.on_key(VK_ESCAPE, True, False, False)
        self.p.on_key(VK_ESCAPE, False, False, False)
        d = self.p.on_key(VK_RMENU, False, False, False)
        self.assertIsNone(d.action)

    def test_esc_up_after_cancel_is_swallowed_once_only(self):
        self.p.on_key(VK_ESCAPE, True, False, True)
        self.p.on_key(VK_ESCAPE, False, False, False)
        d = self.p.on_key(VK_ESCAPE, False, False, False)
        self.assertFalse(d.suppress)

    def test_lost_esc_up_after_cancel_does_not_eat_next_idle_esc(self):
        self.p.on_key(VK_ESCAPE, True, False, True)  # cancel; its up is lost
        d = self.p.on_key(VK_ESCAPE, True, False, False)
        self.assertEqual((d.action, d.suppress), (None, False))
        d = self.p.on_key(VK_ESCAPE, False, False, False)
        self.assertEqual((d.action, d.suppress), (None, False))

if __name__ == "__main__":
    unittest.main()
