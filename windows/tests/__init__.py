import whispertyper_win  # noqa: F401  (puts the repo root on sys.path for shared modules like providers)

# The tests are written for the Chinese UI; pin it so a developer's or CI's language setting cannot turn them red.
# English tests switch explicitly with text_en.set_language("en") and restore "zh" afterwards.
import os  # noqa: E402

os.environ.pop("WHISPERTYPER_UI_LANG", None)
from whispertyper_win import text_en as _text_en  # noqa: E402

_text_en.set_language("zh")
