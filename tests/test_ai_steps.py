import logging
import os
import re
from datetime import datetime
import sys
import unittest
from unittest import mock

# The modules under test live in backend/
sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend"
    ),
)

try:
    import ollama
    from fastapi.testclient import TestClient
    import app
    import event_log
    import messages
    import retry
    import grant_assistant
    from grant_assistant import FollowupError
    from template import new_grant_data
except ImportError:
    app = None

SECRET_PROMPT = "my private grant request about drones"


# Time the test controls: sleeping moves it forward, so a five-minute
# window passes instantly
class FakeTime:

    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


# Stands in for NuExtract: each queued result is returned by one
# attempt, or raised if it is an
# error. It records the time limit each attempt was given.
class FakeExtract:

    def __init__(self, *results):
        self.results = list(results)
        self.timeouts = []
        self.texts = []

    def __call__(self, text, timeout=None):
        self.texts.append(text)
        self.timeouts.append(timeout)
        result = (
            self.results.pop(0)
            if self.results
            else ValueError("no more results")
        )
        if isinstance(result, Exception):
            raise result
        return result


# Stands in for Phi-4's reply step in the same way
class FakeFollowup:

    def __init__(self, *results, judgements=()):
        self.results = list(results)
        self.timeouts = []
        self.judgements = list(judgements)
        self.judged = []
        self.targets = []
        self.stages = []

    def generate_followup(self, captured, targets, stage=None, timeout=None):
        self.timeouts.append(timeout)
        self.targets.append(targets)
        self.stages.append(stage)
        result = (
            self.results.pop(0)
            if self.results
            else FollowupError("no more results")
        )
        if isinstance(result, Exception):
            raise result
        return result

    # Stands in for Phi-4's judging step. Each queued judgement is
    # returned (or raised) by one
    # call; with none queued, every check of every answer is met.
    def judge_fields(self, fields, timeout=None):
        self.judged.append(fields)
        if self.judgements:
            result = self.judgements.pop(0)
            if isinstance(result, Exception):
                raise result
            return result
        return {
            entry["field"]: {check["id"]: True for check in entry["criteria"]}
            for entry in fields
        }


GOOD_FOLLOWUP = {
    "reply": "Thanks, I noted that.",
    "questions": ["1. What problem are you solving?"],
}
GOOD_EXTRACTION = {"intake": {"project_name": "Night Watch"}}


