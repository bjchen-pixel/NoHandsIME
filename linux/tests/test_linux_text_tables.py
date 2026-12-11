"""S12 U3: nothing the Linux UI shows is left in Chinese only. Every Chinese text in the two UI modules goes
through t()/tr()/N_() and has an English entry; the English table has no stragglers, no Chinese, and
agrees with the Mac app's English where both have the sentence."""
import ast
import importlib.util
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import linux_text  # noqa: E402
import ui_text  # noqa: E402

LINUX = Path(__file__).resolve().parents[1]
ROOT = LINUX.parent
UI_MODULES = ("voicetyper.py", "voicetyper-tray.py")
CJK = re.compile("[　-〿㐀-鿿＀-￯]")
PLACEHOLDER = re.compile(r"%(?:\.\d+)?[sdf]")
_spec = importlib.util.spec_from_file_location("swift_l10n", Path(__file__).resolve().parents[2] / "tests/swift_l10n.py")
swift_l10n = importlib.util.module_from_spec(_spec)  # the Mac tests' .strings reader (root tests/ is not on the path)
_spec.loader.exec_module(swift_l10n)
MARKERS = {"t", "tr", "N_", "t_state", "_t", "_t_state"}

# Chinese text in the UI modules that is data, not a message for the user: (module, top-level name) -> why.
NOT_UI_TEXT = {
    ("voicetyper.py", "CJK"): "regex character class",
    ("voicetyper.py", "PUNCT"): "punctuation table",
    ("voicetyper.py", "FULL"): "punctuation table",
    ("voicetyper.py", "clean_filler_words"): "filler-word regexes",
    ("voicetyper.py", "SYSTEM_PROMPT"): "polish prompt",
    ("voicetyper.py", "PROMPT"): "recognition prompt note",
    ("voicetyper-tray.py", "VOCAB_TEMPLATE"): "the vocabulary file template: its section names are what the parser reads",
}


def source(name):
    return ast.parse((LINUX / name).read_text(encoding="utf-8"))


def parents_of(tree):
    return {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}


def is_marker_call(node):
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in MARKERS


def marked_literals():
    """{Chinese text: [file:line]} for every string literal given straight to t()/tr()/N_()."""
    found = {}
    for name in UI_MODULES:
        for node in ast.walk(source(name)):
            if is_marker_call(node) and node.args and isinstance(node.args[0], ast.Constant) \
                    and isinstance(node.args[0].value, str):
                found.setdefault(node.args[0].value, []).append("%s:%d" % (name, node.lineno))
    return found


def bare_chinese(tree, module):
    """[(line, text)] of Chinese literals outside a marker call that are not docstrings or allowlisted data."""
    parent = parents_of(tree)
    found = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str) and CJK.search(node.value)):
            continue
        if isinstance(parent[node], ast.Expr):
            continue  # docstring
        chain, up = [], node
        while up in parent:
            up = parent[up]
            chain.append(up)
        if any(is_marker_call(n) for n in chain):
            continue
        top = next(n for n in [node] + chain if parent.get(n) is tree)
        name = getattr(top, "name", None) or (top.targets[0].id if isinstance(top, ast.Assign)
                                                and isinstance(top.targets[0], ast.Name) else None)
        if (module, name) not in NOT_UI_TEXT:
            found.append((node.lineno, node.value))
    return found


class NoBareChineseTests(unittest.TestCase):
    def test_every_chinese_text_in_the_ui_modules_is_marked_or_listed_as_data(self):
        problems = {name: bare_chinese(source(name), name) for name in UI_MODULES}
        self.assertEqual({k: v for k, v in problems.items() if v}, {},
                         "wrap a message in t(…) and add its English to linux_text.EN; "
                         "or list prompt/data text in NOT_UI_TEXT")

    def test_the_scan_catches_a_bare_message_and_ignores_marked_ones(self):
        code = ('def f():\n    """說明"""\n    a = t("已標記")\n    b = t("有 %s") % x\n    c = {"k": N_("表值")}\n'
                '    notify("標題", "沒標記的訊息")\n    raise ValueError("也沒標記")\n')
        self.assertEqual(bare_chinese(ast.parse(code), "voicetyper.py"), [(6, "標題"), (6, "沒標記的訊息"), (7, "也沒標記")])
        self.assertEqual(bare_chinese(ast.parse("PUNCT = {'﹐': '，'}\n"), "voicetyper.py"), [])


# N_ only marks a text for translation later (table values, module constants, messages handed back to a caller
# that translates them). Inside a function body a text meant for the user must go through t() right there, so
# these are the only function-level N_ texts: the daemon's polish-fallback reasons, which the caller shows via t().
DEFERRED_IN_FUNCTIONS = {
    "voicetyper.py": {"AI 潤飾已在設定中關閉，只做規則整理。", "DeepSeek 回傳空白，已改用規則整理。",
                      "DeepSeek 結果異常偏長（疑似回答內容），已改用規則整理。", "DeepSeek 結果異常偏短，已改用規則整理。",
                      "找不到 DeepSeek 金鑰，已改用規則整理。", "DeepSeek 未回應，已改用規則整理。"},
}


