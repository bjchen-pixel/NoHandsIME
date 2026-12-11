import io
import json
import unittest
import urllib.error

import cloud_polish
import languages
import key_rejection
import text_processing
import translation

from test_openai_chat import Recorder
from vocabulary import Vocabulary

ENTRY = {"id": "fake", "label": "Fake", "base_url": "https://fake.test/v1",
         "polish_model": "fake-1", "polish_extra": {"top_k": 3}, "needs_key": True}


def polish(text="今天開會", opener=None, key="k", entry=ENTRY, log=None, vocab=None):
    return cloud_polish.chat_polish(text, key, entry, vocab=vocab, opener=opener, log=log)


class ChatPolishTests(unittest.TestCase):
    def test_posts_to_entry_url_with_entry_model_and_extra(self):
        rec = Recorder("今天開會。")
        self.assertEqual(polish(opener=rec), "今天開會。")
        self.assertEqual(rec.request.full_url, "https://fake.test/v1/chat/completions")
        body = json.loads(rec.request.data.decode())
        self.assertEqual(body["model"], "fake-1")
        self.assertEqual(body["top_k"], 3)
        self.assertEqual(body["messages"][0]["content"], cloud_polish.build_system_prompt(None))
        self.assertEqual(rec.request.get_header("Authorization"), "Bearer k")

    def test_missing_key_is_skipped_when_vendor_needs_one(self):
        rec = Recorder()
        self.assertIsNone(polish(key=None, opener=rec))
        self.assertIsNone(rec.request)

    def test_missing_key_still_calls_when_vendor_needs_none(self):
        rec = Recorder("今天開會。")
        entry = dict(ENTRY, needs_key=False)
        self.assertEqual(polish(key=None, entry=entry, opener=rec), "今天開會。")
        self.assertFalse(rec.request.has_header("Authorization"))

    def test_think_block_is_stripped(self):
        self.assertEqual(polish(opener=Recorder("<think>x</think>今天開會。")), "今天開會。")

    def test_answer_like_reply_is_rejected_by_safety_check(self):
        self.assertIsNone(polish(opener=Recorder("很長" * 50)))

    def test_401_notes_rejection_and_returns_none(self):
        def opener(request, timeout=None):
            raise urllib.error.HTTPError(request.full_url, 401, "no", {}, io.BytesIO())
        key_rejection.clear()
        self.assertIsNone(polish(opener=opener))
        self.assertTrue(key_rejection.take())

    def test_500_is_not_a_rejection(self):
        def opener(request, timeout=None):
            raise urllib.error.HTTPError(request.full_url, 500, "no", {}, io.BytesIO())
        key_rejection.clear()
        self.assertIsNone(polish(opener=opener))
        self.assertFalse(key_rejection.take())

    def test_log_names_vendor_and_never_the_key(self):
        lines = []
        def opener(request, timeout=None):
            raise urllib.error.HTTPError(request.full_url, 500, "no", {}, io.BytesIO())
        polish(key="SECRETKEY", opener=opener, log=lines.append)
        self.assertEqual(lines, ["fake polish failed: HTTP 500"])


class TranslatingChatPolishTests(unittest.TestCase):
    ORIGINAL = "我們明天下午四點在會議室開會，請大家準時到。"
    ENGLISH = "We meet in the conference room tomorrow at 4 p.m.; please be on time."

    def translate(self, opener, lang="en", key="k", log=None, vocab=None):
        return cloud_polish.chat_polish(self.ORIGINAL, key, ENTRY, vocab=vocab, opener=opener,
                                        log=log, translate=lang)

    def test_sends_the_translation_prompt(self):
        rec = Recorder(self.ENGLISH)
        self.assertEqual(self.translate(rec, vocab=None), self.ENGLISH)
        body = json.loads(rec.request.data.decode())
        self.assertEqual(body["messages"][0]["content"], translation.build_prompt("en", None))

    def test_english_result_is_not_blocked_by_the_chinese_length_check(self):
        self.assertIsNotNone(text_processing.deepseek_problem(self.ORIGINAL, self.ENGLISH + " Thank you very much."))
        self.assertEqual(self.translate(Recorder(self.ENGLISH + " Thank you very much.")),
                         self.ENGLISH + " Thank you very much.")

    def test_untranslated_reply_is_rejected_by_the_translation_check(self):
        self.assertIsNone(self.translate(Recorder(self.ORIGINAL)))

    def test_think_block_is_still_stripped(self):
        self.assertEqual(self.translate(Recorder("<think>x</think>" + self.ENGLISH)), self.ENGLISH)

    def test_401_still_notes_rejection(self):
        def opener(request, timeout=None):
            raise urllib.error.HTTPError(request.full_url, 401, "no", {}, io.BytesIO())
        key_rejection.clear()
        self.assertIsNone(self.translate(opener))
        self.assertTrue(key_rejection.take())

    def test_log_never_holds_the_key(self):
        lines = []
        self.translate(Recorder(self.ORIGINAL), key="SECRETKEY", log=lines.append)
        self.assertTrue(lines)
        self.assertNotIn("SECRETKEY", " ".join(lines))

    def test_without_translate_the_old_prompt_and_check_apply(self):
        rec = Recorder("今天開會。")
        self.assertEqual(polish(opener=rec), "今天開會。")
        self.assertEqual(json.loads(rec.request.data.decode())["messages"][0]["content"],
                         cloud_polish.build_system_prompt(None))


class SpokenChatPolishTests(unittest.TestCase):
    EN = languages.parse("en")
    SAID = "um I have a meeting at three no wait four"

    def english(self, opener, text=None, vocab=None):
        return cloud_polish.chat_polish(text or self.SAID, "k", ENTRY, vocab=vocab, opener=opener, spoken=self.EN)

    def test_english_request_carries_the_english_system_prompt_with_vocabulary(self):
        rec = Recorder("I have a meeting at four.")
        vocab = Vocabulary(["Groq"], [], [], [])
        self.assertEqual(self.english(rec, vocab=vocab), "I have a meeting at four.")
        sent = json.loads(rec.request.data.decode())["messages"][0]["content"]
        self.assertEqual(sent, cloud_polish.build_system_prompt(vocab, self.EN))
        self.assertIn("Vocabulary (correct spelling): Groq", sent)

    def test_without_spoken_the_chinese_prompt_is_still_sent(self):
        rec = Recorder("今天開會。")
        polish(opener=rec)
        self.assertEqual(json.loads(rec.request.data.decode())["messages"][0]["content"],
                         cloud_polish.build_system_prompt(None))

    def test_reply_translated_into_chinese_is_rejected_when_the_input_had_no_chinese(self):
        lines = []
        result = cloud_polish.chat_polish(self.SAID, "k", ENTRY, opener=Recorder("我三點開會，不對，四點。"),
                                          spoken=self.EN, log=lines.append)
        self.assertIsNone(result)
        self.assertEqual(lines, ["fake polish rejected by safety check"])

    def test_chinese_in_the_reply_is_fine_when_the_input_had_chinese_too(self):
        said = "send it to 王小明 at four"
        self.assertEqual(self.english(Recorder("Send it to 王小明 at four."), text=said), "Send it to 王小明 at four.")

    def test_length_checks_still_apply_in_english(self):
        self.assertIsNone(self.english(Recorder("word " * 60)))
        self.assertIsNone(self.english(Recorder(" ")))
