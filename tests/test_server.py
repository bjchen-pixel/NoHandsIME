import os
os.environ["WHISPERTYPER_NO_CLOUD"] = "1"  # 測試不連 DeepSeek
import json
import hashlib
import io
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import wave
from unittest.mock import patch
from pathlib import Path
from http.server import ThreadingHTTPServer
import numpy as np
import languages
import text_processing
import whisper_server as module


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.entered = threading.Event()
        self.release = threading.Event()
        self.decoded = 0
        def decode(*args, **kwargs):
            self.decoded += 1
            self.entered.set()
            self.release.wait(4)
            return {'text': '原始辨識 123，不要刪除。'}
        self.previous = module.engine
        module.engine = module.WhisperEngine(transcriber=decode)
        module.engine.warmed = True
        module.engine.speech_detector = lambda audio: [{"start": 0, "end": len(audio)}]
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), module.RequestHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = 'http://127.0.0.1:' + str(self.server.server_port)
        self.temp = tempfile.TemporaryDirectory()
        # Hermetic: never read the real ~/.config/whispertyper files.
        self.config_path = Path(self.temp.name) / 'config'
        self.vocab_path = Path(self.temp.name) / 'vocabulary.txt'
        self.patches = [patch.object(text_processing, 'CONFIG_PATH', str(self.config_path)),
                        patch.object(module, 'VOCAB_PATH', str(self.vocab_path))]
        for patcher in self.patches:
            patcher.start()
        self.wav = Path(self.temp.name) / 'sample.wav'
        audio = (np.sin(np.arange(16000) * .08) * 10000).astype(np.int16)
        with wave.open(str(self.wav), 'wb') as stream:
            stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
            stream.writeframes(audio.tobytes())

    def tearDown(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        module.engine = self.previous
        for patcher in self.patches:
            patcher.stop()
        self.temp.cleanup()

    def request(self, path, body=None, origin=None):
        request = urllib.request.Request(self.base + path, data=json.dumps(body).encode() if body is not None else None, headers={'Content-Type':'application/json', **({'Origin':origin} if origin else {})})
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.load(error)

    def test_default_prompt_does_not_seed_unspoken_technical_words(self):
        options = []
        def decode(audio, **kwargs):
            options.append(kwargs)
            return {'text': 'Python Python，這是實際辨識結果。'}
        module.engine.transcriber = decode
        status, data = self.request('/transcribe', {'wav_path': str(self.wav), 'mode': 'raw'})
        self.assertEqual(status, 200)
        self.assertNotIn('Python', options[0]['initial_prompt'], 'Default prompt must not seed the word hallucinated in recording 123')
        self.assertNotIn('API', options[0]['initial_prompt'])
        # Remove the prompt bias, not legitimate words or repetitions from ASR output.
        self.assertEqual(data['raw_text'], 'Python Python，這是實際辨識結果。')
        self.assertEqual(data['text'], data['raw_text'])
        status, _ = self.request('/transcribe', {'wav_path': str(self.wav), 'mode': 'raw', 'vocabulary': ['Python', 'ProjectZeta']})
        self.assertEqual(status, 200)
        self.assertIn('Python、ProjectZeta', options[1]['initial_prompt'])

    def test_vad_trims_only_the_asr_array_and_enables_decoder_fallback(self):
        module.engine.speech_detector = lambda audio: [{'start': 400, 'end': 12000}]
        captured = []
        def decode(audio, **kwargs):
            captured.append((audio.copy(), kwargs))
            return {'text': '繁體中文測試。'}
        module.engine.decode = decode
        before = hashlib.sha256(self.wav.read_bytes()).hexdigest()
        status, result = self.request('/transcribe', {'wav_path': str(self.wav), 'mode': 'raw'})
        self.assertEqual(status, 200)
        self.assertEqual(len(captured[0][0]), 11600)
        opts = captured[0][1]
        self.assertEqual(opts['temperature'], (0., .2, .4, .6, .8, 1.))
        self.assertTrue(opts['word_timestamps'])
        self.assertTrue(opts['condition_on_previous_text'])
        self.assertEqual(opts['hallucination_silence_threshold'], 2.)
        self.assertEqual(result['duration'], 1.)
        self.assertEqual(hashlib.sha256(self.wav.read_bytes()).hexdigest(), before)

    def test_no_vad_speech_never_reaches_whisper_or_qwen(self):
        module.engine.speech_detector = lambda audio: []
        module.engine.decode = lambda *a, **k: self.fail('Non-speech reached decoder')
        with patch.object(module, 'deepseek_clean') as refine:
            status, result = self.request('/transcribe', {'wav_path': str(self.wav), 'mode': 'ai'})
        self.assertEqual(status, 200)
        self.assertEqual(result['text'], '')
        refine.assert_not_called()

    def test_qwen_only_receives_filtered_segments_and_capped_repetition(self):
        self.config_path.write_text('polish=deepseek\n')  # legacy DeepSeek path
        module.engine.decode = lambda *a, **k: {'text': 'unfiltered', 'segments': [
            {'text': '可信內容。', 'avg_logprob': -.1},
            {'text': '不可信內容。', 'avg_logprob': -2.},
            {'text': '呃，' * 12}]}
        with patch.object(module, 'deepseek_clean', side_effect=lambda raw: (raw, None)) as refine:
            status, result = self.request('/transcribe', {'wav_path': str(self.wav), 'mode': 'ai'})
        self.assertEqual(status, 200)
        refine.assert_called_once_with('可信內容。' + '呃，' * 4)
        self.assertEqual(result['raw_text'], '可信內容。' + '呃，' * 4)

    def test_health_and_cancel_remain_responsive_during_decode(self):
        responses = []
        worker = threading.Thread(target=lambda: responses.append(self.request('/transcribe', {'wav_path':str(self.wav),'request_id':'request-1','mode':'raw'})))
        worker.start()
        self.assertTrue(self.entered.wait(2))
        started = time.monotonic()
        self.assertEqual(self.request('/health')[1]['status'], 'ready')
        self.assertEqual(self.request('/cancel', {'request_id':'request-1'})[0], 200)
        self.assertLess(time.monotonic()-started, 1.0)
        self.release.set()
        worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(responses[0][0], 409)
        self.assertTrue(responses[0][1]['cancelled'])
        self.assertNotIn('text', responses[0][1])

    def test_cancel_before_request_and_retry_new_id(self):
        self.request('/cancel', {'request_id':'cancelled'})
        self.assertEqual(self.request('/transcribe', {'wav_path':str(self.wav),'request_id':'cancelled','mode':'raw'})[0], 409)
        self.assertEqual(self.decoded, 0)
        self.release.set()
        status, data = self.request('/transcribe', {'wav_path':str(self.wav),'request_id':'retry-new-id','mode':'raw','vocabulary':['Typeless']})
        self.assertEqual(status, 200)
        self.assertEqual(data['raw_text'], data['text'])
        self.assertEqual(data['request_id'], 'retry-new-id')

    def test_readiness_and_validation(self):
        module.engine.warmed = False
        self.assertEqual(self.request('/health')[1]['status'], 'warming')
        self.assertEqual(self.request('/transcribe', {'wav_path':str(self.wav),'mode':'raw'})[0], 503)
        self.assertEqual(self.request('/mode', {'mode':'invalid'})[0], 400)
        self.assertEqual(self.request('/transcribe', [], origin=None)[0], 400)
        self.assertEqual(self.request('/cancel', {'request_id':'x'}, origin='https://example.com')[0], 403)

    def test_first_clean_request_and_repeated_mode_switches_keep_explicit_mode(self):
        self.config_path.write_text('polish=deepseek\n')  # legacy DeepSeek path
        self.release.set()
        with patch.object(module, 'deepseek_clean', return_value=('AI 整理 123，不要刪除。', None)):
            for index, mode in enumerate(['clean', 'ai', 'clean', 'raw', 'ai', 'clean']):
                # Deliberately disagree with /mode: each request is authoritative.
                self.request('/mode', {'mode': 'raw' if mode != 'raw' else 'ai'})
                status, result = self.request('/transcribe', {
                    'wav_path': str(self.wav), 'mode': mode, 'request_id': f'mode-{index}',
                })
                self.assertEqual(status, 200)
                self.assertTrue(result['success'])
                self.assertEqual(result['mode'], mode)
                self.assertEqual(result['raw_text'], '原始辨識 123，不要刪除。')
                self.assertTrue(result['text'])
                self.assertEqual(result['request_id'], f'mode-{index}')
                self.assertEqual(result['text'].startswith('AI'), mode == 'ai')

    def test_ai_failure_returns_deliverable_raw_text(self):
        self.config_path.write_text('polish=deepseek\n')  # legacy DeepSeek path
        self.release.set()
        with patch.object(module, 'deepseek_clean', return_value=('原始辨識 123，不要刪除。', '模型未回應，已保留原文。')):
            status, result = self.request('/transcribe', {'wav_path': str(self.wav), 'mode': 'ai'})
        self.assertEqual(status, 200)
        self.assertTrue(result['success'])
        self.assertEqual(result['text'], result['raw_text'])
        self.assertIsNotNone(result['refinement_warning'])

    def test_ai_mode_uses_deepseek_and_falls_back(self):
        self.config_path.write_text('polish=deepseek\n')  # legacy DeepSeek path
        module.engine.decode = lambda *a, **k: {'text': '呃我明天三点欸不是四点开会'}
        with patch.object(module, 'deepseek_clean', return_value=('我明天四點開會。', None)) as clean:
            status, result = self.request('/transcribe', {'wav_path': str(self.wav), 'mode': 'ai'})
        self.assertEqual((status, result['text'], result['raw_text']), (200, '我明天四點開會。', '呃我明天三點欸不是四點開會'))
        clean.assert_called_once_with('呃我明天三點欸不是四點開會')
        with patch.object(module, 'deepseek_clean', side_effect=lambda raw: (raw, 'DeepSeek 未回應，已改用規則整理。')):
            status, result = self.request('/transcribe', {'wav_path': str(self.wav), 'mode': 'ai'})
        self.assertTrue(result['success'] and result['text'] and result['refinement_warning'])

    def test_prompt_echo_is_discarded(self):
        module.engine.decode = lambda *a, **k: {'text': 'VS Code，GitHub，Python'}
        status, result = self.request('/transcribe', {'wav_path': str(self.wav), 'mode': 'raw', 'vocabulary': ['VS Code', 'GitHub', 'Python']})
        self.assertEqual(result['text'], '')

    def test_short_and_silent_audio_do_not_decode(self):
        for frames in [1000, 16000]:
            with wave.open(str(self.wav), 'wb') as stream:
                stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
                stream.writeframes(bytes(frames * 2))
            status, result = self.request('/transcribe', {'wav_path': str(self.wav), 'mode': 'clean'})
            self.assertEqual(status, 200)
            self.assertTrue(result['success'])
            self.assertEqual(result['text'], '')
        self.assertEqual(self.decoded, 0)

    def test_invalid_and_missing_audio_preserve_service(self):
        self.release.set()
        for path in [str(self.wav) + '.missing', str(self.wav)]:
            self.wav.write_bytes(b'not a wave file')
            status, result = self.request('/transcribe', {'wav_path': path, 'mode': 'raw'})
            self.assertEqual(status, 400)
            self.assertFalse(result['success'])
        self.assertEqual(self.request('/health')[1]['status'], 'ready')

    def test_validation_rejects_bad_modes_vocabulary_and_ids(self):
        base = {'wav_path': str(self.wav), 'mode': 'clean'}
        for invalid in [{'mode': 'bad'}, {'vocabulary': ['x' * 81]}, {'vocabulary': [123]}, {'request_id': ''}, {'language': 123}]:
            self.assertEqual(self.request('/transcribe', {**base, **invalid})[0], 400)

    def test_queued_cancelled_job_never_enters_decoder(self):
        responses = {}
        first = threading.Thread(target=lambda: responses.update(first=self.request('/transcribe', {'wav_path': str(self.wav), 'request_id': 'first', 'mode': 'clean'})))
        first.start()
        self.assertTrue(self.entered.wait(2))
        second = threading.Thread(target=lambda: responses.update(second=self.request('/transcribe', {'wav_path': str(self.wav), 'request_id': 'queued', 'mode': 'ai'})))
        second.start()
        self.assertEqual(self.request('/cancel', {'request_id': 'queued'})[0], 200)
        self.release.set()
        first.join(3); second.join(3)
        self.assertFalse(first.is_alive() or second.is_alive())
        self.assertEqual(responses['first'][0], 200)
        self.assertEqual(responses['second'][0], 409)
        self.assertEqual(self.decoded, 1)

    def test_stereo_and_32bit_pcm_and_invalid_audio_formats(self):
        self.release.set()
        for width, dtype, scale in [(2, np.int16, 10000), (4, np.int32, 600000000)]:
            mono = (np.sin(np.arange(16000) * .08) * scale).astype(dtype)
            with wave.open(str(self.wav), 'wb') as stream:
                stream.setparams((2, width, 16000, 0, 'NONE', 'not compressed'))
                stream.writeframes(np.repeat(mono[:, None], 2, axis=1).tobytes())
            status, result = self.request('/transcribe', {'wav_path': str(self.wav), 'mode': 'raw'})
            self.assertEqual(status, 200)
            self.assertTrue(result['text'])
        for width, rate in [(1, 16000), (2, 8000)]:
            with wave.open(str(self.wav), 'wb') as stream:
                stream.setparams((1, width, rate, 0, 'NONE', 'not compressed'))
                stream.writeframes(bytes(rate * width))
            self.assertEqual(self.request('/transcribe', {'wav_path': str(self.wav), 'mode': 'raw'})[0], 400)

    def test_cancel_during_ai_refinement_cannot_return_late_text(self):
        self.config_path.write_text('polish=deepseek\n')  # legacy DeepSeek path
        self.release.set()
        def refine(raw):
            module.engine.cancel('cancel-in-refinement')
            return raw, None
        with patch.object(module, 'deepseek_clean', side_effect=refine):
            status, result = self.request('/transcribe', {'wav_path': str(self.wav), 'mode': 'ai', 'request_id': 'cancel-in-refinement'})
        self.assertEqual(status, 409)
        self.assertTrue(result['cancelled'])
        self.assertNotIn('text', result)

    def test_high_resolution_original_is_preserved_and_asr_receives_16khz(self):
        for rate in (48000, 44100):
            for width in (2, 3):
                with self.subTest(rate=rate, width=width):
                    scale = 1 << (width * 8 - 1)
                    samples = np.rint(np.sin(np.arange(rate) * (2 * np.pi * 440 / rate)) * scale * .5).astype(np.int32)
                    if width == 3:
                        body = np.column_stack([(samples >> shift) & 255 for shift in (0, 8, 16)]).astype(np.uint8).tobytes()
                    else:
                        body = samples.astype('<i2').tobytes()
                    with wave.open(str(self.wav), 'wb') as stream:
                        stream.setparams((1, width, rate, 0, 'NONE', 'not compressed'))
                        stream.writeframes(body)
                    before = hashlib.sha256(self.wav.read_bytes()).hexdigest()
                    captured = []
                    def decode(audio, **kwargs):
                        captured.append(audio.copy())
                        return {'text': '格式測試'}
                    module.engine.decode = decode
                    status, result = self.request('/transcribe', {'wav_path': str(self.wav), 'mode': 'raw'})
                    self.assertEqual(status, 200)
                    self.assertEqual(result['duration'], 1.0)
                    self.assertEqual(captured[0].dtype, np.float32)
                    self.assertEqual(len(captured[0]), 16000)
                    expected = .5 * np.sin(np.arange(16000) * (2 * np.pi * 440 / 16000))
                    self.assertLess(np.max(np.abs(captured[0][100:-100] - expected[100:-100])), .003)
                    self.assertEqual(hashlib.sha256(self.wav.read_bytes()).hexdigest(), before)

    def test_24bit_signed_extremes_and_stereo_are_decoded_correctly(self):
        values = np.array([-8388608, -4194304, -1, 0, 1, 4194304, 8388607], dtype=np.int32)
        mono = np.resize(values, 16002)
        samples = np.repeat(mono[:, None], 2, axis=1).reshape(-1)
        body = np.column_stack([(samples >> shift) & 255 for shift in (0, 8, 16)]).astype(np.uint8).tobytes()
        with wave.open(str(self.wav), 'wb') as stream:
            stream.setparams((2, 3, 16000, 0, 'NONE', 'not compressed'))
            stream.writeframes(body)
        captured = []
        module.engine.decode = lambda audio, **kwargs: captured.append(audio.copy()) or {'text': 'PCM'}
        self.assertEqual(self.request('/transcribe', {'wav_path': str(self.wav), 'mode': 'raw'})[0], 200)
        np.testing.assert_array_equal(captured[0], mono.astype(np.float32) / 8388608.0)

    # --- Groq cloud ASR (S7) ---------------------------------------------
    def use_groq(self, response, key='gsk_test'):
        """Install a fake Groq; returns the list of recorded calls."""
        calls = []
        self.release.set()  # the stub local decoder must not block
        def fake(wav_path, key, prompt=None, log=None, wav_bytes=None, **kwargs):
            calls.append({'wav_path': wav_path, 'key': key, 'prompt': prompt, 'wav_bytes': wav_bytes})
            return response
        for patcher in (patch.object(module.cloud_asr, 'groq_transcribe', fake),
                        patch.object(module, 'get_groq_key', lambda: key)):
            patcher.start()
            self.addCleanup(patcher.stop)
        return calls

    def test_groq_result_is_used_and_local_model_is_not_called(self):
        module.engine.decode = lambda *a, **k: self.fail('local model must not run when Groq answers')
        calls = self.use_groq({'text': '雲端辨識結果。'})
        result = module.engine.transcribe_file(str(self.wav), mode='raw')
        self.assertEqual(result['raw_text'], '雲端辨識結果。')
        self.assertEqual(result['text'], '雲端辨識結果。')
        self.assertEqual(result['asr_engine'], 'groq:whisper-large-v3')
        self.assertEqual(calls[0]['key'], 'gsk_test')

    def test_groq_receives_vad_trimmed_16khz_mono_16bit_wav(self):
        module.engine.speech_detector = lambda audio: [{'start': 400, 'end': 12000}]
        calls = self.use_groq({'text': '好'})
        module.engine.transcribe_file(str(self.wav), mode='raw')
        with wave.open(io.BytesIO(calls[0]['wav_bytes']), 'rb') as sent:
            self.assertEqual((sent.getnchannels(), sent.getsampwidth(), sent.getframerate()), (1, 2, 16000))
            self.assertEqual(sent.getnframes(), 11600)

    def test_groq_prompt_uses_default_vocabulary_when_no_vocabulary_file(self):
        calls = self.use_groq({'text': '好'})
        module.engine.transcribe_file(str(self.wav), mode='raw')
        self.assertTrue(calls[0]['prompt'].startswith('常用詞：'))
        self.assertIn('Claude Code', calls[0]['prompt'])

    def test_groq_failure_falls_back_to_local_model(self):
        calls = self.use_groq(None)
        result = module.engine.transcribe_file(str(self.wav), mode='raw')
        self.assertEqual(len(calls), 1)
        self.assertEqual(result['raw_text'], '原始辨識 123，不要刪除。')
        self.assertEqual(result['asr_engine'], 'local(fallback)')

    def test_groq_answering_with_nothing_is_silence_and_does_not_retry_locally(self):
        module.engine.decode = lambda *a, **k: self.fail('empty Groq answer must not trigger the local model')
        self.use_groq({'text': '   '})
        result = module.engine.transcribe_file(str(self.wav), mode='raw')
        self.assertEqual((result['raw_text'], result['text']), ('', ''))
        self.assertEqual(result['asr_engine'], 'groq:whisper-large-v3')

    def test_groq_unreliable_segments_count_as_silence_not_failure(self):
        module.engine.decode = lambda *a, **k: self.fail('filtered Groq answer must not trigger the local model')
        self.use_groq({'text': '幻覺', 'segments': [{'text': '幻覺', 'no_speech_prob': .9}]})
        self.assertEqual(module.engine.transcribe_file(str(self.wav), mode='raw')['text'], '')

    def test_groq_reading_back_the_prompt_is_dropped(self):
        module.engine.decode = lambda *a, **k: self.fail('no local retry')
        self.use_groq({'text': 'Claude Code、Codex'})
        self.assertEqual(module.engine.transcribe_file(str(self.wav), mode='raw')['text'], '')

    def test_cancel_arriving_during_groq_call_stops_before_any_text_is_produced(self):
        module.engine.decode = lambda *a, **k: self.fail('cancelled before local fallback')
        self.use_groq(None)
        with patch.object(module.cloud_asr, 'groq_transcribe',
                          lambda *a, **k: module.engine.cancel('r1')):
            with self.assertRaises(module.Cancelled):
                module.engine.transcribe_file(str(self.wav), mode='raw', request_id='r1')

    def test_cancel_arriving_during_local_decode_stops_before_polish(self):
        self.release.set()
        self.config_path.write_text('asr=local\n')
        module.engine.decode = lambda *a, **k: module.engine.cancel('r2') or {'text': '我明天開會'}
        with patch.object(module, 'get_groq_key', lambda: 'gsk_test'), \
             patch.object(module.cloud_polish, 'groq_polish', side_effect=AssertionError('must not polish')):
            with self.assertRaises(module.Cancelled):
                module.engine.transcribe_file(str(self.wav), mode='ai', request_id='r2')

    def test_local_echo_is_judged_against_the_local_initial_prompt_with_menu_words(self):
        self.release.set()
        module.engine.decode = lambda *a, **k: {'text': '自訂詞彙：星雲'}
        result = module.engine.transcribe_file(str(self.wav), mode='raw', vocabulary=['星雲'])
        self.assertEqual(result['raw_text'], '')

    def groq_kwargs(self, **request):
        seen = {}
        def fake(wav_path, key, **kwargs):
            seen.update(kwargs)
            return {'text': '好'}
        with patch.object(module.cloud_asr, 'groq_transcribe', fake), \
             patch.object(module, 'get_groq_key', lambda: 'gsk_test'):
            module.engine.transcribe_file(str(self.wav), mode='raw', **request)
        return seen

    def test_groq_receives_language_when_given(self):
        self.assertEqual(self.groq_kwargs(language='en')['language'], 'en')

    def test_groq_gets_no_language_argument_when_language_is_none(self):
        self.assertNotIn('language', self.groq_kwargs(language=None))

    def groq_language_via_http(self, **body):
        seen = {}
        def fake(wav_path, key, **kwargs):
            seen.update(kwargs)
            return {'text': '好'}
        with patch.object(module.cloud_asr, 'groq_transcribe', fake), \
             patch.object(module, 'get_groq_key', lambda: 'gsk_test'):
            status, _ = self.request('/transcribe', {'wav_path': str(self.wav), 'mode': 'raw', **body})
        self.assertEqual(status, 200)
        return seen.get('language')

    def test_request_without_language_uses_the_speak_setting_code(self):
        self.assertEqual(self.groq_language_via_http(), 'zh')
        fake = languages.Spoken('xx-YY', 'Fake', 'xx')
        with patch.object(text_processing, 'speak_setting', lambda: fake):
            self.assertEqual(self.groq_language_via_http(), 'xx')

    def local_decode_language(self, **body):
        seen = {}
        def decode(audio, **options):
            seen.update(options)
            return {'text': '好'}
        module.engine.decode = decode
        self.config_path.write_text('asr=local\n')
        status, _ = self.request('/transcribe', {'wav_path': str(self.wav), 'mode': 'raw', **body})
        self.assertEqual(status, 200)
        return seen.get('language')

    def test_local_decoding_gets_the_speak_setting_code_when_request_has_no_language(self):
        fake = languages.Spoken('xx-YY', 'Fake', 'xx')
        with patch.object(text_processing, 'speak_setting', lambda: fake):
            self.assertEqual(self.local_decode_language(), 'xx')
            self.assertEqual(self.local_decode_language(language='en'), 'en')

    def test_explicit_language_in_the_request_still_wins_over_the_setting(self):
        fake = languages.Spoken('xx-YY', 'Fake', 'xx')
        with patch.object(text_processing, 'speak_setting', lambda: fake):
            self.assertEqual(self.groq_language_via_http(language='en'), 'en')

    def test_simplified_menu_word_read_back_by_local_decoder_is_dropped(self):
        self.release.set()
        module.engine.decode = lambda *a, **k: {'text': '自訂詞彙：软件'}
        result = module.engine.transcribe_file(str(self.wav), mode='raw', vocabulary=['软件'])
        self.assertEqual(result['raw_text'], '')

    def test_asr_local_setting_never_calls_groq(self):
        self.release.set()
        self.config_path.write_text('asr=local\n')
        calls = self.use_groq({'text': '雲端'})
        result = module.engine.transcribe_file(str(self.wav), mode='raw')
        self.assertEqual(calls, [])
        self.assertEqual(result['asr_engine'], 'local')
        self.assertEqual(result['raw_text'], '原始辨識 123，不要刪除。')

    def test_missing_key_uses_local_model_without_calling_groq(self):
        calls = self.use_groq({'text': '雲端'}, key=None)
        result = module.engine.transcribe_file(str(self.wav), mode='raw')
        self.assertEqual(calls, [])
        self.assertEqual(result['asr_engine'], 'local')

    def test_fixed_corrections_apply_to_both_groq_and_local_text(self):
        self.vocab_path.write_text('# 常用詞\nClaude\n\n# 固定改正\n克勞德扣 => Claude Code\n', encoding='utf-8')
        calls = self.use_groq({'text': '請用克勞德扣。'})
        self.assertEqual(module.engine.transcribe_file(str(self.wav), mode='raw')['text'], '請用Claude Code。')
        calls.clear()
        module.engine.decode = lambda *a, **k: {'text': '用克勞德扣寫程式'}
        self.use_groq(None)
        self.assertEqual(module.engine.transcribe_file(str(self.wav), mode='raw')['text'], '用Claude Code寫程式')

    def test_log_names_the_engine_but_never_the_key(self):
        self.use_groq({'text': '雲端辨識結果。'}, key='gsk_SECRETVALUE')
        with self.assertLogs('WhisperServer', level='INFO') as logged:
            module.engine.transcribe_file(str(self.wav), mode='raw')
        output = '\n'.join(logged.output)
        self.assertIn('groq:whisper-large-v3', output)
        self.assertNotIn('SECRETVALUE', output)

    # --- Groq polish (S7) --------------------------------------------------
    def ai_request(self, text='呃我明天三點欸不是四點開會', key='gsk_test'):
        self.release.set()
        module.engine.decode = lambda *a, **k: {'text': text}
        for patcher in (patch.object(module, 'get_groq_key', lambda: key),
                        patch.object(module.cloud_asr, 'groq_transcribe', lambda *a, **k: None)):  # never online
            patcher.start()
            self.addCleanup(patcher.stop)
        return module.engine.transcribe_file(str(self.wav), mode='ai')

    def test_ai_mode_polishes_with_groq_by_default(self):
        self.vocab_path.write_text('# 常用詞\nClaude\n', encoding='utf-8')
        with patch.object(module.cloud_polish, 'groq_polish', return_value='我明天四點開會。') as polish, \
             patch.object(module, 'deepseek_clean', side_effect=AssertionError('DeepSeek must not run')):
            result = self.ai_request()
        self.assertEqual(result['text'], '我明天四點開會。')
        self.assertEqual(result['polish_engine'], 'groq:qwen/qwen3.8-27b')
        self.assertIsNone(result['refinement_warning'])
        self.assertEqual(polish.call_args[0][1], 'gsk_test')
        self.assertEqual(polish.call_args[1]['vocab'].words, ['Claude'])

    def test_groq_polish_failure_falls_back_to_rules_with_warning(self):
        with patch.object(module.cloud_polish, 'groq_polish', return_value=None):
            result = self.ai_request('呃，我明天開會')
        self.assertEqual(result['text'], '我明天開會')
        self.assertEqual(result['polish_engine'], 'rules')
        self.assertEqual(result['refinement_warning'], 'Groq 潤飾未回應，已改用規則整理。')

    def test_missing_groq_key_uses_rules_with_its_own_warning(self):
        with patch.object(module.cloud_polish, 'groq_polish', side_effect=AssertionError('no key, no call')):
            result = self.ai_request('呃，我明天開會', key=None)
        self.assertEqual(result['text'], '我明天開會')
        self.assertEqual(result['polish_engine'], 'rules')
        self.assertEqual(result['refinement_warning'], '找不到 Groq 金鑰，已改用規則整理。')

    def test_polish_deepseek_setting_uses_deepseek(self):
        self.config_path.write_text('polish=deepseek\n')
        with patch.object(module, 'deepseek_clean', return_value=('我明天四點開會。', None)) as clean, \
             patch.object(module.cloud_polish, 'groq_polish', side_effect=AssertionError('Groq must not run')):
            result = self.ai_request()
        clean.assert_called_once()
        self.assertEqual((result['text'], result['polish_engine']), ('我明天四點開會。', 'deepseek'))

    def test_polish_deepseek_failure_reports_rules(self):
        self.config_path.write_text('polish=deepseek\n')
        with patch.object(module, 'deepseek_clean', side_effect=lambda raw: (raw, 'DeepSeek 未回應，已改用規則整理。')):
            result = self.ai_request('呃，我明天開會')
        self.assertEqual((result['text'], result['polish_engine']), ('我明天開會', 'rules'))
        self.assertEqual(result['refinement_warning'], 'DeepSeek 未回應，已改用規則整理。')

    def test_deepseek_off_means_rules_only_and_no_network(self):
        self.config_path.write_text('deepseek=off\n')
        with patch.object(module.cloud_polish, 'groq_polish', side_effect=AssertionError('offline')), \
             patch.object(module, 'deepseek_clean', side_effect=AssertionError('offline')):
            result = self.ai_request('呃，我明天開會')
        self.assertEqual((result['text'], result['polish_engine']), ('我明天開會', 'rules'))
        self.assertEqual(result['refinement_warning'], 'AI 潤飾已在設定中關閉，只做規則整理。')

    def test_raw_and_clean_modes_report_no_polish_engine(self):
        self.release.set()
        for mode in ('raw', 'clean'):
            self.assertEqual(module.engine.transcribe_file(str(self.wav), mode=mode)['polish_engine'], 'none')

    # --- Custom vocabulary (S7) ----------------------------------------------
    def test_menu_vocabulary_goes_first_deduplicated_in_cloud_prompt(self):
        self.vocab_path.write_text('# 常用詞\nClaude\nGrok\n', encoding='utf-8')
        calls = self.use_groq({'text': '好'})
        module.engine.transcribe_file(str(self.wav), mode='raw', vocabulary=['ProjectZeta', 'Grok'])
        self.assertEqual(calls[0]['prompt'], '常用詞：ProjectZeta、Grok、Claude。')

    def test_menu_vocabulary_alone_is_used_when_vocabulary_file_is_missing(self):
        calls = self.use_groq({'text': '好'})
        module.engine.transcribe_file(str(self.wav), mode='raw', vocabulary=['ProjectZeta'])
        self.assertTrue(calls[0]['prompt'].startswith('常用詞：ProjectZeta、'))

    def test_polish_receives_menu_words_ahead_of_file_words(self):
        self.vocab_path.write_text('# 常用詞\nClaude\nGrok\n', encoding='utf-8')
        self.release.set()
        module.engine.decode = lambda *a, **k: {'text': '我明天四點開會'}
        with patch.object(module, 'get_groq_key', lambda: 'gsk_test'), \
             patch.object(module.cloud_asr, 'groq_transcribe', lambda *a, **k: None), \
             patch.object(module.cloud_polish, 'groq_polish', return_value='我明天四點開會。') as polish:
            module.engine.transcribe_file(str(self.wav), mode='ai', vocabulary=['ProjectZeta', 'Grok'])
        self.assertEqual(polish.call_args[1]['vocab'].words, ['ProjectZeta', 'Grok', 'Claude'])

    def test_vocabulary_file_is_reread_on_every_request(self):
        calls = self.use_groq({'text': '好'})
        self.vocab_path.write_text('# 常用詞\nAlpha\n', encoding='utf-8')
        module.engine.transcribe_file(str(self.wav), mode='raw')
        self.vocab_path.write_text('# 常用詞\nBeta\n', encoding='utf-8')
        module.engine.transcribe_file(str(self.wav), mode='raw')
        self.assertEqual([c['prompt'] for c in calls], ['常用詞：Alpha。', '常用詞：Beta。'])

    def test_simplified_echo_of_default_prompt_is_dropped_locally(self):
        self.release.set()
        module.engine.decode = lambda *a, **k: {'text': '这是一段台湾繁体中文与英文夹杂的语音'}
        result = module.engine.transcribe_file(str(self.wav), mode='raw')
        self.assertEqual(result['raw_text'], '')

    def test_simplified_echo_of_cloud_prompt_is_silence_not_failure(self):
        self.vocab_path.write_text('# 常用詞\n視窗\n潤飾\n', encoding='utf-8')
        module.engine.decode = lambda *a, **k: self.fail('no local retry')
        self.use_groq({'text': '视窗、润饰'})
        result = module.engine.transcribe_file(str(self.wav), mode='raw')
        self.assertEqual(result['raw_text'], '')
        self.assertEqual(result['asr_engine'], 'groq:whisper-large-v3')

    def test_keep_words_section_preserves_custom_terms_in_asr_and_polish_on_next_request(self):
        self.use_groq({'text': '游錫堃與软件'})
        with patch.object(module, 'get_groq_key', lambda: 'gsk_test'), \
             patch.object(module.cloud_polish, 'groq_polish', return_value='游錫堃討論萬里長征與网络'):
            before = module.engine.transcribe_file(str(self.wav), mode='ai')
            self.assertEqual(before['raw_text'], '遊錫堃與軟體')
            self.assertEqual(before['text'], '遊錫堃討論萬里長徵與網路')

            self.vocab_path.write_text('# 保持原樣\n游錫堃\n萬里長征\n', encoding='utf-8')
            after = module.engine.transcribe_file(str(self.wav), mode='ai')
            self.assertEqual(after['raw_text'], '游錫堃與軟體')
            self.assertEqual(after['text'], '游錫堃討論萬里長征與網路')


if __name__ == '__main__':
    unittest.main()
