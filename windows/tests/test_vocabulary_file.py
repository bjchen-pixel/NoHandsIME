import os

import whispertyper_win  # noqa: F401
from whispertyper_win import config
from tests.test_groq_config import HomeTestCase

import vocabulary


class EnsureVocabularyFileTests(HomeTestCase):
    def test_missing_file_is_created_with_the_four_section_template(self):
        path = config.ensure_vocabulary_file()
        self.assertEqual(path, os.path.join(self.tmp.name, 'vocabulary.txt'))
        with open(path, encoding='utf-8') as f:
            text = f.read()
        for header in ('# 常用詞', '# 易混淆詞組', '# 固定改正', '# 保持原樣'):
            self.assertIn(header, text)

    def test_template_parses_to_an_empty_vocabulary_without_problems(self):
        with open(config.ensure_vocabulary_file(), encoding='utf-8') as f:
            parsed = vocabulary.parse_vocabulary(f.read())
        self.assertEqual(list(parsed.problems), [])
        self.assertEqual((list(parsed.words), list(parsed.groups), list(parsed.corrections),
                          list(parsed.keep_words)), ([], [], [], []))

    def test_existing_file_is_left_untouched(self):
        path = os.path.join(self.tmp.name, 'vocabulary.txt')
        with open(path, 'w', encoding='utf-8') as f:
            f.write('# 常用詞\nNoHandsIME\n')
        self.assertEqual(config.ensure_vocabulary_file(), path)
        with open(path, encoding='utf-8') as f:
            self.assertEqual(f.read(), '# 常用詞\nNoHandsIME\n')

    def test_missing_config_folder_is_created(self):
        nested = os.path.join(self.tmp.name, 'fresh')
        os.environ['WHISPERTYPER_HOME'] = nested
        self.assertTrue(os.path.exists(config.ensure_vocabulary_file()))


import sys  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from tests import test_app_groq as groq  # noqa: E402


class VocabularyMenuTests(unittest.TestCase):
    def setUp(self):
        # Compose the app fixture from test_app_groq rather than subclassing it.
        self.fx = groq.AppIntegrationTests('_make_app')
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.app = self.fx._make_app()
        with mock.patch.dict(sys.modules, {'pystray': groq.FakePystray}):
            icon = self.app._build_tray()
        # 「自訂詞彙…」 sits in the 「設定」 submenu since S13
        settings = [it for it in icon.menu.items if isinstance(it, groq.FakeMenuItem) and it.text == '設定'][0]
        self.items = {it.text: it for it in settings.action.items if isinstance(it, groq.FakeMenuItem)}

    def test_menu_has_custom_vocabulary_item_like_linux_and_mac(self):
        self.assertIn('自訂詞彙…', self.items)

    def test_choosing_it_creates_the_file_and_opens_it(self):
        opened = []
        with mock.patch.object(self.fx.app_mod.os, 'startfile', opened.append, create=True):
            self.items['自訂詞彙…'].action(None, None)
        path = os.path.join(self.fx.tmp.name, 'vocabulary.txt')
        self.assertEqual(opened, [path])
        self.assertTrue(os.path.exists(path))
        self.assertTrue(any('下一句' in (msg or '') for _t, msg in self.app.notifications))

    def test_open_failure_is_reported_not_raised(self):
        def boom(_path):
            raise OSError('no handler')
        with mock.patch.object(self.fx.app_mod.os, 'startfile', boom, create=True):
            self.items['自訂詞彙…'].action(None, None)
        self.assertTrue(any('詞彙檔' in title + (msg or '') for title, msg in self.app.notifications))
