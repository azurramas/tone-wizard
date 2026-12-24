"""Asks the AI for a tone descriptor and checks it."""

import json
import time

from .formats import DESCRIPTOR_SCHEMA, REGISTRY, SCHEMA_DIR, FormatError, check_descriptor

PROMPT_FILE = SCHEMA_DIR.parent / "prompts" / "system.md"
OPTIONS = 3


def describe(request, provider, usage_log):
    """Returns (descriptor, warnings). A broken answer goes back to the AI once, with the list of problems."""
    system = PROMPT_FILE.read_text(encoding="utf-8").replace("{{effects}}", effects_guide())
    answer = _ask(provider, system, request, usage_log)
    try:
        return _check(answer)
    except FormatError as error:
        problems = "\n".join(f"- {problem}" for problem in error.problems)
    retry = (f"{request}\n\nYour previous answer:\n{answer}\n\nIt has these problems:\n{problems}\n\n"
             "Send the whole descriptor again with these fixed.")
    return _check(_ask(provider, system, retry, usage_log))


def effects_guide():
    """The effect registry as short text, so the prompt can't drift from schema/effects.json."""
    lines = []
    for name, effect in REGISTRY["effects"].items():
        params = ", ".join(f"{param} {spec['min']} to {spec['max']} (default {spec['default']})"
                           for param, spec in effect["params"].items())
        lines.append(f"- `{name}`: {effect['about']} Params: {params}.")
    return "\n".join(lines)


def _ask(provider, system, prompt, usage_log):
    reply = provider.generate(system, prompt, DESCRIPTOR_SCHEMA)
    entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "provider": provider.name, "model": provider.model,
             "input_tokens": reply.input_tokens, "output_tokens": reply.output_tokens,
             "seconds": round(reply.seconds, 1)}
    usage_log.parent.mkdir(parents=True, exist_ok=True)
    with usage_log.open("a", encoding="utf-8") as file:
        file.write(json.dumps(entry) + "\n")
    return reply.text


def _check(answer):
    try:
        data = json.loads(answer)
    except ValueError as error:
        raise FormatError([f"not valid JSON: {error}"]) from None
    descriptor, warnings = check_descriptor(data)
    if len(descriptor["candidates"]) != OPTIONS:
        raise FormatError([f"candidates: give exactly {OPTIONS}, not {len(descriptor['candidates'])}"])
    return descriptor, warnings
