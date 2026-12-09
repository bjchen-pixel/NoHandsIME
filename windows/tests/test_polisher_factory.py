import io
import json
import os
import tempfile
import unittest
import urllib.error
from unittest import mock

import whispertyper_win  # noqa: F401
import providers
from whispertyper_win import config, pipeline
from .test_groq_config import FakeKeyring

FAKE = {'id': 'fake', 'label': 'Fake', 'asr': False, 'polish': True, 'needs_key': True,
        'key_file': 'fake.key', 'env_var': 'FAKE_API_KEY', 'keychain_service': 'FAKE_CRED',
        'polish_api': 'openai_chat', 'base_url': 'https://fake.test/v1',
        'polish_model': 'fake-1', 'polish_extra': {}, 'asr_prompt': False}


class Recorder:
    def __init__(self, content='今天要開會。'):
        self.content = content
        self.request = None

    def __call__(self, request, timeout=None):
        self.request = request
        return io.BytesIO(json.dumps({'choices': [{'message': {'content': self.content}}]}).encode())


def rejecting(request, timeout=None):
    raise urllib.error.HTTPError(request.full_url, 401, 'no', {}, io.BytesIO())


class WindowsPolisherSelectionTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(providers, 'PROVIDERS', providers.PROVIDERS + [FAKE])
        patcher.start()
        self.addCleanup(patcher.stop)

    def process(self, polish, **kwargs):
        info = {}
        result = pipeline.process('嗯，今天要開會', 'ai', polish=polish, already_normalized=True,
                                  info=info, **kwargs)
        return result, info

    def test_table_vendor_is_selectable_and_posts_to_its_endpoint(self):
        rec = Recorder()
        (text, warning), info = self.process('fake', opener=rec, key_for=lambda v: 'key-for-' + v)
        self.assertEqual((text, warning), ('今天要開會。', None))
        self.assertEqual(info['polish_engine'], 'fake:fake-1')
        self.assertEqual(rec.request.full_url, 'https://fake.test/v1/chat/completions')
        self.assertEqual(json.loads(rec.request.data.decode())['model'], 'fake-1')
        self.assertEqual(rec.request.get_header('Authorization'), 'Bearer key-for-fake')

    def test_table_vendor_without_key_warns_with_label(self):
        (text, warning), _ = self.process('fake', opener=Recorder(), key_for=lambda v: None)
        self.assertEqual(warning, '找不到 Fake 金鑰，已改用規則整理。')

    def test_table_vendor_rejected_key_is_reported_by_vendor_id(self):
        info = {}
        text, warning = pipeline.process('嗯，今天要開會', 'ai', polish='fake', already_normalized=True,
                                         opener=rejecting, key_for=lambda v: 'k', info=info)
        self.assertEqual(warning, 'Fake 金鑰失效，已改用規則整理。')
        self.assertEqual(info['key_rejected'], ('fake',))

    def test_unknown_polish_value_falls_back_to_groq(self):
        (text, warning), info = self.process('nonsense', groq_key_provider=lambda: None)
        self.assertEqual(warning, '找不到 Groq 金鑰，已改用規則整理。')

    def test_legacy_default_without_polish_is_still_deepseek(self):
        (text, warning), _ = self.process(None, key_provider=lambda: None)
        self.assertEqual(warning, '找不到 DeepSeek 金鑰，已改用規則整理。')


class ProviderKeyLookupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        env = {k: v for k, v in os.environ.items() if k not in ('FAKE_API_KEY', 'WHISPERTYPER_NO_CLOUD')}
        env['WHISPERTYPER_HOME'] = tmp.name
        for p in (mock.patch.dict(os.environ, env, clear=True),
                  mock.patch.object(providers, 'PROVIDERS', providers.PROVIDERS + [FAKE])):
            p.start()
            self.addCleanup(p.stop)

    def test_env_var_then_file_then_credential_named_by_the_table(self):
        credential = FakeKeyring({('WhisperTyper', 'FAKE_CRED'): 'from_cred'})
        self.assertEqual(config.get_provider_key('fake', keyring_backend=credential), 'from_cred')
        with open(os.path.join(self.dir, 'fake.key'), 'w') as handle:
            handle.write('from_file\n')
        self.assertEqual(config.get_provider_key('fake', keyring_backend=credential), 'from_file')
        os.environ['FAKE_API_KEY'] = ' from_env '
        self.assertEqual(config.get_provider_key('fake', keyring_backend=credential), 'from_env')

    def test_unknown_vendor_has_no_key(self):
        self.assertIsNone(config.get_provider_key('nope', keyring_backend=FakeKeyring()))
