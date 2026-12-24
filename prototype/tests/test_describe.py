"""Prompt to descriptor, with made-up Gemini replies. No network."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from tests.test_formats import example
from tests.test_t3k import FakeSend, reply
from wizard.describe import describe
from wizard.formats import REGISTRY, FormatError
from wizard.gemini import AiError, Gemini


def answer(text, status="completed"):
    return reply(body={
        "status": status,
        "steps": [{"type": "thought", "signature": "x"},
                  {"type": "model_output", "content": [{"type": "text", "text": text}]}],
        "usage": {"total_input_tokens": 1000, "total_output_tokens": 400, "total_thought_tokens": 50}})


class DescribeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.log = Path(folder.name) / "logs" / "usage.jsonl"
        self.tone = example("karnivool.tone.json")

    def describe(self, *replies):
        self.send, self.waits = FakeSend(*replies), []
        self.bodies = []

        def send(url, headers, data):
            self.bodies.append(json.loads(data))
            return self.send(url, headers)

        with contextlib.redirect_stderr(io.StringIO()):
            return describe("karnivool rhythm", Gemini("secret", "some-model", send, self.waits.append), self.log)

    def test_request_and_answer(self):
        self.assertEqual(self.describe(answer(json.dumps(self.tone))), (self.tone, []))
        url, headers, _ = self.send.requests[0]
        self.assertNotIn("secret", url)
        self.assertEqual(headers["x-goog-api-key"], "secret")
        body = self.bodies[0]
        self.assertEqual((body["model"], body["input"], body["store"]), ("some-model", "karnivool rhythm", False))
        self.assertNotIn("{{", body["system_instruction"])
        for effect in REGISTRY["effects"].values():
            for param in effect["params"]:
                self.assertIn(param, body["system_instruction"])

    def test_usage_is_logged_without_the_prompt(self):
        self.describe(answer(json.dumps(self.tone)))
        entry = json.loads(self.log.read_text())
        self.assertEqual((entry["model"], entry["input_tokens"], entry["output_tokens"]), ("some-model", 1000, 450))
        self.assertNotIn("karnivool", self.log.read_text())

    def test_broken_answer_is_repaired_once(self):
        two = {**self.tone, "candidates": self.tone["candidates"][:2]}
        for broken, problem in [("{oops", "not valid JSON"), (json.dumps(two), "exactly 3"), ("{}", "'target'")]:
            with self.subTest(problem):
                self.assertEqual(self.describe(answer(broken), answer(json.dumps(self.tone)))[0], self.tone)
                self.assertIn(problem, self.bodies[1]["input"])
                with self.assertRaises(FormatError):
                    self.describe(answer(broken), answer(broken))

    def test_busy_is_retried_then_reported(self):
        self.describe(reply(503), reply(429), answer(json.dumps(self.tone)))
        self.assertEqual(self.waits, [5, 15])
        with self.assertRaisesRegex(AiError, "429.*quota"):
            self.describe(*[reply(429, {"error": {"message": "Daily quota used up"}})] * 3)

    def test_malformed_key_is_not_shown(self):
        with self.assertRaises(AiError) as caught:
            Gemini("sec\nret")
        self.assertNotIn("sec", str(caught.exception))

    def test_errors_are_explained(self):
        for response, message in [(reply(404, {"error": {"message": "Model not found"}}), "Model not found"),
                                  (reply(0), "online"), (answer("{", status="incomplete"), "didn't finish")]:
            with self.assertRaisesRegex(AiError, message):
                self.describe(response)
            self.assertEqual(len(self.bodies), 1)


if __name__ == "__main__":
    unittest.main()
