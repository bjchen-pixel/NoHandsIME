"""WhisperTyper for Windows.

Shared transcript rules live in the repo-root ``text_processing.py``; this package
adds the repo root to ``sys.path`` so they can be imported without copying.
"""
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)
