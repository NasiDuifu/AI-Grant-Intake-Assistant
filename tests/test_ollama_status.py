import os
import sys
import unittest

# The modules under test live in backend/
sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend"
    ),
)

import httpx  # noqa: E402 (backend/ is added to the search path first)
import ollama  # noqa: E402 (backend/ is added to the search path first)

import ollama_status  # noqa: E402 (backend/ is added to the search path first)
from grant_assistant import FollowupError  # noqa: E402


class IsUnavailableTests(unittest.TestCase):

    def test_an_unreachable_ollama_is_unavailable(self):
        for error in [
            ConnectionError("Failed to connect to Ollama"),
            ConnectionRefusedError(),
            ConnectionResetError(),
        ]:
            self.assertTrue(ollama_status.is_unavailable(error), repr(error))

    def test_a_missing_model_is_unavailable(self):
        self.assertTrue(
            ollama_status.is_unavailable(
                ollama.ResponseError("model 'phi4' not found", 404)
            )
        )

    def test_other_failures_can_still_be_fixed_by_trying_again(self):
        errors = [
            TimeoutError("timed out"),
            ValueError("not json"),
            RuntimeError("something else"),
            ollama.ResponseError("server error", 500),
            ollama.ResponseError("busy", 503),
        ]
        for error in errors:
            self.assertFalse(ollama_status.is_unavailable(error), repr(error))


class ClassifyTests(unittest.TestCase):

    def test_each_kind_of_error_is_recognised(self):
        cases = {
            "unreachable": [
                ConnectionError("Failed to connect"),
                ConnectionRefusedError(),
            ],
            "model_missing": [
                ollama.ResponseError("model 'x' not found", 404)
            ],
            "timeout": [
                TimeoutError("slow"),
                httpx.ReadTimeout("slow"),
                httpx.ConnectTimeout("slow"),
            ],
            "unusable": [
                ValueError("bad"),
                json_error(),
                FollowupError("no questions"),
            ],
            "other": [
                RuntimeError("bug"),
                ollama.ResponseError("server error", 500),
                KeyError("x"),
                None,
            ],
        }
        for kind, errors in cases.items():
            for error in errors:
                self.assertEqual(
                    ollama_status.classify(error), kind, repr(error)
                )

    def test_every_kind_it_can_return_is_listed(self):
        results = {
            ollama_status.classify(error)
            for error in [
                ConnectionError(),
                ollama.ResponseError("x", 404),
                TimeoutError(),
                ValueError(),
                RuntimeError(),
            ]
        }

        self.assertEqual(results, set(ollama_status.KINDS))


# An error like the one json.loads raises for text that is not JSON
def json_error():
    import json

    try:
        json.loads("not json")
    except json.JSONDecodeError as error:
        return error


if __name__ == "__main__":
    unittest.main()
