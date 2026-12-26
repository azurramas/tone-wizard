"""The rigs in schema/examples/rig-cases.json, which the C++ version (test/src/rig_tests.cpp) must turn into the same
chain and gate. After changing the conversion on purpose, rewrite the expected results and review the diff:

    cd prototype && .venv/bin/python -m tests.test_rig_cases
"""

import json
import unittest

from tests.test_preset import read_preset
from wizard.formats import SCHEMA_DIR, check_chain
from wizard.preset import build_preset

PATH = SCHEMA_DIR / "examples" / "rig-cases.json"


def convert(case, captures):
    chain, warnings = check_chain(case["chain"])
    data, notes = build_preset(chain, {capture["models"][0]["id"]: capture for capture in captures})
    snapshot, params = read_preset(data)[1][2]
    blocks = []
    for _, properties, (eq,) in snapshot[2][0][2]:
        del properties["id"]  # random
        properties["toneJson"] = json.loads(properties["toneJson"])
        blocks.append({**properties, "eq": [band[1] for band in eq[2]]})
    params = {param[1]["id"]: param[1]["value"] for param in params[2]}
    gate = {"threshold": params["gateThreshold"], "release": params["gateRelease"]} if params["gateEnabled"] else None
    return {"blocks": blocks, "gate": gate, "notes": notes, "warnings": len(warnings)}


class RigCaseTests(unittest.TestCase):
    def test_expected_results(self):
        data = json.loads(PATH.read_text(encoding="utf-8"))
        for case in data["cases"]:
            with self.subTest(case["name"]):
                self.assertEqual(convert(case, data["captures"]), case["expected"])


if __name__ == "__main__":
    content = json.loads(PATH.read_text(encoding="utf-8"))
    for case in content["cases"]:
        case["expected"] = convert(case, content["captures"])
    PATH.write_text(json.dumps(content, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
