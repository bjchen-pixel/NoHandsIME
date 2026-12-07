"""ProvidersAdapter: what the 「服務與金鑰…」 window sees and does (PROVIDERS-SPEC §2, §4)."""
import unittest
import urllib.error

from tests import test_app_save_verify as save_verify

DS_KEY, GROQ_KEY = save_verify.DS_KEY, save_verify.GROQ_KEY


class ProvidersAdapterTests(unittest.TestCase):
    def setUp(self):
        # Borrow the save/verify fixture (temp home, fake Credential Manager, fake opener).
        fixture = save_verify.SaveAndVerifyTests('test_valid_groq_key_is_stored_then_verified_in_background')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture, self.app, self.ring = fixture, fixture.app, fixture.ring
        self.results = fixture.results
        self.done = fixture.done

    def test_state_reports_choices_and_key_presence_without_key_text(self):
        adapter = self.app.providers_adapter
        adapter.select_asr('local')
        adapter.select_polish('deepseek')
        self.ring.stored[('WhisperTyper', 'GROQ_API_KEY')] = GROQ_KEY
        state = adapter.state()
        self.assertEqual((state['asr'], state['polish']), ('local', 'deepseek'))
        self.assertTrue(state['keys']['groq']['present'])
        self.assertFalse(state['keys']['deepseek']['present'])
        self.assertNotIn(GROQ_KEY, repr(state))

    def test_runtime_rejection_shows_as_rejected_in_the_window(self):
        self.app._notify_key_rejected('groq', 'asr')
        self.assertIs(self.app.providers_adapter.state()['verified']['groq'], False)

    def test_save_records_verification_and_notifies_without_the_key(self):
        adapter = self.app.providers_adapter
        adapter.save_and_verify_key('deepseek', DS_KEY, self.done)
        self.assertIs(self.results[0][0], True)
        self.assertIs(adapter.state()['verified']['deepseek'], True)
        self.assertEqual(len(self.app.notifications), 1)
        title, message = self.app.notifications[0]
        self.assertIn('DeepSeek', title)
        self.assertNotIn(DS_KEY, title + (message or ''))

    def test_rejected_on_save_is_shown_as_rejected(self):
        self.fixture.reply = urllib.error.HTTPError('https://api.deepseek.com/models', 401, 'no', {}, None)
        self.app.providers_adapter.save_and_verify_key('deepseek', DS_KEY, self.done)
        self.assertIs(self.app.providers_adapter.state()['verified']['deepseek'], False)
        self.assertIn('沒有生效', self.app.notifications[0][0])

