"""One-device, in-memory RoomCaptions server. Python standard library only."""
import argparse
from collections import OrderedDict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import queue
import secrets
import struct
import subprocess
import threading
import time

ROOT = Path(__file__).resolve().parent
CHUNK = 4000                    # 250 ms, signed 16-bit mono at 16 kHz
STALE = 2.2                    # missing frames -> mic drop
MAX_LINES = 160
MAX_WINDOWS = 4
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/mic.js": ("mic.js", "text/javascript; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/icon-512.png": ("icon-512.png", "image/png"),
    "/sw.js": ("sw.js", "text/javascript; charset=utf-8"),
}


class Decoder:
    def __init__(self, path, model, threads):
        self.proc = subprocess.Popen(
            [str(path), model.name, str(threads)], cwd=model.parent, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
        self.replies = queue.Queue(maxsize=2)
        threading.Thread(target=self._read, daemon=True).start()
        try:
            if self.replies.get(timeout=25) != b"READY\n":
                raise RuntimeError("Decoder did not load the multilingual model")
        except Exception:
            self.close()
            raise

    def _read(self):
        for line in iter(lambda: self.proc.stdout.readline(32768), b""):
            self.replies.put(line)
        self.replies.put(b"")

    def decode(self, lang, sound):
        self.proc.stdin.write(f"{lang} {len(sound) // 2}\n".encode() + sound)
        self.proc.stdin.flush()
        line = self.replies.get(timeout=10)
        if not line.startswith(b"OK "):
            raise RuntimeError("Local transcription engine stopped responding")
        return " ".join(bytes.fromhex(line[3:].decode()).decode("utf-8").split())

    def close(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait(timeout=5)


class Room:
    def __init__(self, decoder, clock=time.monotonic, accuracy_decoder=None):
        self.decoder, self.clock = decoder, clock
        self.accuracy_decoder = accuracy_decoder
        self.mode = "fast"
        self.condition = threading.Condition()
        self.jobs = deque()
        self.token, self.fault, self.lang = None, None, "en"
        self.last = self.started = 0.0
        self.received = False
        self.lines = OrderedDict()
        self.frames = []
        self.pre = None
        self.quiet = self.serial = 0
        self.closed = False
        threading.Thread(target=self._work, daemon=True).start()

    def _clear(self):
        self.token = None
        self.received = False
        self.lines.clear()
        self.jobs.clear()
        self.frames.clear()
        self.pre = None
        self.quiet = self.serial = 0

    def _expire(self):
        if self.token and self.clock() - (self.last if self.received else self.started) > STALE:
            self._clear()
            self.fault = "Microphone disconnected. Start again to resume."

    def _status(self):
        return dict(mic=("live" if self.received else "starting") if self.token else "off",
                    warning=self.fault, lines=list(self.lines.values()),
                    mode=self.mode, german_accuracy=self.accuracy_decoder is not None)

    def start(self, lang, mode="fast"):
        with self.condition:
            self._expire()
            if mode not in ("fast", "accuracy") or (mode == "accuracy" and
                    (lang != "de" or self.accuracy_decoder is None)):
                return None
            if self.token or self.closed:
                return None
            self._clear()
            self.fault, self.lang, self.mode = None, lang, mode
            self.token, self.started = secrets.token_urlsafe(24), self.clock()
            return self.token

    def stop(self, token):
        with self.condition:
            if self.token and self.token == token:
                self._clear()
                self.fault = None
                return True
            return False

    def status(self, token):
        with self.condition:
            self._expire()
            if token and token == self.token:
                return self._status()
            return dict(mic="off", warning=self.fault, lines=[],
                        german_accuracy=self.accuracy_decoder is not None)

    def push(self, token, frame):
        voiced = sum(sample * sample for (sample,) in struct.iter_unpack("<h", frame)) > CHUNK * 85**2
        with self.condition:
            self._expire()
            if not token or token != self.token:
                return False
            self.last, self.received = self.clock(), True
            if not self.frames:
                if not voiced:
                    self.pre = frame
                    return True
                self.serial += 1
                self.frames = [self.pre] if self.pre is not None else []
                self.pre = None
            self.frames.append(frame)
            self.quiet = 0 if voiced else self.quiet + 1
            n = len(self.frames)
            final = self.quiet >= 3 or n >= 32
            draft = n == 3 or (n > 3 and (n - 3) % (6 if self.mode == "accuracy" else 2) == 0)
            if final or draft:
                self.jobs = deque(j for j in self.jobs if j[1] != self.serial)
                if len(self.jobs) >= MAX_WINDOWS:
                    self._clear()
                    self.fault = "Captioning could not keep up. Try again on a faster computer."
                    return False
                self.jobs.append((token, self.serial, self.lang, b"".join(self.frames), final, self.mode))
                self.condition.notify()
            if final:
                self.frames.clear()
                self.quiet = 0
            return True

    def _work(self):
        while True:
            with self.condition:
                self._expire()
                if not self.jobs and not self.closed:
                    self.condition.wait(0.1)
                    continue
                if self.closed:
                    return
                token, serial, lang, data, final, mode = self.jobs.popleft()
            failed = False
            try:
                decoder = self.accuracy_decoder if mode == "accuracy" and final else self.decoder
                text = decoder.decode(lang, data)
            except Exception:
                failed, text = True, ""
            with self.condition:
                self._expire()
                if token != self.token:
                    continue
                if failed:
                    self._clear()
                    self.fault = "Caption engine unavailable. Restart the RoomCaptions server."
                    self.closed = True
                    return
                if text or final:
                    # An unsupported final result must not leave an earlier guess visible.
                    self.lines[serial] = dict(id=serial, text=text or "[unclear]", final=final)
                    while len(self.lines) > MAX_LINES:
                        self.lines.popitem(last=False)

    def close(self):
        with self.condition:
            self.closed = True
            self._clear()
            self.condition.notify_all()
        self.decoder.close()
        if self.accuracy_decoder is not None:
            self.accuracy_decoder.close()


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, room):
        self.room = room
        super().__init__(("127.0.0.1", port), Handler)
        self.host = f"127.0.0.1:{self.server_port}"


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(4)
        super().setup()

    def log_message(self, *_):
        pass  # do not log requests, room tokens, or captions

    def reply(self, body, status=200, mime="application/json"):
        if isinstance(body, dict):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Permissions-Policy", "microphone=(self)")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; connect-src 'self'; object-src 'none'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def allowed(self, api):
        origin = self.headers.get("Origin")
        if (self.headers.get("Host") != self.server.host
                or (origin and origin != "http://" + self.server.host)
                or (api and self.headers.get("X-RoomCaptions") != "1")):
            self.reply({"error": "Only the local RoomCaptions page can access this server."}, 403)
            return False
        return True

    def do_GET(self):
        api = self.path == "/api/status"
        if not self.allowed(api):
            return
        if api:
            self.reply(self.server.room.status(self.headers.get("X-Room-Session")))
        elif self.path in ASSETS:
            filename, mime = ASSETS[self.path]
            self.reply((ROOT / "web" / filename).read_bytes(), mime=mime)
        else:
            self.reply({"error": "Not found"}, 404)

    def do_POST(self):
        if not self.allowed(True):
            return
        room = self.server.room
        key = self.headers.get("X-Room-Session")
        raw = self.headers.get("Content-Length", "0")
        try:
            n = int(raw)
        except ValueError:
            n = -1
        if self.path == "/api/start" and 2 <= n <= 80:
            try:
                payload = json.loads(self.rfile.read(n))
                lang, mode = payload["language"], payload.get("mode", "fast")
            except (ValueError, KeyError, TypeError):
                lang, mode = None, None
            if lang not in ("de", "en"):
                self.reply({"error": "Choose German or English."}, 400)
                return
            if mode not in ("fast", "accuracy") or (mode == "accuracy" and lang != "de"):
                self.reply({"error": "German Accuracy is available only in German."}, 400)
                return
            if mode == "accuracy" and room.accuracy_decoder is None:
                self.reply({"error": "German Accuracy is not enabled on this computer."}, 409)
                return
            token = room.start(lang, mode)
            self.reply({"token": token} if token else
                       {"error": "Room is already in use or the decoder needs restarting."},
                       200 if token else 409)
        elif self.path == "/api/audio" and n == CHUNK * 2:
            frame = self.rfile.read(n)
            ok = len(frame) == n and room.push(key, frame)
            self.reply({"ok": True} if ok else room.status(key), 200 if ok else 409)
        elif self.path == "/api/stop" and n == 0:
            room.stop(key)
            self.reply({"ok": True})
        else:
            self.reply({"error": "Invalid request."}, 400)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--threads", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--german-accuracy", action="store_true", help="enable optional German Accuracy mode")
    args = parser.parse_args()
    from setup_engine import verify_accuracy_model, verify_engine
    fast = accuracy = None
    try:
        engine, model = verify_engine()
        accuracy_model = verify_accuracy_model() if args.german_accuracy else None
        fast = Decoder(engine, model, args.threads)
        accuracy = Decoder(engine, accuracy_model, args.threads) if accuracy_model else None
        room = Room(fast, accuracy_decoder=accuracy)
    except (OSError, RuntimeError, ValueError, KeyError, queue.Empty) as exc:
        if fast is not None:
            fast.close()
        if accuracy is not None:
            accuracy.close()
        if args.german_accuracy:
            print("For German Accuracy run setup_engine.py --download-german-accuracy first.", flush=True)
        parser.exit(1, f"RoomCaptions could not start: {exc or 'engine load timed out'}.\n"
                       "Run setup_engine.py before starting the server.\n")
    try:
        with LocalServer(args.port, room) as server:
            print(f"Open http://{server.host}/ on this computer. Ctrl+C to stop.", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        room.close()


if __name__ == "__main__":
    main()
