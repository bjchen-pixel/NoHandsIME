"""S12 U2: the Mac backend words what it tells the UI in the language the app reports (header X-UI-Language).
No header (or any zh tag) keeps today's Chinese byte for byte."""
import os
os.environ["WHISPERTYPER_NO_CLOUD"] = "1"
import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import numpy as np
import text_processing
import wave
import whisper_server as module
from test_server_local import chat_opener


class UiLanguageServerBase(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), module.RequestHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:" + str(self.server.server_port)
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(text_processing, "CONFIG_PATH", str(Path(self.temp.name) / "config")),
                        patch.object(text_processing, "KEY_DIR", self.temp.name),
                        patch.object(text_processing, "GROQ_KEY_FILE", str(Path(self.temp.name) / "groq.key"))]
        for p in self.patches:
            p.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        for p in self.patches:
            p.stop()
        self.temp.cleanup()

    def request(self, path, body=None, lang=None):
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json"}
        if lang is not None:
            headers["X-UI-Language"] = lang
        req = urllib.request.Request(self.base + path, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.load(error)


class HealthLabelTests(UiLanguageServerBase):
    def test_without_the_header_the_labels_are_the_chinese_ones(self):
        _, health = self.request("/health")
        self.assertEqual([row["label"] for row in health["translate_languages"]], ["英文", "日文", "韓文"])
        self.assertEqual([row["label"] for row in health["speak_languages"]], ["繁體中文", "English"])
        labels = {row["id"]: row["label"] for row in health["polish_vendors"]}
        self.assertEqual((labels["ollama"], labels["lmstudio"], labels["custom"]),
                         ("Ollama（本機）", "LM Studio（本機）", "自訂（OpenAI 相容）…"))
        self.assertEqual(health["key_details"]["groq"]["key_hint"], "gsk_ 開頭、56 字元")
        self.assertEqual(health["key_details"]["groq"]["key_placeholder"], "gsk_…")

    def test_a_chinese_tag_keeps_the_chinese_labels(self):
        _, plain = self.request("/health")
        _, zh = self.request("/health", lang="zh-Hant")
        self.assertEqual(zh, plain)

    def test_english_labels_under_english(self):
        _, health = self.request("/health", lang="en")
        self.assertEqual([row["label"] for row in health["translate_languages"]], ["English", "Japanese", "Korean"])
        self.assertEqual([row["label"] for row in health["speak_languages"]], ["Traditional Chinese", "English"])
        labels = {row["id"]: row["label"] for row in health["polish_vendors"]}
        self.assertEqual((labels["ollama"], labels["lmstudio"], labels["custom"]),
                         ("Ollama (local)", "LM Studio (local)", "Custom (OpenAI-compatible)…"))
        self.assertEqual(health["key_details"]["groq"]["key_hint"], "starts with gsk_, 56 characters")
        self.assertEqual(health["key_details"]["openrouter"]["key_hint"], "starts with sk-or-v1-, 73 characters")

    def test_the_mac_menu_text_reads_translate_to_english(self):
        """The app builds the menu item as String(format: "翻成%@", label) from /health's label."""
        import swift_l10n
        mac = dict(swift_l10n.parse_strings(
            (Path(__file__).resolve().parent.parent / "mac/Resources/en.lproj/Localizable.strings").read_text(encoding="utf-8")))
        _, health = self.request("/health", lang="en")
        items = [mac["翻成%@"].replace("%@", row["label"]) for row in health["translate_languages"]]
        self.assertEqual(items, ["Translate to English", "Translate to Japanese", "Translate to Korean"])

    def test_identifiers_do_not_change_with_the_language(self):
        _, zh = self.request("/health")
        _, en = self.request("/health", lang="en")
        ids = lambda h: ([r["id"] for r in h["translate_languages"]], [r["id"] for r in h["polish_vendors"]],
                         [r["id"] for r in h["key_vendors"]], sorted(h["key_details"]))
        self.assertEqual(ids(zh), ids(en))


class ErrorTextTests(UiLanguageServerBase):
    def test_an_invalid_speak_value_is_refused_in_the_ui_language(self):
        body = {"speak": "xx"}
        self.assertEqual(self.request("/speak", body), (400, {
            "success": False, "error": "說話語言只能是 zh-TW 或 en。", "key_rejected": []}))
        self.assertEqual(self.request("/speak", body, lang="zh-Hans")[1]["error"], "說話語言只能是 zh-TW 或 en。")
        status, data = self.request("/speak", body, lang="en")
        self.assertEqual((status, data["error"]), (400, "The speaking language must be zh-TW or en."))

    def test_validation_errors_of_other_settings(self):
        self.assertEqual(self.request("/mode", {"mode": "x"}, lang="en")[1]["error"], "Invalid mode.")
        self.assertEqual(self.request("/polish", {"polish": "x"}, lang="en")[1]["error"],
                         "The polish service must be groq or deepseek or openai or gemini or openrouter "
                         "or ollama or lmstudio or custom.")
        self.assertEqual(self.request("/translate", {"translate": "x"}, lang="en")[1]["error"],
                         "The output language must be off or en or ja or ko.")

    def test_not_found_and_origin_refusals(self):
        self.assertEqual(self.request("/nope", {}, lang="en")[1]["error"], "Not Found")
        req = urllib.request.Request(self.base + "/mode", data=b"{}", headers={
            "Origin": "http://x", "X-UI-Language": "en"})
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(req, timeout=5)
        with caught.exception as error:
            self.assertEqual(json.load(error)["error"], "Only the native client on this computer is accepted.")

    def test_the_warming_up_error_and_a_transcribe_before_the_model_is_ready(self):
        previous = module.engine
        self.addCleanup(setattr, module, "engine", previous)
        module.engine = module.WhisperEngine(transcriber=lambda *a, **k: {"text": ""})
        module.engine.warmup_error = module.tr("模型載入失敗，請檢查本機模型與 Python 環境。")
        self.assertEqual(self.request("/health")[1]["error"], "模型載入失敗，請檢查本機模型與 Python 環境。")
        self.assertEqual(self.request("/health", lang="en")[1]["error"],
                         "The model failed to load; check the local model and the Python environment.")
        status, data = self.request("/transcribe", {"wav_path": "/nowhere.wav", "mode": "raw"}, lang="en")
        self.assertEqual((status, data["error"]), (503, "The model failed to load; check the local model and the Python environment."))
        module.engine.warmup_error = None
        status, data = self.request("/transcribe", {"wav_path": "/nowhere.wav", "mode": "raw"}, lang="en")
        self.assertEqual(data["error"], "The model is still getting ready; please try again shortly.")
        self.assertEqual(self.request("/transcribe", {"wav_path": "/nowhere.wav", "mode": "raw"})[1]["error"],
                         "模型仍在準備中，請稍後重試。")


class KeyMessageTests(UiLanguageServerBase):
    def test_key_check_messages_follow_the_language(self):
        for path, body, zh, en in (
                ("/groq_key/check", {"key": ""}, "尚未輸入", "Nothing entered yet"),
                ("/groq_key/check", {"key": "gsk_" + "a" * 5}, "已輸入 9 字元，Groq 金鑰應為 56 字元",
                 "9 characters entered; a Groq key has 56 characters"),
                ("/provider_key/openrouter/check", {"key": "abc"}, "開頭應為 sk-or-v1-", "Should start with sk-or-v1-"),
                ("/deepseek_key/check", {"key": "sk-" + "b" * 20}, "已輸入 23 字元 ✓", "23 characters entered ✓")):
            self.assertEqual(self.request(path, body)[1]["message"], zh, path)
            self.assertEqual(self.request(path, body, lang="en")[1]["message"], en, path)

    def test_a_refused_save_carries_the_english_error(self):
        status, data = self.request("/groq_key", {"key": "abc"}, lang="en")
        self.assertEqual((status, data["error"]), (400, "Should start with gsk_"))

    def test_a_malformed_key_field(self):
        status, data = self.request("/groq_key", {"key": 5}, lang="en")
        self.assertEqual(data["error"], "The key format is not valid.")


class TestButtonTextTests(UiLanguageServerBase):
    def test_the_local_test_button_success_and_failure(self):
        with patch.object(module, "LOCAL_TEST_OPENER", chat_opener([])):
            data = self.request("/local_models/ollama/test", {"model": "m"}, lang="en")[1]
            self.assertEqual(data["message"], "Test succeeded. Polished result: 我們明天下午四點開會。")
            self.assertEqual(self.request("/local_models/ollama/test", {"model": "m"})[1]["message"],
                             "測試成功，整理結果：我們明天下午四點開會。")
        error = urllib.error.URLError(ConnectionRefusedError())
        with patch.object(module, "LOCAL_TEST_OPENER", chat_opener([], error=error)):
            data = self.request("/local_models/lmstudio/test", {"model": "m"}, lang="en")[1]
            self.assertEqual(data["message"], "Cannot connect; check the address and that the service is running.")

    def test_the_custom_test_button_messages_including_the_withheld_key_note(self):
        data = self.request("/custom_polish/test", {"base_url": "ftp://x", "model": "m", "key": ""}, lang="en")[1]
        self.assertEqual(data["message"], "The address must start with https://; http:// is only allowed for this computer (localhost).")
        self.assertEqual(self.request("/custom_polish/test", {"base_url": "https://a.example/v1", "model": "m",
                                                              "key": ""})[1]["ok"], False)

    def test_model_output_that_looks_like_a_message_is_shown_untouched(self):
        """The model's polished sentence is not UI text: even when it equals a template sentence, no language changes it."""
        def opener_saying(content):
            def opener(request, timeout=None):
                return io.BytesIO(json.dumps({"choices": [{"message": {"content": content}}]}).encode())
            return opener
        output = "Groq 金鑰失效，已改用規則整理。"
        for lang, prefix in ((None, "測試成功，整理結果："), ("zh-Hant", "測試成功，整理結果："),
                             ("en", "Test succeeded. Polished result: ")):
            with patch.object(module, "LOCAL_TEST_OPENER", opener_saying(output)):
                data = self.request("/local_models/ollama/test", {"model": "m"}, lang=lang)[1]
            self.assertEqual((lang, data["ok"], data["message"], data["text"]), (lang, True, prefix + output, output))
            with patch.object(module, "CUSTOM_TEST_OPENER", opener_saying(output)):
                data = self.request("/custom_polish/test", {"base_url": "http://localhost:1/v1", "model": "m", "key": ""},
                                    lang=lang)[1]
            self.assertEqual((lang, data["ok"], data["message"]), (lang, True, prefix + output))

    def test_a_saved_choice_message(self):
        data = self.request("/custom_polish", {"base_url": "ftp://x", "model": "m"}, lang="en")[1]
        self.assertEqual(data["error"], "The address must start with https://; http:// is only allowed for this computer (localhost).")


class RefinementWarningTests(UiLanguageServerBase):
    def dictate(self, lang, said="我們明天下午三點開會", mode="ai"):
        previous = module.engine
        self.addCleanup(setattr, module, "engine", previous)
        module.engine = module.WhisperEngine(transcriber=lambda *a, **k: {"text": said})
        module.engine.warmed = True
        module.engine.speech_detector = lambda audio: [{"start": 0, "end": len(audio)}]
        config = Path(self.temp.name) / "config"
        config.write_text("asr=local\npolish=groq\n", encoding="utf-8")
        wav = Path(self.temp.name) / "s.wav"
        with wave.open(str(wav), "wb") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            stream.writeframes((np.sin(np.arange(16000) * .08) * 10000).astype(np.int16).tobytes())
        with patch.object(module, "VOCAB_PATH", str(Path(self.temp.name) / "v.txt")):
            return self.request("/transcribe", {"wav_path": str(wav), "mode": mode}, lang=lang)[1]

    def test_the_fallback_warning_follows_the_language(self):
        self.assertEqual(self.dictate(None)["refinement_warning"], "找不到 Groq 金鑰，已改用規則整理。")
        self.assertEqual(self.dictate("en")["refinement_warning"],
                         "No Groq key found; fell back to rule-based cleanup.")

    def test_the_dictated_text_is_never_translated(self):
        """What was said is not UI text: a sentence that happens to be a table key ("本機", "日文") stays as said."""
        for said in ("本機", "日文"):
            for lang in (None, "en"):
                data = self.dictate(lang, said=said, mode="raw")
                self.assertEqual((lang, data["text"], data["raw_text"]), (lang, said, said))


if __name__ == "__main__":
    unittest.main()
