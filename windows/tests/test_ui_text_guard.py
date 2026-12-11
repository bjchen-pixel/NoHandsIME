"""S12 U4 guard: every Chinese text a Windows user can see goes through tr() and has an English version.

Scans the Windows app modules (not the tests, not text_en.py itself). A Chinese string literal is fine when it is
  - a docstring, or an argument of a logging call (logs are never translated),
  - the first argument of tr()/tr_state() (text_en) or ui_text.tr() (the Chinese marker for a text that is
    translated later at the display boundary),
  - listed in ALLOWED below with the reason.
"""
import ast
import pathlib
import re
import tempfile
import unittest

import whispertyper_win  # noqa: F401
from whispertyper_win import config, text_en
import ui_text

PACKAGE = pathlib.Path(whispertyper_win.__file__).resolve().parent
CJK = re.compile("[　-〿㐀-鿿＀-￯]")
PLACEHOLDER = re.compile(r"%[sd]")
TR_NAMES = {"tr", "tr_state"}
LOG_NAMES = {"log", "logger", "logging"}

# (file, the whole literal) -> why it stays Chinese. Whole-text match: a longer or edited text is not covered.
ALLOWED = {
    ("config.py", config.VOCABULARY_TEMPLATE): "the vocabulary file template: its section headings are what vocabulary.py parses",
    ("app.py", "找不到 DeepSeek 金鑰"): "prefix of a Chinese warning, matched by App._should_warn before the warning is localized",
    ("app.py", "AI 潤飾已在設定中關閉"): "same: prefix of a Chinese warning",
    ("app.py", "找不到 Groq 金鑰"): "same: prefix of a Chinese warning",
}

# (file, the whole first argument) of tr()/tr_state() calls that pin a language on purpose. Nothing needs it today.
PINNED_LANGUAGE_ALLOWED = {}


def modules():
    return sorted(path for path in PACKAGE.glob("*.py") if path.name != "text_en.py")


def _call_name(node):
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _is_logging_call(node):
    func = node.func
    return (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id in LOG_NAMES)


def _pins_zh(call):
    """True for tr(x, "zh") / tr(x, lang="zh"): a call that can never show English."""
    if _call_name(call) not in TR_NAMES:
        return False
    given = list(call.args[1:2]) + [kw.value for kw in call.keywords if kw.arg == "lang"]
    return any(isinstance(arg, ast.Constant) and isinstance(arg.value, str) and arg.value.lower().startswith("zh")
               for arg in given)


def bare_literals(path):
    """["file:line text", ...] for every Chinese string literal that is not wrapped, logged or allowed,
    plus every tr()/tr_state() call that pins the language to Chinese."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    found = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str) and CJK.search(node.value)):
            continue
        parent = parents[node]
        if isinstance(parent, ast.Expr):  # a docstring
            continue
        call = parent
        while call is not None and not isinstance(call, ast.Call):  # inside "%" or "+" inside a call argument
            call = parents.get(call)
            if isinstance(call, (ast.stmt, ast.Module)):
                call = None
        if (isinstance(parent, ast.Call) and parent.args and parent.args[0] is node and _call_name(parent) in TR_NAMES
                and not _pins_zh(parent)):
            continue
        if call is not None and _is_logging_call(call):
            continue
        if any(path.name == name and node.value == whole for (name, whole) in ALLOWED):
            continue
        found.append("%s:%d %s" % (path.name, node.lineno, node.value[:40]))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _pins_zh(node):
            first = node.args[0].value if node.args and isinstance(node.args[0], ast.Constant) else None
            already_reported = isinstance(first, str) and CJK.search(first) and (path.name, first) not in ALLOWED
            if (path.name, first) not in PINNED_LANGUAGE_ALLOWED and not already_reported:
                found.append("%s:%d tr() pinned to Chinese" % (path.name, node.lineno))
    return found


def tr_literals():
    """{Chinese text: ["file:line", ...]} for tr()/tr_state() calls whose first argument is a literal,
    split into (tr, ui_text.tr marker, tr_state)."""
    plain, state = {}, {}
    for path in modules():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)):
                continue
            name = _call_name(node)
            if name in TR_NAMES:
                (state if name == "tr_state" else plain).setdefault(node.args[0].value, []).append(
                    "%s:%d" % (path.name, node.lineno))
    return plain, state


class NoBareChineseTests(unittest.TestCase):
    def test_every_chinese_literal_in_the_windows_modules_is_wrapped_in_tr(self):
        bare = [line for path in modules() for line in bare_literals(path)]
        self.assertEqual(bare, [], "wrap these in tr(...) and add English to text_en.EN (or list them in ALLOWED)")


class GuardCatchesTests(unittest.TestCase):
    """The guard itself: what it lets through and what it stops."""

    def scan(self, source, name="app.py"):
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / name
            path.write_text(source, encoding="utf-8")
            return bare_literals(path)

    def test_a_wrapped_text_passes(self):
        self.assertEqual(self.scan('x = tr("測試")\n'), [])

    def test_a_text_pinned_to_chinese_by_a_second_argument_is_caught(self):
        self.assertEqual(len(self.scan('x = tr("測試", "zh")\n')), 1)
        self.assertEqual(len(self.scan('x = tr_state(name, "zh")\n')), 1)
        self.assertEqual(len(self.scan('x = tr(name, lang="zh")\n')), 1)

    def test_a_language_variable_in_the_second_argument_passes(self):
        self.assertEqual(self.scan('x = tr("測試", lang)\n'), [])

    def test_an_allowed_text_must_match_whole(self):
        self.assertEqual(self.scan('x = "找不到 DeepSeek 金鑰"\n'), [])
        self.assertEqual(len(self.scan('x = "找不到 DeepSeek 金鑰，另外一句"\n')), 1)

    def test_an_allowed_text_does_not_cover_other_files(self):
        self.assertEqual(len(self.scan('x = "找不到 DeepSeek 金鑰"\n', name="other.py")), 1)


class EnglishTableTests(unittest.TestCase):
    def test_every_wrapped_text_has_an_english_version(self):
        plain, state = tr_literals()
        missing = [key for key in plain
                   if text_en.EN.get(key) is None and ui_text.tr(key, "en") == key]
        self.assertEqual(missing, [])
        self.assertEqual([key for key in state if key not in text_en.EN_STATE], [])

    def test_the_windows_table_has_nothing_unused(self):
        plain, state = tr_literals()
        self.assertEqual([key for key in text_en.EN if key not in plain], [])
        self.assertEqual([key for key in text_en.EN_STATE if key not in state], [])

    def test_english_has_no_chinese_japanese_or_korean_text(self):
        for table in (text_en.EN, text_en.EN_STATE):
            for key, english in table.items():
                self.assertFalse(CJK.search(english), "%r -> %r" % (key, english))

    def test_english_keeps_the_placeholders_of_the_chinese_text(self):
        for table in (text_en.EN, text_en.EN_STATE):
            for key, english in table.items():
                self.assertEqual(PLACEHOLDER.findall(english), PLACEHOLDER.findall(key), key)


if __name__ == "__main__":
    unittest.main()
