"""S12 U3: the Linux UI language follows the system language, read from the environment like gettext."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import linux_text  # noqa: E402


class DetectLangTests(unittest.TestCase):
    def test_a_chinese_locale_means_chinese_and_anything_else_english(self):
        for value in ("zh_TW.UTF-8", "zh_CN.UTF-8", "zh_HK", "zh"):
            self.assertEqual(linux_text.detect_lang({"LANG": value}, files=()), "zh", value)
        for value in ("en_US.UTF-8", "ja_JP.UTF-8", "de_DE", "fr_CA.UTF-8"):
            self.assertEqual(linux_text.detect_lang({"LANG": value}, files=()), "en", value)

    def test_lc_all_beats_lc_messages_beats_lang_and_empty_values_are_skipped(self):
        env = {"LC_ALL": "", "LC_MESSAGES": "zh_TW.UTF-8", "LANG": "en_US.UTF-8"}
        self.assertEqual(linux_text.detect_lang(env, files=()), "zh")
        env["LC_ALL"] = "en_US.UTF-8"
        self.assertEqual(linux_text.detect_lang(env, files=()), "en")

    def test_language_lists_its_first_entry_first(self):
        env = {"LANG": "en_US.UTF-8", "LANGUAGE": "zh_TW:en"}
        self.assertEqual(linux_text.detect_lang(env, files=()), "zh")
        env = {"LANG": "zh_TW.UTF-8", "LANGUAGE": "en:zh_TW"}
        self.assertEqual(linux_text.detect_lang(env, files=()), "en")

    def test_c_and_posix_mean_no_preference_which_is_english(self):
        for value in ("C", "POSIX", "C.UTF-8"):
            self.assertEqual(linux_text.detect_lang({"LANG": value}, files=()), "en", value)
        self.assertEqual(linux_text.detect_lang({"LANG": "C", "LANGUAGE": "zh_TW"}, files=()), "en")

    def test_nothing_set_anywhere_is_english(self):
        self.assertEqual(linux_text.detect_lang({}, files=()), "en")

    def test_a_service_without_lang_reads_locale_conf_files_in_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            user, system = Path(tmp, "user.conf"), Path(tmp, "system.conf")
            system.write_text('# comment\nLANG="zh_TW.UTF-8"\n', encoding="utf-8")
            self.assertEqual(linux_text.detect_lang({}, files=(user, system)), "zh")
            user.write_text("LANG=en_US.UTF-8\n", encoding="utf-8")
            self.assertEqual(linux_text.detect_lang({}, files=(user, system)), "en")
            self.assertEqual(linux_text.detect_lang({"LANG": "zh_TW.UTF-8"}, files=(user, system)), "zh")

    def test_the_default_files_cover_user_systemd_and_debian_style_locale_settings(self):
        names = [str(path) for path in linux_text.LOCALE_FILES]
        self.assertEqual([n for n in names if not n.endswith(".config/locale.conf")], ["/etc/locale.conf", "/etc/default/locale"])
        self.assertTrue(names[0].endswith("/.config/locale.conf"))

    def test_an_unreadable_locale_file_is_ignored(self):
        self.assertEqual(linux_text.detect_lang({}, files=(Path("/nonexistent/locale.conf"),)), "en")


if __name__ == "__main__":
    unittest.main()


class TrTests(unittest.TestCase):
    def setUp(self):
        self._saved = dict(linux_text.EN)
        linux_text.EN["只有 Linux 看得到"] = "Linux only"
        linux_text.EN["共用也在這裡"] = "Linux wins"

    def tearDown(self):
        linux_text.EN.clear()
        linux_text.EN.update(self._saved)

    def test_chinese_stays_as_written(self):
        self.assertEqual(linux_text.tr("只有 Linux 看得到", "zh"), "只有 Linux 看得到")
        self.assertEqual(linux_text.tr("尚未輸入", "zh"), "尚未輸入")

    def test_english_comes_from_the_linux_table_first(self):
        self.assertEqual(linux_text.tr("只有 Linux 看得到", "en"), "Linux only")

    def test_a_shared_backend_text_falls_back_to_the_root_table(self):
        self.assertEqual(linux_text.tr("尚未輸入", "en"), "Nothing entered yet")
        self.assertEqual(linux_text.tr("已輸入 12 字元 ✓", "en"), "12 characters entered ✓")

    def test_an_unknown_text_stays_as_written(self):
        self.assertEqual(linux_text.tr("沒人翻過", "en"), "沒人翻過")

    def test_forced_language_wins_over_the_environment_and_is_restored(self):
        with linux_text.forced("en"):
            self.assertEqual(linux_text.lang(), "en")
            self.assertEqual(linux_text.t("只有 Linux 看得到"), "Linux only")
            with linux_text.forced("zh"):
                self.assertEqual(linux_text.t("只有 Linux 看得到"), "只有 Linux 看得到")
            self.assertEqual(linux_text.lang(), "en")
