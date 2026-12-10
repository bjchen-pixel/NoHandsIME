r"""Manual check of the TSF path: send text through tsf_client to the foreground app.

usage (from windows\):  .venv\Scripts\python.exe tsf\try_send.py [--wait-exe chrome.exe] [--settle 2] "text"

Waits (up to --timeout s, default 300) until --wait-exe is in the foreground, waits --settle seconds,
then delivers once and prints the outcome (action, reason, detail).
"""
import argparse
import ctypes
import os
import sys
import time
from ctypes import wintypes

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from whispertyper_win import tsf_client  # noqa: E402

user32 = ctypes.WinDLL("user32")
kernel32 = ctypes.WinDLL("kernel32")


def foreground_title():
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(user32.GetForegroundWindow(), buf, 512)
    return buf.value


def foreground_exe():
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(520)
        size = wintypes.DWORD(520)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(h)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("text")
    ap.add_argument("--wait-exe", default="")
    ap.add_argument("--settle", type=float, default=2)
    ap.add_argument("--timeout", type=float, default=300)
    ap.add_argument("--wait-title", default="", help="foreground window title must contain this too")
    args = ap.parse_args()
    if args.wait_exe:
        # Send only after the target has stayed in the foreground for --settle seconds.
        end = time.monotonic() + args.timeout
        since = None
        while True:
            now = time.monotonic()
            if foreground_exe() == args.wait_exe.lower() and args.wait_title in foreground_title():
                since = since or now
                if now - since >= args.settle:
                    break
            else:
                since = None
            if now > end:
                print("gave up: %s never stayed in the foreground" % args.wait_exe)
                return 1
            time.sleep(0.1)
    t0 = time.perf_counter()
    out = tsf_client.deliver(args.text)
    print("fg=%s action=%s reason=%s detail=%s total=%.0fms"
          % (foreground_exe(), out.action, out.reason, out.detail, (time.perf_counter() - t0) * 1000))
    return 0


if __name__ == "__main__":
    sys.exit(main())
