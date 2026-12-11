"""S12 U2: backend texts the user sees come in two languages, picked by the UI language the app reports."""
import ast
import pathlib
import re
import unittest

import providers
import swift_l10n
import ui_text

ROOT = pathlib.Path(__file__).resolve().parent.parent
CJK = re.compile("[\u3000-\u303f\u3400-\u9fff\uff00-\uffef]")
PLACEHOLDER = re.compile(r"%[sd]")


def source_files():
    """The Python sources a user can see text from: the shared root modules and the Linux/Windows apps."""
    return sorted([*ROOT.glob("*.py"), *(ROOT / "linux").glob("*.py"), *(ROOT / "windows").glob("*.py")])


def tr_literals():
    """{Chinese text: ["file:line", ...]} for every tr("…") call whose first argument is a string literal."""
    found = {}
    for path in source_files():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "tr"
                    and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                found.setdefault(node.args[0].value, []).append("%s:%d" % (path.name, node.lineno))
    return found


class UiLangTests(unittest.TestCase):
    def test_missing_or_empty_means_chinese(self):
        for value in (None, "", "   "):
            self.assertEqual(ui_text.ui_lang(value), "zh", repr(value))

    def test_any_chinese_tag_means_chinese(self):
        for value in ("zh", "zh-Hant", "zh-Hans", "zh_TW", "ZH-hant-TW", " zh-CN "):
            self.assertEqual(ui_text.ui_lang(value), "zh", repr(value))

    def test_everything_else_means_english(self):
        for value in ("en", "en-US", "ja", "fr-CA", "de"):
            self.assertEqual(ui_text.ui_lang(value), "en", repr(value))


class TrTests(unittest.TestCase):
    def test_chinese_comes_back_unchanged_without_a_language(self):
        self.assertEqual(ui_text.tr("尚未輸入"), "尚未輸入")

    def test_chinese_language_returns_the_chinese_text(self):
        self.assertEqual(ui_text.tr("尚未輸入", "zh-Hant"), "尚未輸入")

    def test_english_language_returns_the_english_text(self):
        self.assertEqual(ui_text.tr("尚未輸入", "en"), "Nothing entered yet")

    def test_a_text_without_an_english_entry_is_returned_as_is(self):
        self.assertEqual(ui_text.tr("沒有人翻過的句子", "en"), "沒有人翻過的句子")


class FormattedTextTests(unittest.TestCase):
    """A message built from a "%d"/"%s" template is Chinese by the time it reaches the display layer;
    tr() still finds its English template."""

    def test_a_filled_in_number_is_carried_into_the_english_text(self):
        self.assertEqual(ui_text.tr("已輸入 12 字元 ✓", "en"), "12 characters entered ✓")

    def test_a_filled_in_label_is_translated_too(self):
        self.assertEqual(ui_text.tr("找不到 Ollama（本機） 金鑰，已改用規則整理。", "en"),
                         "No Ollama (local) key found; fell back to rule-based cleanup.")

    def test_the_template_itself_is_still_found_with_its_placeholders(self):
        self.assertEqual(ui_text.tr("已輸入 %d 字元 ✓", "en"), "%d characters entered ✓")

    def test_a_list_joined_with_the_chinese_or_reads_as_english_or(self):
        self.assertEqual(ui_text.tr("潤飾服務只能是 groq 或 deepseek 或 custom。", "en"),
                         "The polish service must be groq or deepseek or custom.")

    def test_a_s_argument_that_looks_like_a_number_is_kept_as_written(self):
        self.assertEqual(ui_text.tr("金鑰被拒（007），請確認金鑰是否正確。", "en"),
                         "The key was rejected (007); check that the key is correct.")

    def test_a_superscript_digit_in_a_s_argument_does_not_raise(self):
        self.assertEqual(ui_text.tr("金鑰被拒（²），請確認金鑰是否正確。", "en"),
                         "The key was rejected (²); check that the key is correct.")

    def test_chinese_text_is_left_alone_for_a_chinese_language(self):
        self.assertEqual(ui_text.tr("已輸入 12 字元 ✓", "zh-Hant"), "已輸入 12 字元 ✓")


