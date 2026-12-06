"""Recording state machine and reload command policy (pure logic; time is passed in)."""
import ntpath
import os

MIN_RECORD_SECONDS = 0.4
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200


class Session:
    def __init__(self):
        self.state = "idle"
        self._start = 0.0

    def can_reload(self):
        return self.state == "idle"

    def toggle(self, now):
        if self.state == "busy":
            return "busy_notice"
        if self.state == "recording":
            if now - self._start < MIN_RECORD_SECONDS:
                self.state = "idle"
                return "too_short"
            self.state = "busy"
            return "transcribe"
        self.state = "recording"
        self._start = now
        return "start"

    def cancel(self):
        if self.state != "recording":
            return None
        self.state = "idle"
        return "cancelled"

    def finish(self):
        """Call after transcription ends, on success or failure."""
        if self.state == "busy":
            self.state = "idle"


def parse_wait_pid(argv, current_pid=None):
    """Extract a positive --wait-pid from argv, ignoring invalid values or self."""
    args = list(argv or [])[1:]
    raw = None
    for idx, token in enumerate(args):
        if token == "--wait-pid" and idx + 1 < len(args):
            raw = args[idx + 1]
            break
        if token.startswith("--wait-pid="):
            raw = token.split("=", 1)[1]
            break
    if raw is None:
        return None
    try:
        pid = int(raw)
    except ValueError:
        return None
    if pid <= 0 or (current_pid is not None and pid == current_pid):
        return None
    return pid


def build_reload_command(base_prefix, entry_script, current_pid,
                         fallback_executable="", pythonw_exists=None):
    """Build (argv, creationflags) to relaunch WhisperTyper.pyw detached from the old process."""
    pythonw = ntpath.join(base_prefix, "pythonw.exe")
    exists = os.path.isfile(pythonw) if pythonw_exists is None else bool(pythonw_exists)
    executable = pythonw if exists else fallback_executable
    cmd = [executable, entry_script, "--wait-pid", str(int(current_pid))]
    return cmd, (DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP)
