"""Audit hook that notices a test opening a file under the real ~/.config/voicetyper (keys, config, vocabulary).
Tests must point every such path at a temp dir. Only the path is recorded, never any content."""
import os
import sys

REAL_DIR = os.path.realpath(os.path.expanduser("~/.config/voicetyper"))
opened = []
_active = [0]


def _hook(event, args):
    if event == "open" and _active[0] and isinstance(args[0], (str, bytes, os.PathLike)):
        path = os.fsdecode(args[0])
        if os.path.realpath(path).startswith(REAL_DIR + os.sep) or os.path.realpath(path) == REAL_DIR:
            opened.append(path)


sys.addaudithook(_hook)


def start():
    del opened[:]
    _active[0] += 1


def stop():
    _active[0] -= 1
    return list(opened)
