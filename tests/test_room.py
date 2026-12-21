import http.client
import json
import struct
import threading
import time
import unittest
from unittest.mock import patch

from roomcaptions import CHUNK, LocalServer, Room, STALE

LOUD = struct.pack("<h", 900) * CHUNK
QUIET = bytes(CHUNK * 2)


class FakeDecoder:
    def __init__(self):
        self.calls = []
        self.failure = False

    def decode(self, lang, data):
        if self.failure:
            raise RuntimeError("decoder exited")
        self.calls.append((lang, len(data)))
        return ("Guten Morgen" if lang == "de" else "Good morning") if len(data) else ""

    def close(self):
        pass


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.clock = 10
        self.decoder = FakeDecoder()
        self.accuracy = FakeDecoder()
        self.room = Room(self.decoder, lambda: self.clock, accuracy_decoder=self.accuracy)
        self.server = LocalServer(0, self.room)
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.room.close()

    def http(self, method, path, body=None, key=None, **extra):
        headers = {"X-RoomCaptions": "1", **extra}
        if key:
            headers["X-Room-Session"] = key
        conn = http.client.HTTPConnection(self.server.host, timeout=2)
        try:
            conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            return response.status, response.read(), dict(response.getheaders())
        finally:
            conn.close()

    def api(self, *args, **kwargs):
        status, body, _ = self.http(*args, **kwargs)
        return status, json.loads(body)

    def start(self, lang="en"):
        status, response = self.api("POST", "/api/start", json.dumps({"language": lang}))
        self.assertEqual(status, 200)
        return response["token"]

    def wait_for(self, fn):
        for _ in range(100):
            value = fn()
            if value:
                return value
            time.sleep(0.01)
        self.fail("background processing timed out")

    def test_partial_and_final_update_same_id(self):
        key = self.start("de")
        self.assertEqual(self.api("GET", "/api/status", key=key)[1]["mic"], "starting")
        for _ in range(3):
            self.assertEqual(self.api("POST", "/api/audio", LOUD, key)[0], 200)
        lines = self.wait_for(lambda: self.api("GET", "/api/status", key=key)[1]["lines"])
        self.assertEqual(lines, [{"id": 1, "text": "Guten Morgen", "final": False, "speaker_id": None, "speaker": "Unknown"}])
        for _ in range(3):
            self.api("POST", "/api/audio", QUIET, key)
        def final():
            rows = self.api("GET", "/api/status", key=key)[1]["lines"]
            return rows if rows and rows[0]["final"] else []
        self.assertEqual(self.wait_for(final), [{"id": 1, "text": "Guten Morgen", "final": True, "speaker_id": None, "speaker": "Unknown"}])
        self.assertEqual(self.decoder.calls[0], ("de", 3 * 8000))

    def test_audio_timeout_invalidates_session(self):
        key = self.start()
        self.api("POST", "/api/audio", LOUD, key)
        self.clock += STALE + 0.02
        status = self.api("GET", "/api/status", key=key)[1]
        self.assertEqual(status["mic"], "off")
        self.assertIn("disconnected", status["warning"])
        self.assertEqual(self.api("POST", "/api/audio", LOUD, key)[0], 409)
        self.assertNotEqual(self.start(), key)

    def test_end_room_erases_lines_and_old_token_cannot_stop_new_room(self):
        key = self.start()
        for _ in range(3):
            self.api("POST", "/api/audio", LOUD, key)
        self.wait_for(lambda: self.api("GET", "/api/status", key=key)[1]["lines"])
        self.api("POST", "/api/stop", b"", key)
        self.assertFalse(self.room.lines)
        self.assertFalse(self.room.frames)
        self.assertFalse(self.room.jobs)
        fresh = self.start()
        self.api("POST", "/api/stop", b"", key)
        self.assertEqual(self.api("GET", "/api/status", key=fresh)[1]["mic"], "starting")
        self.assertEqual(self.api("GET", "/api/status", key=key)[1]["lines"], [])

    def test_improper_requests_and_second_mic_rejected(self):
        self.assertEqual(self.http("GET", "/", Host="outside.invalid")[0], 403)
        self.assertEqual(self.http("GET", "/api/status", **{"X-RoomCaptions": "wrong"})[0], 403)
        self.assertEqual(self.http("POST", "/api/start", b"{}", Origin="https://outside.invalid")[0], 403)
        self.assertEqual(self.api("POST", "/api/start", '{"language":"fr"}')[0], 400)
        key = self.start()
        self.assertEqual(self.api("POST", "/api/start", '{"language":"en"}')[0], 409)
        self.assertEqual(self.api("POST", "/api/audio", b"x", key)[0], 400)
        self.assertEqual(self.api("POST", "/api/audio", LOUD)[0], 409)
        self.assertEqual(self.http("GET", "/../roomcaptions.py")[0], 404)

    def test_silence_has_no_words_and_ui_is_never_cached(self):
        key = self.start()
        for _ in range(12):
            self.api("POST", "/api/audio", QUIET, key)
        self.assertEqual(self.decoder.calls, [])
        self.assertEqual(self.api("GET", "/api/status", key=key)[1]["lines"], [])
        self.assertEqual(self.http("GET", "/")[2]["Cache-Control"], "no-store")

    def test_engine_failure_visible_not_silent(self):
        self.decoder.failure = True
        key = self.start()
        for _ in range(3):
            self.api("POST", "/api/audio", LOUD, key)
        warning = self.wait_for(lambda: self.api("GET", "/api/status", key=key)[1]["warning"])
        self.assertIn("engine unavailable", warning.lower())
        self.assertEqual(self.api("POST", "/api/start", '{"language":"en"}')[0], 409)

    def test_accuracy_mode_uses_fast_draft_and_optional_final_decoder(self):
        self.assertTrue(self.api("GET", "/api/status")[1]["german_accuracy"])
        status, result = self.api("POST", "/api/start", '{"language":"de","mode":"accuracy"}')
        self.assertEqual(status, 200)
        key = result["token"]
        for _ in range(3):
            self.api("POST", "/api/audio", LOUD, key)
        current = self.wait_for(lambda: self.api("GET", "/api/status", key=key)[1]["lines"])
        self.assertEqual(current[0]["text"], "Guten Morgen")
        self.assertTrue(self.decoder.calls)
        self.assertFalse(self.accuracy.calls)
        for _ in range(3):
            self.api("POST", "/api/audio", QUIET, key)
        def final():
            rows = self.api("GET", "/api/status", key=key)[1]["lines"]
            return rows if rows and rows[0]["final"] else []
        self.assertEqual(self.wait_for(final), [{"id": 1, "text": "Guten Morgen", "final": True, "speaker_id": None, "speaker": "Unknown"}])
        self.assertTrue(self.accuracy.calls)
        self.assertEqual(self.api("GET", "/api/status", key=key)[1]["mode"], "accuracy")
        self.api("POST", "/api/stop", b"", key)
        fast = self.start("de")
        self.assertEqual(self.api("GET", "/api/status", key=fast)[1]["mode"], "fast")

    def test_accuracy_is_not_implicit_or_available_for_english(self):
        bad = '{"language":"en","mode":"accuracy"}'
        self.assertEqual(self.api("POST", "/api/start", bad)[0], 400)
        self.room.accuracy_decoder = None
        self.assertFalse(self.api("GET", "/api/status")[1]["german_accuracy"])
        self.assertEqual(self.api("POST", "/api/start", '{"language":"de","mode":"accuracy"}')[0], 409)
        self.start("de")

    def test_room_invite_has_independent_scope_and_expires(self):
        from lan_reader import LanConfig
        self.room.reader_configs["tls"] = LanConfig("192.168.10.2", 8766, "cert.pem", "key.pem")
        key = self.start("de")
        status, invite = self.api("GET", "/api/invite", key=key)
        self.assertEqual(status, 200)
        reader = invite["url"].split("#")[1]
        self.assertNotEqual(reader, key)
        self.assertIn("<svg", invite["svg"])
        self.assertEqual(self.api("POST", "/api/audio", LOUD, reader)[0], 409)
        self.assertEqual(self.room.reader_status(key)["lines"], [])
        self.assertEqual(self.room.reader_status(reader)["mic"], "starting")
        self.assertNotIn("profiles", self.room.reader_status(reader))
        self.clock += STALE + 0.1
        self.assertIn("not active", self.room.reader_status(reader)["warning"])
        new_key = self.start()
        self.assertNotEqual(self.api("GET", "/api/invite", key=new_key)[1]["url"], invite["url"])

    def test_consent_enrollment_pauses_captioning_and_delete_clears_features(self):
        key = self.start("de")
        self.api("POST", "/api/audio", LOUD, key)
        self.assertEqual(self.api("POST", "/api/enroll", b'{"name":"Anna"}', key)[0], 400)
        self.assertEqual(self.api("POST", "/api/enroll", b'{"name":"Anna","consent":true}', key)[0], 200)
        with patch.object(self.room.speakers, "embedding", return_value=(1,)*10):
            for _ in range(8*12):
                self.assertEqual(self.api("POST", "/api/audio", LOUD, key)[0], 200)
        state = self.api("GET", "/api/status", key=key)[1]
        self.assertEqual(state["enrollment"]["status"], "complete")
        self.assertEqual(state["profiles"], [{"id":"p1","name":"Anna"}])
        self.assertEqual(state["lines"], [])
        self.assertFalse(self.room.enroll_audio)
        self.assertFalse(self.room.enroll_features)
        self.assertEqual(self.api("POST", "/api/delete-profile", b'{"id":"p1"}', key)[0], 200)
        self.assertEqual(self.api("GET", "/api/status", key=key)[1]["profiles"], [])

    def test_manual_rename_changes_prior_lines_but_reader_key_cannot_edit(self):
        from lan_reader import LanConfig
        self.room.reader_configs["tls"] = LanConfig("192.168.10.2", 8766, "cert.pem", "key.pem")
        key = self.start()
        reader = self.api("GET", "/api/invite", key=key)[1]["url"].split("#")[1]
        with patch("speakers.embedding", return_value=(1,)*10):
            for frame in [LOUD]*4 + [QUIET]*3:
                self.api("POST", "/api/audio", frame, key)
            self.wait_for(lambda: any(x["final"] for x in self.room.status(key)["lines"]))
        self.assertEqual(self.room.reader_status(reader)["lines"][0]["speaker"], "Speaker 1")
        payload = b'{"id":"s1","name":"Anna"}'
        self.assertEqual(self.api("POST", "/api/rename", payload, reader)[0], 409)
        self.assertEqual(self.api("POST", "/api/rename", payload, key)[0], 200)
        self.assertEqual(self.room.reader_status(reader)["lines"][0]["speaker"], "Anna")


if __name__ == "__main__":
    unittest.main()
