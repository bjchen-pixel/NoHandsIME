import unittest

from whispertyper_win.session import (
    CREATE_NEW_PROCESS_GROUP,
    DETACHED_PROCESS,
    Session,
    build_reload_command,
    parse_wait_pid,
)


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

    def test_can_reload_only_when_idle(self):
        self.assertTrue(self.s.can_reload())
        self.s.toggle(10.0)
        self.assertFalse(self.s.can_reload())  # recording
        self.s.toggle(11.0)
        self.assertFalse(self.s.can_reload())  # busy
        self.s.finish()
        self.assertTrue(self.s.can_reload())   # back to idle


class ReloadPolicyTest(unittest.TestCase):
    def test_parse_wait_pid_extracts_valid_pid_and_rejects_invalid_or_self(self):
        self.assertIsNone(parse_wait_pid(["WhisperTyper.pyw"], current_pid=100))
        self.assertEqual(parse_wait_pid(["WhisperTyper.pyw", "--wait-pid", "4321"], current_pid=100), 4321)
        self.assertEqual(parse_wait_pid(["WhisperTyper.pyw", "--wait-pid=4321"], current_pid=100), 4321)
        self.assertIsNone(parse_wait_pid(["WhisperTyper.pyw", "--wait-pid", "100"], current_pid=100))
        self.assertIsNone(parse_wait_pid(["WhisperTyper.pyw", "--wait-pid", "0"], current_pid=100))
        self.assertIsNone(parse_wait_pid(["WhisperTyper.pyw", "--wait-pid", "-5"], current_pid=100))
        self.assertIsNone(parse_wait_pid(["WhisperTyper.pyw", "--wait-pid", "abc"], current_pid=100))
        self.assertIsNone(parse_wait_pid(["WhisperTyper.pyw", "--wait-pid"], current_pid=100))

    def test_build_reload_command_uses_detached_flags_and_passes_wait_pid(self):
        cmd, flags = build_reload_command(
            base_prefix=r"C:\Python313",
            entry_script=r"C:\WhisperTyper\windows\WhisperTyper.pyw",
            current_pid=2468,
            pythonw_exists=True,
        )
        self.assertEqual(
            cmd,
            [r"C:\Python313\pythonw.exe", r"C:\WhisperTyper\windows\WhisperTyper.pyw", "--wait-pid", "2468"],
        )
        self.assertEqual(flags, DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP)

    def test_build_reload_command_falls_back_to_current_executable_when_pythonw_absent(self):
        cmd, flags = build_reload_command(
            base_prefix=r"C:\Missing",
            entry_script=r"C:\WhisperTyper\windows\WhisperTyper.pyw",
            current_pid=999,
            fallback_executable=r"C:\Venv\Scripts\python.exe",
            pythonw_exists=False,
        )
        self.assertEqual(cmd[0], r"C:\Venv\Scripts\python.exe")
        self.assertEqual(cmd[-2:], ["--wait-pid", "999"])
        self.assertEqual(flags, DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP)


if __name__ == "__main__":
    unittest.main()
