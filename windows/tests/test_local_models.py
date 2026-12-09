"""E8a: local polish vendors (Ollama, LM Studio) on Windows: config, polishing, and the adapter calls."""
import http.server
import io
import json
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

import providers
import whispertyper_win  # noqa: F401
from tests import test_app_save_verify as save_verify
from tests import test_app_table_polish as table_polish
from whispertyper_win import config
from tests.test_groq_config import HomeTestCase


class RedirectingServer:
    """A real 127.0.0.1 server: /v1/models answers 302 to /elsewhere, which would list a model if reached."""

    def __init__(self):
        outer = self
        self.hits = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                outer.hits.append(self.path)
                if self.path == "/v1/models":
                    self.send_response(302)
                    self.send_header("Location", "/elsewhere")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                else:
                    body = json.dumps({"data": [{"id": "sneaky"}]}).encode()
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

            def log_message(self, *args):
                pass
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base_url = "http://127.0.0.1:%d/v1" % self.server.server_port

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def table(self, providers):
        """providers.PROVIDERS with Ollama pointed at this server."""
        return [{**p, "base_url": self.base_url} if p["id"] == "ollama" else p for p in providers.PROVIDERS]


class LocalModelConfigTests(HomeTestCase):
    def test_unset_means_no_model(self):
        self.assertIsNone(config.get_local_model('ollama'))
        self.assertIsNone(config.get_local_model('lmstudio'))

    def test_set_validates_trims_and_round_trips_beside_other_settings(self):
        config.set_mode('clean')
        config.set_local_model('ollama', ' qwen3.5:4b ')
        config.set_local_model('lmstudio', 'qwen3-4b')
        self.assertEqual(config.get_local_model('ollama'), 'qwen3.5:4b')
        self.assertEqual(config.get_local_model('lmstudio'), 'qwen3-4b')
        self.assertEqual(config.get_mode(), 'clean')

    def test_bad_values_raise_with_a_message_and_leave_the_saved_one(self):
        config.set_local_model('ollama', 'good')
        for bad in ('', '  ', 'a\nb', 'x' * 201, None):
            with self.assertRaises(ValueError) as caught:
                config.set_local_model('ollama', bad)
            self.assertTrue(str(caught.exception))
        self.assertEqual(config.get_local_model('ollama'), 'good')

    def test_only_local_vendors_have_a_model(self):
        with self.assertRaises(ValueError):
            config.set_local_model('custom', 'm')
        self.assertIsNone(config.get_local_model('custom'))

    def test_a_hand_edited_bad_value_reads_as_unset(self):
        self.write_config('ollama_model=\n')
        self.assertIsNone(config.get_local_model('ollama'))


class AppLocalPolishTests(unittest.TestCase):
    def setUp(self):
        fixture = table_polish.AppTableVendorPolishTests('test_vendor_chosen_with_set_polish_reaches_its_endpoint_with_its_own_key')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture, self.app, self.config = fixture, fixture.app, fixture.app_mod.config
        self.recorder = fixture.recorder

    def test_ollama_polishes_through_its_table_address_with_the_saved_model_and_no_key(self):
        self.config.set_polish('ollama')
        self.config.set_local_model('ollama', 'qwen3.5:4b')
        self.fixture.utterance()
        self.assertEqual(self.app.pasted, [('我明天下午開會討論預算。', None)])
        request = self.recorder.request
        self.assertEqual(request.full_url, 'http://localhost:11434/v1/chat/completions')
        body = json.loads(request.data.decode())
        self.assertEqual((body['model'], body['reasoning_effort']), ('qwen3.5:4b', 'none'))
        self.assertIsNone(request.get_header('Authorization'))

    def test_no_chosen_model_makes_no_request_and_falls_back_to_rules_with_a_warning(self):
        self.config.set_polish('lmstudio')
        self.fixture.utterance()
        self.assertIsNone(self.recorder.request)
        self.assertEqual(self.app.pasted[0][1], 'LM Studio（本機） 還沒選模型，已改用規則整理。')


