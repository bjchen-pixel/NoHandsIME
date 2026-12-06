"""Archive each dictation's WAV plus a JSON sidecar, keeping the newest N."""
import json
import os
import re
import shutil
import tempfile
from datetime import datetime

_PATTERN = re.compile(r"^WhisperTyper_(\d{6})\.(wav|json)$")


def _now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


class RecordingArchive:
    def __init__(self, directory, keep=200, enabled=True, log=None):
        self.directory = str(directory)
        self.keep = keep
        self.enabled = enabled
        self.log = log or (lambda msg: None)

    def save(self, wav_path, meta):
        """Archive one recording. Never raises; returns the WAV path or None."""
        if not self.enabled:
            return None
        created = []
        try:
            return self._save(wav_path, meta, created)
        except Exception as exc:
            for path in created:
                try:
                    os.remove(path)
                except OSError:
                    pass
            self.log("recording archive skipped: %s: %s" % (type(exc).__name__, exc))
            return None

    def _save(self, wav_path, meta, created):
        os.makedirs(self.directory, mode=0o700, exist_ok=True)
        nums = [int(m.group(1)) for n in os.listdir(self.directory)
                if (m := _PATTERN.match(n))]
        n = max(nums, default=0) + 1
        while True:
            dst = os.path.join(self.directory, "WhisperTyper_%06d.wav" % n)
            try:
                fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                created.append(dst)
                break
            except FileExistsError:
                n += 1
        with os.fdopen(fd, "wb") as out, open(wav_path, "rb") as src:
            shutil.copyfileobj(src, out)
        jpath = os.path.join(self.directory, "WhisperTyper_%06d.json" % n)
        record = dict(meta)
        record["saved_at"] = _now_iso()
        record["source"] = str(wav_path)
        payload = json.dumps(record, ensure_ascii=False)
        fd = os.open(jpath, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        created.append(jpath)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
        created.clear()  # the pair is complete; a prune error must not undo it
        try:
            self._prune()
        except OSError as exc:
            self.log("recording archive prune failed: %s" % exc)
        return dst

    def _prune(self):
        by_num = {}
        for name in os.listdir(self.directory):
            m = _PATTERN.match(name)
            if m:
                by_num.setdefault(int(m.group(1)), []).append(name)
        for num in sorted(by_num)[:-self.keep]:
            for name in by_num[num]:
                os.remove(os.path.join(self.directory, name))


_WAV_PATTERN = re.compile(r"^WhisperTyper_(\d{6})\.wav$")


def write_sidecar(wav_path, meta, log=None):
    """Write WhisperTyper_NNNNNN.json next to an archive-named WAV. Never raises."""
    m = _WAV_PATTERN.match(os.path.basename(str(wav_path)))
    if not m:
        return None
    log = log or (lambda msg: None)
    directory = os.path.dirname(str(wav_path))
    jpath = os.path.join(directory, "WhisperTyper_%s.json" % m.group(1))
    try:
        record = dict(meta)
        record["saved_at"] = _now_iso()
        record["source"] = str(wav_path)
        payload = json.dumps(record, ensure_ascii=False)
        fd, tmp = tempfile.mkstemp(prefix=".sidecar-", suffix=".tmp", dir=directory or ".")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(payload)
            os.chmod(tmp, 0o600)
            os.replace(tmp, jpath)
        except BaseException:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
        return jpath
    except Exception as exc:
        log("recording sidecar skipped: %s: %s" % (type(exc).__name__, exc))
        return None


def archive_settings(conf):
    """Return (enabled, keep) from a parsed key=value config dict."""
    enabled = str(conf.get("archive", "on")).strip().lower() in ("on", "1", "true", "yes")
    try:
        keep = int(str(conf.get("archive_keep", "200")).strip())
    except ValueError:
        keep = 200
    if keep < 1:
        keep = 200
    return enabled, keep
