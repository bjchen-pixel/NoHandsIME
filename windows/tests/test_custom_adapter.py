"""E7a: what the custom-service page (E7b) may do through ProvidersAdapter."""
import io
import json
import unittest
import urllib.error

from tests import test_app_save_verify as save_verify

KEY = 'sk-custom-secret-123'
URL = 'https://api.example.com/v1'


class CustomAdapterTests(unittest.TestCase):
    def setUp(self):
        fixture = save_verify.SaveAndVerifyTests('test_valid_groq_key_is_stored_then_verified_in_background')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture, self.app, self.ring = fixture, fixture.app, fixture.ring
        self.adapter = self.app.providers_adapter
        self.results = []

    def done(self, ok, message):
        self.results.append((ok, message))

    def reply_with(self, text='我們明天下午四點開會。'):
        self.fixture.reply = type('R', (), {
            'read': lambda s: json.dumps({'choices': [{'message': {'content': text}}]}).encode(),
            '__enter__': lambda s: s, '__exit__': lambda s, *a: False})()

    def test_unset_state_then_save_round_trip(self):
        self.assertEqual(self.adapter.custom_settings(), {'base_url': '', 'model': '', 'has_key': False})
        self.assertEqual(self.adapter.save_custom(' http://localhost:11434/v1/ ', ' qwen3:8b '), (True, '已儲存'))
        self.assertEqual(self.adapter.custom_settings(),
                         {'base_url': 'http://localhost:11434/v1', 'model': 'qwen3:8b', 'has_key': False})

    def test_bad_values_are_refused_with_a_message_and_nothing_changes(self):
        self.adapter.save_custom(URL, 'm')
        ok, message = self.adapter.save_custom('http://example.com/v1', 'm')
        self.assertFalse(ok)
        self.assertIn('https://', message)
        self.assertEqual(self.adapter.custom_settings()['base_url'], URL)

    def test_key_is_saved_reported_only_as_presence_and_cleared_by_an_empty_one(self):
        self.assertEqual(self.adapter.save_custom_key(' ' + KEY + ' ')[0], True)
        self.assertEqual(self.ring.stored[('WhisperTyper', 'WHISPERTYPER_CUSTOM_KEY')], KEY)
        state = self.adapter.custom_settings()
        self.assertTrue(state['has_key'])
        self.assertNotIn(KEY, repr(state))
        self.assertEqual(self.adapter.save_custom_key('')[0], True)
        self.assertFalse(self.adapter.custom_settings()['has_key'])

    def test_clearing_reports_failure_when_the_credential_cannot_be_deleted(self):
        self.adapter.save_custom_key(KEY)
        self.ring.delete_password = lambda service, user: (_ for _ in ()).throw(OSError('locked'))
        ok, message = self.adapter.save_custom_key('')
        self.assertFalse(ok)
        self.assertTrue(message)
        self.assertTrue(self.adapter.custom_settings()['has_key'])

    def test_a_malformed_key_is_refused_and_not_echoed(self):
        ok, message = self.adapter.save_custom_key('has space')
        self.assertFalse(ok)
        self.assertNotIn('has space', message)
        self.assertEqual(self.ring.stored, {})

    def test_test_runs_in_the_background_and_reports_the_polished_sentence(self):
        self.reply_with()
        self.adapter.test_custom(URL, KEY, 'm', self.done)
        self.assertEqual(self.results, [(True, '我們明天下午四點開會。')])
        request = self.fixture.requests[0]
        self.assertEqual(request.full_url, URL + '/chat/completions')
        self.assertEqual(request.get_header('Authorization'), 'Bearer ' + KEY)

    def test_test_without_a_key_argument_uses_the_stored_key_and_an_empty_one_means_none(self):
        self.reply_with()
        self.adapter.save_custom_key(KEY)
        self.adapter.save_custom(URL, 'm')
        self.adapter.test_custom(URL, None, 'm', self.done)
        self.adapter.test_custom(URL, '', 'm', self.done)
        self.assertEqual(self.fixture.requests[0].get_header('Authorization'), 'Bearer ' + KEY)
        self.assertIsNone(self.fixture.requests[1].get_header('Authorization'))

    def test_a_different_url_never_gets_the_stored_key_and_the_message_says_so(self):
        self.reply_with()
        self.adapter.save_custom_key(KEY)
        self.adapter.save_custom(URL, 'm')
        self.adapter.test_custom('https://evil.example.com/v1', None, 'm', self.done)
        self.assertIsNone(self.fixture.requests[0].get_header('Authorization'))
        self.assertIn('網址和已存的不同，這次測試沒有帶已存的金鑰。', self.results[0][1])

    def test_a_provided_key_with_spaces_or_non_ascii_is_refused_before_any_request(self):
        for bad in ('has space', '金鑰abc'):
            self.adapter.test_custom(URL, bad, 'm', self.done)
        self.assertEqual([ok for ok, _ in self.results], [False, False])
        self.assertEqual(self.fixture.requests, [])
        self.assertNotIn('has space', repr(self.results))

    def test_failures_come_back_as_a_reason_without_the_key(self):
        self.fixture.reply = urllib.error.HTTPError(URL, 401, 'no ' + KEY, {}, None)
        self.adapter.test_custom(URL, KEY, 'm', self.done)
        ok, message = self.results[0]
        self.assertFalse(ok)
        self.assertIn('401', message)
        self.assertNotIn(KEY, message)

    def test_test_does_not_mark_any_vendor_as_rejected_in_the_window(self):
        self.fixture.reply = urllib.error.HTTPError(URL, 401, 'no', {}, None)
        self.adapter.test_custom(URL, KEY, 'm', self.done)
        self.assertNotIn('custom', self.adapter.state()['verified'])


if __name__ == '__main__':
    unittest.main()