class EnglishTableTests(unittest.TestCase):
    def test_the_scan_sees_the_backend_sources(self):
        where = {place.split(":")[0] for places in tr_literals().values() for place in places}
        self.assertTrue({"providers.py", "pipeline.py", "cloud_asr.py", "whisper_server.py"} <= where, where)

    def test_every_marked_chinese_text_has_an_english_entry(self):
        missing = {zh: places for zh, places in tr_literals().items() if zh not in ui_text.EN}
        self.assertEqual(missing, {})

    def test_no_english_entry_is_left_without_a_use(self):
        unused = sorted(set(ui_text.EN) - set(tr_literals()))
        self.assertEqual(unused, [])

    def test_english_has_no_chinese_characters(self):
        self.assertEqual([k for k, v in ui_text.EN.items() if CJK.search(v)], [])

    def test_english_keeps_the_same_placeholders_in_the_same_order(self):
        bad = [k for k, v in ui_text.EN.items() if PLACEHOLDER.findall(k) != PLACEHOLDER.findall(v)]
        self.assertEqual(bad, [])

    def test_every_key_is_chinese_text_not_english(self):
        self.assertEqual([k for k in ui_text.EN if not CJK.search(k)], [])


class MacParityTests(unittest.TestCase):
    """The Mac app and the backend word the same sentence the same way: where a Chinese text is in both
    mac/Resources/en.lproj and ui_text.EN, the English is identical (%@ there is %s here)."""

    def test_shared_texts_read_the_same_in_english(self):
        mac = dict(swift_l10n.parse_strings(
            (ROOT / "mac/Resources/en.lproj/Localizable.strings").read_text(encoding="utf-8")))
        differing, shared = {}, 0
        for zh, english in ui_text.EN.items():
            for key in (zh, zh.replace("%s", "%@")):
                if key in mac:
                    shared += 1
                    if mac[key].replace("%@", "%s") != english:
                        differing[zh] = (mac[key], english)
        self.assertEqual(differing, {})
        self.assertGreater(shared, 20)


class PageWordingTests(unittest.TestCase):
    """The shared settings-page wording of providers.py, in either language (default: Chinese, unchanged)."""

    def test_default_is_the_chinese_wording(self):
        self.assertEqual(providers.custom_side_text(False, ""), "尚未設定")
        self.assertEqual(providers.custom_key_placeholder(True, False), "已存金鑰")
        self.assertEqual(providers.custom_result_text(True, "ok"), "✓ 可以使用：ok")
        self.assertEqual(providers.local_side_text(False, ""), "尚未選模型")
        self.assertEqual(providers.local_status_text("ollama", {"running": True, "models": ["a"]}), "找到 1 個模型")
        self.assertEqual(providers.local_model_items(["a"], "gone")[0][-1], ("gone", "gone（未偵測到）"))
        self.assertEqual(providers.local_page_title("lmstudio"), "WhisperTyper · LM Studio（本機）")

    def test_english_wording(self):
        self.assertEqual(providers.custom_side_text(False, "", "en"), "Not set up")
        self.assertEqual(providers.custom_side_text(True, "m", "en"), "· m")
        self.assertEqual(providers.custom_key_placeholder(True, False, "en"), "Key saved")
        self.assertEqual(providers.custom_result_text(True, "ok", "en"), "✓ Works: ok")
        self.assertEqual(providers.custom_result_text(False, "bad", "en"), "✗ bad")
        self.assertEqual(providers.local_side_text(False, "", "en"), "No model chosen")
        self.assertEqual(providers.local_status_text("ollama", None, "en"), "Detecting…")
        self.assertEqual(providers.local_status_text("lmstudio", {"running": False, "models": []}, "en"),
                         "Cannot detect LM Studio (localhost:1234). Please open LM Studio and start its local server.")
        self.assertEqual(providers.local_status_text("ollama", {"running": True, "models": ["a", "b"]}, "en"),
                         "Found 2 model(s)")
        self.assertEqual(providers.local_model_items(["a"], "gone", "en")[0][-1], ("gone", "gone (not detected)"))
        self.assertEqual(providers.local_page_title("lmstudio", "en"), "WhisperTyper · LM Studio (local)")


