"""One HTTP request in, one Response out. Tests replace `send` with a fake."""

import http.client
import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field


class T3kError(Exception):
    """Something the user should be told about, already in plain language."""


@dataclass
class Response:
    status: int  # 0 = no answer at all (offline, timeout)
    headers: dict = field(default_factory=dict)  # keys in lower case
    body: bytes = b""

    def json(self):
        """The parsed body, or None when it isn't JSON (e.g. a proxy's error page)."""
        try:
            return json.loads(self.body)
        except ValueError:
            return None


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    # urllib would resend our login token to wherever the redirect points.
    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(_NoRedirects)


def send(url, headers=None, data=None, timeout=30):
    """GET, or POST when `data` is given. HTTP errors are returned, not raised."""
    headers = {"Accept": "application/json", "User-Agent": "python-client/1.0", **(headers or {})}
    request = urllib.request.Request(url, data=data, headers=headers)
    try:
        with _opener.open(request, timeout=timeout) as reply:
            return _response(reply.status, reply.headers, reply.read())
    except urllib.error.HTTPError as error:
        try:
            return _response(error.code, error.headers, error.read())
        except (OSError, http.client.HTTPException):  # the error page got cut off
            return _response(error.code, error.headers, b"")
    except (OSError, http.client.HTTPException):  # offline, timeout, or cut off mid-reply
        return Response(status=0)


def _response(status, headers, body):
    return Response(status, {k.lower(): v for k, v in headers.items()}, body)
