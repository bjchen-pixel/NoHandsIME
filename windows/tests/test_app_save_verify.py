import logging
import os
import tempfile
import types
import unittest
import urllib.error
from unittest import mock


import cloud_asr
from tests.test_app_groq import _load_app_module_portable
from tests.test_app_key_rejected import REAL_GROQ_TRANSCRIBE, http_error, raiser, speech_like
from tests.test_groq_config import FakeKeyring

GROQ_KEY = 'gsk_' + 'a' * 52
DS_KEY = 'sk-' + 'b' * 30


class FakeResponse:
    def read(self):
        return b'{}'

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class SaveAndVerifyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {'WHISPERTYPER_HOME': tmp.name})
        env.start()
        self.addCleanup(env.stop)
        for name in ('GROQ_API_KEY', 'DEEPSEEK_API_KEY', 'WHISPERTYPER_NO_CLOUD'):
            os.environ.pop(name, None)
        self.app_mod = _load_app_module_portable()
        self.ring = FakeKeyring()
        ring_patch = mock.patch.object(self.app_mod.config, '_default_keyring', return_value=self.ring)
        ring_patch.start()
        self.addCleanup(ring_patch.stop)
        app = self.app_mod.App()
        app.notifications = []
        app.notify = lambda title, msg: app.notifications.append((title, msg))
        app._refresh_tray = lambda: None
        app.spawn = lambda fn: fn()  # run the background verification synchronously
        self.requests = []
        self.reply = FakeResponse()

        def opener(request, timeout=None):
            self.requests.append(request)
            if isinstance(self.reply, Exception):
                raise self.reply
            return self.reply
        app.key_check_opener = opener
        self.app = app
        self.results = []

    def done(self, verified, message):
        self.results.append((verified, message))

    def stored(self, user):
        return self.ring.stored.get(('WhisperTyper', user))

    def test_valid_groq_key_is_stored_then_verified_in_background(self):
        self.app.save_and_verify_key('groq', ' ' + GROQ_KEY + '\n', self.done)
        self.assertEqual(self.stored('GROQ_API_KEY'), GROQ_KEY)
        self.assertEqual(len(self.requests), 1)
        self.assertIn('groq', self.requests[0].full_url)
        self.assertEqual(self.results[0][0], True)

    def test_valid_deepseek_key_goes_to_its_own_credential(self):
        self.app.save_and_verify_key('deepseek', DS_KEY, self.done)
        self.assertEqual(self.stored('DEEPSEEK_API_KEY'), DS_KEY)
        self.assertIsNone(self.stored('GROQ_API_KEY'))
        self.assertIn('deepseek', self.requests[0].full_url)

    def test_key_pasted_twice_is_stored_once(self):
        self.app.save_and_verify_key('groq', GROQ_KEY + GROQ_KEY, self.done)
        self.assertEqual(self.stored('GROQ_API_KEY'), GROQ_KEY)

    def test_invalid_key_is_not_stored_and_not_verified(self):
        self.app.save_and_verify_key('groq', 'not-a-key', self.done)
        self.assertIsNone(self.stored('GROQ_API_KEY'))
        self.assertEqual(self.requests, [])
        self.assertEqual(len(self.results), 1)
        self.assertIs(self.results[0][0], False)
        self.assertTrue(self.results[0][1])

    def test_unknown_vendor_reports_failure_without_raising(self):
        self.app.save_and_verify_key('acme', 'whatever', self.done)
        self.assertEqual(self.results[0][0], False)
        self.assertEqual(self.ring.stored, {})

    def test_verification_is_tri_state(self):
        for reply, expected in ((http_error(401), False), (http_error(429), True),
                                (urllib.error.URLError('down'), None)):
            self.results.clear()
            self.reply = reply
            self.app.save_and_verify_key('groq', GROQ_KEY, self.done)
            self.assertIs(self.results[0][0], expected, reply)

    def test_store_failure_reports_false_and_never_leaks_the_key(self):
        self.ring.error = RuntimeError('failed with ' + GROQ_KEY)
        self.app.save_and_verify_key('groq', GROQ_KEY, self.done)
        self.assertEqual(self.requests, [])
        self.assertIs(self.results[0][0], False)
        self.assertNotIn(GROQ_KEY[4:], self.results[0][1])

    def test_verification_runs_on_the_injected_spawner_not_inline(self):
        pending = []
        self.app.spawn = pending.append
        self.app.save_and_verify_key('deepseek', DS_KEY, self.done)
        self.assertEqual(self.stored('DEEPSEEK_API_KEY'), DS_KEY)  # stored right away
        self.assertEqual((self.requests, self.results), ([], []))  # verification waits for the thread
        pending[0]()
        self.assertEqual(len(self.results), 1)

    def test_key_text_never_reaches_notifications_or_messages(self):
        self.reply = http_error(401)
        self.app.save_and_verify_key('groq', GROQ_KEY, self.done)
        self.app.save_and_verify_key('deepseek', DS_KEY, self.done)
        for secret in (GROQ_KEY[4:], DS_KEY[3:]):
            for _title, message in self.app.notifications:
                self.assertNotIn(secret, message)
            for _verified, message in self.results:
                self.assertNotIn(secret, message)

    def test_store_failure_message_is_exactly_the_fixed_text(self):
        self.ring.error = RuntimeError('boom')
        self.app.save_and_verify_key('deepseek', DS_KEY, self.done)
        self.assertEqual(self.results, [(False, '金鑰儲存失敗，請再試一次')])

    def test_save_and_verify_never_logs_the_key(self):
        for reply in (FakeResponse(), http_error(401), urllib.error.URLError('down')):
            self.reply = reply
            with self.assertLogs(level='DEBUG') as captured:
                logging.getLogger().info('sentinel')  # assertLogs fails on zero records
                self.app.save_and_verify_key('groq', GROQ_KEY, self.done)
                self.app.save_and_verify_key('deepseek', DS_KEY, self.done)
                self.ring.error = RuntimeError('failed with ' + GROQ_KEY)
                self.app.save_and_verify_key('groq', GROQ_KEY, self.done)
                self.ring.error = None
            text = '\n'.join(captured.output)
            self.assertNotIn(GROQ_KEY[4:], text)
            self.assertNotIn(DS_KEY[3:], text)


