import logging
import types
import unittest

import whispertyper_win  # noqa: F401
import languages
import translation
from whispertyper_win import config, pipeline

from tests.test_translate_app import _AppBase, ZH

EN_HEARD = 'um so we meet at three'


class _Capture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


class SentenceEndTests(unittest.TestCase):
    def test_appends_the_table_sentence_end_to_non_empty_text_only(self):
        en, zh = languages.parse('en'), languages.parse(None)
        self.assertEqual(pipeline.with_sentence_end('Four.', en), 'Four. ')
        self.assertEqual(pipeline.with_sentence_end('Four. ', en), 'Four. ')
        self.assertEqual(pipeline.with_sentence_end('', en), '')
        self.assertEqual(pipeline.with_sentence_end('四點。', zh), '四點。')


class SpeakAppTests(_AppBase):
    def hear(self, text):
        self.app.model = types.SimpleNamespace(
            transcribe=lambda *a, **kw: ([types.SimpleNamespace(
                text=text, avg_logprob=-0.2, compression_ratio=1.1, no_speech_prob=0.05)], None))

    def dictate_logged(self, reply):
        capture = _Capture()
        self.app_mod.log.addHandler(capture)
        self.app_mod.log.setLevel(logging.INFO)
        self.addCleanup(self.app_mod.log.removeHandler, capture)
        calls = self.dictate(reply)
        return calls, capture.lines

    def test_english_sentence_is_polished_in_english_and_delivered_with_a_trailing_space(self):
        config.set_speak('en')
        self.hear(EN_HEARD)
        calls, lines = self.dictate_logged("We'll meet at three.")
        self.assertEqual(calls[0].get('spoken').id, 'en')
        self.assertEqual(self.app.pasted[-1], ("We'll meet at three. ", None))
        self.assertTrue(any('speak=en' in line for line in lines), lines)

    def test_english_sentence_falls_back_to_the_english_rule_cleaner(self):
        config.set_speak('en')
        self.hear(EN_HEARD)
        self.dictate(None)
        text, warning = self.app.pasted[-1]
        self.assertEqual(text, 'so we meet at three ')
        self.assertTrue(warning)

    def test_translate_is_skipped_and_logged_when_speaking_english(self):
        config.set_speak('en')
        config.set_translate('ja')
        self.hear(EN_HEARD)
        calls, lines = self.dictate_logged('We meet at three.')
        self.assertNotIn('translate', calls[0])
        self.assertEqual(self.app.pasted[-1], ('We meet at three. ', None))
        self.assertTrue(any('translate=ja skipped: speak=en' in line for line in lines), lines)

    def test_traditional_chinese_is_unchanged_and_logged(self):
        config.set_speak('zh-TW')
        calls, lines = self.dictate_logged('我明天開會討論預算。')
        self.assertNotIn('spoken', calls[0])
        self.assertEqual(self.app.pasted[-1], ('我明天開會討論預算。', None))
        self.assertTrue(any('speak=zh-TW' in line for line in lines), lines)
        self.assertFalse(any('skipped' in line for line in lines), lines)

    def test_traditional_chinese_still_translates(self):
        config.set_translate('en')
        calls = self.dictate('I have a meeting tomorrow.')
        self.assertEqual(calls[0].get('translate'), 'en')
        self.assertNotIn('spoken', calls[0])


class SpeakTrayTests(_AppBase):
    def build(self):
        import sys
        from unittest import mock
        from tests.test_app_groq import FakePystray, FakeMenuItem
        self.app._refresh_tray = lambda: None
        with mock.patch.dict(sys.modules, {'pystray': FakePystray}):
            icon = self.app._build_tray()
        items = [it for it in icon.menu.items if isinstance(it, FakeMenuItem)]
        texts = [it.text for it in items]
        return icon, items, texts

    def test_speak_submenu_sits_above_translate_with_radio_rows_that_set_the_language(self):
        _icon, items, texts = self.build()
        speak_at = texts.index('說話語言：繁體中文')
        self.assertEqual(speak_at + 1, [i for i, t in enumerate(texts) if t.startswith('翻譯輸出')][0])
        rows = items[speak_at].action.items
        self.assertEqual([r.text for r in rows], ['繁體中文', 'English'])
        self.assertTrue(all(r.radio for r in rows))
        self.assertEqual([r.checked(None) for r in rows], [True, False])
        rows[1].action(None, rows[1])
        self.assertEqual(config.get_speak().id, 'en')
        self.assertEqual([r.checked(None) for r in rows], [False, True])
        self.assertEqual(items[speak_at].text, '說話語言：English')

    def test_translate_item_is_disabled_with_a_reason_when_not_speaking_chinese(self):
        _icon, items, texts = self.build()
        translate = [i for i in items if i.text.startswith('翻譯輸出')][0]
        self.assertTrue(translate.enabled)
        config.set_speak('en')
        self.assertFalse(translate.enabled)
        self.assertEqual(translate.text, '翻譯輸出（說English時不適用）')

    def test_tooltip_names_the_spoken_language_instead_of_the_translate_badge(self):
        title = self.app_mod.App._tray_title
        self.assertEqual(title(), 'WhisperTyper · 右 Alt 開始／結束')
        config.set_translate('ja')
        self.assertEqual(title(), 'WhisperTyper · 右 Alt 開始／結束 · 翻譯 JA')
        config.set_speak('en')
        self.assertEqual(title(), 'WhisperTyper · 右 Alt 開始／結束 · 說 EN')
