"""Tell "the vendor refused our key" (HTTP 401/403) apart from "unreachable".

The cloud clients keep their return contract (None on any failure) and call note()
on 401/403. The caller that just ran the request calls take() to learn whether that
failure was a rejection. The flag is per thread, so concurrent utterances do not mix.
"""
import threading

from ui_text import tr

_state = threading.local()


def note():
    _state.rejected = True


def clear():
    _state.rejected = False


def take():
    """Return True if a rejection was noted since the last clear()/take(); then reset."""
    rejected = getattr(_state, "rejected", False)
    _state.rejected = False
    return rejected


_FALLBACKS = {"asr": tr("本機辨識"), "polish": tr("規則整理")}


class KeyRejectionNotices:
    """Notify once per run per vendor; reset(vendor) re-arms it (the user changed the key)."""

    def __init__(self):
        self._notified = set()
        self._lock = threading.Lock()

    def should_notify(self, vendor):
        with self._lock:
            if vendor in self._notified:
                return False
            self._notified.add(vendor)
            return True

    def reset(self, vendor):
        with self._lock:
            self._notified.discard(vendor)


def display_name(vendor):
    """The table label for a vendor id; the id itself when the table does not know it."""
    import providers  # lazy: providers -> cloud_asr -> this module
    entry = providers.provider(vendor)
    return entry["label"] if entry else vendor


def message(vendor, stage):
    """User-facing text; stage is "asr" or "polish"."""
    return tr("%s 金鑰失效，已改用%s。請到「服務與金鑰…」更換。") % (
        display_name(vendor), _FALLBACKS[stage])


def log_line(vendor, stage):
    """Ids only; never the key."""
    return "key rejected: %s (%s)" % (vendor, stage)