@unittest.skipIf(
    app is None, "the backend packages are not installed (use backend/.venv)"
)
class AiStepTests(unittest.TestCase):

    def setUp(self):
        self.client = TestClient(app.app)
        self.time = FakeTime()

        # Short window so a failing step ends after a few attempts; the
        # delay is the configured one
        # min_attempt_seconds 0 keeps every retry inside the window (the
        # minimum has its own tests)
        settings = {
            "window_seconds": 20,
            "delay_seconds": 5,
            "call_timeout_seconds": 300,
            "min_attempt_seconds": 0,
            "reply_tries": 2,
        }
        patches = [
            mock.patch.dict(app.APP_CONFIG["ai_retry"], settings),
            mock.patch.object(retry, "_now", self.time.clock),
            mock.patch.object(retry, "_pause", self.time.sleep),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

        self.session_id = self.client.get("/api/dossier/current").json()[
            "session_id"
        ]
        self.session = app.SESSIONS.get(self.session_id)
        self.original_assistant = app.ASSISTANT
        self.addCleanup(setattr, app, "ASSISTANT", self.original_assistant)

    # Sends a chat message for the session and returns the reply as a
    # dictionary. The message is
    # processed after the "accepted" reply, so the result is read from
    # the status endpoint (the
    # test client has already run the background work when the post
    # returns).
    def chat(self, text=SECRET_PROMPT):
        response = self.client.post(
            "/api/chat-and-extract",
            json={"message": text, "session_id": self.session_id},
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        if body["state"] == "pending":
            status = self.client.get(
                "/api/chat/status", params={"session_id": self.session_id}
            )
            self.assertEqual(status.status_code, 200)
            body = status.json()
        self.assertEqual(body["state"], "done")
        return body

    # Gives the session an extraction step that behaves as the given
    # results say
    def extraction(self, *results):
        fake = FakeExtract(*results)
        self.session.extractor.extract_information = fake
        return fake

    def test_failing_extraction_retried_until_window_ends_then_fixed_message(
        self,
    ):
        extract = self.extraction(*[ValueError("not json")] * 50)

        reply = self.chat()

        # Attempts at 0, 5, 10 and 15 seconds: no attempt starts once
        # the 20 second window has ended
        self.assertEqual(len(extract.texts), 4)
        self.assertEqual(self.time.sleeps, [5, 5, 5])
        self.assertEqual(
            reply["reply"], messages.extraction_failed("unusable")
        )
        self.assertTrue(reply["failed"])
        self.assertEqual(self.session.extractor.get_data(), new_grant_data())

    def test_every_attempt_gets_same_prompt_and_time_limit_inside_window(
        self,
    ):
        extract = self.extraction(*[TimeoutError("slow")] * 50)

        self.chat()

        self.assertEqual(set(extract.texts), {SECRET_PROMPT})
        self.assertEqual(extract.timeouts, [20, 15, 10, 5])

    def test_a_later_valid_attempt_continues_as_normal(self):
        extract = self.extraction(
            ValueError("not json"), TimeoutError("slow"), GOOD_EXTRACTION
        )
        app.ASSISTANT = FakeFollowup(GOOD_FOLLOWUP)

        reply = self.chat()

        self.assertEqual(len(extract.texts), 3)
        self.assertFalse(reply["failed"])
        self.assertEqual(reply["reply"], GOOD_FOLLOWUP["reply"])
        self.assertEqual(
            self.session.extractor.get_data()["intake"]["project_name"],
            "Night Watch",
        )

    # A message whose only answers were kept by the overwrite guard says
    # so, and how to replace
    # them, instead of "nothing captured"
    def test_a_message_whose_answers_were_all_kept_says_how_to_replace_them(
        self,
    ):
        self.extraction(
            {
                "intake": {
                    "operational_problem": "Searches take three hours",
                    "current_state": "Two old drones",
                }
            },
            {
                "intake": {
                    "operational_problem": "No radio coverage",
                    "current_state": "A wall phone",
                }
            },
        )
        app.ASSISTANT = FakeFollowup(GOOD_FOLLOWUP)
        self.chat()

        reply = self.chat()

        self.assertEqual(
            reply["reply"],
            app.kept_answers_notice(["operational_problem", "current_state"]),
        )
        self.assertIn("If you wanted to replace them", reply["reply"])
        self.assertIn(
            '"Operational problem or need" and "Current state"', reply["reply"]
        )
        self.assertEqual(
            self.session.extractor.get_data()["intake"]["current_state"],
            "Two old drones",
        )

    # A field the last reply asked about (here an operational problem
    # that failed its "effect"
    # check) is replaced by the next message even when that message also
    # changes another stored
    # answer; the other one is kept
    def test_the_answer_to_a_question_replaces_the_stored_answer(self):
        self.extraction(
            {
                "intake": {
                    "requesting_division": "Marine Unit",
                    "project_point_of_contact": "Deputy Lee",
                    "project_name": "Harbor Watch",
                    "request_type": "equipment",
                    "operational_problem": "We need better boats",
                    "current_state": "Two old boats",
                }
            },
            {
                "intake": {
                    "operational_problem": (
                        "Old boats break down, so rescues take hours"
                    ),
                    "current_state": "One old boat",
                }
            },
        )
        app.ASSISTANT = FakeFollowup(
            GOOD_FOLLOWUP,
            GOOD_FOLLOWUP,
            judgements=[
                {
                    "operational_problem": {
                        "specific": True,
                        "effect": False,
                        "evidence": False,
                    },
                    "current_state": {"today": True, "limits": False},
                },
                {
                    "operational_problem": {
                        "specific": True,
                        "effect": True,
                        "evidence": False,
                    }
                },
            ],
        )
        self.chat()
        asked = [
            t["key"]
            for t in app.pick_question_targets(self.session)
            if t["group"] == "intake"
        ]
        self.assertIn("operational_problem", asked)
        self.assertNotIn("current_state", asked)

        reply = self.chat()

        intake = self.session.extractor.get_data()["intake"]
        self.assertEqual(
            intake["operational_problem"],
            "Old boats break down, so rescues take hours",
        )
        self.assertEqual(intake["current_state"], "Two old boats")
        self.assertIn('"Current state" was already saved', reply["reply"])

    # When the message also changed something, the notice follows
    # Phi-4's reply
    def test_the_kept_answers_notice_follows_the_reply(self):
        self.extraction(
            {"intake": {"operational_problem": "Searches take three hours"}},
            {
                "intake": {
                    "operational_problem": "No radio coverage",
                    "current_state": "Two old drones",
                }
            },
        )
        app.ASSISTANT = FakeFollowup(GOOD_FOLLOWUP, GOOD_FOLLOWUP)
        self.chat()

        reply = self.chat()

        self.assertEqual(
            reply["reply"],
            GOOD_FOLLOWUP["reply"]
            + "\n\n"
            + app.kept_answers_notice(["operational_problem"]),
        )
        self.assertIn(
            "If you wanted to replace it, send the new answer in a message of"
            " its own.",
            reply["reply"],
        )

    # When the message held text addressed to the program, the reply
    # says that part was not saved
    def test_the_reply_says_when_instruction_text_was_not_saved(self):
        extractor = self.session.extractor

        def extract(text, timeout=None):
            extractor.last_instruction_found = True
            return {"intake": {"requesting_division": "Marine Unit"}}

        extractor.extract_information = extract
        app.ASSISTANT = FakeFollowup(GOOD_FOLLOWUP)

        reply = self.chat()["reply"]

        self.assertTrue(reply.startswith(GOOD_FOLLOWUP["reply"]))
        self.assertIn(app.INSTRUCTION_NOTICE, reply)

    # A message that only held an instruction gets the notice instead of
    # "nothing captured"
    def test_a_message_that_was_only_an_instruction_gets_the_notice(self):
        extractor = self.session.extractor

        def extract(text, timeout=None):
            extractor.last_instruction_found = True
            return {"intake": {}}

        extractor.extract_information = extract

        self.assertEqual(self.chat()["reply"], app.INSTRUCTION_NOTICE)

    # Every reply tells the page each field's status and checklist, from
    # the readiness config
    def test_the_reply_includes_each_fields_status_and_checklist(self):
        self.extraction(
            {
                "intake": {
                    "project_name": "Night Watch",
                    "current_state": "Two old boats",
                },
                "budget": [
                    {"item_description": "patrol boats", "quantity": 2}
                ],
            }
        )
        app.ASSISTANT = FakeFollowup(
            GOOD_FOLLOWUP,
            judgements=[{"current_state": {"today": True, "limits": False}}],
        )

        status = self.chat()["field_status"]

        # A short field is filled once it has a value and has no checks
        self.assertEqual(
            status["intake"]["project_name"],
            {"required": True, "status": "filled", "checks": []},
        )
        # A judged long answer shows each check's result, required
        # ("must") or optional
        self.assertEqual(status["intake"]["current_state"]["status"], "filled")
        self.assertEqual(
            [
                (c["must"], c["met"])
                for c in status["intake"]["current_state"]["checks"]
            ],
            [(True, True), (False, False)],
        )
        # An empty field's checks are not checked yet
        self.assertEqual(
            status["intake"]["operational_problem"]["status"], "empty"
        )
        self.assertEqual(
            {
                c["met"]
                for c in status["intake"]["operational_problem"]["checks"]
            },
            {None},
        )
        self.assertFalse(status["intake"]["project_description"]["required"])
        # A list item lists the details it needs and which it has
        budget = status["budget"]
        self.assertTrue(budget["required"])
        self.assertEqual(budget["items"][0]["status"], "needs_detail")
        self.assertEqual(
            [(n["met"], n["value"]) for n in budget["items"][0]["requires"]],
            [(True, "patrol boats"), (True, 2), (False, None), (False, None)],
        )
        self.assertEqual(status["partners"]["items"], [])
        self.assertFalse(status["partners"]["required"])

    def test_an_unreachable_ollama_is_not_retried_and_ends_the_step_at_once(
        self,
    ):
        extract = self.extraction(
            ConnectionError("Failed to connect to Ollama"), GOOD_EXTRACTION
        )

        reply = self.chat()

        self.assertEqual(len(extract.texts), 1)
        self.assertEqual(self.time.sleeps, [])
        self.assertEqual(
            reply["reply"], messages.extraction_failed("unreachable")
        )
        self.assertIn("Ollama couldn't be accessed", reply["reply"])
        self.assertTrue(reply["failed"])
        self.assertEqual(self.session.extractor.get_data(), new_grant_data())

    def test_a_missing_model_is_not_retried_either(self):
        extract = self.extraction(
            ollama.ResponseError("model 'x' not found", 404), GOOD_EXTRACTION
        )

        self.chat()

        self.assertEqual(len(extract.texts), 1)

    # The readiness on the page comes from the statuses judged after the
    # extraction: a budget item
    # without a cost earns nothing, and a long answer is complete when
    # Phi-4 finds its checks met
    def test_readiness_uses_the_judged_statuses(self):
        self.extraction(
            {
                "intake": {
                    "project_name": "Night Watch",
                    "operational_problem": "Searches at night take hours",
                },
                "budget": [{"item_description": "thermal drones"}],
            }
        )
        app.ASSISTANT = FakeFollowup(GOOD_FOLLOWUP)

        reply = self.chat()

        statuses = self.session.extractor.get_statuses()
        self.assertEqual(statuses["budget"], ["incomplete"])
        self.assertEqual(statuses["intake"]["operational_problem"], "complete")
        self.assertEqual(reply["readiness"]["score"], 0.18)
        self.assertIn("budget", reply["readiness"]["missing_required"])

    # A vague answer fails a must check, so it is incomplete and earns
    # nothing
    def test_a_vague_long_answer_is_incomplete(self):
        self.extraction(
            {"intake": {"operational_problem": "we need better equipment"}}
        )
        app.ASSISTANT = FakeFollowup(
            GOOD_FOLLOWUP,
            judgements=[
                {
                    "operational_problem": {
                        "specific": False,
                        "effect": False,
                        "evidence": False,
                    }
                },
            ],
        )

        reply = self.chat()

        self.assertEqual(
            self.session.extractor.get_statuses()["intake"][
                "operational_problem"
            ],
            "incomplete",
        )
        self.assertEqual(
            self.session.extractor.get_checks()["operational_problem"][
                "specific"
            ],
            False,
        )
        self.assertEqual(reply["readiness"]["score"], 0)

    # Optional checks (must false) never make an answer incomplete
    def test_an_answer_that_misses_only_optional_checks_is_complete(self):
        self.extraction(
            {
                "intake": {
                    "operational_problem": (
                        "Searches at night take hours because drones lack"
                        " thermal cameras"
                    )
                }
            }
        )
        app.ASSISTANT = FakeFollowup(
            GOOD_FOLLOWUP,
            judgements=[
                {
                    "operational_problem": {
                        "specific": True,
                        "effect": True,
                        "evidence": False,
                    }
                },
            ],
        )

        self.chat()

        self.assertEqual(
            self.session.extractor.get_statuses()["intake"][
                "operational_problem"
            ],
            "complete",
        )

    # Phi-4 judges only the long answers that changed, and never sees
    # the user's prompt
    def test_only_changed_long_answers_are_judged_without_the_prompt(self):
        followup = FakeFollowup(GOOD_FOLLOWUP, GOOD_FOLLOWUP)
        app.ASSISTANT = followup
        self.extraction(
            {"intake": {"current_state": "Two deputies search on foot"}}
        )
        self.chat()
        self.extraction(
            {
                "intake": {
                    "current_state": "Two deputies search on foot",
                    "project_name": "Night Watch",
                    "supporting_data": "47 night searches in 2025",
                }
            }
        )

        self.chat()

        self.assertEqual(
            [
                [entry["field"] for entry in fields]
                for fields in followup.judged
            ],
            [["current_state"], ["supporting_data"]],
        )
        self.assertNotIn(SECRET_PROMPT, str(followup.judged))

    # A failed judgement keeps the information, leaves the answer
    # unjudged (incomplete), writes no
    # new questions, and judges the answer again after the next change
    def test_if_judging_fails_information_kept_and_no_questions_written(
        self,
    ):
        self.session.questions = ["1. An earlier question?"]
        followup = FakeFollowup(
            GOOD_FOLLOWUP, judgements=[*[FollowupError("unusable")] * 50]
        )
        app.ASSISTANT = followup
        self.extraction(
            {"intake": {"current_state": "Two deputies search on foot"}}
        )

        reply = self.chat()

        self.assertTrue(
            reply["reply"].startswith(messages.reply_failed_intro("unusable"))
        )
        self.assertEqual(reply["questions"], ["1. An earlier question?"])
        self.assertEqual(followup.timeouts, [])
        self.assertIsNone(
            self.session.extractor.get_statuses()["intake"]["current_state"]
        )
        self.assertEqual(
            self.session.extractor.get_data()["intake"]["current_state"],
            "Two deputies search on foot",
        )

        followup.judgements = []
        self.extraction({"intake": {"project_name": "Night Watch"}})
        self.chat()

        self.assertEqual(
            self.session.extractor.get_statuses()["intake"]["current_state"],
            "complete",
        )

    # The reply asks about the chosen targets, most important first
    def test_questions_target_what_is_incomplete(self):
        self.extraction(
            {
                "intake": {"requesting_division": "Aviation Section"},
                "budget": [
                    {"item_description": "thermal drones", "unit_cost": 18500}
                ],
            }
        )
        three = {"reply": "Noted.", "questions": ["1. A?", "2. B?", "3. C?"]}
        followup = FakeFollowup(three)
        app.ASSISTANT = followup

        reply = self.chat()

        self.assertEqual(reply["questions"], three["questions"])
        self.assertEqual(
            [target["about"].split(":")[0] for target in followup.targets[0]],
            ["Point of contact", "Project name", "Type of request"],
        )

    def test_the_point_of_contact_question_asks_only_for_a_name(self):
        self.extraction(
            {"intake": {"requesting_division": "Aviation Section"}}
        )
        followup = FakeFollowup(
            {"reply": "Noted.", "questions": ["1. A?", "2. B?", "3. C?"]}
        )
        app.ASSISTANT = followup

        self.chat()

        about = followup.targets[0][0]["about"]
        self.assertTrue(
            about.startswith("Point of contact: nothing has been provided yet")
        )
        self.assertIn("only for the name or job title", about)
        self.assertIn("not for any contact details", about)

    def test_an_item_question_gets_the_item_name_and_what_it_lacks(self):
        for field, rule in app.READINESS_CONFIG["intake"].items():
            if rule["required"]:
                self.session.extractor.get_data()["intake"][field] = "x"
        self.session.extractor.get_data()["goals"] = [
            {"description": "Cut search times", "target_date": "2027-01-01"}
        ]
        self.extraction(
            {
                "budget": [
                    {"item_description": "thermal drones", "unit_cost": 18500}
                ]
            }
        )
        followup = FakeFollowup(
            {"reply": "Noted.", "questions": ["1. A?", "2. B?", "3. C?"]}
        )
        app.ASSISTANT = followup

        self.chat()

        self.assertEqual(
            followup.targets[0][0],
            {
                "about": (
                    'Budget item "thermal drones": still needed: quantity,'
                    ' justification'
                ),
                "name": "thermal drones",
            },
        )

    # Without ask limits, a field is asked about again until it is
    # answered
    def test_an_unanswered_field_is_asked_about_again(self):
        three = {"reply": "Noted.", "questions": ["1. A?", "2. B?", "3. C?"]}
        followup = FakeFollowup(three, three, three)
        app.ASSISTANT = followup
        for name in ["Night Watch", "Sky Watch", "Star Watch"]:
            self.extraction({"intake": {"project_name": name}})
            self.chat()

        asked = [
            [target["about"].split(":")[0] for target in targets]
            for targets in followup.targets
        ]
        self.assertEqual(
            [("Point of contact" in replies) for replies in asked],
            [True, True, True],
        )

    # A message that captures nothing ("I don't know") keeps the earlier
    # questions as they were
    def test_a_message_that_captures_nothing_keeps_the_questions(self):
        self.session.questions = ["1. Name?", "2. Type?"]
        self.extraction({})

        reply = self.chat("I don't know")

        self.assertEqual(reply["questions"], ["1. Name?", "2. Type?"])
        self.assertEqual(
            reply["reply"],
            f"{app.NOTHING_CAPTURED_MESSAGE} {app.PROMPT_INSTRUCTIONS}",
        )

    def test_the_reply_is_told_where_the_request_stands(self):
        followup = FakeFollowup(GOOD_FOLLOWUP)
        app.ASSISTANT = followup
        self.extraction({"intake": {"project_name": "Night Watch"}})

        self.chat()

        self.assertEqual(followup.stages, [grant_assistant.STAGE_ASKING])

    def test_reply_stage(self):
        ready = {"range": "ready", "score": 0.9}
        needs_work = {"range": "needs_work", "score": 0.6}
        target = [{"group": "intake", "key": "supporting_data"}]

        self.assertEqual(
            app.reply_stage(target, ready), grant_assistant.STAGE_OPTIONAL
        )
        self.assertEqual(
            app.reply_stage(target, needs_work), grant_assistant.STAGE_ASKING
        )
        self.assertEqual(
            app.reply_stage([], {"range": "ready", "score": 1}),
            grant_assistant.STAGE_COMPLETE,
        )
        self.assertEqual(
            app.reply_stage([], ready), grant_assistant.STAGE_STOPPED
        )
        self.assertEqual(
            app.reply_stage([], needs_work), grant_assistant.STAGE_STOPPED
        )

    def test_an_unreachable_ollama_in_the_judging_step_is_not_retried(self):
        followup = FakeFollowup(
            GOOD_FOLLOWUP,
            judgements=[ConnectionError("Failed to connect to Ollama")],
        )
        app.ASSISTANT = followup
        self.extraction(
            {"intake": {"current_state": "Two deputies search on foot"}}
        )

        reply = self.chat()

        self.assertEqual(len(followup.judged), 1)
        self.assertTrue(
            reply["reply"].startswith(
                messages.reply_failed_intro("unreachable")
            )
        )

    def test_the_reply_step_is_retried_and_succeeds_on_a_later_attempt(self):
        self.extraction(GOOD_EXTRACTION)
        followup = FakeFollowup(FollowupError("unusable"), GOOD_FOLLOWUP)
        app.ASSISTANT = followup

        reply = self.chat()

        self.assertEqual(len(followup.timeouts), 2)
        self.assertEqual(reply["reply"], GOOD_FOLLOWUP["reply"])
        self.assertEqual(reply["questions"], GOOD_FOLLOWUP["questions"])

    # The earlier questions may ask for what this message just gave, so
    # they are replaced by the
    # program's own questions for what is missing now
    def test_if_reply_fails_information_kept_and_program_asks_own_questions(
        self,
    ):
        self.extraction(GOOD_EXTRACTION)
        self.session.questions = ["1. An earlier question?"]
        app.ASSISTANT = FakeFollowup(*[FollowupError("unusable")] * 50)

        reply = self.chat()

        self.assertTrue(
            reply["reply"].startswith(messages.reply_failed_intro("unusable"))
        )
        targets = app.pick_question_targets(self.session)
        self.assertEqual(
            reply["questions"],
            app.program_questions(targets, self.session.extractor.get_data()),
        )
        self.assertEqual(
            reply["questions"][0],
            "1. "
            + app.READINESS_CONFIG["intake"]["requesting_division"]["ask"],
        )
        self.assertEqual(
            self.session.extractor.get_data()["intake"]["project_name"],
            "Night Watch",
        )

    # After reply_tries unusable answers Phi-4 is not asked again: the
    # questions that passed are
    # kept and the program writes the ones that did not
    def test_after_two_unusable_answers_program_writes_failed_questions(
        self,
    ):
        self.extraction(GOOD_EXTRACTION)
        partial = {
            "reply": "Noted the name.",
            "questions": ["1. Phi-4's good question?", None, None],
        }
        followup = FakeFollowup(*[FollowupError("unusable", partial)] * 5)
        app.ASSISTANT = followup

        reply = self.chat()

        self.assertEqual(len(followup.timeouts), 2)
        self.assertEqual(reply["reply"], "Noted the name.")
        targets = app.pick_question_targets(self.session)
        written = app.program_questions(
            targets, self.session.extractor.get_data()
        )
        self.assertEqual(
            reply["questions"],
            ["1. Phi-4's good question?", written[1], written[2]],
        )

    # Without a usable confirmation the program's own one is used
    def test_without_a_usable_confirmation_the_program_writes_it(self):
        self.extraction(GOOD_EXTRACTION)
        partial = {"reply": None, "questions": [None, None, None]}
        app.ASSISTANT = FakeFollowup(*[FollowupError("unusable", partial)] * 5)

        reply = self.chat()

        self.assertEqual(
            reply["reply"],
            app.build_reply(
                [
                    {
                        "group": "intake",
                        "index": None,
                        "field": "project_name",
                        "new_value": "Night Watch",
                    }
                ]
            ),
        )

    # The program's question for an item lists one short question per
    # missing field, and joins
    # the questions of an entry where either field will do with "Or"
    def test_program_question_for_an_item(self):
        data = {"goals": [{"description": "Cut search times"}]}
        target = {
            "group": "goals",
            "key": 0,
            "kind": "item_fields",
            "fields": [["target_metric", "target_date"]],
            "optional": False,
        }

        self.assertEqual(
            app.program_question(target, data),
            'About "Cut search times": What number or result do you want to'
            ' reach? Or by when?',
        )

    def test_an_unreachable_ollama_in_the_reply_step_is_not_retried(self):
        self.extraction(GOOD_EXTRACTION)
        followup = FakeFollowup(
            ConnectionError("Failed to connect to Ollama"), GOOD_FOLLOWUP
        )
        app.ASSISTANT = followup

        reply = self.chat()

        self.assertEqual(len(followup.timeouts), 1)
        self.assertEqual(self.time.sleeps, [])
        self.assertTrue(
            reply["reply"].startswith(
                messages.reply_failed_intro("unreachable")
            )
        )
        self.assertIn("Ollama couldn't be accessed", reply["reply"])
        self.assertIn("- project name: Night Watch", reply["reply"])

    def test_each_kind_of_extraction_failure_gets_its_own_message(self):
        failures = {
            "unreachable": [ConnectionError("Failed to connect to Ollama")],
            "model_missing": [
                ollama.ResponseError("model 'x' not found", 404)
            ],
            "timeout": [TimeoutError("slow")] * 50,
            "unusable": [ValueError("not json")] * 50,
            "other": [RuntimeError("something else")] * 50,
        }
        replies = {}
        for kind, errors in failures.items():
            with self.subTest(kind=kind):
                self.time.now = 0
                self.extraction(*errors)

                reply = self.chat()

                self.assertEqual(
                    reply["reply"], messages.extraction_failed(kind)
                )
                self.assertTrue(reply["failed"])
                replies[kind] = reply["reply"]

        # Five kinds of failure, five different messages
        self.assertEqual(len(set(replies.values())), 5)

    def test_each_reply_failure_kind_gets_own_message_and_information_kept(
        self,
    ):
        failures = {
            "unreachable": [ConnectionError("Failed to connect to Ollama")],
            "model_missing": [
                ollama.ResponseError("model 'x' not found", 404)
            ],
            "timeout": [TimeoutError("slow")] * 50,
            "unusable": [FollowupError("unusable")] * 50,
        }
        intros = set()
        for kind, errors in failures.items():
            with self.subTest(kind=kind):
                self.time.now = 0
                self.session.extractor.reset()
                self.extraction(GOOD_EXTRACTION)
                app.ASSISTANT = FakeFollowup(*errors)

                reply = self.chat()

                self.assertTrue(
                    reply["reply"].startswith(
                        messages.reply_failed_intro(kind)
                    )
                )
                self.assertIn("- project name: Night Watch", reply["reply"])
                intros.add(reply["reply"].split("\n")[0])

        self.assertEqual(len(intros), 4)

    def test_no_message_shown_to_the_user_contains_the_error_text(self):
        self.extraction(
            ConnectionError("Failed to connect to Ollama at 127.0.0.1:11434")
        )

        reply = self.chat()

        self.assertNotIn("127.0.0.1", reply["reply"])
        self.assertNotIn("Failed to connect", reply["reply"])

    def test_each_kind_of_package_failure_is_passed_to_the_submit_message(
        self,
    ):
        for kind, error in {
            "unreachable": ConnectionError("down"),
            "model_missing": ollama.ResponseError("not found", 404),
            "timeout": TimeoutError("slow"),
            "unusable": ValueError("bad"),
            "other": RuntimeError("bug"),
        }.items():
            with self.subTest(kind=kind):

                class Failing:
                    def generate_section(
                        self, project_data, title, instruction, error=error
                    ):
                        raise error

                app.ASSISTANT = Failing()
                request = {
                    "intake": dict.fromkeys(app.LAYOUT["groups"]["intake"]),
                    "goals": [],
                    "budget": [],
                    "partners": [],
                    "readiness_score": 0.1,
                    "submitted_at": datetime(2026, 11, 14),
                }
                request["intake"]["operational_problem"] = "Drones fall short"

                _, failure_kind = app.generate_package(
                    request, self.session_id
                )

                self.assertEqual(failure_kind, kind)
                self.assertEqual(
                    app.submission_message(
                        "text_failed", 7, None, failure_kind
                    ),
                    messages.package_text_failed(7, kind),
                )

    # With nothing provided, only the suggestions need Phi-4. If Ollama
    # is down they fail, so the
    # package must hold only the submitted information and the failure
    # kind must be reported.
    def test_a_blank_request_with_ollama_down_gets_the_data_only_package(self):
        from io import BytesIO
        from docx import Document

        class Down:
            def generate_section(self, project_data, title, instruction):
                raise AssertionError(
                    "no section has information, so no section should be"
                    " written by the model"
                )

            def generate_suggestions(self, project_data, missing_labels):
                raise ConnectionError("Failed to connect to Ollama")

        app.ASSISTANT = Down()
        request = {
            "intake": dict.fromkeys(app.LAYOUT["groups"]["intake"]),
            "goals": [],
            "budget": [],
            "partners": [],
            "readiness_score": 0.0,
            "submitted_at": datetime(2026, 11, 14),
        }

        with self.assertLogs("grant.events", level="WARNING") as logged:
            package, failure_kind = app.generate_package(
                request, self.session_id
            )

        self.assertEqual(failure_kind, "unreachable")
        text = "\n".join(p.text for p in Document(BytesIO(package)).paragraphs)
        self.assertNotIn("Executive Project Summary", text)
        self.assertIn("Submitted Information", text)
        self.assertIn(
            f"session={self.session_id} user=- event=failure outcome=error"
            " step=package attempt=1 error_type=ConnectionError",
            logged.records[0].getMessage(),
        )

    def test_every_failed_attempt_logged_with_step_attempt_session_and_time(
        self,
    ):
        self.extraction(
            ValueError("not json"),
            TimeoutError("slow"),
            ConnectionError("ollama is down"),
        )

        with self.assertLogs("grant.events", level="WARNING") as logged:
            self.chat()

        # Only the kind of error is written, never what the error said
        lines = [
            record.getMessage()
            for record in logged.records
            if record.levelno == logging.WARNING
        ]
        self.assertEqual(len(lines), 3)
        self.assertIn(
            f"session={self.session_id} user=- event=failure outcome=error"
            " step=extraction attempt=1 error_type=ValueError",
            lines[0],
        )
        self.assertIn(
            "step=extraction attempt=2 error_type=TimeoutError", lines[1]
        )
        self.assertIn("attempt=3 error_type=ConnectionError", lines[2])
        self.assertNotIn("not json", " ".join(lines))

        # The formatted entry also has the time
        formatted = logging.Formatter(event_log.LINE_FORMAT).format(
            logged.records[0]
        )
        self.assertRegex(
            formatted,
            r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} WARNING session=",
        )

    def test_the_log_says_when_a_step_was_given_up_and_why(self):
        self.extraction(ConnectionError("ollama is down"))

        with self.assertLogs("grant.events", level="ERROR") as logged:
            self.chat()

        message = logged.records[-1].getMessage()
        self.assertIn(
            f"session={self.session_id} user=- event=ai_step outcome=gave_up"
            " step=extraction kind=unreachable attempts=1 retried=no",
            message,
        )

    def test_the_log_never_contains_what_the_user_typed(self):
        self.extraction(*[ValueError("not json")] * 50)

        with self.assertLogs("grant.events", level="DEBUG") as logged:
            self.chat()

        self.assertNotIn(
            SECRET_PROMPT,
            " ".join(record.getMessage() for record in logged.records),
        )

    def test_package_generation_is_not_retried_and_is_logged(self):
        calls = []

        class Down:
            def generate_section(self, project_data, title, instruction):
                calls.append(title)
                raise ConnectionError("Failed to connect to Ollama")

        app.ASSISTANT = Down()
        request = {
            "intake": dict.fromkeys(app.LAYOUT["groups"]["intake"]),
            "goals": [],
            "budget": [],
            "partners": [],
            "readiness_score": 0.1,
            "submitted_at": datetime(2026, 11, 14),
        }
        request["intake"]["operational_problem"] = "Drones fall short"

        with self.assertLogs("grant.events", level="WARNING") as logged:
            package, failure_kind = app.generate_package(
                request, self.session_id
            )

        self.assertEqual(failure_kind, "unreachable")
        self.assertEqual(package[:2], b"PK")
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.time.sleeps, [])
        self.assertIn(
            f"session={self.session_id} user=- event=failure outcome=error"
            " step=package attempt=1",
            logged.records[0].getMessage(),
        )

    # A reply that passes the checks is kept as Phi-4 wrote it
    def test_a_usable_reply_is_kept(self):
        self.extraction(GOOD_EXTRACTION)
        app.ASSISTANT = FakeFollowup(GOOD_FOLLOWUP)

        self.assertEqual(self.chat()["reply"], GOOD_FOLLOWUP["reply"])


