"""Try TONE3000 search from the terminal.

    python3.12 prototype/search.py "5150" --gear amp
    python3.12 prototype/search.py "5150" --inspect     # also show fields and rate-limit headers

The first run opens your browser to sign in. Nothing is downloaded, and results aren't saved.
"""

import argparse
import sys

from t3k.auth import Login, publishable_key
from t3k.client import Client
from t3k.http import T3kError

GEARS = ["amp", "amp-cab", "cab", "pedal", "outboard", "space"]


def printable(text):
    """Titles are written by strangers: drop control characters that could mess with the terminal."""
    return "".join(c for c in str(text or "") if c.isprintable())


def names(items):
    return ", ".join(printable(item.get("name")) for item in items or [])


def describe(tone):
    user = tone.get("user") or {}
    link = tone.get("url") or f"https://www.tone3000.com/tones/{tone.get('id')}"
    return "\n".join([
        f"{printable(tone.get('title'))}  [{printable(tone.get('gear'))}]",
        f"   by {printable(user.get('username'))} · {tone.get('downloads_count', '?')} downloads"
        f" · {tone.get('models_count', '?')} models",
        f"   makes: {names(tone.get('makes')) or '-'}",
        f"   tags:  {names(tone.get('tags')) or '-'}",
        f"   {printable(link)}",
    ])


def inspect_requests(log):
    for status, headers, seconds in log:
        limits = {k: v for k, v in headers.items() if "ratelimit" in k or "rate-limit" in k or k == "retry-after"}
        print(f"Request: status {status}, {seconds:.1f} s, rate-limit headers: {limits or 'none'}")


def main():
    parser = argparse.ArgumentParser(description="Search TONE3000.")
    parser.add_argument("query")
    parser.add_argument("--gear", choices=GEARS)
    parser.add_argument("--limit", type=int, default=5, help="1 to 25 (default 5)")
    parser.add_argument("--inspect", action="store_true", help="show fields, timing and rate-limit headers")
    args = parser.parse_args()

    client = Client(Login(publishable_key()))
    try:
        page = client.search(args.query, args.gear, max(1, args.limit))
    finally:  # also when the search fails: that's when these matter most
        if args.inspect:
            inspect_requests(client.log)

    tones = page.get("data") or []
    print(f"Powered by TONE3000 (https://www.tone3000.com): showing {len(tones)} of {page.get('total', '?')}\n")
    for tone in tones:
        print(describe(tone) + "\n")
    if args.inspect and tones:
        print("Tone fields:", ", ".join(f"{key} ({type(value).__name__})" for key, value in tones[0].items()))


if __name__ == "__main__":
    try:
        main()
    except T3kError as error:
        sys.exit(str(error))
    except KeyboardInterrupt:
        sys.exit("Stopped.")
