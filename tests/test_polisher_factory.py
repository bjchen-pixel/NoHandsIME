import io
import json
import unittest
import urllib.error
from unittest import mock

import pipeline
import providers

from test_openai_chat import Recorder

FAKE = {"id": "fake", "label": "Fake", "asr": False, "polish": True, "needs_key": True,
        "key_file": "fake.key", "env_var": "FAKE_KEY", "keychain_service": "FAKE_KEY",
        "polish_api": "openai_chat", "base_url": "https://fake.test/v1",
        "polish_model": "fake-1", "polish_extra": {}, "asr_prompt": False}


def http_error(code):
    def opener(request, timeout=None):
        raise urllib.error.HTTPError(request.full_url, code, "x", {}, io.BytesIO())
    return opener


class OpenAIChatPolisherTests(unittest.TestCase):
    def polisher(self, key="k", opener=None, entry=FAKE):
        return pipeline.OpenAIChatPolisher(entry, lambda: key, opener=opener)

    def test_success_returns_text_and_identifies_vendor(self):
        rec = Recorder("今天開會。")
        p = self.polisher(opener=rec)
        self.assertEqual(p.polish("今天開會", None), "今天開會。")
        self.assertEqual((p.vendor, p.name, p.warning, p.key_rejected), ("fake", "fake:fake-1", None, False))
        self.assertEqual(rec.request.full_url, "https://fake.test/v1/chat/completions")

    def test_missing_key_warns_with_label(self):
        p = self.polisher(key=None, opener=Recorder())
        self.assertIsNone(p.polish("今天開會", None))
        self.assertEqual(p.warning, "找不到 Fake 金鑰，已改用規則整理。")

    def test_rejected_key_sets_flag_and_warning(self):
        p = self.polisher(opener=http_error(401))
        self.assertIsNone(p.polish("今天開會", None))
        self.assertTrue(p.key_rejected)
        self.assertEqual(p.warning, "Fake 金鑰失效，已改用規則整理。")

    def test_server_error_is_unanswered_not_rejected(self):
        p = self.polisher(opener=http_error(500))
        self.assertIsNone(p.polish("今天開會", None))
        self.assertFalse(p.key_rejected)
        self.assertEqual(p.warning, "Fake 潤飾未回應，已改用規則整理。")

    def test_same_object_recovers_after_failure(self):
        p = self.polisher(opener=http_error(401))
        p.polish("今天開會", None)
        p._opener = Recorder("今天開會。")
        self.assertEqual(p.polish("今天開會", None), "今天開會。")
        self.assertEqual((p.warning, p.key_rejected), (None, False))

    def test_keyless_vendor_without_key_still_calls(self):
        rec = Recorder("今天開會。")
        p = self.polisher(key=None, opener=rec, entry=dict(FAKE, needs_key=False))
        self.assertEqual(p.polish("今天開會", None), "今天開會。")


class BuildPolishersTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(providers, "PROVIDERS", providers.PROVIDERS + [FAKE])
        patcher.start()
        self.addCleanup(patcher.stop)
        self.groq, self.deepseek = object(), object()
        self.builders = {"groq": lambda: self.groq, "deepseek": lambda: self.deepseek}

    def build(self, vendor, **kw):
        return pipeline.build_polishers(vendor, builders=self.builders,
                                        key_for=kw.pop("key_for", lambda v: "k"), **kw)

    def test_legacy_vendors_use_the_platform_builders(self):
        self.assertEqual(self.build("groq"), [self.groq])
        self.assertEqual(self.build("deepseek"), [self.deepseek])

    def test_unknown_or_invalid_vendor_falls_back_to_groq(self):
        for bad in ("nope", "", None, 5, "local", "GROQ"):
            self.assertEqual(self.build(bad), [self.groq], bad)

    def test_table_vendor_gets_generic_polisher_posting_to_its_endpoint(self):
        rec = Recorder("今天開會。")
        asked = []
        [polisher] = self.build("fake", key_for=lambda v: asked.append(v) or "k", opener=rec)
        self.assertIsInstance(polisher, pipeline.OpenAIChatPolisher)
        self.assertEqual(polisher.polish("今天開會", None), "今天開會。")
        self.assertEqual(asked, ["fake"])
        self.assertEqual(rec.request.full_url, "https://fake.test/v1/chat/completions")
        self.assertEqual(json.loads(rec.request.data.decode())["model"], "fake-1")
        self.assertEqual(rec.request.get_header("Authorization"), "Bearer k")

    def test_table_vendor_without_openai_chat_api_falls_back_to_groq(self):
        entry = dict(FAKE, id="odd", polish_api="other")
        with mock.patch.object(providers, "PROVIDERS", providers.PROVIDERS + [entry]):
            self.assertEqual(self.build("odd"), [self.groq])