class LocalAdapterTests(unittest.TestCase):
    def setUp(self):
        fixture = save_verify.SaveAndVerifyTests('test_valid_groq_key_is_stored_then_verified_in_background')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.app = fixture.app
        self.adapter = self.app.providers_adapter
        self.calls, self.results = [], []

        def opener(request, timeout=None):
            self.calls.append((request.get_method(), request.full_url, timeout))
            if request.full_url.endswith('/v1/models'):
                return io.BytesIO(json.dumps({'data': [{'id': 'qwen3.5:4b'}, {'id': 'bge-m3:latest'}]}).encode())
            if request.full_url.endswith('/api/show'):
                caps = ['embedding'] if json.loads(request.data)['model'].startswith('bge') else ['completion']
                return io.BytesIO(json.dumps({'capabilities': caps}).encode())
            if request.full_url.endswith('/chat/completions'):
                return io.BytesIO(json.dumps({'choices': [{'message': {'content': '我們明天下午四點開會。'}}]}).encode())
            raise ConnectionRefusedError()
        self.app.key_check_opener = opener

    def test_local_models_reports_detection_and_the_saved_choice(self):
        config.set_local_model('ollama', 'qwen3.5:4b')
        self.assertEqual(self.adapter.local_models('ollama'),
                         {'running': True, 'models': ['qwen3.5:4b'], 'model': 'qwen3.5:4b'})
        self.assertTrue(self.calls)
        self.assertTrue(all(url.startswith('http://localhost:11434/') for _, url, _ in self.calls))

    def test_nothing_running_is_an_answer_not_an_error(self):
        self.app.key_check_opener = lambda request, timeout=None: (_ for _ in ()).throw(ConnectionRefusedError())
        self.assertEqual(self.adapter.local_models('lmstudio'), {'running': False, 'models': [], 'model': ''})

    def test_saving_a_model_validates_and_reports_in_state(self):
        self.assertEqual(self.adapter.save_local_model('ollama', ' qwen3.5:4b '), (True, '已儲存'))
        self.assertEqual(config.get_local_model('ollama'), 'qwen3.5:4b')
        ok, message = self.adapter.save_local_model('ollama', '  ')
        self.assertEqual((ok, message), (False, '請輸入模型名稱'))
        self.assertEqual(config.get_local_model('ollama'), 'qwen3.5:4b')
        state = self.adapter.state()
        self.assertEqual(state['ollama'], {'configured': True, 'model': 'qwen3.5:4b'})
        self.assertEqual(state['lmstudio'], {'configured': False, 'model': ''})

    def test_a_config_write_failure_is_a_message_not_an_exception(self):
        with mock.patch.object(config, '_write_value', side_effect=OSError('read-only')):
            ok, message = self.adapter.save_local_model('ollama', 'm')
        self.assertFalse(ok)
        self.assertTrue(message)
        self.assertNotIn('read-only', message)

    def test_detection_through_the_default_opener_never_follows_a_redirect(self):
        server = RedirectingServer()
        self.addCleanup(server.close)
        self.app.key_check_opener = urllib.request.urlopen  # what a real App starts with
        with mock.patch.object(providers, 'PROVIDERS', server.table(providers)):
            result = self.adapter.local_models('ollama')
        self.assertEqual(result, {'running': False, 'models': [], 'model': ''})
        self.assertEqual(server.hits, ['/v1/models'])

    def test_a_vendor_that_is_not_local_is_refused(self):
        self.assertEqual(self.adapter.save_local_model('custom', 'm')[0], False)
        self.assertEqual(self.adapter.local_models('custom'), {'running': False, 'models': [], 'model': ''})

    def test_test_local_runs_on_the_injected_spawner_not_inline_and_reports_the_polished_sentence(self):
        pending = []
        self.app.spawn = pending.append
        self.adapter.test_local('ollama', 'qwen3.5:4b', lambda ok, message: self.results.append((ok, message)))
        self.assertEqual((self.results, self.calls), ([], []))  # nothing happens until the thread runs
        pending[0]()
        self.assertEqual(self.results, [(True, '我們明天下午四點開會。')])
        self.assertEqual(self.calls[-1][1], 'http://localhost:11434/v1/chat/completions')

    def test_test_local_failure_is_a_plain_reason(self):
        self.app.key_check_opener = lambda request, timeout=None: (_ for _ in ()).throw(ConnectionRefusedError())
        self.adapter.test_local('ollama', 'm', lambda ok, message: self.results.append((ok, message)))
        self.assertEqual(self.results, [(False, '連不上，請確認網址與服務是否已啟動。')])


if __name__ == '__main__':
    unittest.main()
