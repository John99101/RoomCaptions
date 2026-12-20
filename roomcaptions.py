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

from speakers import SpeakerTracker

ROOT = Path(__file__).resolve().parent
CHUNK = 4000                    # 250 ms, signed 16-bit mono at 16 kHz
STALE = 2.2                    # missing frames -> mic drop
MAX_LINES = 160
MAX_WINDOWS = 4
ENROLL_SECONDS = 24
ENROLL_WINDOW = 8  # two seconds at four microphone frames per second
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
        self.lan = None
        self.speakers = SpeakerTracker()
        self.manual_names = {}
        self.reader_token = None
        self.enrollment = None
        self.enroll_audio = bytearray()
        self.enroll_features = []
        self.enroll_name = None
        self.enroll_started = None
        self.enroll_seen = 0
        self.enroll_voices = 0
        self.generation = 0
        threading.Thread(target=self._work, daemon=True).start()

    def _clear(self):
        self.token = None
        self.reader_token = None
        self.speakers.clear()
        self.manual_names.clear()
        self._end_enrollment(None)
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

    def _render_lines(self):
        names = {p["name"] for p in self.speakers.profiles()}
        result = []
        for line in self.lines.values():
            speaker_id = line["speaker_id"]
            fallback = f"Speaker {speaker_id[1:]}" if speaker_id else "Unknown"
            guess = line["guess"]
            label = self.manual_names.get(speaker_id)
            if label is None:
                label = f"Maybe {guess}" if guess in names else fallback
            result.append(dict(id=line["id"], text=line["text"], final=line["final"],
                               speaker_id=speaker_id, speaker=label))
        return result

    def _status(self):
        return dict(mic=("live" if self.received else "starting") if self.token else "off",
                    warning=self.fault, lines=self._render_lines(),
                    mode=self.mode, german_accuracy=self.accuracy_decoder is not None,
                    profiles=self.speakers.profiles(), enrollment=self.enrollment,
                    lan=self.lan is not None, language=self.lang)

    def _end_enrollment(self, status, message=""):
        self.enroll_audio.clear()
        self.enroll_features.clear()
        self.enroll_name = None
        self.enroll_started = None
        self.enroll_seen = self.enroll_voices = 0
        self.enrollment = (dict(status=status, seconds=0, target=ENROLL_SECONDS, message=message)
                           if status else None)

    def _enroll_frame(self, frame, voiced):
        self.enroll_audio.extend(frame)
        self.enroll_seen += 1
        self.enroll_voices += int(voiced)
        # Non-overlapping windows; retain only a bounded vector summary.
        if self.enroll_seen == ENROLL_WINDOW:
            vector = (self.speakers.embedding(self.enroll_audio)
                      if self.enroll_voices >= 6 else None)
            self.enroll_audio.clear()
            self.enroll_seen = self.enroll_voices = 0
            if vector is not None:
                self.enroll_features.append(vector)
            seconds = len(self.enroll_features) * 2
            if seconds >= ENROLL_SECONDS:
                try:
                    self.speakers.enroll_embedding(self.enroll_name, True, self.enroll_features)
                except ValueError as exc:
                    self._end_enrollment("error", str(exc))
                else:
                    self._end_enrollment("complete", "Voice profile is ready for this room.")
                return
            self.enrollment = dict(status="recording", seconds=seconds,
                                   target=ENROLL_SECONDS, message="")
        if self.clock() - self.enroll_started >= 45:
            self._end_enrollment("error", "Not enough clear speech from one person. Try again.")

    def control(self, token, action, payload):
        with self.condition:
            self._expire()
            if not token or token != self.token:
                return False
            if action == "/api/enroll":
                name = payload.get("name")
                if payload.get("consent") is not True:
                    raise ValueError("The speaker must explicitly consent.")
                if not self.received:
                    raise ValueError("Start a live microphone before enrolling.")
                if self.enroll_started is not None:
                    raise ValueError("A voice enrollment is already in progress.")
                if not isinstance(name, str) or not name.strip() or len(name.strip()) > 40:
                    raise ValueError("Enter a name of 1–40 characters.")
                self._end_enrollment(None)
                self.enroll_name = name
                self.enroll_started = self.clock()
                self.enrollment = dict(status="recording", seconds=0,
                                       target=ENROLL_SECONDS, message="")
                # Invalidate any caption still decoding when enrollment starts.
                self.generation += 1
                self.jobs.clear()
                self.frames.clear()
                self.quiet = 0
                self.pre = None
                if self.lines and not next(reversed(self.lines.values()))["final"]:
                    self.lines.popitem(last=True)
            elif action == "/api/cancel-enrollment":
                self._end_enrollment(None)
            elif action == "/api/rename":
                speaker, name = payload.get("id"), payload.get("name")
                if not isinstance(speaker, str):
                    raise ValueError("Unknown speaker.")
                self.speakers.rename(speaker, name)
                self.manual_names[speaker] = name.strip()
            elif action == "/api/delete-profile":
                profile = payload.get("id")
                if not isinstance(profile, str):
                    raise ValueError("Unknown profile.")
                self.speakers.delete(profile)
                for line in self.lines.values():
                    line["guess"] = None
            else:
                raise ValueError("Unsupported room action.")
            return True

    def invite(self, token):
        with self.condition:
            self._expire()
            if self.lan is None or not token or token != self.token:
                return None
            if self.reader_token is None:
                self.reader_token = secrets.token_urlsafe(27)
            reader = self.reader_token
            return dict(url=self.lan.reader_url(reader), svg=self.lan.qr_svg(reader))

    def reader_status(self, token):
        with self.condition:
            self._expire()
            if not token or self.reader_token is None or token != self.reader_token:
                return dict(mic="off", warning="This room link is not active. Ask for a new link.", lines=[])
            return dict(mic=("paused" if self.enroll_started is not None else
                             ("live" if self.received else "starting")),
                        warning=None, lines=self._render_lines(), mode=self.mode, language=self.lang)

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
                        german_accuracy=self.accuracy_decoder is not None, lan=self.lan is not None,
                        profiles=[], enrollment=None)

    def push(self, token, frame):
        voiced = sum(sample * sample for (sample,) in struct.iter_unpack("<h", frame)) > CHUNK * 85**2
        with self.condition:
            self._expire()
            if not token or token != self.token:
                return False
            self.last, self.received = self.clock(), True
            if self.enroll_started is not None:
                self._enroll_frame(frame, voiced)
                return True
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
                self.jobs.append((token, self.serial, self.lang, b"".join(self.frames), final, self.mode, self.generation))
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
                token, serial, lang, data, final, mode, generation = self.jobs.popleft()
            failed = False
            try:
                decoder = self.accuracy_decoder if mode == "accuracy" and final else self.decoder
                text = decoder.decode(lang, data)
            except Exception:
                failed, text = True, ""
            with self.condition:
                self._expire()
                if token != self.token or generation != self.generation:
                    continue
                if failed:
                    self._clear()
                    self.fault = "Caption engine unavailable. Restart the RoomCaptions server."
                    self.closed = True
                    return
                if text or final:
                    # An unsupported final result must not leave an earlier guess visible.
                    speaker_id = (self.speakers.classify(data)
                                  if final and text and text != "[unclear]" else None)
                    label = self.speakers.label(speaker_id)
                    guess = label.removeprefix("Maybe ") if label.startswith("Maybe ") else None
                    self.lines[serial] = dict(id=serial, text=text or "[unclear]", final=final,
                                              speaker_id=speaker_id, guess=guess)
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
        self.send_header("Permissions-Policy", "microphone=()" if getattr(self.server, "readonly", False) else "microphone=(self)")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; connect-src 'self'; object-src 'none'; "
                         "img-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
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
        api = self.path in ("/api/status", "/api/invite")
        if not self.allowed(api):
            return
        if self.path == "/api/status":
            self.reply(self.server.room.status(self.headers.get("X-Room-Session")))
        elif self.path == "/api/invite":
            invite = self.server.room.invite(self.headers.get("X-Room-Session"))
            self.reply(invite or {"error": "LAN sharing needs a running room and trusted HTTPS."},
                       200 if invite else 409)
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
        elif ((self.path in ("/api/enroll", "/api/rename", "/api/delete-profile") and 2 <= n <= 512)
              or (self.path == "/api/cancel-enrollment" and n == 0)):
            try:
                payload = json.loads(self.rfile.read(n)) if n else {}
                if not isinstance(payload, dict):
                    raise ValueError("Invalid request.")
            except (ValueError, UnicodeError):
                self.reply({"error": "Invalid request."}, 400)
                return
            try:
                ok = room.control(key, self.path, payload)
            except ValueError as exc:
                self.reply({"error": str(exc)}, 400)
                return
            self.reply({"ok": True} if ok else {"error": "The room is no longer live."},
                       200 if ok else 409)
        elif self.path == "/api/stop" and n == 0:
            room.stop(key)
            self.reply({"ok": True})
        else:
            self.reply({"error": "Invalid request."}, 400)


