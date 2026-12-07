import os
os.environ["WHISPERTYPER_NO_CLOUD"] = "1"
import io
import json
import subprocess
import logging
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from http.server import ThreadingHTTPServer
from unittest.mock import patch
import text_processing
import whisper_server as module


class SettingsServerBase(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), module.RequestHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = 'http://127.0.0.1:' + str(self.server.server_port)
        self.temp = tempfile.TemporaryDirectory()
        self.config_path = Path(self.temp.name) / 'sub' / 'config'
        self.key_path = Path(self.temp.name) / 'groq.key'
        self.patches = [patch.object(text_processing, 'CONFIG_PATH', str(self.config_path)),
                        patch.object(text_processing, 'GROQ_KEY_FILE', str(self.key_path))]
        for p in self.patches:
            p.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        for p in self.patches:
            p.stop()
        self.temp.cleanup()

    def request(self, path, body=None, origin=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, headers={
            'Content-Type': 'application/json', **({'Origin': origin} if origin else {})})
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.load(error)


class HealthAsrTests(SettingsServerBase):
    def test_health_reports_current_asr_engine_without_touching_keychain(self):
        with patch.object(text_processing, 'get_groq_key', side_effect=AssertionError('keychain')), \
             patch.object(module, 'get_groq_key', side_effect=AssertionError('keychain')):
            status, data = self.request('/health')
        self.assertEqual(status, 200)
        self.assertEqual(data['asr'], text_processing.asr_engine_setting())
        self.assertIn(data['asr'], ('groq', 'local'))


class WriteConfigValueTests(SettingsServerBase):
    def test_updates_existing_line_and_preserves_comments_and_other_lines(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("# my comment\nfoo=bar\nasr=local\n\nbaz = qux\n", encoding="utf-8")
        module.write_config_value("asr", "groq")
        self.assertEqual(self.config_path.read_text(encoding="utf-8"),
                         "# my comment\nfoo=bar\nasr=groq\n\nbaz = qux\n")

    def test_adds_missing_name_and_creates_file_and_parent_dir(self):
        self.assertFalse(self.config_path.parent.exists())
        module.write_config_value("asr", "groq")
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), "asr=groq\n")
        module.write_config_value("other", "1")
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), "asr=groq\nother=1\n")


class AsrEndpointTests(SettingsServerBase):
    def test_post_asr_writes_config_and_setting_follows(self):
        for value in ("local", "groq"):
            status, data = self.request('/asr', {'asr': value})
            self.assertEqual((status, data), (200, {'success': True, 'asr': value}))
            self.assertEqual(text_processing.asr_engine_setting(), value)
            self.assertEqual(self.request('/health')[1]['asr'], value)

    def test_post_asr_rejects_other_values_and_leaves_file_untouched(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("asr=local\n", encoding="utf-8")
        for bad in ("cloud", "", None, 1, ["groq"]):
            status, data = self.request('/asr', {'asr': bad})
            self.assertEqual(status, 400)
            self.assertFalse(data['success'])
            self.assertTrue(data['error'])
        self.assertEqual(self.request('/asr', {})[0], 400)
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), "asr=local\n")


FAKE_KEY = "gsk_" + "a" * 52


def leaks_key(text, key=FAKE_KEY):
    return any(key[i:i + 8] in text for i in range(len(key) - 7))


class GroqKeyCheckTests(SettingsServerBase):
    def test_check_stays_offline(self):
        def boom(*args, **kwargs):
            raise AssertionError("network used by /groq_key/check")
        with patch.object(module, 'KEY_CHECK_OPENER', boom):
            status, data = self.request('/groq_key/check', {'key': FAKE_KEY})
        self.assertEqual((status, data['valid']), (200, True))

    def test_check_reports_validity_without_echoing_the_key(self):
        cases = [(FAKE_KEY, True), ("gsk_" + "b" * 10, False), ("", False), ("abc", False)]
        for raw, valid in cases:
            status, data = self.request('/groq_key/check', {'key': raw})
            self.assertEqual(status, 200)
            self.assertTrue(data['success'])
            self.assertEqual(data['valid'], valid, raw)
            self.assertTrue(data['message'])
            self.assertFalse(leaks_key(json.dumps(data, ensure_ascii=False), raw) if len(raw) >= 8 else False)
        self.assertFalse(self.key_path.exists())

    def test_check_never_leaks_valid_key_in_response(self):
        _, data = self.request('/groq_key/check', {'key': FAKE_KEY})
        self.assertFalse(leaks_key(json.dumps(data, ensure_ascii=False)))


