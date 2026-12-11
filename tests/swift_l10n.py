"""Reads the Mac app's Swift sources for the localization checks (S12 U1).

`scan` finds every string literal (comments skipped, interpolations followed) and says whether it is the constant
first argument of `NSLocalizedString(`. `parse_strings` reads a Localizable.strings file."""
import re
from dataclasses import dataclass, field

CJK = re.compile("[　-〿㐀-鿿＀-￯]")
SPEC = re.compile(r"%(?:(\d+)\$)?[-+ 0#]*\d*(?:\.\d+)?(?:l|ll|h)?([@dDiufsScC])")
ESCAPES = {"n": "\n", "t": "\t", '"': '"', "\\": "\\", "'": "'", "r": "\r", "0": "\0"}


@dataclass
class Literal:
    line: int
    text: str            # source text between the quotes, interpolations removed
    has_interp: bool
    calls: tuple         # names of the enclosing calls, outermost first
    localized: bool      # first argument of NSLocalizedString(
    key: str = ""        # unescaped text, for localized literals
    start: int = 0       # offset of the opening quote
    end: int = 0         # offset just after the closing quote
    table: str = "Localizable"   # .strings table: `tableName: "X"` after the key, else Localizable


def unescape(raw):
    return re.sub(r"\\(.)", lambda m: ESCAPES.get(m.group(1), m.group(1)), raw, flags=re.S)


def scan(src):
    lits = []

    def line_of(i):
        return src.count("\n", 0, i) + 1

    def string(i, stack):
        triple = src.startswith('"""', i)
        start = i
        i += 3 if triple else 1
        body_from, parts, has_interp = i, [], False
        while True:
            if src.startswith("\\(", i):
                parts.append(src[body_from:i])
                has_interp = True
                i = code(i + 2, stack + [("<interp>", i + 1)], True)
                body_from = i
            elif src[i] == "\\":
                i += 2
            elif (triple and src.startswith('"""', i)) or (not triple and src[i] == '"'):
                parts.append(src[body_from:i])
                break
            else:
                i += 1
        name, opened = stack[-1] if stack else ("", -1)
        first = bool(stack) and src[opened + 1:start].strip() == ""
        text = "".join(parts)
        end = i + (3 if triple else 1)
        named = re.match(r'\s*,\s*tableName:\s*"([A-Za-z]+)"', src[end:end + 60])
        lits.append(Literal(line_of(start), text, has_interp, tuple(n for n, _ in stack),
                            name == "NSLocalizedString" and first, unescape(text), start, end,
                            named.group(1) if named else "Localizable"))
        return end

    def code(i, stack, in_interp):
        base = len(stack)
        while i < len(src):
            c = src[i]
            if src.startswith("//", i):
                i = src.find("\n", i)
                i = len(src) if i < 0 else i
            elif src.startswith("/*", i):
                end = src.find("*/", i + 2)
                i = len(src) if end < 0 else end + 2
            elif c == '"':
                i = string(i, stack)
            elif c == "(":
                name = re.search(r"[A-Za-z_][A-Za-z0-9_.]*$", src[max(0, i - 40):i])
                stack = stack + [(name.group(0).split(".")[-1] if name else "", i)]
                i += 1
            elif c == ")":
                if in_interp and len(stack) == base:
                    return i + 1
                stack = stack[:-1]
                i += 1
            else:
                i += 1
        return i

    code(0, [], False)
    lits.sort(key=lambda l: l.line)
    return lits


def parse_strings(text):
    """Returns the (key, value) pairs of a .strings file, in order."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"^\s*//.*$", "", text, flags=re.M)
    pair = re.compile(r'\s*"((?:[^"\\]|\\.)*)"\s*=\s*"((?:[^"\\]|\\.)*)"\s*;', re.S)
    pairs, pos = [], 0
    while text[pos:].strip():
        m = pair.match(text, pos)
        if not m:
            raise ValueError("cannot parse .strings near: %r" % text[pos:pos + 40])
        pairs.append((unescape(m.group(1)), unescape(m.group(2))))
        pos = m.end()
    return pairs


def specifiers(text):
    """The conversion types in argument order (explicit %2$@ positions honoured, %% ignored)."""
    found = []
    for n, m in enumerate(SPEC.finditer(text.replace("%%", ""))):
        found.append((int(m.group(1)) if m.group(1) else n + 1, m.group(2)))
    return [t for _, t in sorted(found)]


def arg_count(text):
    """How many arguments a format string consumes: the highest argument position (%1$@ twice is one argument)."""
    found = [int(m.group(1)) if m.group(1) else n + 1
             for n, m in enumerate(SPEC.finditer(text.replace("%%", "")))]
    return max(found, default=0)


def format_calls(src):
    """Every `String(format: ..., args)` call: (line, [localization keys in the format expression], argument count).
    Calls that pass `arguments:` (a ready-made array) are skipped."""
    masked = list(src)
    for lit in scan(src):
        for i in range(lit.start + 1, lit.end - 1):
            if masked[i] != "\n":
                masked[i] = "x"
    masked = "".join(masked)
    calls = []
    for m in re.finditer(r"String\(format:", masked):
        depth, i, cuts = 1, m.end(), []
        while depth:
            c = masked[i]
            if c in "([{":
                depth += 1
            elif c in ")]}":
                depth -= 1
            elif c == "," and depth == 1:
                cuts.append(i)
            i += 1
        call = src[m.start():i]
        if "arguments:" in masked[m.start():i]:
            continue
        first_end = cuts[0] if cuts else i - 1
        keys = [l for l in scan(src[m.end():first_end]) if l.localized]
        calls.append((src.count("\n", 0, m.start()) + 1, [l.key for l in keys], len(cuts)))
    return calls
