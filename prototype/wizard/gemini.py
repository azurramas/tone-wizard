"""Calls Google's Gemini (Interactions API). Checked against the live API on 2026-12-24."""

import functools
import json
import sys
import time
from dataclasses import dataclass

from t3k import http

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
MAX_OUTPUT_TOKENS = 16000  # thinking counts too; a descriptor is about 1,000
RETRY_WAITS_S = [5, 15]
BUSY = (429, 500, 503)


class AiError(Exception):
    """Something the user should be told about, already in plain language."""


@dataclass
class Reply:
    text: str
    input_tokens: int
    output_tokens: int  # including thinking, which is billed as output
    seconds: float


class Gemini:
    name = "gemini"

    def __init__(self, key, model=DEFAULT_MODEL, send=functools.partial(http.send, timeout=120), sleep=time.sleep):
        if not key.isascii() or not key.isprintable() or " " in key:  # Python's own error would show the key
            raise AiError("GEMINI_API_KEY contains a space or an odd character. Copy it again.")
        self.model = model
        self._key = key
        self._send = send
        self._sleep = sleep

    def generate(self, system, prompt, schema):
        """One answer, as JSON text shaped by the schema. Gemini ignores some schema rules, so check it."""
        body = json.dumps({
            "model": self.model,
            "system_instruction": system,
            "input": prompt,
            "generation_config": {"thinking_level": "medium", "max_output_tokens": MAX_OUTPUT_TOKENS},
            "response_format": {"type": "text", "mime_type": "application/json", "schema": schema},
            "store": False,  # otherwise Google keeps the request for later calls
        }).encode()
        # The key goes in a header, not the URL, so it can't end up in an error message.
        headers = {"x-goog-api-key": self._key, "Content-Type": "application/json"}
        started = time.monotonic()
        response = self._send(URL, headers, body)
        for wait in RETRY_WAITS_S:
            if response.status not in BUSY:
                break
            print(f"Gemini is busy or rate-limited. Trying again in {wait} s...", file=sys.stderr)
            self._sleep(wait)
            response = self._send(URL, headers, body)
        return _read(response, time.monotonic() - started)


def _read(response, seconds):
    if response.status == 0:
        raise AiError("Couldn't reach Gemini. Are you online?")
    data = response.json()
    data = data if isinstance(data, dict) else {}
    if response.status != 200:
        error = data.get("error")
        message = error.get("message") if isinstance(error, dict) else None
        raise AiError(f"Gemini answered with an error (status {response.status}): {message or 'no details'}")
    if data.get("status") != "completed":
        raise AiError(f"Gemini didn't finish its answer (status: {data.get('status')}).")
    text = "".join(part.get("text") or "" for step in data.get("steps") or [] if step.get("type") == "model_output"
                   for part in step.get("content") or [] if part.get("type") == "text")
    usage = data.get("usage") or {}
    return Reply(text, usage.get("total_input_tokens") or 0,
                 (usage.get("total_output_tokens") or 0) + (usage.get("total_thought_tokens") or 0), seconds)
