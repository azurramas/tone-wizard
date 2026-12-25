"""Writes a chain as a .t3kpreset file, which the TONE3000 plugin can open.

The file is a JUCE ValueTree: nested nodes with a name, properties and children. Framing: plugin/include/PresetFile.h.
We leave the captures themselves out. The plugin downloads them when the preset is opened, if signed in.
"""

import json
import os
import re
import struct
import sys
import uuid
from pathlib import Path

CAB_OUTPUT_DB = 8  # the plugin turns cabs down by 18 dB; its factory presets turn them up by about this much
FLAT_Q = 0.71  # no bump at the corner
# What the plugin reads from a stored tone and model. The rest of the search result isn't kept.
TONE_FIELDS = ["id", "title", "format", "gear", "url", "published_at", "images", "user", "models_count",
               "a2_models_count", "downloads_count", "favorites_count"]
MODEL_FIELDS = ["id", "name", "model_url"]


def build_preset(chain, captures):
    """Returns (bytes, notes). `captures` comes from the resolver; the notes say what the plugin can't play yet."""
    notes = []
    effects = {}
    for block in chain["blocks"]:
        if block["enabled"] and "source" not in block:
            if block["type"] not in ("gate", "eq") or block["type"] in effects:
                notes.append(f"{block['type']} left out: the plugin can't do it yet")
            else:
                effects[block["type"]] = block["params"]

    sounds = [block for block in chain["blocks"] if "source" in block]
    eqs = _equalizers(sounds, effects.get("eq", {}), notes)
    blocks = [_block(block, bands, captures) for block, bands in zip(sounds, eqs)]

    settings = {"gateEnabled": 1.0 if "gate" in effects else 0.0, "outputLevel": _knob(chain["output_db"])}
    if "gate" in effects:
        settings["gateThreshold"] = float(effects["gate"]["threshold_db"])
        settings["gateRelease"] = float(effects["gate"]["release_ms"])

    names = {"id": uuid.uuid4().hex, "name": "".join(c for c in chain["name"] if c.isprintable())}
    body = ("T3KPreset", {"schemaVersion": 1, **names}, [
        ("ChainSnapshot", {"stereoEnabled": False}, [("ChainBlocks", {}, blocks)]),
        # The plugin sets everything we don't list to its default.
        ("Params", {}, [("Param", {"id": name, "value": value}, []) for name, value in settings.items()]),
    ])
    header = write_tree(("T3KPresetHeader", names, []))
    return b"T3KH" + struct.pack("<i", len(header)) + header + write_tree(body), notes


def plugin_folder():
    """Where the plugin keeps the user's presets, or None if it has never run here."""
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif os.name == "nt":
        base = Path(os.environ["APPDATA"])
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    folder = base / "TONE3000" / "Presets"
    return folder if folder.is_dir() else None


def free_name(folder, name):
    """Adds 2, 3... until no preset in the folder has this name inside. The plugin's Save goes by that name, so with
    two the same, it could save over the wrong one."""
    starts = []
    for path in folder.glob("*.t3kpreset"):
        with path.open("rb") as file:
            starts.append(file.read(4096).lower())  # the name is at the start; upper and lower case count as equal
    candidate, number = name, 2
    while any((_text("name") + _value(candidate)).lower() in start for start in starts):
        candidate, number = f"{name} {number}", number + 1
    return candidate


def install(folder, name, data):
    """Adds a preset file. Never replaces one: the user's own presets live here too."""
    stem = re.sub(r'[/\\:*?"<>|\x00-\x1f]+', "-", name).strip(" .~")[:80] or "Preset"
    number = 1
    while True:
        path = folder / f"{stem}{f' {number}' if number > 1 else ''}.t3kpreset"
        try:
            with path.open("xb") as file:  # x: fail if it exists
                file.write(data)
            return path
        except FileExistsError:
            number += 1


# --- Chain to plugin settings -------------------------------------------------


