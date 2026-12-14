"""A loopback-only queue and virtual output for an explicitly paired tab."""

import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread
from urllib.parse import parse_qs, urlsplit

from .corpus import key
from .jobs import seconds

ORIGIN = "https://speak.51learning.com.cn"
PORT = 8782


class Playback:
    def __init__(self, queue, output):
        self.queue = queue
        self.output = output
        self.state = {"state": "idle"}
        self.lock = Lock()
        self.worker = None

    def snapshot(self):
        with self.lock:
            return dict(self.state)

    def start(self, file, delay):
        if not isinstance(file, str) or not file.endswith(".wav") or delay != 0.25:
            raise ValueError("Bad playback request.")
        name = key(file[:-4])
        status = self.queue.status([name])
        if status["paused"] or not status["jobs"] or status["jobs"][0]["state"] != "done":
            raise ValueError("Not ready.")
        path = self.queue.audio(name)
        seconds(path)
        with self.lock:
            if self.state["state"] == "playing":
                raise ValueError("Playback is busy.")
            self.state = {"state": "playing", "file": file}
            self.worker = Thread(target=self._play, args=(path, delay))
            self.worker.start()
            return dict(self.state)

    def _play(self, path, delay):
        try:
            self.output(path, delay)
            result = {"state": "completed", "file": path.name}
        except Exception:
            result = {"state": "error", "file": path.name, "error": "Virtual output failed."}
        with self.lock:
            self.state = result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        # Request paths can contain private exercise identifiers.
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(8)

    def permitted(self):
        return (
            self.headers.get("Origin") == ORIGIN
            and self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"
        )

    def reply(self, status, obj=None):
        body = json.dumps(obj, separators=(",", ":")).encode() if obj is not None else b""
        self.send_response(status)
        if self.permitted():
            self.send_header("Access-Control-Allow-Origin", ORIGIN)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Practice-Key")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Vary", "Origin")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_OPTIONS(self):
        self.reply(204 if self.permitted() else 403)

    def do_GET(self):
        self.dispatch()

    def do_POST(self):
        self.dispatch()

    def dispatch(self):
        presented = self.headers.get("X-Practice-Key", "")
        if (
            not self.permitted()
            or not presented.isascii()
            or not secrets.compare_digest(presented, self.server.secret)
        ):
            self.reply(403, {"error": "Pairing required."})
            return
        try:
            target = urlsplit(self.path)
            if target.scheme or target.netloc or target.fragment:
                raise ValueError
            route = target.path
            if self.command == "GET" and route == "/status":
                query = parse_qs(target.query, max_num_fields=128)
                result = self.server.jobs.status(query.get("key", []))
            elif self.command == "GET" and route == "/playback/status":
                result = self.server.player.snapshot()
            elif self.command == "POST" and not target.query:
                size = int(self.headers.get("Content-Length", "-1"))
                if (
                    not 0 < size <= 262144
                    or self.headers.get_content_type() != "application/json"
                    or self.headers.get("Transfer-Encoding")
                ):
                    raise ValueError
                data = json.loads(self.rfile.read(size))
                if route == "/enqueue":
                    result = self.server.jobs.enqueue(data)
                elif route in ("/pause", "/resume") and data == {}:
                    result = self.server.jobs.control(route[1:])
                elif (
                    route == "/playback/play"
                    and isinstance(data, dict)
                    and set(data) == {"file", "delay"}
                ):
                    result = self.server.player.start(data["file"], data["delay"])
                else:
                    raise ValueError
            else:
                self.reply(404, {"error": "Unknown endpoint."})
                return
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            self.reply(400, {"error": "Invalid request, duplicate key or unavailable job."})
        except Exception:
            self.reply(500, {"error": "Local processing failed."})
        else:
            self.reply(200, result)


def make_server(queue, output, port=PORT):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.secret = secrets.token_urlsafe(24)
    server.jobs = queue
    server.player = Playback(queue, output)
    return server


def serve(queue, output):
    with make_server(queue, output) as server:
        print(f"Listening only on 127.0.0.1:{PORT}. Keep this terminal private.")
        print("Pairing code for this run:", server.secret, flush=True)
        worker = Thread(target=queue.worker)
        worker.start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            queue.control("stop")
            worker.join()
            if server.player.worker:
                server.player.worker.join()
