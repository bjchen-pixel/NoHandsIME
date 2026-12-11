import email
import email.policy
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cloud_asr
import languages


class ReadKeyTests(unittest.TestCase):
    def _file(self, content):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "groq.key")
        with open(p, "w") as f:
            f.write(content)
        return p

    def test_returns_stripped_key(self):
        self.assertEqual(cloud_asr.read_key(self._file("  gsk_abc\n")), "gsk_abc")

    def test_missing_or_empty_file_gives_none(self):
        self.assertIsNone(cloud_asr.read_key("/nonexistent/groq.key"))
        self.assertIsNone(cloud_asr.read_key(self._file("  \n")))


class BuildPromptTests(unittest.TestCase):
    def test_joins_words_in_order(self):
        self.assertEqual(cloud_asr.build_prompt(["Claude", "視窗"]), "常用詞：Claude、視窗。")

    def test_empty_list_gives_empty_string(self):
        self.assertEqual(cloud_asr.build_prompt([]), "")

    def test_drops_duplicates_and_blank_entries(self):
        self.assertEqual(cloud_asr.build_prompt(["A", "", "B", "A", "  ", "C"]), "常用詞：A、B、C。")

    def test_only_blank_entries_gives_empty_string(self):
        self.assertEqual(cloud_asr.build_prompt(["", "  "]), "")


class BuildPromptSpokenTests(unittest.TestCase):
    EN = languages.parse("en")

    def test_english_prompt_uses_english_label_and_separators(self):
        self.assertEqual(self.EN.id, "en")
        self.assertEqual(cloud_asr.build_prompt(["Claude", "Groq"], self.EN), "Vocabulary: Claude, Groq.")

    def test_english_prompt_still_drops_duplicates_and_blanks(self):
        self.assertEqual(cloud_asr.build_prompt(["A", "", "B", "A"], self.EN), "Vocabulary: A, B.")
        self.assertEqual(cloud_asr.build_prompt([], self.EN), "")

    def test_traditional_chinese_prompt_is_unchanged_with_or_without_the_entry(self):
        zh = languages.parse("zh-TW")
        self.assertEqual(cloud_asr.build_prompt(["Claude", "視窗"], zh), "常用詞：Claude、視窗。")
        self.assertEqual(cloud_asr.build_prompt(["Claude", "視窗"], None), "常用詞：Claude、視窗。")


class DropPromptEchoTests(unittest.TestCase):
    PROMPT = "常用詞：ChatGPT、Claude Code、視窗。"

    def test_english_prompt_read_back_is_dropped_but_real_speech_is_kept(self):
        prompt = cloud_asr.build_prompt(["ChatGPT", "Claude Code"], languages.parse("en"))
        self.assertEqual(cloud_asr.drop_prompt_echo("Vocabulary: ChatGPT, Claude Code.", prompt), "")
        self.assertEqual(cloud_asr.drop_prompt_echo("Claude Code", prompt), "")
        self.assertEqual(cloud_asr.drop_prompt_echo("Open Claude Code please", prompt), "Open Claude Code please")

    def test_text_inside_prompt_is_dropped(self):
        self.assertEqual(cloud_asr.drop_prompt_echo("Claude Code、視窗", self.PROMPT), "")

    def test_real_text_is_kept(self):
        self.assertEqual(cloud_asr.drop_prompt_echo("請打開視窗", self.PROMPT), "請打開視窗")

    def test_empty_prompt_keeps_text(self):
        self.assertEqual(cloud_asr.drop_prompt_echo("你好", ""), "你好")

    def test_empty_text_stays_empty(self):
        self.assertEqual(cloud_asr.drop_prompt_echo("", self.PROMPT), "")


WAV_BYTES = b"RIFF\x24\x00\x00\x00WAVEfmt fake-audio-bytes\x00\xff"


class FakeResponse:
    def __init__(self, payload):
        self._data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeOpener:
    def __init__(self, result):
        self.result, self.requests, self.timeouts = result, [], []

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        self.timeouts.append(timeout)
        if isinstance(self.result, BaseException):
            raise self.result
        return FakeResponse(self.result)


def parse_multipart(request):
    ctype = request.get_header("Content-type")
    raw = b"Content-Type: " + ctype.encode() + b"\r\n\r\n" + request.data
    msg = email.message_from_bytes(raw, policy=email.policy.HTTP)
    parts = {}
    for part in msg.iter_parts():
        parts[part.get_param("name", header="content-disposition")] = part
    return parts


class GroqRequestTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.wav = os.path.join(d, "clip.wav")
        with open(self.wav, "wb") as f:
            f.write(WAV_BYTES)

    def test_request_is_multipart_post_with_expected_fields_and_headers(self):
        opener = FakeOpener({"text": "ok", "segments": []})
        cloud_asr.groq_transcribe(self.wav, "gsk_secret", prompt="常用詞：A。", opener=opener)
        req = opener.requests[0]
        self.assertEqual(req.full_url, cloud_asr.GROQ_URL)
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(req.get_header("Authorization"), "Bearer gsk_secret")
        self.assertEqual(req.get_header("User-agent"), "WhisperTyper")
        self.assertTrue(req.get_header("Content-type").startswith("multipart/form-data; boundary="))
        parts = parse_multipart(req)
        text = lambda n: parts[n].get_payload(decode=True).decode("utf-8").strip()
        self.assertEqual(text("model"), cloud_asr.DEFAULT_MODEL)
        self.assertEqual(text("language"), "zh")
        self.assertEqual(text("temperature"), "0")
        self.assertEqual(text("response_format"), "verbose_json")
        self.assertEqual(text("prompt"), "常用詞：A。")
        f = parts["file"]
        self.assertTrue(f.get_filename().endswith(".wav"))
        self.assertEqual(f.get_content_type(), "audio/wav")
        self.assertEqual(f.get_payload(decode=True), WAV_BYTES)

    def test_wav_bytes_are_sent_directly_without_reading_the_path(self):
        opener = FakeOpener({"text": "ok"})
        result = cloud_asr.groq_transcribe("/nonexistent/clip.wav", "k", wav_bytes=b"RIFFmemory-audio", opener=opener)
        self.assertEqual(result, {"text": "ok"})
        f = parse_multipart(opener.requests[0])["file"]
        self.assertEqual(f.get_filename(), "audio.wav")
        self.assertEqual(f.get_payload(decode=True), b"RIFFmemory-audio")

    def test_prompt_field_omitted_when_empty(self):
        opener = FakeOpener({"text": "ok"})
        cloud_asr.groq_transcribe(self.wav, "k", prompt="", opener=opener)
        self.assertNotIn("prompt", parse_multipart(opener.requests[0]))

    def test_timeout_is_passed_to_opener(self):
        opener = FakeOpener({"text": "ok"})
        cloud_asr.groq_transcribe(self.wav, "k", timeout=7, opener=opener)
        self.assertEqual(opener.timeouts, [7])


class GroqResultTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.wav = os.path.join(d, "clip.wav")
        with open(self.wav, "wb") as f:
            f.write(WAV_BYTES)

    def test_success_returns_text_and_segment_scores(self):
        payload = {"text": "你好", "language": "zh", "segments": [
            {"id": 0, "text": "你好", "avg_logprob": -0.2, "compression_ratio": 1.1,
             "no_speech_prob": 0.01, "tokens": [1, 2]},
            {"id": 1, "text": "世界"},
        ]}
        result = cloud_asr.groq_transcribe(self.wav, "k", opener=FakeOpener(payload))
        self.assertEqual(result["text"], "你好")
        self.assertEqual(result["segments"][0], {
            "text": "你好", "avg_logprob": -0.2, "compression_ratio": 1.1, "no_speech_prob": 0.01})
        self.assertEqual(result["segments"][1].get("text"), "世界")
        self.assertIsNone(result["segments"][1].get("avg_logprob"))

    def test_missing_segments_key_is_omitted_so_text_filter_uses_text(self):
        # filter_asr_result treats segments=[] as "no text", so omit the key instead.
        result = cloud_asr.groq_transcribe(self.wav, "k", opener=FakeOpener({"text": "嗨"}))
        self.assertEqual(result, {"text": "嗨"})
        from text_processing import filter_asr_result
        self.assertEqual(filter_asr_result(result), "嗨")


class GroqFailureTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.wav = os.path.join(d, "clip.wav")
        with open(self.wav, "wb") as f:
            f.write(WAV_BYTES)
        self.logs = []

    def call(self, result, key="gsk_k", wav=None):
        return cloud_asr.groq_transcribe(wav or self.wav, key, opener=FakeOpener(result),
                                         log=lambda *a: self.logs.append(" ".join(str(x) for x in a)))

    def http_error(self, code, body=b"{}"):
        return urllib.error.HTTPError(cloud_asr.GROQ_URL, code, "err", {}, io.BytesIO(body))

    def test_http_errors_return_none_and_log_status(self):
        for code in (401, 429, 500, 503):
            self.logs.clear()
            self.assertIsNone(self.call(self.http_error(code)))
            self.assertEqual(self.logs, ["groq asr failed: HTTP %d" % code])

    def test_url_error_returns_none(self):
        self.assertIsNone(self.call(urllib.error.URLError("no route")))
        self.assertEqual(self.logs, ["groq asr failed: URLError"])

    def test_timeout_returns_none(self):
        self.assertIsNone(self.call(TimeoutError("timed out")))
        self.assertEqual(self.logs, ["groq asr failed: TimeoutError"])

    def test_socket_error_returns_none(self):
        self.assertIsNone(self.call(ConnectionResetError("reset")))
        self.assertEqual(self.logs, ["groq asr failed: ConnectionResetError"])

    def test_invalid_json_returns_none(self):
        self.assertIsNone(self.call(b"<html>oops</html>"))
        self.assertEqual(self.logs, ["groq asr failed: invalid response"])

    def test_missing_text_returns_none(self):
        self.assertIsNone(self.call({"segments": []}))
        self.assertEqual(self.logs, ["groq asr failed: invalid response"])

    def test_non_string_text_returns_none(self):
        self.assertIsNone(self.call({"text": 5}))

    def test_empty_key_returns_none_without_calling_network(self):
        opener = FakeOpener({"text": "x"})
        self.assertIsNone(cloud_asr.groq_transcribe(self.wav, "", opener=opener, log=self.logs.append))
        self.assertIsNone(cloud_asr.groq_transcribe(self.wav, None, opener=opener, log=self.logs.append))
        self.assertEqual(opener.requests, [])
        self.assertEqual(self.logs, ["groq asr failed: no key"] * 2)

    def test_missing_wav_returns_none(self):
        self.assertIsNone(self.call({"text": "x"}, wav="/nonexistent/clip.wav"))
        self.assertEqual(self.logs, ["groq asr failed: cannot read audio"])

    def test_works_without_log_callable(self):
        opener = FakeOpener(self.http_error(429))
        self.assertIsNone(cloud_asr.groq_transcribe(self.wav, "k", opener=opener))

    def test_key_never_appears_in_logs_even_if_error_body_echoes_it(self):
        key = "gsk_SECRETSECRETSECRET"
        body = json.dumps({"error": {"message": "Invalid API Key " + key}}).encode()
        self.assertIsNone(self.call(self.http_error(401, body), key=key))
        self.assertIsNone(self.call(urllib.error.URLError("bad " + key), key=key))
        self.assertTrue(self.logs)
        for message in self.logs:
            self.assertNotIn(key, message)


class DefaultVocabularyTests(unittest.TestCase):
    def test_lists_both_homophones_and_traditional_terms(self):
        for word in ("Groq", "Grok", "視窗", "潤飾", "程式"):
            self.assertIn(word, cloud_asr.DEFAULT_VOCABULARY)

    def test_vocabulary_builds_a_nonempty_prompt(self):
        self.assertTrue(cloud_asr.build_prompt(cloud_asr.DEFAULT_VOCABULARY).startswith("常用詞："))


if __name__ == "__main__":
    unittest.main()


GOOD = "gsk_" + "a" * 52  # 56 chars


