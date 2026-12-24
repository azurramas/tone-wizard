"""The schemas, the effect registry and the clamping, using the Karnivool examples in schema/examples."""

import copy
import json
import unittest

from jsonschema import Draft202012Validator

from wizard.formats import REGISTRY, SCHEMA_DIR, FormatError, check_chain, check_descriptor


def example(name):
    return json.loads((SCHEMA_DIR / "examples" / name).read_text(encoding="utf-8"))


class SchemaFileTests(unittest.TestCase):
    def test_schemas_are_valid(self):
        for path in SCHEMA_DIR.glob("*.schema.json"):
            Draft202012Validator.check_schema(json.loads(path.read_text(encoding="utf-8")))

    def test_defaults_are_in_range(self):
        for name, entry in {**REGISTRY["effects"], **REGISTRY["captures"]}.items():
            for param, spec in entry["params"].items():
                with self.subTest(f"{name}.{param}"):
                    self.assertLess(spec["min"], spec["max"])
                    self.assertTrue(spec["min"] <= spec["default"] <= spec["max"])


class DescriptorTests(unittest.TestCase):
    def setUp(self):
        self.tone = example("karnivool.tone.json")
        self.first = self.tone["candidates"][0]

    def assertProblem(self, text):
        with self.assertRaises(FormatError) as caught:
            check_descriptor(self.tone)
        self.assertIn(text, "\n".join(caught.exception.problems))

    def test_example_passes_unchanged(self):
        self.assertEqual(check_descriptor(self.tone), (self.tone, []))

    def test_params_are_fixed_with_a_warning(self):
        self.first["effects"] = [{"type": "eq", "params": {"mid_db": 40, "sparkle": 3}}]
        before = copy.deepcopy(self.tone)
        fixed, warnings = check_descriptor(self.tone)
        self.assertEqual(fixed["candidates"][0]["effects"][0]["params"], {"mid_db": 15})
        self.assertEqual(warnings, [
            "candidates[0].effects[0].mid_db: 40 changed to 15 (allowed -15 to 15)",
            "candidates[0].effects[0].sparkle: unknown param, ignored",
        ])
        self.assertEqual(self.tone, before)  # the input isn't modified

    def test_unknown_effect(self):
        self.first["effects"][0]["type"] = "flanger"
        self.assertProblem("candidates[0].effects[0]: unknown type 'flanger', use one of: gate, comp")

    def test_captures_are_not_effects(self):
        self.first["effects"][0]["type"] = "nam"
        self.assertProblem("unknown type 'nam'")

    def test_ai_cannot_supply_ids(self):
        self.first["amp"]["tone_id"] = 123
        self.assertProblem("candidates[0].amp")

    def test_every_problem_is_listed(self):
        del self.tone["target"]["instrument"]
        self.first["amp"]["gain"] = "brutal"
        self.assertProblem("'instrument' is a required property")
        self.assertProblem("'brutal' is not one of")

    def test_not_an_object(self):
        self.tone = ["nonsense"]
        self.assertProblem("is not of type 'object'")


class ChainTests(unittest.TestCase):
    def setUp(self):
        self.chain = example("karnivool-faithful.chain.json")
        self.amp = self.chain["blocks"][2]

    def test_example_passes_unchanged(self):
        self.assertEqual(check_chain(self.chain), (self.chain, []))

    def test_missing_params_get_defaults(self):
        self.amp["params"] = {"input_db": -3}
        del self.chain["output_db"]
        fixed, warnings = check_chain(self.chain)
        self.assertEqual(fixed["blocks"][2]["params"], {"input_db": -3, "output_db": 0})
        self.assertEqual(fixed["output_db"], 0)
        self.assertEqual(warnings, [])

    def test_extreme_numbers(self):
        self.amp["params"] = {"input_db": float("-inf"), "output_db": float("nan")}
        self.chain["output_db"] = 10**400
        fixed, warnings = check_chain(self.chain)
        self.assertEqual(fixed["blocks"][2]["params"], {"input_db": -24, "output_db": 0})
        self.assertEqual(fixed["output_db"], 24)
        self.assertEqual(len(warnings), 3)

    def test_local_source(self):
        self.amp["source"] = {"kind": "local", "path": "amps/5150.nam"}
        self.assertEqual(check_chain(self.chain)[1], [])

    def test_broken_blocks_are_rejected(self):
        gate, nam = self.chain["blocks"][0], self.amp
        for name, block in {
            "nam without source": {k: v for k, v in nam.items() if k != "source"},
            "nam without role": {k: v for k, v in nam.items() if k != "role"},
            "effect with source": {**gate, "source": nam["source"]},
            "effect with role": {**gate, "role": "amp"},
            "unknown type": {**gate, "type": "flanger"},
            "tone3000 without model": {**nam, "source": {"kind": "tone3000", "tone_id": 1}},
            "local with an ID": {**nam, "source": {"kind": "local", "path": "a.nam", "tone_id": 1}},
            "text as a number": {**gate, "params": {"threshold_db": "-55"}},
        }.items():
            with self.subTest(name), self.assertRaises(FormatError):
                check_chain({**self.chain, "blocks": [block]})


if __name__ == "__main__":
    unittest.main()
