import json
import tempfile
from http.client import HTTPConnection
from pathlib import Path
from threading import Event, Thread
from unittest import TestCase

from test_core import Stub, task

from speak_kit.bridge import ORIGIN, make_server
from speak_kit.jobs import Queue


class BridgeTests(TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.queue = Queue(Path(directory.name), Stub())
        self.heard = []
        self.release = Event()

        def play(path, delay):
            self.heard.append(path.name)
            self.release.wait(timeout=2)

        self.server = make_server(self.queue, play, 0)
        self.thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01})
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.thread.join)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.release.set)

    def request(self, method, path, body=None, **extra):
        h = {
            "Origin": ORIGIN,
            "X-Practice-Key": self.server.secret,
            "Content-Type": "application/json",
        }
        c = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            c.request(method, path, json.dumps(body) if body is not None else None, h | extra)
            r = c.getresponse()
            return (
                r.status,
                json.loads(r.read() or b"{}"),
                r.getheader("Access-Control-Allow-Origin"),
            )
        finally:
            c.close()

    def test_origin_host_and_pair(self):
        self.assertEqual(
            self.request("OPTIONS", "/status", **{"X-Practice-Key": ""}), (204, {}, ORIGIN)
        )
        for h in ({"Origin": "https://example.org"}, {"Host": "example.org"}, {"Origin": "null"}):
            status, _, cors = self.request("GET", "/status", **h)
            self.assertEqual((status, cors), (403, None))
        self.assertEqual(self.request("GET", "/status", **{"X-Practice-Key": "wrong"})[0], 403)
        self.assertEqual(self.request("GET", "/nonexistent")[0], 404)

    def test_queue_and_playback(self):
        row = task("one", "A short phrase.")
        self.assertEqual(self.request("POST", "/enqueue", row)[0], 200)
        args = dict(file="one.wav", delay=0.25)
        self.assertEqual(self.request("POST", "/playback/play", args)[0], 400)
        self.assertTrue(self.queue.step())
        self.assertEqual(self.request("GET", "/status?key=one")[1]["jobs"][0]["state"], "done")
        self.assertEqual(self.request("POST", "/playback/play", args)[1]["state"], "playing")
        self.assertEqual(self.request("POST", "/playback/play", args)[0], 400)
        self.release.set()
        self.server.player.worker.join(3)
        self.assertEqual(self.heard, ["one.wav"])
        self.assertEqual(self.request("GET", "/playback/status")[1]["state"], "completed")

    def test_limits_and_controls(self):
        row = task("test", "Some text.")
        self.assertEqual(
            self.request("POST", "/enqueue", row, **{"Content-Type": "text/plain"})[0], 400
        )
        self.assertEqual(self.request("POST", "/enqueue", task("bad", "x" * 500))[0], 400)
        self.assertEqual(
            self.request("POST", "/playback/play", dict(file="../file.wav", delay=0.25))[0], 400
        )
        self.assertTrue(self.request("POST", "/pause", {})[1]["paused"])
        self.assertFalse(self.request("POST", "/resume", {})[1]["paused"])
        self.assertEqual(self.request("POST", "/save", {})[0], 400)
