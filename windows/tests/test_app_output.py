import logging
import os
import tempfile
import unittest
from unittest import mock

import whispertyper_win  # noqa: F401
import translation
from whispertyper_win.tsf_client import Outcome

from tests.test_app_groq import _load_app_module_portable

TEXT = '這是一句私人的話'


class OutputTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {'WHISPERTYPER_HOME': tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.app_mod = _load_app_module_portable()
        self.app = self.app_mod.App()
        self.notes = []
        self.app.notify = lambda title, msg: self.notes.append((title, msg))
        self.clipboard = []
        self.clipboard_ok = True

    def output(self, outcome, warning=None):
        def set_clipboard(text):
            self.clipboard.append(text)
            return self.clipboard_ok
        with mock.patch.object(self.app_mod.tsf_client, 'deliver', return_value=outcome), \
                mock.patch.object(self.app_mod.winio, 'set_clipboard', side_effect=set_clipboard):
            self.app.output(TEXT, warning)

    def windows(self):
        return [args for fn, args in self.app.ui.calls if fn == self.app.ui.show_result]

    def test_done_leaves_the_clipboard_alone_and_opens_no_window(self):
        self.output(Outcome('done', '', 'ok'))
        self.assertEqual(self.clipboard, [])
        self.assertEqual(self.windows(), [])

    def test_window_copies_the_text_and_opens_the_result_window_with_reason_and_warning(self):
        self.output(Outcome('window', '目前沒有可編輯的輸入欄位', 'no_focus'), warning='潤飾未回應')
        self.assertEqual(self.clipboard, [TEXT])
        self.assertEqual(self.windows(), [(TEXT, '目前沒有可編輯的輸入欄位', '潤飾未回應')])
        self.assertEqual(self.notes, [])

    def test_clipboard_failure_is_added_to_the_reason(self):
        self.clipboard_ok = False
        self.output(Outcome('window', '文字太長，請手動貼上', 'too long'))
        self.assertEqual(self.windows(), [(TEXT, '文字太長，請手動貼上（剪貼簿也寫入失敗，請在視窗內手動複製）', None)])

    def test_done_with_a_warning_notifies_with_the_usual_title(self):
        self.output(Outcome('done', '', 'ok'), warning='Groq 潤飾未回應，已改用規則整理。')
        self.assertEqual(self.notes, [('已貼上（規則整理）', 'Groq 潤飾未回應，已改用規則整理。')])

    def test_done_with_a_translation_failure_uses_the_translation_title(self):
        warning = translation.FAILED_WARNING
        self.output(Outcome('done', '', 'ok'), warning=warning)
        self.assertEqual(self.notes, [('已貼上中文（翻譯失敗）', warning)])

    def test_window_does_not_send_a_separate_warning_notice(self):
        self.output(Outcome('window', 'x', 'd'), warning='Groq 潤飾未回應，已改用規則整理。')
        self.assertEqual(self.notes, [])

    def test_a_crash_in_deliver_falls_back_to_the_window(self):
        with mock.patch.object(self.app_mod.tsf_client, 'deliver', side_effect=RuntimeError('boom')), \
                mock.patch.object(self.app_mod.winio, 'set_clipboard', return_value=True) as clip:
            self.app.output(TEXT, None)
        clip.assert_called_once_with(TEXT)
        self.assertEqual(self.windows(), [(TEXT, '系統輸入法送字失敗', None)])

    def logged(self, outcome):
        records = []
        handler = logging.Handler()
        handler.emit = lambda rec: records.append(rec.getMessage())
        self.app_mod.log.addHandler(handler)
        self.app_mod.log.setLevel(logging.INFO)
        self.addCleanup(self.app_mod.log.removeHandler, handler)
        self.output(outcome)
        return '\n'.join(records)

    def test_done_is_logged_without_the_text(self):
        line = self.logged(Outcome('done', '', 'pid=1 ok'))
        self.assertIn('tsf -> done', line)
        self.assertIn('pid=1 ok', line)
        self.assertNotIn(TEXT, line)

    def test_window_is_logged_with_reason_and_copied_flag_but_not_the_text(self):
        self.clipboard_ok = False
        line = self.logged(Outcome('window', '密碼欄位', 'password'))
        self.assertIn('tsf -> window', line)
        self.assertIn('密碼欄位', line)
        self.assertIn('copied=False', line)
        self.assertNotIn(TEXT, line)

    def test_once_per_run_warning_notifies_only_the_first_time(self):
        warning = '找不到 DeepSeek 金鑰，已改用規則整理。'
        self.output(Outcome('done', '', 'ok'), warning=warning)
        self.output(Outcome('done', '', 'ok'), warning=warning)
        self.assertEqual(len(self.notes), 1)

    def test_ordinary_warning_notifies_every_time(self):
        warning = 'Groq 潤飾未回應，已改用規則整理。'
        self.output(Outcome('done', '', 'ok'), warning=warning)
        self.output(Outcome('done', '', 'ok'), warning=warning)
        self.assertEqual(len(self.notes), 2)

    def test_done_without_warning_sends_no_notice(self):
        self.output(Outcome('done', '', 'ok'), warning=None)
        self.assertEqual(self.notes, [])

    def test_a_crash_in_deliver_is_logged_as_error_and_sends_no_notice(self):
        levels = []
        handler = logging.Handler()
        handler.emit = lambda rec: levels.append(rec.levelno)
        self.app_mod.log.addHandler(handler)
        self.addCleanup(self.app_mod.log.removeHandler, handler)
        with mock.patch.object(self.app_mod.tsf_client, 'deliver', side_effect=RuntimeError('boom')), \
                mock.patch.object(self.app_mod.winio, 'set_clipboard', return_value=True), \
                mock.patch.object(self.app_mod.log, 'exception', wraps=self.app_mod.log.exception):
            self.app.output(TEXT, None)
        self.assertIn(logging.ERROR, levels)
        self.assertEqual(self.notes, [])


if __name__ == '__main__':
    unittest.main()
