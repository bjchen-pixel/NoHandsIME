"""S12 U1: the Mac app's own text follows the system language.

Chinese system (any zh-*) -> today's Traditional Chinese; anything else -> English. The Chinese text is the lookup key
(`NSLocalizedString("說話語言", comment: "")`), mac/Resources/en.lproj/Localizable.strings holds the English."""
import pathlib
import plistlib
import re
import shutil
import subprocess
import tempfile
import unittest

import swift_l10n as l10n

ROOT = pathlib.Path(__file__).resolve().parent.parent
MAC = ROOT / "mac"
RES = MAC / "Resources"
LOG_CALLS = {"appLog", "NSLog", "print", "debugPrint"}


def swift_files():
    return sorted(MAC.glob("*.swift"))


def read_table(lang, table="Localizable"):
    return l10n.parse_strings((RES / (lang + ".lproj") / (table + ".strings")).read_text(encoding="utf-8"))


def table_names():
    """Localizable plus every extra table, whether a Swift call names it or only a file exists (a Chinese text with two
    English meanings needs its own; a table nobody calls must fail as unused, not drop out of the checks)."""
    on_disk = {f.stem for f in (RES / "en.lproj").glob("*.strings")} - {"InfoPlist"}
    return sorted({"Localizable"} | on_disk | {t for (t, _) in used_keys()})


def used_keys():
    keys = {}
    for path in swift_files():
        for lit in l10n.scan(path.read_text(encoding="utf-8")):
            if lit.localized:
                keys.setdefault((lit.table, lit.key), []).append("%s:%d" % (path.name, lit.line))
    return keys


class ScannerTests(unittest.TestCase):
    def test_comments_and_urls_are_told_apart(self):
        lits = l10n.scan('let u = "https://x"  // 說明 "不是字串"\n/* 「註解」 "x" */ let a = "b"\n')
        self.assertEqual([l.text for l in lits], ["https://x", "b"])

    def test_nested_literal_in_interpolation_is_its_own_literal(self):
        lits = l10n.scan('let s = "A \\(m == 1 ? "一" : "二") 秒"\n')
        self.assertEqual(sorted(l.text for l in lits), ["A  秒", "一", "二"])
        outer = [l for l in lits if l.has_interp][0]
        self.assertEqual(outer.text, "A  秒")

    def test_only_the_first_constant_argument_of_nslocalizedstring_counts(self):
        lits = l10n.scan('a(NSLocalizedString("鍵", comment: ""), "別的", appLog("日誌"))')
        flags = {l.text: (l.localized, l.calls) for l in lits}
        self.assertTrue(flags["鍵"][0])
        self.assertFalse(flags["別的"][0])
        self.assertIn("appLog", flags["日誌"][1])


class FormatArgumentTests(unittest.TestCase):
    def test_arg_count_uses_the_highest_position(self):
        self.assertEqual(l10n.arg_count("%@ and %@ 100%%"), 2)
        self.assertEqual(l10n.arg_count("%2$@ %1$@ %1$@"), 2)
        self.assertEqual(l10n.arg_count("none"), 0)

    def test_format_calls_find_keys_and_count_arguments(self):
        src = 'let t = String(format: a ? NSLocalizedString("甲%@", comment: "") : NSLocalizedString("乙%@", comment: ""), f(x, y), (z))\n'
        self.assertEqual(l10n.format_calls(src), [(1, ["甲%@", "乙%@"], 2)])

    def test_every_string_format_call_passes_as_many_arguments_as_its_key_has_specifiers(self):
        bad, seen = [], 0
        for path in swift_files():
            for line, keys, nargs in l10n.format_calls(path.read_text(encoding="utf-8")):
                for key in keys:
                    seen += 1
                    if l10n.arg_count(key) != nargs:
                        bad.append("%s:%d  %r takes %d, passed %d" % (path.name, line, key, l10n.arg_count(key), nargs))
        self.assertGreater(seen, 30)
        self.assertEqual(bad, [])

    def test_the_english_text_takes_the_same_number_of_arguments(self):
        bad = [k for t in table_names() for k, v in read_table("en", t) if l10n.arg_count(k) != l10n.arg_count(v)]
        self.assertEqual(bad, [])


class TableNameTests(unittest.TestCase):
    def test_a_named_table_is_read_from_the_call(self):
        lits = l10n.scan('a(NSLocalizedString("關閉", tableName: "State", comment: ""), NSLocalizedString("關閉", comment: ""))')
        self.assertEqual([(l.key, l.table) for l in lits if l.localized], [("關閉", "State"), ("關閉", "Localizable")])


