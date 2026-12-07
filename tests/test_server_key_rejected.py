import os
os.environ["WHISPERTYPER_NO_CLOUD"] = "1"
import json
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np

import key_rejection
import text_processing
import whisper_server as module


class _Base(unittest.TestCase):
    def setUp(self):
        self.previous = module.engine
        module.engine = module.WhisperEngine(transcriber=lambda *a, **k: {'text': '我明天開會討論預算'})
        module.engine.warmed = True
        module.engine.speech_detector = lambda audio: [{"start": 0, "end": len(audio)}]
        self.temp = tempfile.TemporaryDirectory()
        self.config_path = Path(self.temp.name) / 'config'
        patches = [patch.object(text_processing, 'CONFIG_PATH', str(self.config_path)),
                   patch.object(module, 'VOCAB_PATH', str(Path(self.temp.name) / 'vocabulary.txt')),
                   patch.object(module, 'get_groq_key', lambda: 'gsk_test')]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.wav = Path(self.temp.name) / 'sample.wav'
        audio = (np.sin(np.arange(16000) * .08) * 10000).astype(np.int16)
        with wave.open(str(self.wav), 'wb') as stream:
            stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
            stream.writeframes(audio.tobytes())

    def tearDown(self):
        module.engine = self.previous
        self.temp.cleanup()

    def groq_asr(self, rejected):
        def fake(*args, **kwargs):
            if rejected:
                key_rejection.note()
            return None
        return patch.object(module.cloud_asr, 'groq_transcribe', fake)


class KeyRejectedInTranscribeResultTests(_Base):
    def test_rejected_groq_asr_key_is_listed_and_local_still_answers(self):
        with self.groq_asr(rejected=True):
            result = module.engine.transcribe_file(str(self.wav), mode='raw')
        self.assertEqual(result['key_rejected'], ['groq'])
        self.assertEqual(result['text'], '我明天開會討論預算')

    def test_unreachable_groq_asr_is_not_listed(self):
        with self.groq_asr(rejected=False):
            result = module.engine.transcribe_file(str(self.wav), mode='raw')
        self.assertEqual(result['key_rejected'], [])

    def test_utterance_without_cloud_reports_empty_list(self):
        self.config_path.write_text('asr=local\n')
        result = module.engine.transcribe_file(str(self.wav), mode='raw')
        self.assertEqual(result['key_rejected'], [])

    def test_short_recording_early_return_also_has_the_field(self):
        silent = Path(self.temp.name) / 'short.wav'
        with wave.open(str(silent), 'wb') as stream:
            stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
            stream.writeframes(b'\x00\x00' * 100)
        self.assertEqual(module.engine.transcribe_file(str(silent), mode='raw')['key_rejected'], [])

    def test_rejected_groq_polish_key_is_listed(self):
        self.config_path.write_text('asr=local\npolish=groq\n')

        def fake(*args, **kwargs):
            key_rejection.note()
            return None
        with patch.object(module.cloud_polish, 'groq_polish', fake):
            result = module.engine.transcribe_file(str(self.wav), mode='ai')
        self.assertEqual(result['key_rejected'], ['groq'])
        self.assertEqual(result['polish_engine'], 'rules')

    def test_asr_and_polish_rejections_are_merged_without_duplicates(self):
        self.config_path.write_text('polish=groq\n')

        def fake_polish(*args, **kwargs):
            key_rejection.note()
            return None
        with self.groq_asr(rejected=True), patch.object(module.cloud_polish, 'groq_polish', fake_polish):
            result = module.engine.transcribe_file(str(self.wav), mode='ai')
        self.assertEqual(result['key_rejected'], ['groq'])


class KeyRejectedInErrorResponseTests(_Base):
    """Groq answers 401, then the local fallback crashes: the error reply still says so."""

    def setUp(self):
        super().setUp()
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), module.RequestHandler)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def post(self):
        body = json.dumps({'wav_path': str(self.wav), 'mode': 'raw'}).encode()
        request = urllib.request.Request(
            'http://127.0.0.1:%d/transcribe' % self.server.server_port, data=body,
            headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.load(error)

    def crash_local(self, error):
        def decode(*args, **kwargs):
            raise error
        module.engine.decode = decode

    def test_unexpected_local_failure_after_rejection_keeps_the_list_in_the_500(self):
        self.crash_local(Exception('decoder crashed'))
        with self.groq_asr(rejected=True):
            status, data = self.post()
        self.assertEqual(status, 500)
        self.assertEqual(data['key_rejected'], ['groq'])

    def test_runtime_error_after_rejection_keeps_the_list_in_the_503(self):
        self.crash_local(RuntimeError('model not ready'))
        with self.groq_asr(rejected=True):
            status, data = self.post()
        self.assertEqual(status, 503)
        self.assertEqual(data['key_rejected'], ['groq'])

    def test_failure_without_rejection_reports_an_empty_list(self):
        self.crash_local(Exception('decoder crashed'))
        with self.groq_asr(rejected=False):
            status, data = self.post()
        self.assertEqual(status, 500)
        self.assertEqual(data['key_rejected'], [])

if __name__ == '__main__':
    unittest.main()
