import json
import os
import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

runpy.run_path(str(Path(__file__).with_name("_bootstrap.py")))

from app.workers_ai import ask_json

ACCOUNT = "0" * 32


def _answer(text, status="completed"):
    return httpx.Response(
        200,
        request=httpx.Request("POST", "https://api.cloudflare.com"),
        json={
            "status": status,
            "output": [
                {"type": "reasoning", "content": [{"type": "reasoning_text", "text": "hmm"}]},
                {"type": "message", "content": [{"type": "output_text", "text": text}]},
            ],
        },
    )


class AskJsonTestCase(unittest.TestCase):
    def _ask(self, response, environment=None):
        environment = environment or {"CF_ACCOUNT_ID": ACCOUNT, "CF_WORKERS_AI_TOKEN": "token"}

        with (
            patch.dict(os.environ, environment, clear=True),
            patch("app.workers_ai.httpx.post", return_value=response) as self.post,
        ):
            return ask_json("guide", "stories", max_output_tokens=100, effort="medium")

    def test_returns_the_object_without_the_reasoning(self):
        self.assertEqual(self._ask(_answer('{"a": 1}')), {"a": 1})
        self.assertEqual(self._ask(_answer('```json\n{"a": 1}\n```')), {"a": 1})

        sent = self.post.call_args.kwargs["json"]
        self.assertEqual((sent["instructions"], sent["input"]), ("guide", "stories"))
        self.assertEqual(sent["reasoning"], {"effort": "medium"})
        self.assertIn(ACCOUNT, self.post.call_args.args[0])

    def test_unusable_answers_are_errors(self):
        for response in (_answer("{}", "incomplete"), _answer("[1]"), _answer("not json")):
            with self.subTest(response=response), self.assertRaises(ValueError):
                self._ask(response)

        refused = httpx.Response(429, request=httpx.Request("POST", "https://api.cloudflare.com"))
        with self.assertRaises(httpx.HTTPStatusError):
            self._ask(refused)

    def test_nothing_is_sent_without_credentials(self):
        for account, token in (("", "token"), (ACCOUNT, ""), ("../other", "token")):
            with self.subTest(account=account), self.assertRaisesRegex(ValueError, "configure"):
                self._ask(
                    _answer(json.dumps({})),
                    {"CF_ACCOUNT_ID": account, "CF_WORKERS_AI_TOKEN": token},
                )
            self.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
