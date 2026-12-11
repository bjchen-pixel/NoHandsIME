"""Vocabulary file: ASR prompt terms and fixed corrections (stdlib only)."""
import math
import re
from collections import namedtuple

Vocabulary = namedtuple(
    "Vocabulary", "words groups corrections problems keep_words", defaults=((),)
)

_SECTIONS = ("常用詞", "易混淆詞組", "固定改正", "保持原樣")


_NOTE = re.compile(r"^(.*?)\s*[（(]([^）)]*)[）)]$")


_COUNT = re.compile(r"\s*[（(]\s*\d+\s*次\s*[）)]\s*$")


def _split_note(part):
    part = part.strip()
    match = _NOTE.match(part)
    if match:
        return match.group(1).strip(), match.group(2).strip()
    return part, ""


def parse_vocabulary(text):
    words, groups, corrections, problems, keep_words = [], [], [], [], []
    raw_corrections = []
    section = None
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            for name in _SECTIONS:
                if name in line:
                    section = name
                    break
            continue
        if section is None:
            problems.append("line %d: outside any section: %s" % (number, line))
        elif section == "常用詞":
            if line not in words:
                words.append(line)
        elif section == "易混淆詞組":
            terms = [_split_note(p) for p in re.split(r"[/／]", line)]
            terms = [t for t in terms if t[0]]
            if len(terms) < 2:
                problems.append("line %d: group needs at least 2 terms: %s" % (number, line))
            else:
                groups.append(terms)
        elif section == "固定改正":
            if "=>" not in line:
                problems.append("line %d: expected 'wrong => right': %s" % (number, line))
                continue
            wrong, right = line.split("=>", 1)
            raw_corrections.append((number, wrong.strip(), _COUNT.sub("", right).strip()))
        elif section == "保持原樣":
            if len(line) < 2:
                problems.append("line %d: keep-word must be at least 2 characters: %s" % (number, line))
            elif line not in keep_words:
                keep_words.append(line)
    protected = set(words) | {term for group in groups for term, _ in group}
    for number, wrong, right in raw_corrections:
        if not wrong or not right:
            problems.append("line %d: correction has an empty side" % number)
        elif wrong == right:
            problems.append("line %d: correction maps %s to itself" % (number, wrong))
        elif wrong in protected:
            problems.append("line %d: %s is a listed word, never auto-replaced" % (number, wrong))
        else:
            corrections.append((wrong, right))
    return Vocabulary(words, groups, corrections, problems, keep_words)


def load_vocabulary(path, log=None):
    """Parse the vocabulary file; None when it is missing or unreadable (never raises)."""
    try:
        with open(path, encoding="utf-8-sig") as handle:
            text = handle.read()
    except (OSError, ValueError):
        return None
    vocab = parse_vocabulary(text)
    if log:
        for problem in vocab.problems:
            log(problem)
    return vocab


def estimate_tokens(text):
    """Conservative Whisper token estimate (never under-estimates the real tokenizer)."""
    total = 0
    for run in re.findall(r"[A-Za-z0-9]+|[^A-Za-z0-9]", text):
        if run.isascii() and run.isalnum():
            total += math.ceil(len(run) / 4)
        elif run.isascii():
            total += 1
        else:
            total += 2
    return total


def asr_prompt_terms(vocab, budget=224, prefix="常用詞：", suffix="。", sep="、"):
    """Pick ASR prompt terms from 常用詞 only.

    Confusable-group terms bias Whisper toward the wrong word, so a group term
    enters only if it is also a listed word. Order: listed words that are in a
    group, then other words with ASCII letters, then the rest.
    """
    group_terms = {term for group in vocab.groups for term, _ in group}
    in_group = [w for w in vocab.words if w in group_terms]
    ascii_words = [w for w in vocab.words if w not in group_terms and re.search(r"[A-Za-z]", w)]
    other_words = [w for w in vocab.words if w not in group_terms and not re.search(r"[A-Za-z]", w)]
    candidates = in_group + ascii_words + other_words
    chosen = []
    for term in candidates:
        if term in chosen:
            continue
        if estimate_tokens(prefix + sep.join(chosen + [term]) + suffix) <= budget:
            chosen.append(term)
    return chosen


def apply_corrections(text, corrections):
    """Apply fixed wrong => right replacements; returns (new_text, applied_pairs)."""
    applied = []
    for wrong, right in sorted(corrections, key=lambda pair: len(pair[0]), reverse=True):
        if re.search(r"[A-Za-z]", wrong):
            pattern = re.compile(r"(?<![A-Za-z0-9])" + re.escape(wrong) + r"(?![A-Za-z0-9])",
                                 re.IGNORECASE)
        else:
            pattern = re.compile(re.escape(wrong))
        text, count = pattern.subn(lambda _m, r=right: r, text)
        if count and (wrong, right) not in applied:
            applied.append((wrong, right))
    return text, applied
