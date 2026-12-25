"""Calls to the TONE3000 API. Results are only ever kept in memory (API terms: no caching)."""

import sys
import time
from urllib.parse import urlencode

from . import http
from .auth import ORIGIN
from .http import T3kError

MAX_PAGE_SIZE = 25
MAX_ATTEMPTS = 3
MAX_WAIT_S = 60
ALL_MODELS = 300  # the most one page can hold


class Client:
    def __init__(self, login, send=http.send, sleep=time.sleep, max_requests=None):
        self._login = login
        self._send = send
        self._sleep = sleep
        self._max_requests = max_requests
        self.log = []  # (status, headers, seconds) of every attempt, for search.py --inspect

    def search(self, query, gear=None, limit=10):
        """One page of tones, best match first. `gear`: amp, amp-cab, cab, pedal, outboard, space."""
        params = {"query": query, "page": 1, "page_size": min(limit, MAX_PAGE_SIZE), "sort": "best-match",
                  "architecture": 2}  # the model format the plugin plays; the API ignores it for IRs
        if gear:
            params["gears"] = gear
        return self._get("/api/v1/tones/search", params)

    def models(self, tone_id):
        """The captures inside a tone, in its owner's order. NAM ones come in the format the plugin plays (A2)."""
        return self._get("/api/v1/models", {"tone_id": tone_id, "page": 1, "page_size": ALL_MODELS})

    def _get(self, path, params):
        url = f"{ORIGIN}{path}?{urlencode(params)}"
        token = self._login.access_token()
        refreshed = False
        attempt = 1
        while True:
            if self._max_requests is not None and len(self.log) >= self._max_requests:
                raise T3kError(f"Stopped at our own limit of {self._max_requests} TONE3000 requests.")
            started = time.monotonic()
            response = self._send(url, {"Authorization": f"Bearer {token}"})
            self.log.append((response.status, response.headers, time.monotonic() - started))
            if response.status == 200:
                body = response.json()
                if not isinstance(body, dict):
                    raise T3kError("TONE3000 sent a reply we couldn't read.")
                return body
            if response.status == 401 and not refreshed:
                refreshed = True
                token = self._login.access_token(force_refresh=True)
            elif response.status == 0 and attempt < MAX_ATTEMPTS:  # often just a hiccup
                print("Lost the connection to TONE3000. Trying again...", file=sys.stderr)
                self._sleep(2 * attempt)
                attempt += 1
            elif response.status == 429 and attempt < MAX_ATTEMPTS:
                seconds = _wait_seconds(response, attempt)
                print(f"TONE3000 asked us to slow down. Waiting {seconds:.0f} s...", file=sys.stderr)
                self._sleep(seconds)
                attempt += 1
            else:
                raise T3kError(_explain(response))


def _wait_seconds(response, attempt):
    """What the server asks for, else 5 s, then 10 s. Never more than a minute."""
    try:
        wanted = float(response.headers["retry-after"])
    except (KeyError, ValueError):  # missing, or given as a date
        wanted = 5 * 2 ** (attempt - 1)
    return max(1, min(wanted, MAX_WAIT_S))


def _explain(response):
    if response.status == 0:
        return "Couldn't reach TONE3000. Are you online?"
    if response.status == 403:
        return "TONE3000 refused this request (403). Search may be blocked for our key: stop here."
    if response.status == 429:
        return "TONE3000 says we're sending too many requests (429). Wait a few minutes."
    return f"TONE3000 answered with an error (status {response.status})."
