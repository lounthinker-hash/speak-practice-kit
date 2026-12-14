import hashlib
import json
import unittest
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

from speak_kit.corpus import key, read_manifest
from speak_kit.jobs import Queue, best_batch, exclusive, voice_id
from speak_kit.lessons import lesson
from speak_kit.models import LOCK, verify
from speak_kit.review import word_error


def wav(path, level=650):
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        f.writeframes(level.to_bytes(2, "little") * 9600)


class Stub:
    def __init__(self):
        self.calls = []

    def render(self, texts, paths):
        self.calls.append(texts)
        for p in paths:
            wav(p)


def task(name, text, priority=1):
    return dict(key=name, text=text, priority=priority)


class LocalTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.engine = Stub()
        self.q = Queue(self.root, self.engine)

    def test_lesson(self):
        sample = Path(__file__).resolve().parents[1] / "examples/lesson.json"
        rows = lesson(sample)
        self.assertEqual(len(rows), 7)
        self.assertEqual(len({r["key"] for r in rows}), 7)
        self.assertTrue(all(key(r["key"]) for r in rows))

    def test_paths(self):
        for bad in [
            "../../bad",
            "A/B",
            "x.wav",
            "NUL",
            "con",
            "Lpt1",
            "a:b",
            "ü",
            "*",
            "x" * 97,
            1,
            None,
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                key(bad)

    def test_batch_order(self):
        rows = [
            task("first", "one"),
            task("high", "two words", 80),
            task("long", "the train left the station at noon today", 30),
            task("same", "one"),
        ]
        self.assertEqual(
            [r["key"] for r in best_batch([dict(r, state="queued") for r in rows], 4)],
            ["high", "first"],
        )

    def test_pause_dedup_and_restart(self):
        self.q.enqueue([task("a", "Some text."), task("b", "Some text.")])
        self.q.control("pause")
        self.assertFalse(self.q.step())
        self.q.control("resume")
        self.assertTrue(self.q.step())
        self.assertFalse(self.q.step())
        self.assertEqual(self.engine.calls, [["Some text."]])
        self.assertEqual(self.q.audio("a").read_bytes(), self.q.audio("b").read_bytes())
        other = Queue(self.root, self.engine)
        self.assertEqual(other.status()["counts"], {"done": 2})
        self.assertEqual(other.status()["jobs"], [])
        self.assertNotIn("Some text", json.dumps(other.status(["a", "b"])))
        other.audio("b").write_bytes(b"broken")
        self.assertEqual(Queue(self.root, self.engine).status()["counts"], {"done": 1, "queued": 1})

    def test_resume_interrupted(self):
        self.q.enqueue(task("r", "Continue here."))
        rows = json.loads(self.q.path.read_text())
        rows[0]["state"] = "running"
        self.q.path.write_text(json.dumps(rows))
        self.assertTrue(Queue(self.root, self.engine).step())

    def test_invalid_batch_is_atomic(self):
        self.q.enqueue(task("old", "A"))
        for batch in [
            [task("extra", "C"), task("old", "B")],
            [task("test", " "), task("x", "t")],
            [task("entry", "good"), task("ENTRY", "bad")],
            [dict(task("x", "v"), other="ignored")],
            [task("x", "hello", 1000)],
            [],
        ]:
            with self.assertRaises(ValueError):
                self.q.enqueue(batch)
            self.assertEqual(list(self.q.jobs), ["old"])

    def test_retry_failed_render(self):
        self.q.engine = object()
        self.q.enqueue(task("one", "Try again."))
        self.q.step()
        self.assertEqual(self.q.status()["counts"], {"error": 1})
        self.assertFalse(self.q.audio("one").exists())
        self.q.engine = self.engine
        self.q.enqueue(task("one", "Try again."))
        self.q.step()
        self.assertEqual(self.q.status()["counts"], {"done": 1})

    def test_lock(self):
        with exclusive(self.root), self.assertRaises(RuntimeError), exclusive(self.root):
            self.fail("Lock incorrectly granted")

    def test_voice_cache(self):
        clip = self.root / "a.wav"
        wav(clip)
        before = voice_id(reference=clip)
        self.assertNotEqual(before, voice_id(adapter=clip))
        wav(clip, 450)
        self.assertNotEqual(before, voice_id(reference=clip))

    def test_train_validation(self):
        rows = []
        for i, split in enumerate(("train", "valid")):
            name = f"clip{i}"
            wav(self.root / (name + ".wav"), 600 + i)
            rows.append(dict(id=name, source=name, audio=name + ".wav", use=split, text="Test."))
        p = self.root / "manifest.jsonl"

        def write():
            p.write_text("\n".join(map(json.dumps, rows)))
            return read_manifest(p)

        self.assertEqual(len(write()), 2)
        for field, value in [
            ("source", "clip0"),
            ("id", "CLIP0"),
            ("audio", "clip0.wav"),
            ("use", "other"),
            ("audio", "../a.wav"),
            ("text", " "),
        ]:
            keep = rows[1][field]
            rows[1][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                write()
            rows[1][field] = keep
        wav(self.root / "clip1.wav", 0)
        with self.assertRaises(ValueError):
            write()

    def test_model_hash(self):
        raw = b"abc"
        (self.root / "file").write_bytes(raw)
        LOCK["tiny"] = {
            "files": {"file": {"size": 3, "sha256": hashlib.sha256(raw).hexdigest()}},
            "revision": "demo",
        }
        self.addCleanup(LOCK.pop, "tiny")
        verify("tiny", self.root)
        (self.root / "file").write_bytes(b"xyz")
        with self.assertRaises(ValueError):
            verify("tiny", self.root)

    def test_wer(self):
        self.assertEqual(word_error("It's raining.", "it’s raining!"), 0)
        self.assertEqual(word_error("We are here", "We go here"), 0.33333)
        with self.assertRaises(ValueError):
            word_error("...", "noise")