class EveryChineseLiteralIsLocalizedTests(unittest.TestCase):
    def test_no_bare_chinese_string_literal_in_the_mac_sources(self):
        bare = []
        for path in swift_files():
            for lit in l10n.scan(path.read_text(encoding="utf-8")):
                if not l10n.CJK.search(lit.text) or lit.localized or LOG_CALLS & set(lit.calls):
                    continue
                bare.append("%s:%d  %s" % (path.name, lit.line, lit.text[:40]))
        self.assertEqual(bare, [], "Chinese literals outside NSLocalizedString:\n" + "\n".join(bare))

    def test_a_localization_key_is_a_constant_string(self):
        bad = []
        for path in swift_files():
            for lit in l10n.scan(path.read_text(encoding="utf-8")):
                if lit.localized and lit.has_interp:
                    bad.append("%s:%d" % (path.name, lit.line))
        self.assertEqual(bad, [], "NSLocalizedString key with \\(...) interpolation (use %@ and String(format:)):")


class EnglishTableTests(unittest.TestCase):
    def test_en_tables_parse_without_duplicate_keys(self):
        for table in table_names():
            keys = [k for k, _ in read_table("en", table)]
            self.assertTrue(keys, table)
            self.assertEqual(sorted(k for k in set(keys) if keys.count(k) > 1), [], table)

    def test_every_key_used_in_swift_has_an_english_entry(self):
        tables = {t: dict(read_table("en", t)) for t in table_names()}
        missing = ["%s/%s  (%s)" % (t, k, ", ".join(w)) for (t, k), w in sorted(used_keys().items())
                   if k not in tables[t]]
        self.assertEqual(missing, [], "keys without English:\n" + "\n".join(missing))

    def test_no_english_entry_is_unused(self):
        used = used_keys()
        unused = ["%s/%s" % (t, k) for t in table_names() for k, _ in read_table("en", t) if (t, k) not in used]
        self.assertEqual(unused, [])

    def test_english_values_have_no_chinese_and_are_not_empty(self):
        bad = [k for t in table_names() for k, v in read_table("en", t) if l10n.CJK.search(v) or not v.strip()]
        self.assertEqual(bad, [])

    def test_format_specifiers_match_between_key_and_english(self):
        bad = ["%s -> %s" % (k, v) for t in table_names() for k, v in read_table("en", t)
               if l10n.specifiers(k) != l10n.specifiers(v)]
        self.assertEqual(bad, [])

    def test_chinese_tables_map_every_key_to_itself(self):
        for table in table_names():
            keys = [k for k, _ in read_table("en", table)]
            for lang in ("zh-Hant", "zh-Hans"):
                pairs = read_table(lang, table)
                self.assertEqual(sorted(k for k, _ in pairs), sorted(keys), (lang, table))
                self.assertEqual([k for k, v in pairs if k != v], [], (lang, table))


class StateTableTests(unittest.TestCase):
    def test_every_key_in_the_state_table_is_used_through_the_state_table(self):
        used = used_keys()
        unused = [k for k, _ in read_table("en", "State") if ("State", k) not in used]
        self.assertEqual(unused, [], "State.strings keys no Swift call reads with tableName: \"State\"")


class DisplayNameTests(unittest.TestCase):
    """English systems show the public name; Chinese systems keep today's name."""

    def test_display_name_per_language(self):
        info = plistlib.loads((ROOT / "mac" / "Info.plist").read_bytes())
        expected = {"en": "NoHandsIME", "zh-Hant": info["CFBundleDisplayName"], "zh-Hans": info["CFBundleDisplayName"]}
        for lang, name in expected.items():
            text = (RES / (lang + ".lproj") / "InfoPlist.strings").read_text(encoding="utf-8")
            self.assertEqual(dict(l10n.parse_strings(text)).get("CFBundleDisplayName"), name, lang)


class InfoPlistTests(unittest.TestCase):
    def setUp(self):
        self.info = plistlib.loads((MAC / "Info.plist").read_bytes())

    def test_development_region_is_english(self):
        self.assertEqual(self.info["CFBundleDevelopmentRegion"], "en")

    def test_supported_localizations_are_declared(self):
        self.assertEqual(sorted(self.info["CFBundleLocalizations"]), ["en", "zh-Hans", "zh-Hant"])

    def test_microphone_prompt_is_translated(self):
        for lang, check in (("en", lambda v: not l10n.CJK.search(v)), ("zh-Hant", l10n.CJK.search),
                            ("zh-Hans", l10n.CJK.search)):
            text = (RES / (lang + ".lproj") / "InfoPlist.strings").read_text(encoding="utf-8")
            value = dict(l10n.parse_strings(text))["NSMicrophoneUsageDescription"]
            self.assertTrue(check(value), lang)
        zh = dict(l10n.parse_strings((RES / "zh-Hant.lproj" / "InfoPlist.strings").read_text(encoding="utf-8")))
        self.assertEqual(zh["NSMicrophoneUsageDescription"], self.info["NSMicrophoneUsageDescription"])

    def test_build_script_copies_the_resources_into_the_app(self):
        """Runs the real copy step of build.sh against a scratch app and compares every file."""
        build = (ROOT / "build.sh").read_text(encoding="utf-8")
        start = build.index('mkdir -p "$APP_PATH/Contents/Resources"')
        end = build.index("\ndone\n", start) + len("\ndone\n")
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["zsh", "-c", "set -eu\ncd \"$1\"\nAPP_PATH=\"$2\"\n%s" % build[start:end], "zsh", str(ROOT), str(pathlib.Path(tmp) / "App")],
                           check=True, capture_output=True)
            copied = pathlib.Path(tmp) / "App" / "Contents" / "Resources"
            wanted = sorted(p.relative_to(RES) for p in RES.rglob("*.strings"))
            self.assertTrue(wanted)
            for rel in wanted:
                self.assertEqual((copied / rel).read_bytes(), (RES / rel).read_bytes(), str(rel))


