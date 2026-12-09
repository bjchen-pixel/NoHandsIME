import json
import logging
import os
import tempfile
import types
import unittest
from unittest import mock

import numpy as np

import providers
from tests.test_app_groq import _load_app_module_portable
from tests.test_app_key_rejected import speech_like
from .test_groq_config import FAKE_VENDOR
from .test_polisher_factory import Recorder


class AppTableVendorPolishTests(unittest.TestCase):
    """Through App._work: config.set_polish -> pipeline.process(key_for=config.get_provider_key)
    -> the table vendor's endpoint with its key. The opener is a fake; nothing touches the network."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = tmp.name
        for patcher in (mock.patch.dict(os.environ, {'WHISPERTYPER_HOME': tmp.name}),
                        mock.patch.object(providers, 'PROVIDERS', providers.PROVIDERS + [FAKE_VENDOR])):
            patcher.start()
            self.addCleanup(patcher.stop)
        for name in ('GROQ_API_KEY', 'FAKE_KEY', 'WHISPERTYPER_NO_CLOUD'):
            os.environ.pop(name, None)
        self.app_mod = _load_app_module_portable()
        app = self.app_mod.App()
        app._icon_image = lambda: 'img'
        app.notifications, app.pasted = [], []
        app.notify = lambda title, msg: app.notifications.append((title, msg))
        app.output = lambda text, warning: app.pasted.append((text, warning))
        app._refresh_tray = lambda: None
        app.model = types.SimpleNamespace(
            transcribe=lambda *a, **kw: ([types.SimpleNamespace(
                text='我明天下午開會討論預算', avg_logprob=-0.2,
                compression_ratio=1.1, no_speech_prob=0.05)], None))
        app.model_ready.set()
        self.app = app
        self.recorder = Recorder('我明天下午開會討論預算。')
        real_process = self.app_mod.pipeline.process

        def process_with_fake_opener(*args, **kwargs):
            kwargs['opener'] = self.recorder  # the only thing the test injects; key_for is the app's own
            return real_process(*args, **kwargs)
        for patcher in (mock.patch.object(self.app_mod.pipeline, 'process', process_with_fake_opener),
                        mock.patch.object(self.app_mod.config, 'get_asr', lambda: 'local'),
                        mock.patch.object(self.app_mod, 'SPEECH_DETECTOR',
                                          lambda audio: [{'start': 0, 'end': len(audio)}])):
            patcher.start()
            self.addCleanup(patcher.stop)

    def utterance(self):
        self.app.session.toggle(0.0)
        self.app.session.toggle(1.0)
        self.app._work(speech_like())

    def test_vendor_chosen_with_set_polish_reaches_its_endpoint_with_its_own_key(self):
        self.app_mod.config.set_polish('fake')
        with open(os.path.join(self.home, 'fake.key'), 'w', encoding='utf-8') as f:
            f.write('fk-from-file')
        self.utterance()
        self.assertEqual(self.app.pasted, [('我明天下午開會討論預算。', None)])
        self.assertEqual(self.recorder.request.full_url, 'https://fake.test/v1/chat/completions')
        self.assertEqual(json.loads(self.recorder.request.data.decode())['model'], 'fake-1')
        self.assertEqual(self.recorder.request.get_header('Authorization'), 'Bearer fk-from-file')
