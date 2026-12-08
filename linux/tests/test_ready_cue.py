import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("voicetyper", Path(__file__).resolve().parents[1] / "voicetyper.py")
vt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vt)


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def sizes(*values):
    """getsize that returns the given sizes in turn (None = file not there yet)."""
    seq = list(values)

    def getsize(_path):
        value = seq.pop(0) if len(seq) > 1 else seq[0]
        if value is None:
            raise FileNotFoundError
        return value
    return getsize


class WaitForAudioTests(unittest.TestCase):
    def wait(self, getsize, still=lambda: True, timeout=1.0):
        clock = FakeClock()
        return vt.wait_for_audio("x.wav", still, timeout=timeout, poll=0.01,
                                 getsize=getsize, sleep=clock.sleep, clock=clock)

    def test_ready_when_file_grows_past_header(self):
        self.assertTrue(self.wait(sizes(None, None, 44, 44, 684)))

    def test_header_alone_is_not_ready(self):
        self.assertFalse(self.wait(sizes(None, 44)))

    def test_missing_file_times_out(self):
        self.assertFalse(self.wait(sizes(None)))

    def test_stops_waiting_when_recording_ends(self):
        calls = []

        def still():
            calls.append(1)
            return len(calls) < 3
        self.assertFalse(self.wait(sizes(44), still=still, timeout=10))
        self.assertEqual(len(calls), 3)


if __name__ == "__main__":
    unittest.main()