class ReaderHandler(Handler):
    """Separate HTTPS origin with no microphone, enrollment or host actions."""

    def allowed(self, api):
        origin = self.headers.get("Origin")
        if (not self.server.config.accepts_host(self.headers.get("Host"))
                or (origin and origin != self.server.config.origin)
                or (api and self.headers.get("X-RoomCaptions") != "1")):
            self.reply({"error": "Access denied."}, 403)
            return False
        return True

    def do_GET(self):
        api = self.path == "/api/status"
        if not self.allowed(api):
            return
        if api:
            state = self.server.room.reader_status(self.headers.get("X-Room-Session"))
            self.reply(state, 410 if state["warning"] else 200)
        else:
            path = "/" if self.path == "/read" else self.path
            if (self.path == "/read" or self.path != "/") and path in ASSETS:
                file, mime = ASSETS[path]
                self.reply((ROOT / "web" / file).read_bytes(), mime=mime)
            else:
                self.reply({"error": "Not found."}, 404)

    def do_POST(self):
        self.reply({"error": "Reader access is read only."}, 405)


class LanServer(ThreadingHTTPServer):
    daemon_threads = True
    readonly = True

    def __init__(self, config, room):
        self.config, self.room = config, room
        self.context = config.tls_context()
        self.requests = threading.BoundedSemaphore(32)
        super().__init__((config.host, config.port), ReaderHandler)

    def verify_request(self, request, client_address):
        return self.config.is_local_address(client_address[0])

    def process_request(self, request, client_address):
        if not self.requests.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.requests.release()
            raise

    def process_request_thread(self, request, client_address):
        wrapped = None
        try:
            request.settimeout(4)
            wrapped = self.context.wrap_socket(request, server_side=True)
            self.finish_request(wrapped, client_address)
        except OSError:
            pass
        finally:
            self.shutdown_request(wrapped if wrapped is not None else request)
            self.requests.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--threads", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--german-accuracy", action="store_true", help="enable optional German Accuracy mode")
    parser.add_argument("--lan-host", help="private IPv4 address to bind the opt-in LAN reader")
    parser.add_argument("--lan-port", type=int, default=8766)
    parser.add_argument("--lan-cert", help="trusted LAN certificate chain PEM")
    parser.add_argument("--lan-key", help="matching private key PEM, never committed")
    args = parser.parse_args()
    if any((args.lan_host, args.lan_cert, args.lan_key)) and not all((args.lan_host, args.lan_cert, args.lan_key)):
        parser.error("LAN sharing requires --lan-host, --lan-cert and --lan-key together.")
    from setup_engine import verify_accuracy_model, verify_engine, verify_qr_source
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
    lan = None
    try:
        if args.lan_host:
            verify_qr_source()
            from lan_reader import LanConfig
            config = LanConfig(args.lan_host, args.lan_port, args.lan_cert, args.lan_key)
            lan = LanServer(config, room)
            room.lan = config
            threading.Thread(target=lan.serve_forever, daemon=True).start()
            print(f"Read-only LAN captions enabled at {config.origin}. Create the invite in the app.", flush=True)
        with LocalServer(args.port, room) as server:
            print(f"Open http://{server.host}/ on this computer. Ctrl+C to stop.", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"RoomCaptions listener unavailable: {exc}\n")
    finally:
        if lan is not None:
            lan.shutdown()
            lan.server_close()
        room.close()


if __name__ == "__main__":
    main()
