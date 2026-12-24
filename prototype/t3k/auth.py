"""Sign in to TONE3000 in the browser and keep the login fresh.

This is OAuth with PKCE, the same flow as the plugin (plugin/ui/services/OAuth.cpp):

1. We make up a random secret (the "verifier") and open the browser with only its hash.
2. After sign-in, TONE3000 sends the browser to a tiny web server on this computer,
   with a one-time code.
3. We trade the code plus the secret for tokens. A stolen code is useless without the secret,
   so the app needs no password of its own.

The access token expires quickly; the refresh token gets a new one without the browser.
"""

import base64
import hashlib
import json
import os
import secrets
import sys
import tempfile
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from . import http
from .http import T3kError

ORIGIN = "https://www.tone3000.com"
REPO_ROOT = Path(__file__).resolve().parents[2]
SIGN_IN_TIMEOUT_S = 300
REFRESH_MARGIN_S = 60


def publishable_key():
    """The app's public ID. .env.example has the community key."""
    if key := setting("T3K_PUBLISHABLE_KEY"):
        return key
    raise T3kError("No T3K_PUBLISHABLE_KEY found in the environment or .env files.")


def setting(name):
    """From the environment or the .env files, in the same order as the plugin build. None if missing."""
    if value := os.environ.get(name):
        return value.strip()
    for file in (".env.local", ".env", ".env.example"):
        path = REPO_ROOT / file
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            name_part, _, value = line.partition("=")
            if name_part.strip() == name and value.strip():
                return value.strip().strip("\"'")
    return None


# --- Token file ---------------------------------------------------------------


def token_path():
    """Our own folder, never the plugin's settings, so we can't sign the plugin out."""
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif os.name == "nt":
        base = Path(os.environ["APPDATA"])
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "Tone Wizard" / "tone3000-login.json"


def load_tokens(path):
    try:
        tokens = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return tokens if isinstance(tokens, dict) and tokens.get("access_token") else None


def save_tokens(path, tokens):
    path.parent.mkdir(parents=True, exist_ok=True)
    # mkstemp files are readable by this user only. Renaming afterwards means a crash
    # can't leave a half-written login behind.
    handle, temp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(tokens, file)
        os.replace(temp, path)
    except BaseException:
        os.unlink(temp)
        raise


# --- Browser sign-in ----------------------------------------------------------


def challenge_for(verifier):
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def authorize_url(client_id, redirect_uri, verifier, state):
    return f"{ORIGIN}/api/v1/oauth/authorize?" + urlencode({
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "code_challenge": challenge_for(verifier),
        "code_challenge_method": "S256",
        "state": state,
    })


def code_from_callback(query, expected_state):
    """The one-time code from the redirect. `state` proves it answers our own request."""
    params = {key: values[0] for key, values in parse_qs(query).items()}
    if params.get("state") != expected_state:
        raise T3kError("Sign-in failed: the reply didn't match our request. Try again.")
    if "code" in params:
        return params["code"]
    if params.get("canceled") == "true":
        raise T3kError("Sign-in was cancelled.")
    raise T3kError(f"Sign-in failed: {params.get('error', 'no code received')}")


class _CallbackHandler(BaseHTTPRequestHandler):
    timeout = 3  # browsers may open a spare connection and never use it

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path != "/" or "state" not in parse_qs(url.query):  # e.g. /favicon.ico
            self.send_error(404)
            return
        self.server.callback_query = url.query
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        title = b"Almost done" if "code" in parse_qs(url.query) else b"Sign-in didn't finish"
        self.wfile.write(b"<h1>" + title + b"</h1><p>Close this tab and go back to the terminal.</p>")

    def log_message(self, *args):
        pass  # the default log would print the one-time code


class _CallbackServer(HTTPServer):
    callback_query = None
    timeout = 1

    def handle_error(self, *args):
        pass  # a browser dropping a spare connection is harmless; don't print a traceback


def sign_in(client_id, path, send=http.send, open_browser=webbrowser.open):
    verifier, state = secrets.token_urlsafe(32), secrets.token_urlsafe(16)
    with _CallbackServer(("127.0.0.1", 0), _CallbackHandler) as server:  # port 0 = any free port
        redirect_uri = f"http://localhost:{server.server_port}/"
        url = authorize_url(client_id, redirect_uri, verifier, state)
        print(f"Opening your browser to sign in to TONE3000. If nothing opens, visit:\n{url}\n")
        open_browser(url)
        deadline = time.monotonic() + SIGN_IN_TIMEOUT_S
        while server.callback_query is None:
            if time.monotonic() > deadline:
                raise T3kError("Sign-in timed out. Run the command again.")
            server.handle_request()
    code = code_from_callback(server.callback_query, state)
    response = _post_token(send, {
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": verifier,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
    })
    tokens = _tokens_from(response)
    if tokens is None:
        if response.status == 0:
            raise T3kError("Couldn't reach TONE3000 to finish signing in. Are you online?")
        reason = (response.json() or {}).get("error", "no reason given")
        raise T3kError(f"Sign-in failed: TONE3000 answered with status {response.status} ({reason}).")
    save_tokens(path, tokens)
    return tokens


# --- Keeping the login fresh --------------------------------------------------


class Login:
    """Hands out a valid access token, refreshing or signing in when needed."""

    def __init__(self, client_id, path=None, send=http.send, sign_in=sign_in):
        self._client_id = client_id
        self._path = path or token_path()
        self._send = send
        self._sign_in = sign_in
        self._tokens = load_tokens(self._path)

    def access_token(self, force_refresh=False):
        if self._tokens is None:
            self._tokens = self._sign_in(self._client_id, self._path, send=self._send)
        elif force_refresh or time.time() > self._tokens.get("expires_at", 0) - REFRESH_MARGIN_S:
            self._refresh()
        return self._tokens["access_token"]

    def _refresh(self):
        response = _post_token(self._send, {
            "grant_type": "refresh_token",
            "refresh_token": self._tokens.get("refresh_token") or "",
            "client_id": self._client_id,
        })
        tokens = _tokens_from(response)
        if tokens is not None:
            tokens["refresh_token"] = tokens["refresh_token"] or self._tokens.get("refresh_token")
            save_tokens(self._path, tokens)
            self._tokens = tokens
            return
        # Only a clear "no" from TONE3000 ends the login. Being offline or a server
        # hiccup doesn't, so the next run can simply try again.
        rejected = response.status in (400, 401, 403) and isinstance(response.json(), dict)
        if not rejected:
            raise T3kError("Couldn't reach TONE3000 to renew the login. Try again in a moment.")
        self._path.unlink(missing_ok=True)
        self._tokens = None
        raise T3kError("Your TONE3000 login has expired. Run the command again to sign in.")


def _post_token(send, form):
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    return send(f"{ORIGIN}/api/v1/oauth/token", headers, urlencode(form).encode("ascii"))


def _tokens_from(response):
    body = response.json()
    if response.status != 200 or not isinstance(body, dict) or not body.get("access_token"):
        return None
    return {
        "access_token": body["access_token"],
        "refresh_token": body.get("refresh_token"),
        "expires_at": time.time() + float(body.get("expires_in") or 3600),
    }