class FakeResponse:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return b"{}"


class GroqKeySaveTests(SettingsServerBase):
    def setUp(self):
        super().setUp()
        self.calls = []

        def opener(request, timeout=None):
            self.calls.append(request)
            return FakeResponse()
        self.opener = opener
        patcher = patch.object(module, 'KEY_CHECK_OPENER', opener)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_invalid_key_is_rejected_and_nothing_written(self):
        status, data = self.request('/groq_key', {'key': 'gsk_short'})
        self.assertEqual(status, 400)
        self.assertFalse(data['success'])
        self.assertTrue(data['error'])
        self.assertFalse(self.key_path.exists())
        self.assertEqual(self.calls, [])

    def test_valid_key_is_saved_0600_and_verified(self):
        status, data = self.request('/groq_key', {'key': FAKE_KEY})
        self.assertEqual(status, 200)
        self.assertEqual(data['success'], True)
        self.assertEqual(data['verified'], True)
        self.assertTrue(data['message'])
        self.assertEqual(self.key_path.read_text(encoding="utf-8").strip(), FAKE_KEY)
        self.assertEqual(self.key_path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(len(self.calls), 1)
        self.assertFalse(leaks_key(json.dumps(data, ensure_ascii=False)))

    def test_rejected_key_is_still_saved_but_reported_unverified(self):
        def deny(request, timeout=None):
            raise urllib.error.HTTPError(request.full_url, 401, "no", {}, io.BytesIO(b""))
        with patch.object(module, 'KEY_CHECK_OPENER', deny):
            status, data = self.request('/groq_key', {'key': FAKE_KEY})
        self.assertEqual(status, 200)
        self.assertEqual((data['success'], data['verified']), (True, False))
        self.assertTrue(self.key_path.exists())

    def test_doubled_paste_is_saved_once(self):
        status, data = self.request('/groq_key', {'key': FAKE_KEY + FAKE_KEY})
        self.assertEqual(status, 200)
        self.assertEqual(self.key_path.read_text(encoding="utf-8").strip(), FAKE_KEY)
        self.assertFalse(leaks_key(json.dumps(data, ensure_ascii=False)))

    def test_key_never_appears_in_any_log_stdout_or_stderr(self):
        import contextlib
        out, err = io.StringIO(), io.StringIO()
        root = logging.getLogger()
        previous = root.level
        root.setLevel(logging.DEBUG)
        responses = []
        with self.assertLogs(None, level="DEBUG") as captured, \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            logging.getLogger("WhisperServer").info("sentinel")
            responses.append(self.request('/groq_key', {'key': FAKE_KEY})[1])
            responses.append(self.request('/groq_key', {'key': FAKE_KEY[:20]})[1])
            with patch.object(module.cloud_asr, 'save_key', side_effect=OSError("disk " + FAKE_KEY)):
                status, data = self.request('/groq_key', {'key': FAKE_KEY})
            self.assertEqual(status, 500)
            responses.append(data)
            responses.append(self.request('/groq_key/check', {'key': FAKE_KEY})[1])
        root.setLevel(previous)
        everything = "\n".join(captured.output) + out.getvalue() + err.getvalue() \
            + json.dumps(responses, ensure_ascii=False)
        self.assertFalse(leaks_key(everything))

    def test_unreachable_groq_saves_key_and_reports_verified_null(self):
        def offline(request, timeout=None):
            raise urllib.error.URLError("down " + FAKE_KEY)
        with patch.object(module, 'KEY_CHECK_OPENER', offline):
            status, data = self.request('/groq_key', {'key': FAKE_KEY})
        self.assertEqual(status, 200)
        self.assertIs(data['success'], True)
        self.assertIsNone(data['verified'])
        self.assertTrue(data['message'])
        self.assertEqual(self.key_path.read_text(encoding="utf-8").strip(), FAKE_KEY)
        self.assertFalse(leaks_key(json.dumps(data, ensure_ascii=False)))


class OriginAndRequestIdTests(SettingsServerBase):
    def test_new_post_paths_refuse_origin_header_and_write_nothing(self):
        bodies = {'/asr': {'asr': 'local'}, '/groq_key/check': {'key': FAKE_KEY}, '/groq_key': {'key': FAKE_KEY}}
        for path, body in bodies.items():
            status, _ = self.request(path, body, origin='https://evil.example')
            self.assertEqual(status, 403, path)
        self.assertFalse(self.config_path.exists())
        self.assertFalse(self.key_path.exists())

    def test_request_id_is_optional_on_new_paths(self):
        self.assertEqual(self.request('/asr', {'asr': 'local'})[0], 200)
        self.assertEqual(self.request('/asr', {'asr': 'groq', 'request_id': 'abc'})[0], 200)
        self.assertEqual(self.request('/groq_key/check', {'key': FAKE_KEY})[0], 200)


class ConfigWriterRobustnessTests(SettingsServerBase):
    def test_duplicate_lines_do_not_shadow_the_new_value(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("asr=local\npolish=groq\nasr=local\n", encoding="utf-8")
        status, data = self.request('/asr', {'asr': 'groq'})
        self.assertEqual(status, 200)
        self.assertEqual(text_processing.asr_engine_setting(), 'groq')
        self.assertIn("polish=groq", self.config_path.read_text(encoding="utf-8"))

    def test_existing_file_mode_is_preserved(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("asr=local\n", encoding="utf-8")
        os.chmod(self.config_path, 0o600)
        module.write_config_value("asr", "groq")
        self.assertEqual(self.config_path.stat().st_mode & 0o777, 0o600)
        self.assertEqual([p.name for p in self.config_path.parent.iterdir()], ["config"])


class PolishEndpointTests(SettingsServerBase):
    def test_post_polish_writes_config_and_setting_follows(self):
        for value in ("deepseek", "groq"):
            status, data = self.request('/polish', {'polish': value})
            self.assertEqual((status, data), (200, {'success': True, 'polish': value}))
            self.assertEqual(text_processing.polish_engine_setting(), value)

    def test_post_polish_rejects_other_values_and_leaves_file_untouched(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text("polish=groq\n", encoding="utf-8")
        for bad in ("openai", "", None, 1, ["deepseek"], "DeepSeek"):
            status, data = self.request('/polish', {'polish': bad})
            self.assertEqual(status, 400)
            self.assertFalse(data['success'])
            self.assertTrue(data['error'])
        self.assertEqual(self.request('/polish', {})[0], 400)
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), "polish=groq\n")


DS_KEY = "sk-" + "q7Zx" * 8


class DeepseekBase(SettingsServerBase):
    def setUp(self):
        super().setUp()
        self.ds_key_path = Path(self.temp.name) / 'deepseek.key'
        patcher = patch.object(text_processing, 'KEY_DIR', self.temp.name)
        patcher.start()
        self.addCleanup(patcher.stop)


class DeepseekKeyCheckTests(DeepseekBase):
    def test_check_is_offline_and_reports_validity_without_echoing_or_saving(self):
        def boom(*args, **kwargs):
            raise AssertionError("network used by /deepseek_key/check")
        with patch.object(module, 'KEY_CHECK_OPENER', boom):
            status, data = self.request('/deepseek_key/check', {'key': DS_KEY})
            self.assertEqual((status, data['success'], data['valid']), (200, True, True))
            self.assertFalse(leaks_key(json.dumps(data, ensure_ascii=False), DS_KEY))
            status, data = self.request('/deepseek_key/check', {'key': ' \n'})
            self.assertEqual((status, data['valid']), (200, False))
            self.assertTrue(data['message'])
        self.assertFalse(self.ds_key_path.exists())


class DeepseekKeySaveTests(DeepseekBase):
    def setUp(self):
        super().setUp()
        self.calls = []

        def opener(request, timeout=None):
            self.calls.append(request)
            return FakeResponse()
        patcher = patch.object(module, 'KEY_CHECK_OPENER', opener)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_empty_key_is_rejected_and_nothing_written_or_called(self):
        status, data = self.request('/deepseek_key', {'key': '  '})
        self.assertEqual(status, 400)
        self.assertFalse(data['success'])
        self.assertTrue(data['error'])
        self.assertFalse(self.ds_key_path.exists())
        self.assertEqual(self.calls, [])

    def test_valid_key_is_saved_0600_and_verified_against_deepseek(self):
        status, data = self.request('/deepseek_key', {'key': DS_KEY})
        self.assertEqual(status, 200)
        self.assertEqual((data['success'], data['verified']), (True, True))
        self.assertTrue(data['message'])
        self.assertEqual(self.ds_key_path.read_text(encoding="utf-8").strip(), DS_KEY)
        self.assertEqual(self.ds_key_path.stat().st_mode & 0o777, 0o600)
        self.assertEqual([c.full_url for c in self.calls], ["https://api.deepseek.com/models"])
        self.assertFalse(leaks_key(json.dumps(data, ensure_ascii=False), DS_KEY))

    def test_rejected_and_unreachable_are_reported_as_tri_state_and_key_is_kept(self):
        def deny(request, timeout=None):
            raise urllib.error.HTTPError(request.full_url, 401, "no", {}, io.BytesIO(b""))

        def offline(request, timeout=None):
            raise urllib.error.URLError("down " + DS_KEY)
        for opener, expected in ((deny, False), (offline, None)):
            with patch.object(module, 'KEY_CHECK_OPENER', opener):
                status, data = self.request('/deepseek_key', {'key': DS_KEY})
            self.assertEqual(status, 200)
            self.assertIs(data['success'], True)
            self.assertIs(data['verified'], expected)
            self.assertFalse(leaks_key(json.dumps(data, ensure_ascii=False), DS_KEY))
            self.assertEqual(self.ds_key_path.read_text(encoding="utf-8").strip(), DS_KEY)

    def test_doubled_paste_is_saved_once(self):
        status, _ = self.request('/deepseek_key', {'key': DS_KEY + DS_KEY})
        self.assertEqual(status, 200)
        self.assertEqual(self.ds_key_path.read_text(encoding="utf-8").strip(), DS_KEY)

    def test_402_and_429_responses_and_logs_never_contain_the_key(self):
        import contextlib
        out, err = io.StringIO(), io.StringIO()
        root = logging.getLogger()
        previous = root.level
        root.setLevel(logging.DEBUG)
        responses = []
        with self.assertLogs(None, level="DEBUG") as captured, \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            logging.getLogger("WhisperServer").info("sentinel")
            for code, expected_word in ((402, "餘額不足"), (429, "用量上限")):
                def opener(request, timeout=None, code=code):
                    raise urllib.error.HTTPError(request.full_url, code, "x", {}, io.BytesIO(b""))
                with patch.object(module, 'KEY_CHECK_OPENER', opener):
                    status, data = self.request('/deepseek_key', {'key': DS_KEY})
                self.assertEqual((status, data['verified']), (200, True))
                self.assertIn(expected_word, data['message'])
                responses.append(data)
        root.setLevel(previous)
        everything = "\n".join(captured.output) + out.getvalue() + err.getvalue() \
            + json.dumps(responses, ensure_ascii=False)
        self.assertFalse(leaks_key(everything, DS_KEY))

    def test_key_never_appears_in_any_log_stdout_stderr_or_error_response(self):
        import contextlib
        out, err = io.StringIO(), io.StringIO()
        root = logging.getLogger()
        previous = root.level
        root.setLevel(logging.DEBUG)
        responses = []
        with self.assertLogs(None, level="DEBUG") as captured, \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            logging.getLogger("WhisperServer").info("sentinel")
            responses.append(self.request('/deepseek_key', {'key': DS_KEY})[1])
            responses.append(self.request('/deepseek_key/check', {'key': DS_KEY})[1])
            with patch.object(module.cloud_asr, 'save_key', side_effect=OSError("disk " + DS_KEY)):
                status, data = self.request('/deepseek_key', {'key': DS_KEY})
            self.assertEqual(status, 500)
            responses.append(data)
            with patch.object(module.providers, 'check_deepseek_key', side_effect=OSError(DS_KEY)):
                status, data = self.request('/deepseek_key', {'key': DS_KEY})
            self.assertEqual(status, 500)
            responses.append(data)
        root.setLevel(previous)
        everything = "\n".join(captured.output) + out.getvalue() + err.getvalue() \
            + json.dumps(responses, ensure_ascii=False)
        self.assertFalse(leaks_key(everything, DS_KEY))


class NewEndpointsOriginTests(DeepseekBase):
    def test_polish_and_deepseek_paths_refuse_origin_header_and_write_nothing(self):
        bodies = {'/polish': {'polish': 'deepseek'}, '/deepseek_key/check': {'key': DS_KEY},
                  '/deepseek_key': {'key': DS_KEY}}
        for path, body in bodies.items():
            self.assertEqual(self.request(path, body, origin='https://evil.example')[0], 403, path)
        self.assertFalse(self.config_path.exists())
        self.assertFalse(self.ds_key_path.exists())


class HealthPolishAndKeysTests(DeepseekBase):
    def setUp(self):
        super().setUp()
        env = {k: v for k, v in os.environ.items() if k not in ("GROQ_API_KEY", "DEEPSEEK_API_KEY")}
        patcher = patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(text_processing.subprocess, 'run', side_effect=AssertionError('keychain'))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_health_reports_current_polish_setting(self):
        self.assertEqual(self.request('/health')[1]['polish'], 'groq')
        self.request('/polish', {'polish': 'deepseek'})
        self.assertEqual(self.request('/health')[1]['polish'], 'deepseek')

    def test_health_reports_key_presence_as_booleans_only(self):
        self.assertEqual(self.request('/health')[1]['keys'],
                         {'groq': {'present': False, 'from_env': False},
                          'deepseek': {'present': False, 'from_env': False}})
        self.ds_key_path.write_text(DS_KEY + "\n", encoding="utf-8")
        with patch.dict(os.environ, {'GROQ_API_KEY': FAKE_KEY}):
            status, data = self.request('/health')
        self.assertEqual(data['keys'], {'groq': {'present': True, 'from_env': True},
                                        'deepseek': {'present': True, 'from_env': False}})
        self.assertFalse(leaks_key(json.dumps(data, ensure_ascii=False), DS_KEY))
        self.assertFalse(leaks_key(json.dumps(data, ensure_ascii=False)))


class KeyFileDerivedFromProviderTableTests(DeepseekBase):
    def test_a_new_provider_entry_alone_is_enough_for_health_key_status(self):
        acme = {"id": "acme", "label": "Acme", "asr": False, "polish": True, "needs_key": True,
                "key_file": "acme.key", "env_var": "ACME_API_KEY_FOR_TEST", "keychain_service": "ACME_API_KEY_FOR_TEST"}
        (Path(self.temp.name) / "acme.key").write_text("whatever\n", encoding="utf-8")
        with patch.object(text_processing, 'KEY_DIR', self.temp.name), \
             patch.object(module.providers, 'PROVIDERS', module.providers.PROVIDERS + [acme]):
            status, data = self.request('/health')
        self.assertEqual(data['keys']['acme'], {'present': True, 'from_env': False})


class KeyEndpointUnexpectedErrorTests(DeepseekBase):
    def test_unexpected_exceptions_never_echo_their_text_or_log_the_key(self):
        import contextlib
        cases = [('/groq_key/check', FAKE_KEY, module.cloud_asr, 'validate_groq_key'),
                 ('/groq_key', FAKE_KEY, module.cloud_asr, 'check_groq_key'),
                 ('/deepseek_key/check', DS_KEY, module.providers, 'validate_deepseek_key'),
                 ('/deepseek_key', DS_KEY, module.providers, 'check_deepseek_key')]
        out, err = io.StringIO(), io.StringIO()
        root = logging.getLogger()
        previous = root.level
        root.setLevel(logging.DEBUG)
        seen = []
        with self.assertLogs(None, level="DEBUG") as captured, \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            logging.getLogger("WhisperServer").info("sentinel")
            for path, key, owner, name in cases:
                for error in (RuntimeError, ValueError):
                    with patch.object(owner, name, side_effect=error("boom " + key)):
                        status, data = self.request(path, {'key': key})
                    self.assertEqual(status, 500, (path, error))
                    self.assertFalse(data['success'])
                    self.assertNotIn("boom", json.dumps(data, ensure_ascii=False))
                    seen.append(data)
        root.setLevel(previous)
        everything = "\n".join(captured.output) + out.getvalue() + err.getvalue() \
            + json.dumps(seen, ensure_ascii=False)
        self.assertFalse(leaks_key(everything, FAKE_KEY))
        self.assertFalse(leaks_key(everything, DS_KEY))

    def test_ordinary_bad_key_field_still_reports_its_fixed_message_as_400(self):
        status, data = self.request('/deepseek_key', {'key': 123})
        self.assertEqual(status, 400)
        self.assertTrue(data['error'])


class KeychainPresenceTests(DeepseekBase):
    def setUp(self):
        super().setUp()
        env = {k: v for k, v in os.environ.items() if k not in ("GROQ_API_KEY", "DEEPSEEK_API_KEY")}
        env["WHISPERTYPER_NO_CLOUD"] = "0"
        patcher = patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.dict(text_processing._keychain_present, {}, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def fake_run(self, found):
        calls = []

        def run(command, **kwargs):
            calls.append((command, kwargs))
            return type("Done", (), {"returncode": 0 if command[command.index("-s") + 1] in found else 44})()
        return run, calls

    def test_refresh_asks_keychain_for_attributes_only_and_health_uses_the_cache(self):
        run, calls = self.fake_run({"DEEPSEEK_API_KEY"})
        with patch.object(text_processing.subprocess, 'run', run):
            module.refresh_keychain_presence()
            self.assertEqual(sorted(c[0][c[0].index("-s") + 1] for c in calls),
                             ["DEEPSEEK_API_KEY", "GROQ_API_KEY"])
            for command, kwargs in calls:
                self.assertEqual(command[:2], ["/usr/bin/security", "find-generic-password"])
                self.assertNotIn("-w", command)
                self.assertNotIn("-g", command)
                self.assertIs(kwargs.get("stdout"), subprocess.DEVNULL)  # output discarded, never captured
                self.assertIs(kwargs.get("stderr"), subprocess.DEVNULL)
            before = len(calls)
            for _ in range(3):
                keys = self.request('/health')[1]['keys']
            self.assertEqual(len(calls), before)
        self.assertEqual(keys, {'groq': {'present': False, 'from_env': False},
                                'deepseek': {'present': True, 'from_env': False}})

    def test_saving_a_vendor_key_refreshes_only_that_vendors_keychain_answer(self):
        run, calls = self.fake_run(set())
        opener = lambda request, timeout=None: FakeResponse()
        with patch.object(text_processing.subprocess, 'run', run), \
             patch.object(module, 'KEY_CHECK_OPENER', opener):
            self.assertEqual(self.request('/deepseek_key', {'key': DS_KEY})[0], 200)
            self.assertEqual([c[0][c[0].index("-s") + 1] for c in calls], ["DEEPSEEK_API_KEY"])
            self.request('/health')
            self.assertEqual(len(calls), 1)
            self.assertEqual(self.request('/groq_key', {'key': FAKE_KEY})[0], 200)
            self.assertEqual([c[0][c[0].index("-s") + 1] for c in calls], ["DEEPSEEK_API_KEY", "GROQ_API_KEY"])


class KeychainNoCloudTests(SettingsServerBase):
    def test_refresh_never_spawns_a_process_under_no_cloud(self):
        with patch.dict(os.environ, {"WHISPERTYPER_NO_CLOUD": "1"}), \
             patch.object(text_processing.subprocess, 'run', side_effect=AssertionError('subprocess')) as run:
            self.assertFalse(text_processing.refresh_keychain_presence("DEEPSEEK_API_KEY"))
            module.refresh_keychain_presence()
            module.refresh_keychain_presence("deepseek")
        run.assert_not_called()


class StartupTests(unittest.TestCase):
    def test_main_refreshes_keychain_presence_once_before_serving(self):
        events = []

        class FakeServer:
            daemon_threads = False

            def __init__(self, *args):
                pass

            def serve_forever(self):
                events.append("serve")
                raise KeyboardInterrupt

            def server_close(self):
                pass
        with patch.object(module, 'ThreadingHTTPServer', FakeServer), \
             patch.object(module, 'refresh_keychain_presence', lambda *a: events.append("refresh")), \
             patch.object(module.engine, 'warmup', lambda: None):
            module.main()
        self.assertEqual(events, ["refresh", "serve"])


class SaveThenHealthRoundTripTests(SettingsServerBase):
    def test_saved_deepseek_key_shows_up_in_health_with_a_single_path_source(self):
        # KEY_DIR is the only real source; KEY_FILE is a decoy so a divergent save path
        # can never write to the real ~/.config (create=True: the name may not exist at all).
        decoy = Path(self.temp.name) / 'decoy' / 'deepseek.key'
        env = {k: v for k, v in os.environ.items() if k not in ("GROQ_API_KEY", "DEEPSEEK_API_KEY")}
        with patch.dict(os.environ, env, clear=True), \
             patch.object(text_processing, 'KEY_DIR', self.temp.name), \
             patch.object(text_processing, 'KEY_FILE', str(decoy), create=True), \
             patch.object(module, 'KEY_CHECK_OPENER', lambda request, timeout=None: FakeResponse()):
            self.assertFalse(self.request('/health')[1]['keys']['deepseek']['present'])
            self.assertEqual(self.request('/deepseek_key', {'key': DS_KEY})[0], 200)
            self.assertEqual(self.request('/health')[1]['keys']['deepseek'],
                             {'present': True, 'from_env': False})
            self.assertEqual((Path(self.temp.name) / 'deepseek.key').read_text(encoding="utf-8").strip(), DS_KEY)
