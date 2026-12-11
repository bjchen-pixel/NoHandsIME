import unittest

from whispertyper_win.tsf_client import deliver


class FakePipes:
    """假的 pipe 世界：name -> 回覆（bytes / OSError 例外 / 回覆序列 list）。"""

    def __init__(self, replies):
        self.replies = {k: (list(v) if isinstance(v, list) else [v]) for k, v in replies.items()}
        self.opened = []
        self.written = {}

    def list_pipes(self):
        return list(self.replies)

    def open_pipe(self, name):
        self.opened.append(name)
        queue = self.replies[name]
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, OSError) and not isinstance(item, ReadDrops):
            raise item
        return FakeHandle(self, name, item)


class FakeHandle:
    def __init__(self, world, name, reply):
        self.world, self.name, self.reply = world, name, reply

    def write(self, data):
        self.world.written[self.name] = data

    def read(self, n):
        if isinstance(self.reply, ReadDrops):
            raise self.reply
        return self.reply

    def close(self):
        pass


class ReadDrops(OSError):
    """標記：寫入成功，但讀回覆時 pipe 斷線。"""


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def reply(note, hr=0, ms=1.5):
    return ("hr=0x%08X ms=%.2f note=%s" % (hr, ms, note)).encode("ascii")


def run(replies, text="你好", fg=(100, 7), **kw):
    world = FakePipes(replies)
    out = deliver(text, foreground=lambda: fg, list_pipes=world.list_pipes,
                  open_pipe=world.open_pipe, **kw)
    return out, world


