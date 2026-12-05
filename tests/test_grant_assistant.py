import json
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The modules under test live in backend/
sys.path.insert(0, os.path.join(ROOT, "backend"))

import grant_assistant  # noqa: E402
import output_checks  # noqa: E402 (backend/ is added to the search path first)
from grant_assistant import FollowupError, GrantAssistant  # noqa: E402

GOOD_REPLY = """Thanks! I noted that you are with the Aviation Section.

1. What problem is your team trying to solve?
2) What is the current situation?
3. How much funding are you requesting in total?
"""


# Stands in for the Ollama client. Each queued result is returned by one
# call;
# an exception is raised instead.
class FakeClient:
    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append(kwargs)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return SimpleNamespace(message=SimpleNamespace(content=result))


def make_assistant(*results):
    assistant = GrantAssistant()
    assistant.client = FakeClient(*results)
    return assistant


CAPTURED = ["requesting division: Aviation Section"]
# What the program chose to ask about, as app.describe_target describes
# it
MISSING = [
    {
        "about": "Operational problem or need: nothing has been provided yet",
        "name": None,
    },
    {"about": "Current state: nothing has been provided yet", "name": None},
    {
        "about": "Total funding requested: nothing has been provided yet",
        "name": None,
    },
]


class GenerateFollowupTests(unittest.TestCase):

    # When one question fails, the error keeps the confirmation and the
    # questions that passed
    def test_a_failed_answer_keeps_what_passed(self):
        content = (
            "Thanks! I noted your division.\n\n1. What problem are you trying"
            " to fix?\n2. What is the phone number for the point of contact?"
            "\n3. How much money in total are you"
            " asking for?"
        )

        with self.assertRaises(FollowupError) as caught:
            make_assistant(content).generate_followup(CAPTURED, MISSING)

        self.assertEqual(
            caught.exception.partial,
            {
                "reply": "Thanks! I noted your division.",
                "questions": [
                    "1. What problem are you trying to fix?",
                    None,
                    "3. How much money in total are you asking for?",
                ],
            },
        )

    def test_reply_and_questions_are_split(self):
        followup = make_assistant(GOOD_REPLY).generate_followup(
            CAPTURED, MISSING
        )

        self.assertEqual(
            followup["reply"],
            "Thanks! I noted that you are with the Aviation Section.",
        )
        self.assertEqual(
            followup["questions"],
            [
                "1. What problem is your team trying to solve?",
                "2) What is the current situation?",
                "3. How much funding are you requesting in total?",
            ],
        )

    def test_prompt_has_the_captured_information_and_every_target(self):
        assistant = make_assistant(GOOD_REPLY)
        assistant.generate_followup(CAPTURED, MISSING)

        call = assistant.client.calls[0]
        prompt = call["messages"][0]["content"]
        self.assertEqual(call["model"], "phi4")
        self.assertEqual(len(call["messages"]), 1)
        self.assertIn("- requesting division: Aviation Section", prompt)
        self.assertIn(
            "3. Total funding requested: nothing has been provided yet", prompt
        )
        self.assertIn("exactly 3 questions", prompt)
        self.assertIn("Do not mention a readiness score", prompt)

    def test_extra_questions_are_dropped(self):
        followup = make_assistant(GOOD_REPLY).generate_followup(
            CAPTURED, MISSING[:2]
        )

        self.assertEqual(len(followup["questions"]), 2)

    def test_fewer_questions_than_targets_is_unusable(self):
        with self.assertRaises(FollowupError):
            make_assistant(GOOD_REPLY).generate_followup(
                CAPTURED, MISSING + [MISSING[0]]
            )

    def test_a_question_about_an_item_must_name_it(self):
        targets = [
            {
                "about": (
                    'Budget item "thermal drones": still needed: quantity'
                ),
                "name": "thermal drones",
            }
        ]
        named = (
            "Noted.\n\n1. How many Thermal  Drones do you need? Please mention"
            " the thermal drones by name."
        )
        unnamed = "Noted.\n\n1. How many of them do you need?"

        followup = make_assistant(named).generate_followup(CAPTURED, targets)

        self.assertEqual(len(followup["questions"]), 1)
        with self.assertRaises(FollowupError):
            make_assistant(unnamed).generate_followup(CAPTURED, targets)

    def test_the_prompt_asks_for_simple_questions_without_contact_details(
        self,
    ):
        assistant = make_assistant(GOOD_REPLY)

        assistant.generate_followup(CAPTURED, MISSING)

        prompt = assistant.client.calls[0]["messages"][0]["content"]
        self.assertIn("plain, everyday words", prompt)
        self.assertIn("no more than 15 words", prompt)
        # A long item name the question must repeat does not use up the
        # word limit
        self.assertIn(
            "The name of a goal, budget item or partner in double quotes"
            " does not",
            prompt,
        )
        # Long words that make questions hard to read are named, to be
        # avoided
        self.assertIn("mostly with one or two syllables", prompt)
        self.assertIn("Do not use words like specific, currently", prompt)
        self.assertIn("Never ask for a phone number, email address", prompt)

    def test_the_prompt_asks_for_the_item_name_in_the_question(self):
        targets = [
            {
                "about": (
                    'Budget item "thermal drones": still needed: quantity'
                ),
                "name": "thermal drones",
            }
        ]
        assistant = make_assistant(
            "Noted.\n\n1. How many thermal drones do you need?"
        )

        assistant.generate_followup(CAPTURED, targets)

        prompt = assistant.client.calls[0]["messages"][0]["content"]
        self.assertIn(
            '1. Budget item "thermal drones": still needed: quantity', prompt
        )
        self.assertIn("contain that name exactly as written", prompt)
        # Only goal, budget item and partner names are quoted; no other
        # question quotes or names a field
        self.assertIn(
            "Only the lines about a goal, budget item or partner name an item"
            " in double quotes",
            prompt,
        )
        self.assertIn(
            "No other question may use double quotes, name a field", prompt
        )

    def test_optional_questions_say_the_request_can_be_submitted(self):
        assistant = make_assistant(GOOD_REPLY)

        assistant.generate_followup(
            CAPTURED, MISSING, stage=grant_assistant.STAGE_OPTIONAL
        )

        prompt = assistant.client.calls[0]["messages"][0]["content"]
        self.assertIn("can be submitted with the submit button", prompt)
        self.assertIn("optional", prompt)

    def test_asking_does_not_say_the_request_can_be_submitted(self):
        assistant = make_assistant(GOOD_REPLY)

        assistant.generate_followup(CAPTURED, MISSING)

        self.assertNotIn(
            "already has what it needs",
            assistant.client.calls[0]["messages"][0]["content"],
        )

    def test_stopped_does_not_call_the_request_complete(self):
        assistant = make_assistant("Noted. You can submit whenever you like.")

        followup = assistant.generate_followup(
            CAPTURED, [], stage=grant_assistant.STAGE_STOPPED
        )

        prompt = assistant.client.calls[0]["messages"][0]["content"]
        self.assertEqual(followup["questions"], [])
        self.assertIn("no more questions", prompt)
        self.assertIn("Do not say the request is complete", prompt)
        self.assertNotIn("Nothing is missing", prompt)

    def test_nothing_missing_points_to_the_submit_button(self):
        assistant = make_assistant(
            "Great, I have everything. You can now use the submit button."
        )
        followup = assistant.generate_followup(CAPTURED, [])

        self.assertEqual(followup["questions"], [])
        self.assertIn("submit button", followup["reply"])
        self.assertIn(
            "Nothing is missing",
            assistant.client.calls[0]["messages"][0]["content"],
        )

    def test_a_failed_call_raises_its_own_error(self):
        assistant = make_assistant(TimeoutError("timed out"), GOOD_REPLY)

        with self.assertRaises(TimeoutError):
            assistant.generate_followup(CAPTURED, MISSING)

        # One attempt only: the caller decides whether to try again (see
        # retry.py)
        self.assertEqual(len(assistant.client.calls), 1)

    def test_an_unreachable_ollama_raises_a_connection_error(self):
        assistant = make_assistant(ConnectionError("ollama is down"))

        with self.assertRaises(ConnectionError):
            assistant.generate_followup(CAPTURED, MISSING)

    def test_reply_without_questions_is_unusable_when_something_is_missing(
        self,
    ):
        assistant = make_assistant("Thanks, got it.")

        with self.assertRaises(FollowupError):
            assistant.generate_followup(CAPTURED, MISSING)

    def test_an_empty_reply_is_unusable(self):
        assistant = make_assistant("   ")

        with self.assertRaises(FollowupError):
            assistant.generate_followup(CAPTURED, [])

    def test_questions_without_a_confirmation_are_unusable(self):
        assistant = make_assistant("1. What problem?\n2. What now?")

        with self.assertRaises(FollowupError):
            assistant.generate_followup(CAPTURED, MISSING)

    def test_a_call_with_a_time_limit_uses_its_own_client(self):
        assistant = make_assistant()
        client = mock.MagicMock()
        client.chat.return_value = SimpleNamespace(
            message=SimpleNamespace(content=GOOD_REPLY)
        )

        with mock.patch.object(
            grant_assistant.ollama, "Client", return_value=client
        ) as client_class:
            assistant.generate_followup(CAPTURED, MISSING, timeout=42)

        client_class.assert_called_once_with(timeout=42)
        self.assertEqual(client.chat.call_count, 1)
        self.assertEqual(assistant.client.calls, [])

    def test_history_is_not_used_or_grown(self):
        assistant = make_assistant(GOOD_REPLY, GOOD_REPLY)
        assistant.generate_followup(CAPTURED, MISSING)
        assistant.generate_followup(["project name: Secret"], MISSING)

        self.assertEqual(assistant.history, [])
        self.assertNotIn(
            "Aviation", assistant.client.calls[1]["messages"][0]["content"]
        )


