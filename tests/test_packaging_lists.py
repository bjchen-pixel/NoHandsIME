"""Every shared root module that shipped code imports must be in each platform's packaging list, or the installed
copy dies with ImportError (this happened with languages.py once; ui_text.py is the next such module)."""
import ast
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
ROOT_MODULES = {p.stem for p in ROOT.glob("*.py")}


def imported_root_modules(path):
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
        names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                 else [node.module] if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module else [])
        found |= {n.split(".")[0] for n in names} & ROOT_MODULES
    return found


def needed_from(entry_files):
    """Root modules the given files import, directly or through each other."""
    needed, todo = set(), list(entry_files)
    while todo:
        for name in imported_root_modules(todo.pop()):
            if name not in needed:
                needed.add(name)
                todo.append(ROOT / (name + ".py"))
    return needed


def words(text):
    return set(re.findall(r"([A-Za-z_]+)\.py", text))


class PackagingListTests(unittest.TestCase):
    def test_the_linux_install_script_copies_every_module_the_linux_app_needs(self):
        needed = needed_from(sorted((ROOT / "linux").glob("*.py")))
        listed = words((ROOT / "linux/install-ui.sh").read_text(encoding="utf-8"))
        self.assertEqual(sorted(needed - listed), [])

    def test_the_linux_reload_script_syntax_checks_every_shared_module_it_installs(self):
        installed = needed_from(sorted((ROOT / "linux").glob("*.py")))
        listed = words((ROOT / "linux/reload.sh").read_text(encoding="utf-8"))
        self.assertEqual(sorted(installed - listed - {"whisper_server"}), [])

    def test_the_windows_installer_ships_every_module_the_windows_app_needs(self):
        entries = sorted((ROOT / "windows").rglob("*.py"))
        entries = [p for p in entries if "tests" not in p.parts and "installer" not in p.parts]
        needed = needed_from(entries)
        listed = words((ROOT / "windows/installer/WhisperTyper.iss").read_text(encoding="utf-8"))
        self.assertEqual(sorted(needed - listed), [])

    def test_ui_text_is_shared_with_every_platform(self):
        for path in ("linux/install-ui.sh", "linux/reload.sh", "windows/installer/WhisperTyper.iss"):
            self.assertIn("ui_text.py", (ROOT / path).read_text(encoding="utf-8"), path)


if __name__ == "__main__":
    unittest.main()
