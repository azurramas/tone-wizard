"""Offline tests: every TONE3000 reply here is made up.

    cd prototype && python3.12 -m unittest
"""

import contextlib
import io
import json
import os
import stat
import tempfile
import socketserver
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from t3k import auth, http
from t3k.client import Client
from t3k.http import Response, T3kError


def reply(status=200, body=None, **headers):
    return Response(status, {k.replace("_", "-"): v for k, v in headers.items()}, json.dumps(body or {}).encode())


class FakeSend:
    """Returns the given replies in order and remembers the requests."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def __call__(self, url, headers=None, data=None):
        form = {k: v[0] for k, v in parse_qs((data or b"").decode()).items()}
        self.requests.append((url, headers or {}, form))
        return self.replies.pop(0)


class FakeLogin:
    def __init__(self):
        self.refreshes = 0

    def access_token(self, force_refresh=False):
        self.refreshes += force_refresh
        return f"token{self.refreshes}"


class SearchTests(unittest.TestCase):
    def search(self, *replies, **kwargs):
        self.send, self.login, self.waits = FakeSend(*replies), FakeLogin(), []
        self.client = Client(self.login, self.send, self.waits.append)
        with contextlib.redirect_stderr(io.StringIO()):
            return self.client.search("fender twin", **kwargs)

    def test_request(self):
        self.search(reply(), gear="amp-cab", limit=99)
        url, headers, _ = self.send.requests[0]
        query = parse_qs(urlsplit(url).query)
        self.assertEqual(urlsplit(url).path, "/api/v1/tones/search")
        self.assertEqual(query["query"], ["fender twin"])
        self.assertEqual(query["gears"], ["amp-cab"])
        self.assertEqual(query["page_size"], ["25"])
        self.assertEqual(headers["Authorization"], "Bearer token0")

    def test_expired_token_is_refreshed_once(self):
        self.assertEqual(self.search(reply(401), reply(body={"total": 3}))["total"], 3)
        self.assertEqual(self.send.requests[1][1]["Authorization"], "Bearer token1")
        with self.assertRaises(T3kError):
            self.search(reply(401), reply(401))

    def test_rate_limit_waits_then_gives_up(self):
        self.search(reply(429, retry_after="7"), reply(429, retry_after="9999"), reply())
        self.assertEqual(self.waits, [7, 60])
        self.assertEqual([status for status, _, _ in self.client.log], [429, 429, 200])
        self.assertEqual(self.client.log[0][1], {"retry-after": "7"})
        with self.assertRaisesRegex(T3kError, "too many requests"):
            self.search(reply(429), reply(429), reply(429))
        self.assertEqual(self.waits, [5, 10])

    def test_models_request(self):
        send = FakeSend(reply(body={"data": []}))
        Client(FakeLogin(), send).models(42)
        url = urlsplit(send.requests[0][0])
        self.assertEqual((url.path, parse_qs(url.query)["tone_id"]), ("/api/v1/models", ["42"]))

    def test_our_own_request_limit(self):
        send = FakeSend(reply(), reply(429), reply())
        client = Client(FakeLogin(), send, lambda seconds: None, max_requests=2)
        client.models(1)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaisesRegex(T3kError, "our own limit of 2"):
            client.models(2)  # retries count too
        self.assertEqual(len(send.requests), 2)

    def test_dropped_connection_is_retried(self):
        self.assertEqual(self.search(reply(0), reply(body={"total": 3}))["total"], 3)
        with self.assertRaisesRegex(T3kError, "online"):
            self.search(reply(0), reply(0), reply(0))
        self.assertEqual(self.waits, [2, 4])

    def test_blocked_is_not_retried(self):
        for status, message in [(403, "blocked"), (500, "status 500")]:
            with self.assertRaisesRegex(T3kError, message):
                self.search(reply(status))
            self.assertEqual(len(self.send.requests), 1)


class SendTests(unittest.TestCase):
    def send_to_server_answering(self, raw):
        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                self.request.recv(4096)
                self.request.sendall(raw)

        with socketserver.TCPServer(("127.0.0.1", 0), Handler) as server:
            threading.Thread(target=server.handle_request).start()
            return http.send(f"http://127.0.0.1:{server.server_address[1]}/", {"Authorization": "Bearer secret"})

    def test_redirects_are_not_followed(self):
        raw = b"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1:1/\r\nContent-Length: 0\r\n\r\n"
        self.assertEqual(self.send_to_server_answering(raw).status, 302)

    def test_reply_cut_off_counts_as_no_answer(self):
        raw = b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n{"
        self.assertEqual(self.send_to_server_answering(raw).status, 0)


class LoginTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "new folder" / "login.json"

    def store(self, expires_in):
        auth.save_tokens(self.path, {
            "access_token": "old", "refresh_token": "r1", "expires_at": time.time() + expires_in})

    def login(self, *replies):
        self.send = FakeSend(*replies)
        return auth.Login("key", self.path, self.send, sign_in=self.fail)

    @unittest.skipIf(os.name == "nt", "POSIX permissions")
    def test_token_file_is_private(self):
        self.store(3600)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)

    def test_valid_token_is_reused(self):
        self.store(3600)
        self.assertEqual(self.login().access_token(), "old")

    def test_expired_token_is_renewed_and_saved(self):
        self.store(10)
        login = self.login(reply(body={"access_token": "new", "refresh_token": "r2", "expires_in": 3600}))
        self.assertEqual(login.access_token(), "new")
        self.assertEqual(self.send.requests[0][2]["refresh_token"], "r1")
        self.assertEqual(auth.load_tokens(self.path)["refresh_token"], "r2")

    def test_only_a_clear_rejection_ends_the_login(self):
        self.store(10)
        for unclear in (Response(0), reply(503), Response(400, body=b"<html>proxy</html>")):
            with self.assertRaisesRegex(T3kError, "Couldn't reach"):
                self.login(unclear).access_token()
            self.assertTrue(self.path.exists())
        with self.assertRaisesRegex(T3kError, "expired"):
            self.login(reply(400, {"error": "invalid_grant"})).access_token()
        self.assertFalse(self.path.exists())


class SignInTests(unittest.TestCase):
    def test_pkce_example_from_the_standard(self):
        # RFC 7636, appendix B
        self.assertEqual(auth.challenge_for("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"),
                         "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM")

    def test_callback(self):
        self.assertEqual(auth.code_from_callback("code=abc&state=S", "S"), "abc")
        for query, message in [("code=abc&state=X", "match"), ("canceled=true&state=S", "cancelled"),
                               ("error=access_denied&state=S", "access_denied"), ("state=S", "no code")]:
            with self.assertRaisesRegex(T3kError, message):
                auth.code_from_callback(query, "S")

    def test_whole_flow_with_a_pretend_browser(self):
        seen = {}

        def browser(url):
            seen.update({k: v[0] for k, v in parse_qs(urlsplit(url).query).items()})
            callback = f"{seen['redirect_uri']}?code=abc&state={seen['state']}"
            threading.Thread(target=lambda: urllib.request.urlopen(callback).read()).start()

        send = FakeSend(reply(body={"access_token": "a", "refresh_token": "r", "expires_in": 3600}))
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            path = Path(folder) / "login.json"
            auth.sign_in("key", path, send, browser)
            self.assertEqual(auth.load_tokens(path)["access_token"], "a")
        form = send.requests[0][2]
        self.assertEqual(form["code"], "abc")
        self.assertEqual(form["redirect_uri"], seen["redirect_uri"])
        self.assertEqual(auth.challenge_for(form["code_verifier"]), seen["code_challenge"])


if __name__ == "__main__":
    unittest.main()