@unittest.skipIf(
    app is None, "the backend packages are not installed (use backend/.venv)"
)
class FixedErrorTextTests(unittest.TestCase):

    def setUp(self):
        self.client = TestClient(app.app)
        account = app.APP_CONFIG["demo_accounts"][0]
        token = self.client.post(
            "/api/auth/login",
            json={
                "username": account["username"],
                "password": account["password"],
            },
        ).json()["token"]
        self.admin = {"Authorization": f"Bearer {token}"}
        self.secret = "password=hunter2 host=db.internal.example"

    # Makes the database fail with an error whose text must never reach
    # the user
    def break_database(self):
        patch = mock.patch.object(
            app.storage,
            "get_db_connection",
            side_effect=RuntimeError(self.secret),
        )
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_dashboard_failure_gives_fixed_text_not_the_exception(self):
        self.break_database()

        response = self.client.get("/api/dashboard", headers=self.admin)

        self.assertEqual(response.status_code, 500)
        self.assertEqual(
            response.json()["detail"], app.LOAD_REQUESTS_FAILED_MESSAGE
        )
        self.assertNotIn("hunter2", response.text)

    def test_a_download_failure_gives_fixed_text_not_the_exception(self):
        self.break_database()

        response = self.client.get(
            "/api/dashboard/7/package", headers=self.admin
        )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(
            response.json()["detail"], app.DOWNLOAD_FAILED_MESSAGE
        )
        self.assertNotIn("hunter2", response.text)

    def test_submit_without_database_gives_fixed_text_not_the_exception(
        self,
    ):
        session_id = self.client.get("/api/dossier/current").json()[
            "session_id"
        ]
        self.break_database()

        response = self.client.post(
            "/api/submit", json={"session_id": session_id}
        )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(
            response.json()["detail"], app.DATABASE_UNREACHABLE_MESSAGE
        )
        self.assertNotIn("hunter2", response.text)

    def test_the_failure_is_logged_with_its_step_and_session(self):
        session_id = self.client.get("/api/dossier/current").json()[
            "session_id"
        ]
        self.break_database()

        with self.assertLogs("grant.events", level="WARNING") as logged:
            self.client.post("/api/submit", json={"session_id": session_id})

        self.assertIn(
            f"session={session_id} user=- event=failure outcome=error"
            " step=database attempt=1 error_type=RuntimeError",
            logged.records[0].getMessage(),
        )
        self.assertNotIn(
            "hunter2",
            " ".join(record.getMessage() for record in logged.records),
        )

    def test_request_in_wrong_shape_gets_fixed_text_not_field_errors(
        self,
    ):
        for response in [
            self.client.get("/api/submit/status"),
            self.client.post("/api/chat-and-extract", json={"nope": 1}),
            self.client.post("/api/auth/login", json={}),
        ]:
            self.assertEqual(response.status_code, 422)
            self.assertEqual(
                response.json(), {"detail": app.INVALID_REQUEST_MESSAGE}
            )

    def test_the_other_error_texts_are_fixed_too(self):
        # None of these is built from an exception
        for message in [
            app.DATABASE_UNREACHABLE_MESSAGE,
            app.SUBMIT_FAILED_MESSAGE,
            app.LOAD_REQUESTS_FAILED_MESSAGE,
            app.DOWNLOAD_FAILED_MESSAGE,
            app.INVALID_REQUEST_MESSAGE,
            app.EXTRACTION_ERROR_MESSAGE,
            app.SESSION_EXPIRED_MESSAGE,
        ]:
            self.assertFalse(re.search(r"[{}]", message), message)


if __name__ == "__main__":
    unittest.main()