PROBE = '''import Foundation
print(NSLocalizedString("說話語言", comment: ""))
print(NSLocalizedString("關閉", comment: ""))
print(NSLocalizedString("關閉", tableName: "State", comment: ""))
print(String(format: NSLocalizedString("說話語言：%@", comment: ""), "X"))
'''


@unittest.skipUnless(shutil.which("xcrun"), "needs the Swift toolchain (macOS)")
class SystemLanguageChoiceTests(unittest.TestCase):
    """Runs a probe inside a bundle built like the real app (real Info.plist, real .lproj folders) under different
    system language lists."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        app = pathlib.Path(cls.tmp.name) / "Probe.app" / "Contents"
        (app / "MacOS").mkdir(parents=True)
        shutil.copytree(RES, app / "Resources")
        info = plistlib.loads((MAC / "Info.plist").read_bytes())
        info["CFBundleExecutable"] = "probe"
        (app / "Info.plist").write_bytes(plistlib.dumps(info))
        src = pathlib.Path(cls.tmp.name) / "probe.swift"
        src.write_text(PROBE, encoding="utf-8")
        subprocess.run(["xcrun", "swiftc", str(src), "-o", str(app / "MacOS" / "probe")], check=True,
                       capture_output=True)
        cls.binary = app / "MacOS" / "probe"

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def shown_under(self, *languages):
        out = subprocess.run([str(self.binary), "-AppleLanguages", "(%s)" % ",".join(languages)], check=True,
                             capture_output=True, text=True).stdout
        return out.strip().split("\n")

    def test_chinese_systems_keep_the_traditional_chinese_text(self):
        for languages in (("zh-Hant-TW",), ("zh-Hant",), ("zh-Hant-HK",), ("zh-Hans-CN",), ("zh-Hans",),
                          ("ja-JP", "zh-Hant-TW")):
            self.assertEqual(self.shown_under(*languages), ["說話語言", "關閉", "關閉", "說話語言：X"], languages)

    def test_every_other_system_language_gets_english(self):
        en, state = dict(read_table("en")), dict(read_table("en", "State"))
        expected = [en["說話語言"], en["關閉"], state["關閉"], en["說話語言：%@"].replace("%@", "X")]
        for languages in (("en-US",), ("en-GB",), ("ja-JP",), ("fr-FR",), ("ko-KR", "en-US"), ("de-DE",)):
            self.assertEqual(self.shown_under(*languages), expected, languages)


class UiLanguageHeaderTests(unittest.TestCase):
    """S12 U2: every request the app sends to its backend says which UI language is showing (X-UI-Language), so the
    backend words its labels and messages the same way. The language is the localization actually in use."""

    def code(self):
        return {p.name: re.sub(r"(?<![:\"])//.*", "", p.read_text(encoding="utf-8")) for p in swift_files()}

    def test_the_request_helper_sets_the_header_from_the_localization_in_use(self):
        main = self.code()["main.swift"]
        helper = re.search(r"func backendRequest\(_ url: URL\) -> URLRequest \{(.*?)\n\}", main, re.S)
        self.assertIsNotNone(helper, "main.swift needs a func backendRequest(_ url: URL) -> URLRequest")
        body = helper.group(1)
        self.assertIn("URLRequest(url: url)", body)
        self.assertRegex(body, r'setValue\(\s*Bundle\.main\.preferredLocalizations\.first \?\? "zh-Hant",\s*'
                               r'forHTTPHeaderField: "X-UI-Language"\)')

    def test_no_request_to_the_backend_is_built_around_the_helper(self):
        for name, code in self.code().items():
            raw = [m.start() for m in re.finditer(r"URLRequest\(url:", code)]
            allowed = 1 if name == "main.swift" else 0  # the helper itself
            self.assertEqual(len(raw), allowed, "%s builds a URLRequest without backendRequest(" % name)

    def test_every_request_site_uses_the_helper(self):
        main = self.code()["main.swift"]
        self.assertGreaterEqual(len(re.findall(r"backendRequest\(", main)), 7)


if __name__ == "__main__":
    unittest.main()
