"""Double-clickable / autostart entry point (runs with pythonw, no console).

Launch with the *base* interpreter's pythonw.exe (see start.bat): uv's venv
launcher re-executes the console python.exe, which makes Windows open a
terminal window. Here we add the venv's packages ourselves instead.
"""
import os
import site
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
VENV_SITE = os.path.join(HERE, ".venv", "Lib", "site-packages")
if sys.prefix == sys.base_prefix and os.path.isdir(VENV_SITE):
    site.addsitedir(VENV_SITE)
sys.path.insert(0, HERE)

try:
    from whispertyper_win.app import main  # noqa: E402
    main()
except SystemExit:
    raise
except BaseException:
    # Crashes before logging is set up would otherwise vanish (pythonw has no console).
    import time
    import traceback
    folder = os.path.join(os.environ.get("APPDATA", HERE), "WhisperTyper")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "crash.log"), "a", encoding="utf-8") as handle:
        handle.write("%s\n%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), traceback.format_exc()))
    raise
