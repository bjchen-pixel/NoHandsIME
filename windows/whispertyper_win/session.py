"""Recording state machine (pure logic; time is passed in)."""

MIN_RECORD_SECONDS = 0.4


class Session:
    def __init__(self):
        self.state = "idle"
        self._start = 0.0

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