class ValidateGroqKeyTests(unittest.TestCase):
    def test_valid_key_is_accepted(self):
        key, msg = cloud_asr.validate_groq_key(GOOD)
        self.assertEqual(key, GOOD)
        self.assertEqual(msg, "已輸入 56 字元 ✓ 格式正確")

    def test_surrounding_and_internal_whitespace_removed(self):
        key, _ = cloud_asr.validate_groq_key("  " + GOOD[:20] + "\n " + GOOD[20:] + " \r\n")
        self.assertEqual(key, GOOD)

    def test_empty_input(self):
        self.assertEqual(cloud_asr.validate_groq_key(" \n"), (None, "尚未輸入"))

    def test_wrong_length_rejected(self):
        raw = "gsk_" + "b" * 36
        self.assertEqual(cloud_asr.validate_groq_key(raw), (None, "已輸入 40 字元，Groq 金鑰應為 56 字元"))

    def test_wrong_prefix_rejected(self):
        self.assertEqual(cloud_asr.validate_groq_key("xyz_" + "a" * 52), (None, "開頭應為 gsk_"))

    def test_doubled_paste_is_collapsed(self):
        key, msg = cloud_asr.validate_groq_key(GOOD + "\n" + GOOD)
        self.assertEqual(key, GOOD)
        self.assertEqual(msg, "已輸入 112 字元，看起來貼了兩次，已自動改成一份 ✓")

    def test_messages_never_contain_key_material(self):
        body = "SeCrEtKeyBody"
        for raw in ("gsk_" + body, "gsk_" + body * 4, "gsk_" + body * 4 + "\n" + "gsk_" + body * 4,
                    "zz_" + body * 4, GOOD.replace("a" * 10, body[:10], 1)):
            _, msg = cloud_asr.validate_groq_key(raw)
            self.assertNotIn("SeCrEt", msg)
            self.assertNotIn("KeyBody", msg)


class CheckGroqKeyTests(unittest.TestCase):
    KEY = "gsk_" + "Z9" * 26

    def run_check(self, outcome):
        seen = {}

        class Resp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return b"{}"

        def opener(request, timeout=None):
            seen["request"] = request
            seen["timeout"] = timeout
            if isinstance(outcome, BaseException):
                raise outcome
            return Resp()

        result = cloud_asr.check_groq_key(self.KEY, opener=opener)
        return result, seen

    def test_200_means_usable_and_request_is_authenticated_get(self):
        result, seen = self.run_check(None)
        self.assertEqual(result, (True, "金鑰可用 ✓"))
        req = seen["request"]
        self.assertEqual(req.full_url, "https://api.groq.com/openai/v1/models")
        self.assertEqual(req.get_method(), "GET")
        self.assertEqual(req.get_header("Authorization"), "Bearer " + self.KEY)
        self.assertEqual(req.get_header("User-agent"), "WhisperTyper")
        self.assertEqual(seen["timeout"], 8)

    def test_401_and_403_mean_rejected(self):
        for code in (401, 403):
            result, _ = self.run_check(urllib.error.HTTPError("u", code, "x", {}, None))
            self.assertEqual(result, (False, "金鑰被拒絕，請到 Groq 後台重新產生"))

    def test_429_means_usable_but_rate_limited(self):
        result, _ = self.run_check(urllib.error.HTTPError("u", 429, "x", {}, None))
        self.assertEqual(result, (True, "金鑰可用（目前達到用量上限）"))

    def test_other_http_and_network_errors_mean_unverified(self):
        unverified = (None, "無法連線到 Groq，金鑰已存但尚未驗證")
        for err in (urllib.error.HTTPError("u", 500, "x", {}, None),
                    urllib.error.URLError("down"), TimeoutError(), OSError("boom")):
            result, _ = self.run_check(err)
            self.assertEqual(result, unverified)

    def test_key_never_appears_in_any_message(self):
        for err in (None, urllib.error.HTTPError("u", 401, "x", {}, None),
                    urllib.error.HTTPError("u", 429, "x", {}, None),
                    urllib.error.URLError(self.KEY)):
            (_, msg), _ = self.run_check(err)
            self.assertNotIn(self.KEY[4:], msg)


class SaveKeyTests(unittest.TestCase):
    def test_writes_key_with_newline_and_0600(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "groq.key")
        cloud_asr.save_key(path, GOOD)
        with open(path) as f:
            self.assertEqual(f.read(), GOOD + "\n")
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        self.assertEqual(os.listdir(d), ["groq.key"])  # no temp leftovers

    def test_creates_missing_parent_0700_and_overwrites_with_0600(self):
        d = os.path.join(tempfile.mkdtemp(), "sub", "voicetyper")
        path = os.path.join(d, "groq.key")
        cloud_asr.save_key(path, "gsk_old")
        os.chmod(path, 0o644)
        cloud_asr.save_key(path, GOOD)
        with open(path) as f:
            self.assertEqual(f.read(), GOOD + "\n")
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(d).st_mode & 0o777, 0o700)
