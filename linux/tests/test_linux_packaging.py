"""S12 U3: a Linux module the apps import (linux_text.py) is copied by install-ui.sh and syntax-checked by
reload.sh, or the installed copy dies with ImportError (the root-module version of this is in tests/)."""
import ast
import re
import unittest
from pathlib import Path

LINUX = Path(__file__).resolve().parents[1]
LINUX_MODULES = {p.stem for p in LINUX.glob("*.py")}


def imported_linux_modules(path):
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                 else [node.module] if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module else [])
        found |= {n.split(".")[0] for n in names} & LINUX_MODULES
    return found


def logical_commands(script):
    """Shell commands of a script: comments dropped, backslash continuations joined."""
    lines = []
    for raw in script.splitlines():
        line = re.sub(r"(^|\s)#.*$", "", raw).rstrip()
        if line.strip():
            lines.append(line)
    return re.sub(r"\\\n\s*", " ", "\n".join(lines)).splitlines()


def py_names(command):
    return set(re.findall(r"([A-Za-z_]+)\.py", command))


def copied_names(script):
    """Python modules named by the `cp ... "$target_dir/"` commands of an install script."""
    return {n for c in logical_commands(script) if c.lstrip().startswith("cp ") and c.rstrip().endswith('"$target_dir/"')
            for n in py_names(c)}


def checked_names(script):
    """Python modules named by the py_compile command of a reload script."""
    return {n for c in logical_commands(script) if "py_compile" in c for n in py_names(c)}


class CommandLineParsingTests(unittest.TestCase):
    def test_a_name_in_a_comment_or_an_echo_does_not_count_as_copied(self):
        script = 'echo "linux_text.py is next"\n# cp linux_text.py "$target_dir/"\ncp a.py b.py "$target_dir/"  # not linux_text.py\n'
        self.assertEqual(copied_names(script), {"a", "b"})

    def test_a_backup_loop_does_not_count_as_copied(self):
        self.assertEqual(copied_names('for name in linux_text.py a.py; do\n  cp -p x y\ndone\n'), set())

    def test_a_continued_cp_command_counts_every_line(self):
        self.assertEqual(copied_names('cp a.py \\\n   b.py "$target_dir/"\n'), {"a", "b"})

    def test_a_name_in_a_comment_does_not_count_as_syntax_checked(self):
        script = '# py_compile linux_text.py\n"$py" -m py_compile \\\n  "$repo/a.py" \\\n  "$repo/b.py" \\\n  || exit 1  # linux_text.py\n'
        self.assertEqual(checked_names(script), {"a", "b"})


class LinuxPackagingTests(unittest.TestCase):
    def needed(self):
        return {m for name in ("voicetyper.py", "voicetyper-tray.py") for m in imported_linux_modules(LINUX / name)}

    def test_the_apps_import_linux_text(self):
        self.assertIn("linux_text", self.needed())

    def test_the_install_script_copies_every_linux_module_the_apps_import(self):
        self.assertEqual(sorted(self.needed() - copied_names((LINUX / "install-ui.sh").read_text(encoding="utf-8"))), [])

    def test_the_reload_script_syntax_checks_every_linux_module_the_apps_import(self):
        self.assertEqual(sorted(self.needed() - checked_names((LINUX / "reload.sh").read_text(encoding="utf-8"))), [])


if __name__ == "__main__":
    unittest.main()