class ExistingFunctionTests(unittest.TestCase):

    def test_the_model_name_can_be_given(self):
        self.assertEqual(GrantAssistant(model="my-model").model, "my-model")
        self.assertEqual(GrantAssistant().model, "phi4")

    def test_existing_helpers_still_work(self):
        assistant = GrantAssistant()

        self.assertEqual(
            assistant.extract_numbered_questions("Intro\n1. One?\n2. Two?"),
            ["1. One?", "2. Two?"],
        )


# Phi-4 judging answers against their checklists
class JudgeFieldsTests(unittest.TestCase):

    FIELDS = [
        {
            "field": "current_state",
            "label": "Current state",
            "value": "Two deputies search on foot.",
            "criteria": [
                {
                    "id": "today",
                    "text": "Describes how the work is done today",
                    "must": True,
                }
            ],
        }
    ]

    def test_the_judgement_is_checked_and_returned(self):
        answer = json.dumps(
            {
                "results": [
                    {
                        "field": "current_state",
                        "check": "today",
                        "met": True,
                        "evidence": "Two deputies search on foot",
                    },
                ]
            }
        )

        results = make_assistant(answer).judge_fields(self.FIELDS)

        self.assertEqual(results, {"current_state": {"today": True}})

    def test_the_call_asks_for_json_at_temperature_zero_with_only_the_answers(
        self,
    ):
        answer = json.dumps(
            {
                "results": [
                    {
                        "field": "current_state",
                        "check": "today",
                        "met": False,
                        "evidence": "",
                    }
                ]
            }
        )
        assistant = make_assistant(answer)

        assistant.judge_fields(self.FIELDS)

        call = assistant.client.calls[0]
        self.assertEqual(call["format"], "json")
        self.assertEqual(call["options"]["temperature"], 0)
        prompt = call["messages"][1]["content"]
        self.assertIn("Two deputies search on foot.", prompt)
        self.assertIn("Describes how the work is done today", prompt)
        self.assertNotIn("weight", prompt)

    def test_an_answer_that_is_not_json_is_refused(self):
        with self.assertRaises(ValueError):
            make_assistant("The answer looks complete.").judge_fields(
                self.FIELDS
            )

    def test_an_answer_with_a_check_missing_is_refused(self):
        with self.assertRaises(output_checks.UnusableOutput):
            make_assistant(json.dumps({"results": []})).judge_fields(
                self.FIELDS
            )


if __name__ == "__main__":
    unittest.main()