# Chinese text in these modules that is data, not a message for the user: (module, top-level name) -> why.
NOT_UI_TEXT = {
    ("cloud_asr", "DEFAULT_VOCABULARY"): "built-in recognition vocabulary",
    ("cloud_polish", "TEST_SENTENCE"): "the fixed sentence the test button sends to the model",
    ("languages", "Spoken"): "language-table defaults: recognition prompt, vocabulary heads",
    ("languages", "_ZH_POLISH_PROMPT"): "polish prompt",
    ("text_processing", "DEEPSEEK_PROMPT"): "polish prompt",
    ("text_processing", "KEEP_WORDS"): "words OpenCC must not convert",
    ("text_processing", "S2TWP_FIXES"): "OpenCC exceptions",
    ("text_processing", "_CJK"): "regex",
    ("text_processing", "_CJK_CHARS"): "regex",
    ("text_processing", "_FULL"): "punctuation table",
    ("text_processing", "_PUNCT"): "punctuation table",
    ("text_processing", "clean_filler_words"): "filler patterns",
    ("text_processing", "limit_repetition"): "regex",
    ("text_processing", "to_traditional"): "text conversion",
    ("translation", "LANGUAGES"): "the language's own name (日本語)",
    ("translation", "_suffix"): "prompt wording",
    ("translation", "build_prompt"): "prompt wording",
}
NOT_UI_STRINGS = {(" 或 ")}  # the separator of an id list inside a message; tr() turns it into "or"
SCANNED_MODULES = ("whisper_server", "providers", "cloud_polish", "pipeline", "text_processing", "cloud_asr",
                   "translation", "languages", "key_rejection")


def bare_chinese(source, module):
    """[(line, text)] of Chinese string literals that are not inside tr(...), not docstrings, not allowlisted."""
    tree = ast.parse(source)
    parent = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    found = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str) and CJK.search(node.value)):
            continue
        if isinstance(parent[node], ast.Expr) or node.value in NOT_UI_STRINGS:
            continue  # docstring or bare expression
        chain, up = [], node
        while up in parent:
            up = parent[up]
            chain.append(up)
        if any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "tr" for n in chain):
            continue
        top = next(n for n in [node] + chain if parent.get(n) is tree)
        name = getattr(top, "name", None) or (top.targets[0].id if isinstance(top, ast.Assign)
                                                and isinstance(top.targets[0], ast.Name) else None)
        if (module, name) not in NOT_UI_TEXT:
            found.append((node.lineno, node.value))
    return found


class NoBareChineseTests(unittest.TestCase):
    def test_every_chinese_text_in_the_backend_is_marked_with_tr_or_listed_as_data(self):
        problems = {}
        for module in SCANNED_MODULES:
            found = bare_chinese((ROOT / (module + ".py")).read_text(encoding="utf-8"), module)
            if found:
                problems[module] = found
        self.assertEqual(problems, {}, "wrap a message in tr(…) and add its English to ui_text.EN; "
                                       "or list prompt/data text in NOT_UI_TEXT")

    def test_the_scan_catches_a_bare_message_and_ignores_marked_ones(self):
        source = ('def f():\n    """說明"""\n    a = tr("已標記")\n    b = tr("有 %s") % x\n'
                  '    raise ValueError("沒標記的訊息")\n')
        self.assertEqual(bare_chinese(source, "whisper_server"), [(5, "沒標記的訊息")])
        self.assertEqual(bare_chinese("X = '日本語'\n", "translation"), [(1, "日本語")])  # not in the list under X


if __name__ == "__main__":
    unittest.main()
