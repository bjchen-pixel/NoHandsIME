"""Import this first in a test module that pins today's Chinese wording: the Linux UI language follows the
environment (S12 U3), so the tests fix it to a Chinese locale whatever machine they run on. Tests of the
English UI force it with linux_text.forced("en") instead."""
import os

os.environ["LC_ALL"] = "zh_TW.UTF-8"
os.environ.pop("LANGUAGE", None)  # LANGUAGE would outrank LC_ALL
