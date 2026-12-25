"""Preset files, checked by reading them back. The reader is tested on the plugin's own factory presets."""

import json
import struct
import tempfile
import unittest
from pathlib import Path

from tests.test_formats import example
from wizard.formats import check_chain
from wizard.preset import build_preset, free_name, install, write_tree

FACTORY = Path(__file__).resolve().parents[2] / "resources" / "factory-presets"


class Reader:
    def __init__(self, data):
        self.data, self.at = data, 0

    def take(self, size):
        self.at += size
        return self.data[self.at - size:self.at]

    def count(self):
        return int.from_bytes(self.take(self.take(1)[0]), "little")

    def text(self):
        text = self.take(self.data.index(0, self.at) - self.at).decode()
        self.at += 1
        return text

    def value(self):
        data = self.take(self.count())
        return {1: lambda d: struct.unpack("<i", d)[0], 2: lambda d: True, 3: lambda d: False,
                4: lambda d: struct.unpack("<d", d)[0], 5: lambda d: d[:-1].decode(), 8: bytes}[data[0]](data[1:])

    def tree(self):
        name = self.text()
        properties = {self.text(): self.value() for _ in range(self.count())}
        return name, properties, [self.tree() for _ in range(self.count())]


def read_preset(data):
    """Returns (header tree, body tree)."""
    size = struct.unpack("<i", data[4:8])[0]
    header, body = Reader(data[8:8 + size]), Reader(data[8 + size:])
    trees = header.tree(), body.tree()
    assert data[:4] == b"T3KH" and header.at == size and body.at == len(body.data)
    return trees


class FormatTests(unittest.TestCase):
    def test_factory_presets_survive_a_round_trip(self):
        paths = list(FACTORY.glob("*.t3kpreset"))
        self.assertTrue(paths)
        for path in paths:
            with self.subTest(path.name):
                data = path.read_bytes()
                header, body = read_preset(data)
                self.assertTrue(write_tree(header) == data[8:8 + len(write_tree(header))])
                self.assertTrue(data.endswith(write_tree(body)))  # assertEqual would print megabytes


class PresetTests(unittest.TestCase):
    def setUp(self):
        self.chain = example("karnivool-faithful.chain.json")
        self.captures = {model: {"id": tone, "title": "Tone ✨", "models": [{"id": model, "model_url": "https://x"}]}
                         for tone, model in [(1, 11), (2, 22), (3, 33)]}

    def build(self):
        chain, _ = check_chain(self.chain)
        data, self.notes = build_preset(chain, self.captures)
        self.header, body = read_preset(data)
        snapshot, params = body[2]
        self.blocks = [block[1] for block in snapshot[2][0][2]]
        self.eqs = [[tuple(band[1].values()) for band in block[2][0][2]] for block in snapshot[2][0][2]]
        self.params = {param[1]["id"]: param[1]["value"] for param in params[2]}

    def set_eq(self, **params):
        self.chain["blocks"][4]["params"] = params

    def test_blocks(self):
        self.build()
        self.assertEqual([(b["type"], b["toneId"], b["activeModelId"]) for b in self.blocks],
                         [("nam", 1, 11), ("nam", 2, 22), ("ir", 3, 33)])
        self.assertEqual(json.loads(self.blocks[1]["toneJson"]), self.captures[22])
        self.captures[22]["description"] = "long"  # not needed, so not kept
        self.build()
        self.assertNotIn("description", self.blocks[1]["toneJson"])
        self.assertEqual(self.header[1]["name"], self.chain["name"])
        self.assertEqual(self.notes, ["reverb left out: the plugin can't do it yet"])

    def test_levels(self):
        self.chain["blocks"][2]["params"] = {"input_db": -12, "output_db": 24}
        self.chain["output_db"] = 6
        self.build()
        self.assertEqual((self.blocks[1]["inputGain"], self.blocks[1]["outputGain"]), (0.25, 1.0))
        self.assertAlmostEqual(self.blocks[2]["outputGain"], 0.5 + 8 / 48)
        self.assertEqual(self.params["outputLevel"], 0.625)

    def test_gate(self):
        self.build()
        self.assertEqual((self.params["gateEnabled"], self.params["gateThreshold"], self.params["gateRelease"]),
                         (1, -55, 50))
        del self.chain["blocks"][0]
        self.build()
        self.assertEqual(self.params["gateEnabled"], 0)  # the plugin's default is on

    def test_eq_is_shared_by_amp_and_cab(self):
        self.set_eq(low_cut_hz=90, low_shelf_db=-2, mid_hz=700, mid_db=3, high_cut_hz=9000)
        self.chain["blocks"][3]["params"] = {"high_cut_hz": 8000}  # the cab's own, lower cut wins
        self.build()
        _, amp, cab = self.eqs
        self.assertEqual((amp[0][:2], amp[5][:2]), (("lowcut", 90), ("highcut", 8000)))
        self.assertEqual((cab[0], cab[2]), (("lowshelf", 100, -2, 0.71), ("bell", 700, 3, 0.9)))
        self.assertEqual(len(self.notes), 1)  # only the reverb

    def test_eq_without_a_cab(self):
        self.set_eq(low_cut_hz=90, low_shelf_db=-2, high_shelf_db=1)
        del self.chain["blocks"][3]
        self.build()
        self.assertEqual((self.eqs[1][0][0], self.eqs[1][5]), ("lowcut", ("highshelf", 8000, 1, 0.71)))
        self.assertIn("lowshelf left out", self.notes[1])

    def test_no_eq_is_flat(self):
        del self.chain["blocks"][4]
        self.build()
        for bands in self.eqs:
            self.assertEqual([(band[0], band[2]) for band in bands],
                             [("lowshelf", 0)] + [("bell", 0)] * 4 + [("highshelf", 0)])


class InstallTests(unittest.TestCase):
    def test_names_inside_the_files_stay_unique(self):
        chain = {**check_chain(example("karnivool-faithful.chain.json"))[0], "name": "My Tone"}
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            data, _ = build_preset(chain, {model: {"id": 1, "models": []} for model in (11, 22, 33)})
            (folder / "renamed by hand.t3kpreset").write_bytes(data)
            self.assertEqual(free_name(folder, "my tone"), "my tone 2")
            self.assertEqual(free_name(folder, "My"), "My")

    def test_existing_presets_are_never_replaced(self):
        with tempfile.TemporaryDirectory() as folder:
            mine = Path(folder) / "My-Tone.t3kpreset"
            mine.write_bytes(b"mine")
            self.assertEqual(install(Path(folder), "My/Tone", b"new").name, "My-Tone 2.t3kpreset")
            self.assertEqual(install(Path(folder), "../..", b"new").parent, Path(folder))
            self.assertEqual(mine.read_bytes(), b"mine")


if __name__ == "__main__":
    unittest.main()
