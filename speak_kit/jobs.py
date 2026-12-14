"""One model, short priority batches, restart-safe local checkpoints."""

import json
import shutil
import sys
import wave
from collections import Counter
from contextlib import contextmanager
from hashlib import file_digest, sha256
from pathlib import Path
from threading import Condition

from .corpus import clean, key


def voice_id(adapter=None, reference=None, transcript=None, seed=400):
    # A changed voice or recipe must never reuse the previous voice's WAVs.
    h = sha256(Path(__file__).with_name("recipe.json").read_bytes())
    h.update(str(seed).encode())
    for p in (adapter, reference, transcript):
        if p is None:
            h.update(b"-")
        else:
            with p.open("rb") as f:
                h.update(file_digest(f, "sha256").digest())
    return h.hexdigest()[:24]


def seconds(path):
    if path.is_symlink():
        raise ValueError("Symlinked audio is not supported.")
    with wave.open(str(path), "rb") as f:
        frames = f.getnframes()
        rate = f.getframerate()
        if (
            (f.getsampwidth(), f.getnchannels()) != (2, 1)
            or rate < 8000
            or not 0 < frames <= rate * 120
        ):
            raise ValueError("Invalid audio format or length.")
        if len(f.readframes(frames)) != 2 * frames:
            raise ValueError("Incomplete WAV.")
        return round(frames / rate, 3)


def best_batch(rows, limit):
    """Take highest priority FIFO first. Nearby lengths waste less decoder padding."""
    pending = sorted(
        (job for job in rows if job["state"] == "queued"), key=lambda j: -j["priority"]
    )
    if not pending:
        return []
    width = len(pending[0]["text"].split())
    picked = []
    seen = set()
    for job in pending:
        text = job["text"]
        if text in seen or not width - 4 <= len(text.split()) <= width + 3:
            continue
        picked.append(job)
        seen.add(text)
        if len(picked) == limit:
            break
    return picked


@contextmanager
def exclusive(root):
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".lock").open("a+b") as f:
        f.seek(0)
        try:
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("This cache is already in use.") from exc
        yield


class Queue:
    def __init__(self, root, engine, batch=4):
        if not 1 <= batch <= 4:
            raise ValueError("Choose a batch size from 1 to 4.")
        root.mkdir(parents=True, exist_ok=True)
        self.root = root
        self.path = root / "jobs.json"
        self.engine = engine
        self.batch = batch
        self.cv = Condition()
        self.paused = False
        self.stopped = False
        self.jobs = {}
        if self.path.exists():
            for j in json.loads(self.path.read_text(encoding="utf-8")):
                name = key(j["key"])
                if j["state"] == "running":
                    j["state"] = "queued"
                if j["state"] == "done":
                    try:
                        j["audio_seconds"] = seconds(self.audio(name))
                    except (ValueError, EOFError, wave.Error, OSError):
                        j["state"] = "queued"
                self.jobs[name] = j

    def audio(self, name):
        return self.root / (key(name) + ".wav")

    def _flush(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(list(self.jobs.values()), ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)
        self.cv.notify_all()

    def enqueue(self, requests):
        rows = requests if isinstance(requests, list) else [requests]
        if not 1 <= len(rows) <= 128:
            raise ValueError("Send one to 128 items at a time.")
        with self.cv:
            update = {}
            folded = {k.lower(): k for k in self.jobs}
            for item in rows:
                if not isinstance(item, dict) or set(item) - {"key", "text", "priority"}:
                    raise ValueError("Only key, text and priority are supported.")
                name = key(item.get("key"))
                text = clean(item.get("text"), 470)
                priority = item.get("priority", 0)
                if type(priority) is not int or not 0 <= priority <= 100:
                    raise ValueError("Invalid priority.")
                if folded.setdefault(name.lower(), name) != name:
                    raise ValueError("Ambiguous filename.")
                old = update.get(name, self.jobs.get(name))
                if old and old["text"] != text:
                    raise ValueError("Key already belongs to another text. Choose a new key.")
                if not old or old["state"] == "error":
                    update[name] = dict(key=name, text=text, state="queued", priority=priority)
                elif old["state"] == "queued" and old["priority"] < priority:
                    update[name] = dict(old, priority=priority)
            if len(set(update) | self.jobs.keys()) > 10000:
                raise ValueError("Choose a new work directory.")
            self.jobs.update(update)
            if update:
                self._flush()
            return {"accepted": len(rows)}

    def status(self, keys=()):
        with self.cv:
            items = [self.jobs[key(k)] for k in keys if k in self.jobs]
            # The browser never receives the prompt log, local file paths or tracebacks.
            return {
                "paused": self.paused,
                "counts": dict(Counter(j["state"] for j in self.jobs.values())),
                "jobs": [
                    {k: j[k] for k in ("key", "state", "audio_seconds") if k in j} for j in items
                ],
            }

    def control(self, action):
        with self.cv:
            if action == "stop":
                self.stopped = True
            elif action in ("pause", "resume"):
                self.paused = action == "pause"
            else:
                raise ValueError("Unknown action.")
            self.cv.notify_all()
            return {"paused": self.paused}

    def step(self):
        with self.cv:
            if self.paused or self.stopped:
                return False
            ready = {j["text"]: j for j in self.jobs.values() if j["state"] == "done"}
            copied = False
            for j in self.jobs.values():
                match = ready.get(j["text"])
                if j["state"] == "queued" and match:
                    original = self.audio(match["key"])
                    if original.is_symlink() or not original.is_file():
                        match["state"] = "queued"
                        continue
                    path = self.audio(j["key"])
                    tmp = path.with_suffix(".copy")
                    shutil.copyfile(original, tmp)
                    tmp.replace(path)
                    j.update(state="done", audio_seconds=match["audio_seconds"])
                    copied = True
            batch = best_batch(self.jobs.values(), self.batch)
            for j in batch:
                j["state"] = "running"
            if copied or batch:
                self._flush()
            if not batch:
                return False
        tmp = [self.audio(j["key"]).with_suffix(".part.wav") for j in batch]
        try:
            self.engine.render([j["text"] for j in batch], tmp)
            durations = [seconds(p) for p in tmp]
            for j, p in zip(batch, tmp, strict=True):
                p.replace(self.audio(j["key"]))
        except Exception as exc:
            print("Synthesis failed:", type(exc).__name__, file=sys.stderr, flush=True)
            with self.cv:
                for j in batch:
                    j["state"] = "error"
                self._flush()
        else:
            with self.cv:
                for j, duration in zip(batch, durations, strict=True):
                    j.update(state="done", audio_seconds=duration)
                self._flush()
        finally:
            for p in tmp:
                p.unlink(missing_ok=True)
        return True

    def worker(self):
        while True:
            with self.cv:
                self.cv.wait_for(
                    lambda: (
                        self.stopped
                        or (
                            not self.paused
                            and any(j["state"] == "queued" for j in self.jobs.values())
                        )
                    )
                )
                if self.stopped:
                    return
            self.step()
