"""E7a: polishing with vendor "custom" uses the url/model from the platform's custom settings."""
import io
import json
import unittest
import urllib.error

import pipeline


def recording_opener(seen, reply="我明天四點開會。", error=None):
    def opener(request, timeout=None):
        seen.append(request)
        if error is not None:
            raise error
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": reply}}]}).encode())
    return opener


def run(settings, key=None, **opener_args):
    seen = []
    polishers = pipeline.build_polishers(
        "custom", builders={}, key_for=lambda vendor: key, opener=recording_opener(seen, **opener_args),
        custom_settings=settings)
    result = pipeline.process("我明天四點開會", "ai", polishers=polishers, normalize=lambda t: t)
    return result, seen


class CustomEngineNameTests(unittest.TestCase):
    def polisher(self, settings):
        return pipeline.build_polishers("custom", builders={}, key_for=lambda v: None, custom_settings=settings)[0]

    def test_the_name_follows_the_current_model_even_before_any_sentence_was_polished(self):
        current = {"value": ("https://api.example.com/v1", "llama3")}
        polisher = self.polisher(lambda: current["value"])
        self.assertEqual(polisher.name, "custom:llama3")
        current["value"] = ("https://api.example.com/v1", "gpt-4o-mini")
        self.assertEqual(polisher.name, "custom:gpt-4o-mini")

    def test_an_unset_service_is_just_custom_and_never_says_None_or_shows_the_address(self):
        for settings in (lambda: (None, None), lambda: ("https://api.example.com/v1", None), None):
            self.assertEqual(self.polisher(settings).name, "custom")
        self.assertNotIn("api.example.com", self.polisher(lambda: ("https://api.example.com/v1", "m")).name)


class CustomPolisherTests(unittest.TestCase):
    def test_request_goes_to_the_users_url_with_the_users_model_and_no_extra_parameters(self):
        result, seen = run(lambda: ("http://localhost:11434/v1", "qwen3:8b"))
        self.assertEqual(result.text, "我明天四點開會。")
        self.assertEqual(result.polish_engine, "custom:qwen3:8b")
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].full_url, "http://localhost:11434/v1/chat/completions")
        body = json.loads(seen[0].data.decode())
        self.assertEqual(body["model"], "qwen3:8b")
        self.assertEqual(sorted(body), ["max_tokens", "messages", "model", "stream", "temperature"])

    def test_no_authorization_header_without_a_key_and_a_bearer_header_with_one(self):
        _, seen = run(lambda: ("https://api.example.com/v1", "m"))
        self.assertIsNone(seen[0].get_header("Authorization"))
        _, seen = run(lambda: ("https://api.example.com/v1", "m"), key="secret-k")
        self.assertEqual(seen[0].get_header("Authorization"), "Bearer secret-k")

    def test_unset_url_or_model_makes_no_request_and_falls_back_with_a_warning(self):
        for settings in (lambda: (None, None), lambda: ("https://api.example.com/v1", None),
                         lambda: ("", "m"), None):
            result, seen = run(settings)
            self.assertEqual(seen, [])
            self.assertEqual(result.warning, "自訂服務還沒設定網址或模型，已改用規則整理。")
            self.assertEqual(result.polish_engine, "rules")

    def test_a_rejected_key_is_reported_for_custom_with_the_table_label(self):
        error = urllib.error.HTTPError("u", 401, "no", {}, None)
        result, _ = run(lambda: ("https://api.example.com/v1", "m"), key="bad", error=error)
        self.assertEqual(result.key_rejected, ("custom",))
        self.assertEqual(result.warning, "自訂（OpenAI 相容）… 金鑰失效，已改用規則整理。")

    def test_a_server_error_is_not_a_key_rejection(self):
        error = urllib.error.HTTPError("u", 500, "boom", {}, None)
        result, _ = run(lambda: ("https://api.example.com/v1", "m"), error=error)
        self.assertEqual(result.key_rejected, ())

    def test_settings_are_read_at_polish_time_so_a_saved_change_applies_to_the_next_sentence(self):
        current = {"value": ("https://a.example.com/v1", "m1")}
        seen = []
        polishers = pipeline.build_polishers(
            "custom", builders={}, key_for=lambda v: None, opener=recording_opener(seen),
            custom_settings=lambda: current["value"])
        pipeline.process("我明天四點開會", "ai", polishers=polishers, normalize=lambda t: t)
        current["value"] = ("https://b.example.com/v1", "m2")
        pipeline.process("我明天四點開會", "ai", polishers=polishers, normalize=lambda t: t)
        self.assertEqual([r.full_url for r in seen],
                         ["https://a.example.com/v1/chat/completions", "https://b.example.com/v1/chat/completions"])


if __name__ == "__main__":
    unittest.main()