class DeliverTest(unittest.TestCase):
    def test_inserted_reply_means_done(self):
        out, _ = run({"WhisperTyperTip-100-7": reply("inserted")})
        self.assertEqual(out.action, "done")

    def test_pipe_of_foreground_thread_is_tried_first_then_by_name(self):
        out, world = run({
            "WhisperTyperTip-100-3": reply("no_focus"),
            "WhisperTyperTip-100-7": reply("no_focus"),
            "WhisperTyperTip-100-5": reply("no_focus"),
            "WhisperTyperTip-999-7": reply("inserted"),
        })
        self.assertEqual(world.opened, [
            "WhisperTyperTip-100-7", "WhisperTyperTip-100-3", "WhisperTyperTip-100-5"])


    def test_password_field_is_refused_and_other_pipes_are_not_tried(self):
        out, world = run({
            "WhisperTyperTip-100-7": reply("password"),
            "WhisperTyperTip-100-8": reply("inserted"),
        })
        self.assertEqual((out.action, out.reason), ("window", "密碼或私密欄位不自動輸入"))
        self.assertEqual(world.opened, ["WhisperTyperTip-100-7"])


    def test_password_outcome_is_flagged_secure_and_other_refusals_are_not(self):
        out, _ = run({"WhisperTyperTip-100-7": reply("password")})
        self.assertTrue(out.secure)
        out, _ = run({"WhisperTyperTip-100-7": reply("no_focus")})
        self.assertFalse(out.secure)
        out, _ = run({"WhisperTyperTip-100-7": reply("inserted")})
        self.assertFalse(out.secure)

    def test_timeout_stops_without_resending_to_avoid_duplicate_input(self):
        out, world = run({
            "WhisperTyperTip-100-7": reply("timeout"),
            "WhisperTyperTip-100-8": reply("inserted"),
        })
        self.assertEqual((out.action, out.reason), ("window", "輸入法沒有回應"))
        self.assertEqual(world.opened, ["WhisperTyperTip-100-7"])


    def test_no_focus_on_one_pipe_falls_through_to_the_next_that_inserts(self):
        out, world = run({
            "WhisperTyperTip-100-7": reply("no_focus"),
            "WhisperTyperTip-100-8": reply("inserted"),
        })
        self.assertEqual(out.action, "done")
        self.assertEqual(world.opened, ["WhisperTyperTip-100-7", "WhisperTyperTip-100-8"])


    def test_foreground_process_without_the_text_service_gets_a_window(self):
        out, world = run({"WhisperTyperTip-999-7": reply("inserted")})
        self.assertEqual((out.action, out.reason),
                         ("window", "這個程式沒有載入 WhisperTyper 輸入法"))
        self.assertEqual(world.opened, [])


    def test_all_pipes_without_focus_means_nowhere_to_type(self):
        out, _ = run({
            "WhisperTyperTip-100-7": reply("no_focus"),
            "WhisperTyperTip-100-8": reply("not_active"),
        })
        self.assertEqual((out.action, out.reason), ("window", "目前沒有可輸入的位置"))


    def test_malformed_reply_is_an_error_and_the_next_pipe_is_tried(self):
        out, world = run({
            "WhisperTyperTip-100-7": b"garbage",
            "WhisperTyperTip-100-8": reply("inserted"),
        })
        self.assertEqual(out.action, "done")
        self.assertEqual(len(world.opened), 2)

    def test_error_everywhere_reports_text_service_failure(self):
        out, _ = run({
            "WhisperTyperTip-100-7": b"garbage",
            "WhisperTyperTip-100-8": reply("something_new"),
            "WhisperTyperTip-100-9": reply("error"),
        })
        self.assertEqual((out.action, out.reason), ("window", "系統輸入法送字失敗"))


    def test_spike_dll_wording_is_understood(self):
        out, _ = run({
            "WhisperTyperTip-100-7": reply("no focused document"),
            "WhisperTyperTip-100-8": reply("no context"),
            "WhisperTyperTip-100-9": reply("not active"),
        })
        self.assertEqual((out.action, out.reason), ("window", "目前沒有可輸入的位置"))


    def test_access_denied_means_target_runs_elevated(self):
        denied = OSError(); denied.winerror = 5
        out, _ = run({
            "WhisperTyperTip-100-7": denied,
            "WhisperTyperTip-100-8": reply("no_focus"),
        })
        self.assertEqual((out.action, out.reason),
                         ("window", "以系統管理員身分執行的程式無法自動輸入"))

    def test_vanished_pipe_is_skipped(self):
        gone = OSError(); gone.winerror = 2
        out, _ = run({
            "WhisperTyperTip-100-7": gone,
            "WhisperTyperTip-100-8": reply("inserted"),
        })
        self.assertEqual(out.action, "done")


    def test_busy_pipe_is_retried_until_it_accepts(self):
        busy = OSError(); busy.winerror = 231
        clock = FakeClock()
        out, world = run({"WhisperTyperTip-100-7": [busy, busy, reply("inserted")]},
                         sleep=clock.sleep, clock=clock.now)
        self.assertEqual(out.action, "done")
        self.assertEqual(world.opened, ["WhisperTyperTip-100-7"] * 3)

    def test_pipe_busy_for_about_a_second_gives_up_as_send_failure(self):
        busy = OSError(); busy.winerror = 231
        clock = FakeClock()
        out, world = run({"WhisperTyperTip-100-7": busy}, sleep=clock.sleep, clock=clock.now)
        self.assertEqual((out.action, out.reason), ("window", "系統輸入法送字失敗"))
        self.assertTrue(0.9 <= clock.t <= 1.2, clock.t)


    def test_no_foreground_window_touches_no_pipe(self):
        for fg in [(0, 0), None]:
            out, world = run({"WhisperTyperTip-0-0": reply("inserted")}, fg=fg)
            self.assertEqual((out.action, out.reason), ("window", "目前沒有可輸入的位置"))
            self.assertEqual(world.opened, [])


    def test_text_over_100000_characters_is_not_sent(self):
        out, world = run({"WhisperTyperTip-100-7": reply("inserted")}, text="字" * 100001)
        self.assertEqual((out.action, out.reason), ("window", "文字太長，請手動貼上"))
        self.assertEqual(world.opened, [])

    def test_text_of_exactly_100000_characters_is_sent(self):
        out, world = run({"WhisperTyperTip-100-7": reply("inserted")}, text="字" * 100000)
        self.assertEqual(out.action, "done")

    def test_empty_text_is_done_without_touching_pipes(self):
        out, world = run({"WhisperTyperTip-100-7": reply("inserted")}, text="")
        self.assertEqual(out.action, "done")
        self.assertEqual(world.opened, [])


    def test_text_goes_out_as_utf16le_including_surrogate_pairs(self):
        text = "你好 A😀"
        _, world = run({"WhisperTyperTip-100-7": reply("inserted")}, text=text)
        self.assertEqual(world.written["WhisperTyperTip-100-7"], text.encode("utf-16-le"))
        self.assertEqual(len(world.written["WhisperTyperTip-100-7"]), 2 * 6)

    def test_detail_never_contains_the_text_and_names_each_attempt(self):
        secret = "機密內容-4417"
        for replies in [
            {"WhisperTyperTip-100-7": reply("inserted")},
            {"WhisperTyperTip-100-7": reply("no_focus"), "WhisperTyperTip-100-8": reply("error", ms=3.25)},
            {"WhisperTyperTip-100-7": reply("password")},
        ]:
            out, _ = run(replies, text=secret)
            self.assertNotIn("4417", out.detail)
            self.assertNotIn("機密", out.detail)
            self.assertNotIn("4417", out.reason)
        out, _ = run({"WhisperTyperTip-100-7": reply("no_focus"),
                      "WhisperTyperTip-100-8": reply("error", ms=3.25)})
        self.assertIn("WhisperTyperTip-100-7", out.detail)
        self.assertIn("no_focus", out.detail)
        self.assertIn("3.25", out.detail)


    def test_empty_reply_after_writing_means_text_may_be_in_so_stop(self):
        out, world = run({
            "WhisperTyperTip-100-7": b"",
            "WhisperTyperTip-100-8": reply("inserted"),
        })
        self.assertEqual((out.action, out.reason), ("window", "輸入法沒有回應"))
        self.assertEqual(world.opened, ["WhisperTyperTip-100-7"])
        self.assertIn("WhisperTyperTip-100-7:noreply", out.detail)

    def test_pipe_dropping_while_reading_the_reply_also_stops(self):
        out, world = run({
            "WhisperTyperTip-100-7": ReadDrops(),
            "WhisperTyperTip-100-8": reply("inserted"),
        })
        self.assertEqual((out.action, out.reason), ("window", "輸入法沒有回應"))
        self.assertEqual(world.opened, ["WhisperTyperTip-100-7"])
        self.assertIn("WhisperTyperTip-100-7:noreply", out.detail)


    def test_access_denied_on_one_pipe_still_tries_the_next(self):
        denied = OSError(); denied.winerror = 5
        out, world = run({
            "WhisperTyperTip-100-7": denied,
            "WhisperTyperTip-100-8": reply("inserted"),
        })
        self.assertEqual(out.action, "done")
        self.assertEqual(world.opened, ["WhisperTyperTip-100-7", "WhisperTyperTip-100-8"])


    def test_generic_os_errors_before_writing_try_the_next_pipe(self):
        plain = OSError("boom")
        broken = OSError(); broken.winerror = 109
        for first in (plain, broken):
            out, world = run({
                "WhisperTyperTip-100-7": first,
                "WhisperTyperTip-100-8": reply("inserted"),
            })
            self.assertEqual(out.action, "done")
            self.assertEqual(len(world.opened), 2)


    def test_reply_line_with_crlf_is_still_inserted(self):
        out, world = run({
            "WhisperTyperTip-100-7": b"hr=0x00000000 ms=1.00 note=inserted\r\n",
            "WhisperTyperTip-100-8": reply("inserted"),
        })
        self.assertEqual(out.action, "done")
        self.assertEqual(world.opened, ["WhisperTyperTip-100-7"])


    def test_length_limit_counts_utf16_code_units_not_characters(self):
        out, world = run({"WhisperTyperTip-100-7": reply("inserted")}, text="😀" * 50000)
        self.assertEqual(out.action, "done")
        out, world = run({"WhisperTyperTip-100-7": reply("inserted")}, text="😀" * 50001)
        self.assertEqual((out.action, out.reason), ("window", "文字太長，請手動貼上"))
        self.assertEqual(world.opened, [])


if __name__ == "__main__":
    unittest.main()
