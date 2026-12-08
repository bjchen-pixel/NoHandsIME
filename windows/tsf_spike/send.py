"""TSF spike client: send text to the WhisperTyper text service in the foreground app.

usage: python send.py [--delay 3] [--repeat 1] [--switch] [text]

--delay   seconds to wait so you can click into the target input box
--switch  temporarily activate the WhisperTyper keyboard profile (tipctl), send,
          then switch back to the profile that was active before
Prints the foreground process, every candidate pipe and each reply.
"""
import argparse
import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes

HERE = os.path.dirname(os.path.abspath(__file__))
TIPCTL = os.path.join(HERE, "build", "tipctl.exe")
KBD_CLSID = "{6D788591-B4CF-4192-9E77-723AA6CC402B}"
KBD_PROFILE = "{0261679D-E0AD-477F-8690-D67D83361A04}"
PIPE_DIR = "\\\\.\\pipe\\"

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


def foreground():
    hwnd = user32.GetForegroundWindow()
    pid = wintypes.DWORD()
    tid = user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    title = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, title, 256)
    exe = ""
    h = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if h:
        buf = ctypes.create_unicode_buffer(520)
        size = wintypes.DWORD(520)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            exe = os.path.basename(buf.value)
        kernel32.CloseHandle(h)
    return pid.value, tid, exe, title.value


def candidates(pid, tid):
    names = [n for n in os.listdir(PIPE_DIR) if n.startswith("WhisperTyperTip-%d-" % pid)]
    return sorted(names, key=lambda n: n != "WhisperTyperTip-%d-%d" % (pid, tid))


def send(name, text):
    deadline = time.monotonic() + 1.0
    while True:
        try:
            with open(PIPE_DIR + name, "r+b", buffering=0) as pipe:
                pipe.write(text.encode("utf-16-le"))
                return pipe.read(4096).decode("ascii", "replace")
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.02)


def tipctl(*args):
    out = subprocess.run([TIPCTL, *args], capture_output=True, text=True)
    return out.returncode, out.stdout.strip() or out.stderr.strip()


def wait_for_pipe(pid, tid, timeout):
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < timeout:
        names = candidates(pid, tid)
        if names:
            return names, (time.perf_counter() - t0) * 1000
        time.sleep(0.005)
    return [], timeout * 1000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("text", nargs="?", default="WhisperTyper TSF 測試：你好，世界。")
    ap.add_argument("--delay", type=float, default=3)
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--switch", action="store_true")
    ap.add_argument("--settle", type=float, default=3, help="seconds after --wait-exe matches")
    ap.add_argument("--wait-exe", default="", help="wait (up to 120 s) until this exe is in the foreground")
    args = ap.parse_args()

    print("click into the target input box... (%.0fs)" % args.delay, flush=True)
    time.sleep(args.delay)
    if args.wait_exe:
        print("waiting for %s in the foreground..." % args.wait_exe, flush=True)
        t_end = time.monotonic() + 120
        while foreground()[2].lower() != args.wait_exe.lower():
            if time.monotonic() > t_end:
                print("gave up: %s never came to the foreground" % args.wait_exe)
                return 1
            time.sleep(0.2)
        time.sleep(args.settle)  # time to click into an input box
        if foreground()[2].lower() != args.wait_exe.lower():
            print("foreground left %s; not sending" % args.wait_exe)
            return 1
    pid, tid, exe, title = foreground()
    print("foreground: %s pid=%d tid=%d title=%r" % (exe, pid, tid, title[:60]))

    for i in range(args.repeat):
        text = args.text if args.repeat == 1 else "%s #%d " % (args.text, i + 1)
        before = None
        t0 = time.perf_counter()
        if args.switch:
            rc, before = tipctl("active")
            if rc:
                print("tipctl active failed:", before)
                return 1
            rc, out = tipctl("activate", KBD_CLSID, KBD_PROFILE)
            if rc:
                print("switch failed:", out)
                return 1
        names, wait_ms = wait_for_pipe(pid, tid, 1.5 if args.switch else 0.2)
        if not names:
            print("run %d: no WhisperTyper pipe in %s (text service not loaded there)" % (i + 1, exe))
        replies = []
        for name in names:
            reply = send(name, text)
            replies.append("%s -> %s" % (name, reply))
            if "note=inserted" in reply:
                break
        if args.switch:
            rc, out = tipctl("activate", *before.split())
            if rc:
                print("switch back failed:", out, "(was %s)" % before)
        total = (time.perf_counter() - t0) * 1000
        print("run %d: total %.0f ms (pipe ready after %.0f ms)" % (i + 1, total, wait_ms))
        for r in replies:
            print("   ", r)
        time.sleep(0.3)
    return 0


if __name__ == "__main__":
    sys.exit(main())
