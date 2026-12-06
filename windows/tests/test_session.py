import unittest

from whispertyper_win.session import Session


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.s = Session()

    def test_toggle_from_idle_starts_recording(self):
        self.assertEqual(self.s.state, "idle")
        self.assertEqual(self.s.toggle(10.0), "start")
        self.assertEqual(self.s.state, "recording")

    def test_stop_under_0_4s_is_too_short_and_returns_to_idle(self):
        self.s.toggle(10.0)
        self.assertEqual(self.s.toggle(10.39), "too_short")
        self.assertEqual(self.s.state, "idle")

    def test_stop_at_or_after_0_4s_goes_busy_and_transcribes(self):
        self.s.toggle(0.0)
        self.assertEqual(self.s.toggle(0.4), "transcribe")
        self.assertEqual(self.s.state, "busy")

    def test_second_round_is_timed_from_its_own_start(self):
        self.s.toggle(10.0)
        self.s.toggle(11.0)
        self.s.finish()
        self.assertEqual(self.s.toggle(20.0), "start")
        self.assertEqual(self.s.toggle(20.1), "too_short")

    def test_toggle_while_busy_stays_busy_with_notice(self):
        self.s.toggle(10.0)
        self.s.toggle(11.0)
        self.assertEqual(self.s.toggle(12.0), "busy_notice")
        self.assertEqual(self.s.state, "busy")

    def test_cancel_only_works_while_recording(self):
        self.assertIsNone(self.s.cancel())
        self.assertEqual(self.s.state, "idle")
        self.s.toggle(10.0)
        self.assertEqual(self.s.cancel(), "cancelled")
        self.assertEqual(self.s.state, "idle")
        self.s.toggle(10.0)
        self.s.toggle(11.0)
        self.assertIsNone(self.s.cancel())
        self.assertEqual(self.s.state, "busy")

    def test_finish_returns_busy_to_idle(self):
        self.s.toggle(10.0)
        self.s.toggle(11.0)
        self.s.finish()
        self.assertEqual(self.s.state, "idle")
        self.assertEqual(self.s.toggle(20.0), "start")

    def test_finish_does_not_interrupt_a_new_recording(self):
        self.s.toggle(10.0)
        self.s.finish()
        self.assertEqual(self.s.state, "recording")


if __name__ == "__main__":
    unittest.main()
