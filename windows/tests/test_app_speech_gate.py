import logging
import os
import tempfile
import types
import unittest
from unittest import mock

import numpy as np

import cloud_asr
import cloud_polish
from tests.test_app_groq import _load_app_module_portable


def speech_like(seconds=1.0):
    t = np.arange(int(16000 * seconds)) / 16000
    return (0.07 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


class AppSpeechGateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {'WHISPERTYPER_HOME': tmp.name})
        env.start()
        self.addCleanup(env.stop)
        for name in ('GROQ_API_KEY', 'DEEPSEEK_API_KEY', 'WHISPERTYPER_NO_CLOUD'):
            os.environ.pop(name, None)
        self.secret_key = 'gsk_' + 'a' * 52
        with open(os.path.join(tmp.name, 'groq.key'), 'w', encoding='utf-8') as f:
            f.write(self.secret_key)
        self.app_mod = _load_app_module_portable()
        self.local_calls = []
        app = self.app_mod.App()
        app._icon_image = lambda: 'img'
        app.notifications, app.pasted = [], []
        app.notify = lambda title, msg: app.notifications.append((title, msg))
        app.output = lambda text, warning: app.pasted.append((text, warning))
        app.model = types.SimpleNamespace(
            transcribe=lambda *a, **kw: (self.local_calls.append(1) or [
                types.SimpleNamespace(text='私人內容', avg_logprob=-0.2,
                                      compression_ratio=1.1, no_speech_prob=0.05)], None))
        app.model_ready.set()
        self.app = app
        self.records = []
        handler = logging.Handler()
        handler.emit = lambda rec: self.records.append(rec.getMessage())
        self.app_mod.log.addHandler(handler)
        self.app_mod.log.setLevel(logging.INFO)
        self.addCleanup(self.app_mod.log.removeHandler, handler)

    def work(self, detector):
        groq = mock.Mock(return_value={'text': '私人內容', 'segments': [
            {'text': '私人內容', 'avg_logprob': -0.2, 'compression_ratio': 1.1,
             'no_speech_prob': 0.05}]})
        with mock.patch.object(self.app_mod, 'SPEECH_DETECTOR', detector), \
             mock.patch.object(cloud_asr, 'groq_transcribe', groq), \
             mock.patch.object(cloud_polish, 'groq_polish', return_value=None):
            self.app.session.toggle(0.0)
            self.app.session.toggle(1.0)
            self.app._work(speech_like())
        return groq

    def test_no_speech_blocks_groq_local_and_paste_and_notifies(self):
        groq = self.work(lambda audio: [])
        groq.assert_not_called()
        self.assertEqual(self.local_calls, [])
        self.assertEqual(self.app.pasted, [])
        self.assertEqual(self.app.notifications, [('WhisperTyper', '未偵測到語音')])
        gate_lines = [r for r in self.records if 'speech gate' in r]
        self.assertEqual(len(gate_lines), 1)
        self.assertIn('reason=no_speech', gate_lines[0])
        for line in self.records:
            self.assertNotIn('私人內容', line)
            self.assertNotIn(self.secret_key, line)

    def test_detector_failure_still_sends_and_logs_detector_error(self):
        def broken(audio):
            raise RuntimeError('onnx exploded')
        groq = self.work(broken)
        groq.assert_called_once()
        self.assertEqual(len(self.app.pasted), 1)
        gate_lines = [r for r in self.records if 'speech gate' in r]
        self.assertEqual(len(gate_lines), 1)
        self.assertIn('reason=detector_error', gate_lines[0])
        for line in self.records:
            self.assertNotIn('私人內容', line)
            self.assertNotIn(self.secret_key, line)


if __name__ == '__main__':
    unittest.main()