def _block(block, bands, captures):
    source, params = block["source"], block["params"]
    cab = block["type"] == "ir"
    capture = captures[source["model_id"]]
    tone = {field: capture[field] for field in TONE_FIELDS if field in capture}
    tone["models"] = [{field: model[field] for field in MODEL_FIELDS if field in model} for model in capture["models"]]
    return ("ChainBlock", {
        "id": uuid.uuid4().hex, "type": block["type"], "enabled": block["enabled"],
        "inputGain": _knob(params.get("input_db", 0)),
        "outputGain": _knob(CAB_OUTPUT_DB if cab else params["output_db"]),
        "mix": float(params.get("mix", 1)),
        "toneId": source["tone_id"], "activeModelId": source["model_id"],
        "toneJson": json.dumps(tone, ensure_ascii=False),
    }, [("Eq", {"enabled": True, "pre": False}, bands)])


def _knob(db):
    """The plugin stores -24 to +24 dB as 0 to 1."""
    return min(max(db / 48 + 0.5, 0.0), 1.0)


def _equalizers(sounds, eq, notes):
    """Our eq comes after the cab, but the plugin has one EQ inside each block, where the first band is either a
    low cut or a low shelf (and the last a high cut or shelf). So the cuts go on the amp and the rest on the cab.
    The order makes no difference to the sound: neither an EQ nor a cab distorts."""
    cab = sounds[-1]["params"] if sounds[-1]["type"] == "ir" else {}
    low_cut = max(eq.get("low_cut_hz", 20), cab.get("low_cut_hz", 20))
    high_cut = min(eq.get("high_cut_hz", 20000), cab.get("high_cut_hz", 20000))
    cuts = {}
    if low_cut > 20:
        cuts[0] = ("lowcut", low_cut, 0, FLAT_Q)
    if high_cut < 20000:
        cuts[5] = ("highcut", high_cut, 0, FLAT_Q)
    shape = {
        0: ("lowshelf", 100, eq.get("low_shelf_db", 0), FLAT_Q),
        2: ("bell", eq.get("mid_hz", 650), eq.get("mid_db", 0), eq.get("mid_q", 1)),
        5: ("highshelf", 8000, eq.get("high_shelf_db", 0), FLAT_Q),
    }
    if cab:
        per_block = [{} for _ in sounds[:-2]] + [cuts, shape]
    else:  # everything has to fit in the amp's EQ
        for band in cuts:
            if shape[band][2]:
                notes.append(f"{shape[band][0]} left out: the plugin can't combine it with a cut here")
        per_block = [{} for _ in sounds[:-1]] + [{**shape, **cuts}]
    return [_bands(changes) for changes in per_block]


def _bands(changes):
    flat = [("lowshelf", 100, 0, FLAT_Q), ("bell", 250, 0, 1), ("bell", 650, 0, 1), ("bell", 1600, 0, 1),
            ("bell", 3500, 0, 1.4), ("highshelf", 8000, 0, FLAT_Q)]
    return [("Band", {"type": kind, "freqHz": float(hz), "gainDb": float(db), "q": float(q)}, [])
            for kind, hz, db, q in (changes.get(i, band) for i, band in enumerate(flat))]


# --- JUCE's binary format -----------------------------------------------------


def write_tree(tree):
    name, properties, children = tree
    parts = [_text(name), _count(len(properties))]
    parts += [_text(key) + _value(value) for key, value in properties.items()]
    parts.append(_count(len(children)))
    return b"".join(parts + [write_tree(child) for child in children])


def _text(text):
    return text.encode() + b"\0"


def _count(number):
    """How many bytes the number needs, then those bytes, smallest first."""
    size = (number.bit_length() + 7) // 8
    return bytes([size]) + number.to_bytes(size, "little")


def _value(value):
    """Size, then a marker for the type, then the data."""
    if isinstance(value, bool):  # before int: in Python, True is an int
        data = b"\x02" if value else b"\x03"
    elif isinstance(value, int):
        data = b"\x01" + struct.pack("<i", value)
    elif isinstance(value, float):
        data = b"\x04" + struct.pack("<d", value)
    elif isinstance(value, str):
        data = b"\x05" + _text(value)
    else:
        data = b"\x08" + value
    return _count(len(data)) + data
