"""Loopback HTTP integration of the host and isolated reader entry points."""
from contextlib import contextmanager
from copy import copy
import http.client
import json
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from lan_reader import HotspotConfig, LanConfig, ProxyConfig
from roomcaptions import MAX_INVITES, LanServer, LocalServer, Room


class FakeDecoder:
    def decode(self, language, data):
        return "Test captions"

    def close(self):
        pass


@contextmanager
def serve(server):
    with server:
        thread = threading.Thread(target=lambda: server.serve_forever(0.01))
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(2)


def request(server, method, path, headers=None, body=None):
    connection = http.client.HTTPConnection(*server.server_address, timeout=2)
    try:
        connection.request(method, path, None if body is None else json.dumps(body), headers or {})
        response = connection.getresponse()
        payload = response.read()
        if response.getheader("Content-Type") == "application/json":
            payload = json.loads(payload)
        return response.status, payload, dict(response.getheaders())
    finally:
        connection.close()


class ReaderModesTests(unittest.TestCase):
    def setUp(self):
        self.now = 200
        self.room = Room(FakeDecoder(), lambda: self.now)
        self.addCleanup(self.room.close)
        self.configs = (
            LanConfig("192.168.10.2", 8766, "cert.pem", "key.pem"),
            HotspotConfig("192.168.10.2", 8767),
            ProxyConfig("tailscale", "https://laptop.example.ts.net", 8768),
            ProxyConfig("guest", "https://captions.example.com:443", 8769),
        )
        self.room.reader_configs = {config.mode: config for config in self.configs}
        # Only ephemeral localhost sockets are opened for these tests.
        self.host = self.enterContext(serve(LocalServer(0, self.room)))
        status, data, _ = request(self.host, "POST", "/api/start", self.auth(), {"language": "en"})
        self.assertEqual(status, 200)
        self.host_token = data["token"]

    def auth(self, key=None):
        headers = {"X-RoomCaptions": "1"}
        if key is not None:
            headers["X-Room-Session"] = key
        return headers

    def invite(self, mode, minutes):
        status, details, _ = request(self.host, "POST", "/api/invite", self.auth(self.host_token),
                                     {"mode": mode, "minutes": minutes})
        self.assertEqual(status, 200, details)
        return details, urlsplit(details["url"])

    def reader(self, config, token, endpoint="/api/reader/status"):
        # Supply a free test port without weakening configuration validation.
        ephemeral = copy(config)
        object.__setattr__(ephemeral, "port", 0)
        return self._probe(ephemeral, token, endpoint)

    def _probe(self, config, token, endpoint):
        host = urlsplit(config.origin).netloc
        with serve(LanServer(config, self.room)) as server:
            self.assertEqual(server.server_address[0], "127.0.0.1")
            if endpoint == "/api/status":
                headers = self.auth(token)
            else:
                headers = {"Authorization": f"Bearer {token}"}
            return request(server, "GET", endpoint, {"Host": host, "Origin": config.origin, **headers})

    def test_hotspot_is_private_http_and_never_uses_tls(self):
        config = self.configs[1]
        entry, url = self.invite("hotspot", 30)
        self.assertEqual((url.scheme, url.netloc, url.path), ("http", "192.168.10.2:8767", "/read"))
        self.assertIn("<svg", entry["svg"])
        self.assertIsNone(config.tls_context())
        self.assertTrue(config.is_local_address("192.168.10.5"))
        self.assertFalse(config.is_local_address("198.51.100.5"))
        for bad in ("0.0.0.0", "127.0.0.1", "8.8.8.8", "100.72.6.1"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                HotspotConfig(bad, 8767)

    def test_proxy_origins_are_strict_and_public_default_port_is_canonical(self):
        for bad in (
            "http://example.com", "https://EXAMPLE.com", "https://captions",
            "https://user@captions.example.com", "https://captions.example.com/",
            "https://captions.example.com?key=x", "https://captions.example.com#invite",
            "https://captions.example.com:65536", "https://captions.example.com\n",
            "https://192.168.10.2", "https://bad-.example.com",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ProxyConfig("guest", bad, 8769)
        with self.assertRaises(ValueError):
            ProxyConfig("tailscale", "https://captions.example.com", 8768)
        self.assertEqual(self.configs[-1].origin, "https://captions.example.com")

    def test_invites_isolated_by_reader_mode_and_reader_control_is_absent(self):
        _, private = self.invite("tailscale", 30)
        _, guest = self.invite("guest", 30)
        private_config, guest_config = self.configs[2:]
        status, state, headers = self.reader(private_config, private.fragment)
        self.assertEqual(status, 200)
        self.assertEqual(state["mic"], "starting")
        self.assertNotIn("profiles", state)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(headers["Permissions-Policy"], "microphone=()")
        self.assertEqual(self.reader(guest_config, guest.fragment, "/api/status")[0], 200)
        self.assertEqual(self.reader(guest_config, private.fragment)[0], 410)
        self.assertEqual(self.reader(private_config, self.host_token)[0], 410)
        ephemeral = copy(guest_config)
        object.__setattr__(ephemeral, "port", 0)
        with serve(LanServer(ephemeral, self.room)) as server:
            good = {"Host": guest.netloc}
            self.assertEqual(request(server, "GET", "/read", good)[0], 200)
            self.assertEqual(request(server, "GET", "/", good)[0], 404)
            self.assertEqual(request(server, "GET", "/mic.js", good)[0], 404)
            self.assertEqual(request(server, "GET", "/api/invites", good)[0], 404)
            self.assertEqual(request(server, "POST", "/api/start", good, {"language": "en"})[0], 405)
            self.assertEqual(request(server, "GET", "/api/reader/status",
                                     {"Host": "127.0.0.1", "X-Forwarded-Host": guest.netloc})[0], 403)
            self.assertEqual(request(server, "GET", "/api/reader/status",
                                     {**good, "Origin": "https://other.example.com"})[0], 403)

    def test_independent_expiry_revoke_and_end(self):
        config = self.configs[3]
        short, first = self.invite("guest", 1)
        long, second = self.invite("guest", 2)
        _, other = self.invite("guest", 5)
        status, body, _ = request(self.host, "GET", "/api/status", self.auth(self.host_token))
        self.assertEqual(status, 200)
        self.assertEqual([item["id"] for item in body["reader_modes"]], ["tls", "hotspot", "tailscale", "guest"])
        self.assertEqual(body["invites"][0], {"id": short["id"], "mode": "guest", "expires_in": 60})
        status, _, _ = request(self.host, "POST", "/api/revoke-invite", self.auth(self.host_token), {"id": long["id"]})
        self.assertEqual(status, 200)
        self.assertEqual(self.reader(config, second.fragment)[0], 410)
        self.assertEqual(self.reader(config, first.fragment)[0], 200)
        # Keep the microphone live past the expiry, so this is not a stale-room expiry.
        with self.room.condition:
            self.now += 60
            self.room.last = self.now
            self.room.received = True
        self.assertEqual(self.reader(config, first.fragment)[0], 410)
        self.assertEqual(self.reader(config, other.fragment)[0], 200)
        self.assertTrue(self.room.stop(self.host_token))
        self.assertEqual(self.reader(config, other.fragment)[0], 410)
        self.assertEqual(self.room.invites, {})

    def test_active_invite_count_and_guest_duration_are_bounded(self):
        status, _, _ = request(self.host, "POST", "/api/invite", self.auth(self.host_token),
                               {"mode": "guest", "minutes": 31})
        self.assertEqual(status, 400)
        for _ in range(MAX_INVITES):
            with patch.object(ProxyConfig, "qr_svg", return_value="<svg/>"):
                self.assertIsNotNone(self.room.invite(self.host_token, "guest"))
        with self.assertRaises(ValueError):
            self.room.invite(self.host_token, "guest")