class RejectedVendorsTests(unittest.TestCase):
    def setUp(self):
        SaveAndVerifyTests.setUp(self)
        with open(os.path.join(os.environ['WHISPERTYPER_HOME'], 'groq.key'), 'w', encoding='utf-8') as f:
            f.write(GROQ_KEY)
        self.app.output = lambda text, warning: None
        self.app.model = types.SimpleNamespace(
            transcribe=lambda *a, **kw: ([types.SimpleNamespace(
                text='我明天下午開會討論預算', avg_logprob=-0.2,
                compression_ratio=1.1, no_speech_prob=0.05)], None))
        self.app.model_ready.set()

    def utterance_with_401(self):
        def groq_asr(path, key, **kwargs):
            kwargs['opener'] = raiser(http_error(401))
            return REAL_GROQ_TRANSCRIBE(path, key, **kwargs)
        with mock.patch.object(self.app_mod, 'SPEECH_DETECTOR', lambda audio: [{'start': 0, 'end': len(audio)}]), \
             mock.patch.object(cloud_asr, 'groq_transcribe', groq_asr):
            self.app.session.toggle(0.0)
            self.app.session.toggle(1.0)
            self.app._work(speech_like())

    def test_nothing_is_rejected_at_start(self):
        self.assertEqual(self.app.rejected_vendors(), [])

    def test_a_401_marks_the_vendor_rejected_even_after_the_one_time_notice(self):
        self.utterance_with_401()
        self.utterance_with_401()
        self.assertEqual(self.app.rejected_vendors(), ['groq'])

    def test_saving_a_valid_key_clears_that_vendor(self):
        self.utterance_with_401()
        self.app.save_and_verify_key('groq', GROQ_KEY, lambda v, m: None)
        self.assertEqual(self.app.rejected_vendors(), [])

    def test_a_rejected_verification_marks_the_vendor_rejected(self):
        self.reply = http_error(403)
        self.app.save_and_verify_key('deepseek', DS_KEY, lambda v, m: None)
        self.assertEqual(self.app.rejected_vendors(), ['deepseek'])

    def test_an_invalid_key_does_not_clear_the_rejection(self):
        self.utterance_with_401()
        self.app.save_and_verify_key('groq', 'nope', lambda v, m: None)
        self.assertEqual(self.app.rejected_vendors(), ['groq'])

    def test_the_older_save_paths_clear_it_too(self):
        self.utterance_with_401()
        self.app._save_groq_key(GROQ_KEY)
        self.assertEqual(self.app.rejected_vendors(), [])


    def notices(self):
        return [n for n in self.app.notifications if '金鑰失效' in n[1]]

    def test_store_failure_keeps_the_rejection_and_does_not_re_arm_the_notice(self):
        self.utterance_with_401()
        self.assertEqual(len(self.notices()), 1)
        self.ring.error = RuntimeError('locked')
        self.app.save_and_verify_key('groq', GROQ_KEY, lambda v, m: None)
        self.assertEqual(self.app.rejected_vendors(), ['groq'])
        self.utterance_with_401()
        self.assertEqual(len(self.notices()), 1)

    def test_successful_save_re_arms_the_notice(self):
        self.utterance_with_401()
        self.reply = FakeResponse()
        self.app.save_and_verify_key('groq', GROQ_KEY, lambda v, m: None)
        self.utterance_with_401()
        self.assertEqual(len(self.notices()), 2)

    def test_unreachable_or_ok_verification_does_not_mark_rejected(self):
        for reply in (urllib.error.URLError('down'), FakeResponse(), http_error(429), http_error(500)):
            self.reply = reply
            self.app.save_and_verify_key('deepseek', DS_KEY, lambda v, m: None)
            self.assertEqual(self.app.rejected_vendors(), [], reply)


if __name__ == '__main__':
    unittest.main()
