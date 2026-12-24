"""Checks tone descriptors and chains against the files in schema/.

Wrong structure (missing field, unknown effect) raises FormatError, so the AI can be asked to repair it.
A param that is merely off (out of range, unknown name) is fixed, with a warning.
"""

import copy
import json
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schema"


def _load(name):
    return json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))


REGISTRY = _load("effects.json")
DESCRIPTOR_SCHEMA = _load("tone_descriptor.schema.json")
_DESCRIPTOR = Draft202012Validator(DESCRIPTOR_SCHEMA)
_CHAIN = Draft202012Validator(_load("chain.schema.json"))


class FormatError(Exception):
    def __init__(self, problems):
        super().__init__("\n".join(problems))
        self.problems = problems


def check_descriptor(data):
    """Returns (descriptor, warnings). Params the AI left out stay left out."""
    _check(_DESCRIPTOR, data, lambda d: [
        (f"candidates[{c}].effects[{e}]", effect["type"])
        for c, candidate in enumerate(d["candidates"]) for e, effect in enumerate(candidate["effects"])
    ], REGISTRY["effects"])
    data, warnings = copy.deepcopy(data), []
    for c, candidate in enumerate(data["candidates"]):
        for e, effect in enumerate(candidate["effects"]):
            specs = REGISTRY["effects"][effect["type"]]["params"]
            effect["params"] = _fix(effect["params"], specs, f"candidates[{c}].effects[{e}]", warnings)
    return data, warnings


def check_chain(data):
    """Returns (chain, warnings). Missing params get their defaults, so a checked chain is complete."""
    known = {**REGISTRY["effects"], **REGISTRY["captures"]}
    _check(_CHAIN, data, lambda d: [(f"blocks[{b}]", block["type"]) for b, block in enumerate(d["blocks"])], known)
    data, warnings = copy.deepcopy(data), []
    for b, block in enumerate(data["blocks"]):
        specs = known[block["type"]]["params"]
        fixed = _fix(block["params"], specs, f"blocks[{b}]", warnings)
        block["params"] = {name: fixed.get(name, spec["default"]) for name, spec in specs.items()}
    output = REGISTRY["output_db"]
    data["output_db"] = _clamp(data.get("output_db", output["default"]), output, "output_db", warnings)
    return data, warnings


def _check(validator, data, types_in, known):
    problems = [f"{error.json_path.removeprefix('$.')}: {error.message}" for error in validator.iter_errors(data)]
    if not problems:  # only now is it safe to look inside
        problems = [f"{where}: unknown type '{name}', use one of: {', '.join(known)}"
                    for where, name in types_in(data) if name not in known]
    if problems:
        raise FormatError(problems)


def _fix(params, specs, where, warnings):
    fixed = {}
    for name, value in params.items():
        if name in specs:
            fixed[name] = _clamp(value, specs[name], f"{where}.{name}", warnings)
        else:
            warnings.append(f"{where}.{name}: unknown param, ignored")
    return fixed


def _clamp(value, spec, where, warnings):
    # NaN (which Python's JSON parser accepts) slips through min/max. It is the only value not equal to itself;
    # math.isnan would crash on huge integers.
    fixed = spec["default"] if value != value else min(max(value, spec["min"]), spec["max"])
    if fixed != value:
        warnings.append(f"{where}: {value} changed to {fixed} (allowed {spec['min']} to {spec['max']})")
    return fixed
