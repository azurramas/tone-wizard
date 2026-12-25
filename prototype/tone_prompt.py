"""Describe a tone, get 3 rigs built from real TONE3000 captures.

    .venv/bin/python tone_prompt.py "karnivool rhythm"
    .venv/bin/python tone_prompt.py --install "karnivool rhythm"     # also add them to the TONE3000 plugin
    .venv/bin/python tone_prompt.py --resolve-only out/karnivool-rhythm.tone.json     # no AI call

Needs GEMINI_API_KEY in .env at the top of the repo. The first run opens your browser to sign in to TONE3000.
Writes the AI's descriptor, the chains and a preset for each to out/. No captures are downloaded: the plugin does that
when you open a preset, so be signed in there.
"""

import argparse
import json
import re
import sys
from pathlib import Path

from search import printable
from t3k.auth import Login, publishable_key, setting
from t3k.client import Client
from t3k.http import T3kError
from wizard.describe import describe
from wizard.formats import FormatError, check_descriptor
from wizard.gemini import DEFAULT_MODEL, AiError, Gemini
from wizard.preset import build_preset, free_name, install, plugin_folder
from wizard.resolver import resolve

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
USAGE_LOG = HERE / "logs" / "ai_usage.jsonl"
MAX_REQUESTS = 30  # to TONE3000, per prompt; a normal one needs about 18


def main():
    parser = argparse.ArgumentParser(description="Describe a tone, get 3 rigs.")
    parser.add_argument("prompt", nargs="?", help='e.g. "karnivool rhythm"')
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"Gemini model (default {DEFAULT_MODEL})")
    parser.add_argument("--resolve-only", type=Path, metavar="FILE", help="reuse a .tone.json, without the AI")
    parser.add_argument("--install", action="store_true", help="add the presets to the TONE3000 plugin")
    args = parser.parse_args()
    if bool(args.prompt) == bool(args.resolve_only):
        parser.error("give either a prompt or --resolve-only")

    folder = plugin_folder() if args.install else None
    if args.install and not folder:
        sys.exit("The TONE3000 plugin's preset folder wasn't found. Open the plugin once first.")

    if args.resolve_only:
        name = args.resolve_only.name.removesuffix(".json").removesuffix(".tone")
        descriptor, warnings = check_descriptor(json.loads(args.resolve_only.read_text(encoding="utf-8")))
    else:
        name = unused_name(re.sub(r"[^a-z0-9]+", "-", args.prompt.lower()).strip("-")[:60] or "tone")
        key = setting("GEMINI_API_KEY")
        if not key:
            sys.exit("No GEMINI_API_KEY found in the environment or in .env.")
        descriptor, warnings = describe(args.prompt, Gemini(key, args.model), USAGE_LOG)
        write(OUT / f"{name}.tone.json", descriptor)  # before searching, so a failed search can be repeated for free

    client = Client(Login(publishable_key()), max_requests=MAX_REQUESTS)
    chains, captures, more_warnings = resolve(descriptor, client)
    for letter in "abc":  # an earlier run may have had more options
        for kind in ("chain.json", "t3kpreset"):
            (OUT / f"{name}.{letter}.{kind}").unlink(missing_ok=True)
    print("Powered by TONE3000 (https://www.tone3000.com)\n")
    for letter, chain in zip("abc", chains):
        write(OUT / f"{name}.{letter}.chain.json", chain)
        title = free_name(folder, chain["name"]) if folder else chain["name"]
        preset, notes = build_preset({**chain, "name": title}, captures)
        (OUT / f"{name}.{letter}.t3kpreset").write_bytes(preset)
        print(show(letter.upper(), chain))
        for note in notes:
            print(f"   preset: {note}")
        if folder:
            print(f"   installed as {install(folder, title, preset).stem}")
        print()
    for warning in warnings + more_warnings:
        print(f"Note: {printable(warning)}")
    print(f"{len(client.log)} TONE3000 requests. Files: {OUT}/{name}.*")


def unused_name(name):
    """Adds -2, -3... so a new run never overwrites an earlier one."""
    taken, number = name, 2
    while (OUT / f"{taken}.tone.json").exists():
        taken, number = f"{name}-{number}", number + 1
    return taken


def write(path, data):
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def show(letter, chain):
    lines = [f"{letter}. {printable(chain['name'])}", f"   {printable(chain['why'])}"]
    for block in chain["blocks"]:
        source = block.get("source")
        if source:
            label = block.get("role", "cab")
            lines.append(f"   {label:7} {printable(source['title'])} / {printable(source['model_name'])}"
                         f", by {printable(source['creator'])}")
            lines.append(f"   {'':7} https://www.tone3000.com/tones/{source['tone_id']}")
        else:
            lines.append(f"   {block['type']:7} " + ", ".join(f"{k} {v:g}" for k, v in block["params"].items()))
    return "\n".join(lines)


if __name__ == "__main__":
    try:
        main()
    except FormatError as error:
        sys.exit(f"The tone descriptor isn't usable:\n{error}")
    except (AiError, T3kError, OSError, ValueError) as error:
        sys.exit(str(error))
    except KeyboardInterrupt:
        sys.exit("Stopped.")