def stray_deferred_marks(tree, module):
    """[(line, text)] of N_() calls inside a function or lambda whose text is not on the allowlist."""
    parent = parents_of(tree)
    found = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "N_"):
            continue
        up, inside = node, False
        while up in parent:
            up = parent[up]
            inside = inside or isinstance(up, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
        arg = node.args[0].value if node.args and isinstance(node.args[0], ast.Constant) else None
        if inside and arg not in DEFERRED_IN_FUNCTIONS.get(module, ()):
            found.append((node.lineno, arg))
    return found


class DeferredMarkTests(unittest.TestCase):
    def test_n_underscore_is_only_for_table_values_constants_and_listed_messages(self):
        problems = {name: stray_deferred_marks(source(name), name) for name in UI_MODULES}
        self.assertEqual({k: v for k, v in problems.items() if v}, {},
                         "a text shown right away uses t(); N_ would leave it in Chinese under an English UI")

    def test_the_scan_catches_t_swapped_for_n_underscore(self):
        code = 'LABELS = {"a": N_("表值")}\ndef f():\n    caption(N_("網址"))\n    g = lambda: N_("匿名")\n'
        self.assertEqual(stray_deferred_marks(ast.parse(code), "voicetyper-tray.py"), [(3, "網址"), (4, "匿名")])
        self.assertEqual(stray_deferred_marks(ast.parse("def f():\n    return N_(\"%s\")\n" % "找不到 DeepSeek 金鑰，已改用規則整理。"),
                                              "voicetyper.py"), [])


class EnglishTableTests(unittest.TestCase):
    def test_the_scan_sees_both_ui_modules(self):
        where = {place.split(":")[0] for places in marked_literals().values() for place in places}
        self.assertEqual(where, set(UI_MODULES))

    def test_every_marked_text_has_an_english_entry_in_the_linux_or_shared_table(self):
        missing = {zh: places for zh, places in marked_literals().items()
                   if zh not in linux_text.EN and zh not in ui_text.EN
                   and not (zh in linux_text.STATE)}
        self.assertEqual(missing, {})

    def test_no_linux_entry_is_left_without_a_use(self):
        used = set(marked_literals())
        self.assertEqual(sorted(set(linux_text.EN) - used), [])

    def test_a_text_the_shared_table_already_has_is_not_repeated(self):
        self.assertEqual(sorted(set(linux_text.EN) & set(ui_text.EN)), [])

    def test_english_has_no_chinese_characters(self):
        self.assertEqual([k for k, v in {**linux_text.EN, **linux_text.STATE}.items() if CJK.search(v)], [])

    def test_english_keeps_the_same_placeholders_in_the_same_order(self):
        bad = [k for k, v in linux_text.EN.items() if PLACEHOLDER.findall(k) != PLACEHOLDER.findall(v)]
        self.assertEqual(bad, [])

    def test_every_key_is_chinese_text(self):
        self.assertEqual([k for k in linux_text.EN if not CJK.search(k)], [])


# Words that rightly differ because the Linux UI is about a computer, not a Mac (key -> why).
PLATFORM_WORDING = {
    "本機（不送雲端）": "this computer, not this Mac",
    "⚠ 尚未設定金鑰，會改用本機辨識": "this computer, not this Mac",
}


class MacParityTests(unittest.TestCase):
    """The menu and settings page word a sentence the same way on every platform: where a Chinese text is in
    both mac/Resources/en.lproj and the Linux table, the English is identical (%@ there is %s here)."""

    def mac(self, name):
        return dict(swift_l10n.parse_strings((ROOT / "mac/Resources/en.lproj" / name).read_text(encoding="utf-8")))

    def test_shared_texts_read_the_same_in_english(self):
        mac = self.mac("Localizable.strings")
        differing, shared = {}, 0
        for zh, english in linux_text.EN.items():
            for key in (zh, zh.replace("%s", "%@")):
                if key in mac and zh not in PLATFORM_WORDING:
                    shared += 1
                    if mac[key].replace("%@", "%s") != english:
                        differing[zh] = (mac[key], english)
        self.assertEqual(differing, {})
        self.assertGreater(shared, 15)

    def test_the_spoken_language_and_translate_menu_use_the_mac_wording(self):
        mac = self.mac("Localizable.strings")
        for zh in ("說話語言：%s", "翻譯輸出：%s", "翻成%s", "翻譯輸出（說%s時不適用）"):
            self.assertEqual(linux_text.EN[zh], mac[zh.replace("%s", "%@")].replace("%@", "%s"), zh)
        self.assertEqual(linux_text.STATE, self.mac("State.strings"))


if __name__ == "__main__":
    unittest.main()
