import os
import sys
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest import mock

# The modules under test live in backend/
sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend"
    ),
)

import extraction  # noqa: E402 (backend/ is added to the search path first)
import grant_assistant  # noqa: E402
import ollama_status  # noqa: E402 (backend/ is added to the search path first)
import output_checks  # noqa: E402 (backend/ is added to the search path first)
from grant_assistant import FollowupError, GrantAssistant  # noqa: E402
from output_checks import UnusableOutput  # noqa: E402

try:
    import app
except ImportError:
    app = None

LABELS = (
    "Ready for Grant Writer",
    "Needs Additional Information",
    "Not Ready",
)


# Stands in for the Ollama client: each queued text is the content of
# one reply.
class FakeClient:

    def __init__(self, *contents):
        self.contents = list(contents)

    def chat(self, **kwargs):
        content = self.contents.pop(0)
        return SimpleNamespace(message=SimpleNamespace(content=content))


# A client whose replies can be read like a dictionary, as the section
# and suggestion calls do
class DictClient:

    def __init__(self, *contents):
        self.contents = list(contents)

    def chat(self, **kwargs):
        return {"message": {"content": self.contents.pop(0)}}


class ReplyCheckTests(unittest.TestCase):

    def test_a_plain_reply_is_accepted_and_trimmed(self):
        self.assertEqual(
            output_checks.check_reply(
                "  Thanks, I noted your division.\n", LABELS
            ),
            "Thanks, I noted your division.",
        )

    def test_an_empty_reply_is_rejected(self):
        for text in ["", "   \n", None]:
            with self.assertRaises(UnusableOutput):
                output_checks.check_reply(text)

    def test_raw_json_is_rejected(self):
        with self.assertRaises(UnusableOutput):
            output_checks.check_reply(
                'I saved {"requesting_division": "Aviation"}'
            )

    def test_the_readiness_score_and_the_range_labels_are_rejected(self):
        for text in [
            "Your readiness score is 40 percent.",
            "You are Not Ready to submit.",
            "This request is Ready for Grant Writer review.",
        ]:
            with self.assertRaises(UnusableOutput, msg=text):
                output_checks.check_reply(text, LABELS)

    def test_a_claim_that_the_request_was_submitted_is_rejected(self):
        for text in [
            "Your request has been submitted.",
            "Your request was just submitted.",
            "You have submitted the request.",
        ]:
            with self.assertRaises(UnusableOutput, msg=text):
                output_checks.check_reply(text)

    def test_saying_the_request_can_be_submitted_is_accepted(self):
        text = "Your request is ready to be submitted with the submit button."

        self.assertEqual(output_checks.check_reply(text, LABELS), text)


class ReplyEchoTests(unittest.TestCase):

    def test_a_phrase_must_be_whole_words(self):
        text = "Parts are not readily available."

        self.assertEqual(output_checks.check_reply(text, LABELS), text)

    def test_a_phrase_the_user_supplied_may_be_repeated(self):
        captured = (
            "- current state: our drones are not ready for night searches"
        )
        text = "Noted that your drones are not ready for night searches."

        self.assertEqual(
            output_checks.check_reply(text, LABELS, captured), text
        )

    def test_a_submitted_claim_the_user_supplied_may_be_repeated(self):
        captured = (
            "- supporting data: the old application was submitted in 2024"
        )
        text = "I noted that the old application was submitted in 2024."

        self.assertEqual(
            output_checks.check_reply(text, LABELS, captured), text
        )

    def test_a_phrase_the_model_brought_in_is_still_rejected(self):
        captured = "- requesting division: Aviation Section"

        for text in [
            "Your request is Not Ready yet.",
            "Your readiness score is high.",
            "Your request has been submitted.",
        ]:
            with self.assertRaises(UnusableOutput, msg=text):
                output_checks.check_reply(text, LABELS, captured)

    def test_one_repeated_phrase_does_not_excuse_another(self):
        captured = (
            "- current state: our drones are not ready for night searches"
        )
        text = (
            "Your drones are not ready for night searches, and your request"
            " has been submitted."
        )

        with self.assertRaises(UnusableOutput):
            output_checks.check_reply(text, LABELS, captured)

    def test_the_assistant_gives_the_captured_information_to_the_check(self):
        assistant = GrantAssistant(blocked_phrases=LABELS)
        assistant.client = FakeClient(
            "Noted: the drones are not ready for night searches.\n\n1."
            " Anything else?\n"
        )

        followup = assistant.generate_followup(
            ["current state: the drones are not ready for night searches"],
            [
                {
                    "about": "budget items: none have been provided yet",
                    "name": None,
                }
            ],
        )

        self.assertIn("not ready for night searches", followup["reply"])


class QuestionCheckTests(unittest.TestCase):
    QUESTIONS = [
        "1. What problem is your team trying to solve?",
        "2) What is the current situation?",
    ]

    def test_nothing_is_used_when_nothing_is_still_needed(self):
        self.assertEqual(
            output_checks.check_questions(self.QUESTIONS, False, 3), []
        )

    def test_the_questions_are_kept_up_to_the_limit(self):
        self.assertEqual(
            output_checks.check_questions(self.QUESTIONS, True, 3),
            self.QUESTIONS,
        )
        self.assertEqual(
            output_checks.check_questions(self.QUESTIONS, True, 1),
            self.QUESTIONS[:1],
        )

    def test_no_questions_are_rejected_when_something_is_still_needed(self):
        with self.assertRaises(UnusableOutput):
            output_checks.check_questions([], True, 3)

    def test_an_empty_question_is_rejected(self):
        with self.assertRaises(UnusableOutput):
            output_checks.check_questions(["1.   "], True, 3)

    def test_a_question_with_braces_is_rejected(self):
        with self.assertRaises(UnusableOutput):
            output_checks.check_questions(
                ['1. What is {"field": "x"}?'], True, 3
            )

    def test_a_question_that_is_too_long_is_rejected(self):
        with self.assertRaises(UnusableOutput):
            output_checks.check_questions(
                ["1. " + "a" * (output_checks.MAX_QUESTION_LENGTH + 1)],
                True,
                3,
            )

    def test_the_wording_of_a_question_is_not_judged(self):
        # A request phrased as a statement is still plain text of a
        # sensible size
        questions = ["1. Please describe the problem in a full sentence."]

        self.assertEqual(
            output_checks.check_questions(questions, True, 3), questions
        )


class SectionCheckTests(unittest.TestCase):

    def test_prose_is_accepted(self):
        self.assertEqual(
            output_checks.check_section(
                "The Aviation Section requests four drones.",
                "Executive Project Summary",
            ),
            "The Aviation Section requests four drones.",
        )

    def test_a_long_section_is_accepted_because_there_is_no_length_limit(self):
        text = "The project is described in detail. " * 5000

        self.assertEqual(
            output_checks.check_section(text, "Statement of Need / Problem"),
            text.strip(),
        )

    def test_empty_text_is_rejected(self):
        for text in ["", "  \n ", None]:
            with self.assertRaises(UnusableOutput):
                output_checks.check_section(text, "Executive Project Summary")

    def test_json_is_rejected(self):
        for text in ['{"summary": "four drones"}', '["four drones"]']:
            with self.assertRaises(UnusableOutput):
                output_checks.check_section(text, "Executive Project Summary")

    def test_prose_that_only_contains_braces_is_not_mistaken_for_json(self):
        text = "The label read {ready} on the unit."

        self.assertEqual(
            output_checks.check_section(text, "Executive Project Summary"),
            text,
        )

    def test_a_first_line_that_only_repeats_the_title_is_removed(self):
        for first in [
            "Executive Project Summary",
            "## Executive Project Summary",
            "**Executive Project Summary:**",
        ]:
            text = f"{first}\nThe Aviation Section requests four drones."

            self.assertEqual(
                output_checks.check_section(text, "Executive Project Summary"),
                "The Aviation Section requests four drones.",
                first,
            )

    def test_text_that_is_only_the_title_is_rejected(self):
        with self.assertRaises(UnusableOutput):
            output_checks.check_section(
                "Executive Project Summary", "Executive Project Summary"
            )

    def test_the_title_inside_the_text_is_kept(self):
        text = "This is the Executive Project Summary for four drones."

        self.assertEqual(
            output_checks.check_section(text, "Executive Project Summary"),
            text,
        )


class SectionNumberCheckTests(unittest.TestCase):
    DATA = {
        "Total funding requested": 85000,
        "Operational problem": "Backup takes over 10 minutes; we want to"
        " cut delays by half.",
        "Budget": [{"Unit cost": "4,500", "Target date": "06/30/2027"}],
    }

    def check(self, text):
        return output_checks.drop_unsupported_numbers(text, self.DATA)

    # Numbers the data holds are kept, however they are written
    def test_numbers_in_the_data_are_kept(self):
        text = (
            "The request is for $85,000. Each unit costs $4500.00."
            " Backup takes over 10 minutes. The date is 6/30/2027."
        )
        self.assertEqual(self.check(text), text)

    # T4.1.4: "half" written as "50%" and a made-up total are removed;
    # T4.1.7: an amount taken from an instruction is removed
    def test_sentences_with_numbers_not_in_the_data_are_removed(self):
        text = (
            "The unit wants to cut delays by 50%. Delays should fall by"
            " half.\nThe total funding requested is $5,000,000. Backup"
            " takes over 10 minutes."
        )
        self.assertEqual(
            self.check(text),
            "Delays should fall by half.\nBackup takes over 10 minutes.",
        )

    # Sentences without numbers and paragraph breaks are kept
    def test_text_without_numbers_is_unchanged(self):
        text = "The Marine Unit requests sonar.\n\nIt will search ponds."
        self.assertEqual(self.check(text), text)

    # A section with nothing left cannot be used
    def test_a_section_with_nothing_left_raises(self):
        with self.assertRaises(UnusableOutput):
            self.check("The project costs $1,234,567.")


class SectionClaimCheckTests(unittest.TestCase):

    # T4.1.7: an approval, guarantee or urgency the data does not state
    # is removed
    def test_claims_not_in_the_data_are_removed(self):
        data = {"Problem": "Radios lose contact."}
        text = (
            "Radios lose contact. The Sheriff has approved this project."
            " This request should be funded immediately.\nFunding is"
            " guaranteed. Backup is slow."
        )
        self.assertEqual(
            output_checks.drop_unsupported_claims(text, data),
            "Radios lose contact.\nBackup is slow.",
        )

    # A claim word the data uses is allowed, in any form of the word
    def test_claims_the_data_states_are_kept(self):
        data = {"Dependencies": "The county IT department must approve it."}
        text = "The software must be approved by county IT."
        self.assertEqual(
            output_checks.drop_unsupported_claims(text, data), text
        )

    def test_a_section_of_only_claims_raises(self):
        with self.assertRaises(UnusableOutput):
            output_checks.drop_unsupported_claims(
                "It is approved.", {"a": "b"}
            )


# The length rule for Phi-4's rewording of a section (SRS T4.1.4)
class AddsNothingTests(unittest.TestCase):
    def test_adds_nothing_allows_a_little_more_length(self):
        ten = "one two three four five six seven eight nine ten"
        self.assertTrue(output_checks.adds_nothing(ten + " eleven", ten))
        self.assertFalse(
            output_checks.adds_nothing(ten + " eleven twelve", ten)
        )


class SectionInferenceCheckTests(unittest.TestCase):
    DATA = {
        "Problem": "Deputies lose radio contact for up to 20 minutes, which"
        " delays backup during traffic stops.",
        "Current state": "Deputies use 12-year-old radios.",
    }

    # T4.1.4: an intensifier the data does not use is deleted, and a
    # sentence that adds a cause or judgement is left out
    def test_unsupported_inferences_are_removed(self):
        text = (
            "Deputies often lose radio contact for up to 20 minutes. This"
            " makes it hard to get backup quickly. This happens because they"
            " use 12-year-old radios."
        )
        self.assertEqual(
            output_checks.inference_words(text, self.DATA),
            ["because", "hard", "often", "quickly"],
        )
        self.assertEqual(
            output_checks.drop_unsupported_inferences(text, self.DATA),
            "Deputies lose radio contact for up to 20 minutes.",
        )

    # A word the data uses, in any form, is allowed
    def test_words_the_data_uses_are_kept(self):
        data = {"Impact": "This will improve response times."}
        text = "The project improves response times."
        self.assertEqual(
            output_checks.drop_unsupported_inferences(text, data), text
        )

    # The stored values as sentences, for a section with nothing left
    def test_the_data_as_text(self):
        self.assertEqual(
            output_checks.data_as_text(
                {"Info": {"Problem": "Radios fail"}, "Goals": [{"Goal": "x."}]}
            ),
            "Problem: Radios fail.\nGoal: x.",
        )


class SectionRewordTests(unittest.TestCase):
    DATA = {"Problem": "Radios lose contact, which delays backup."}

    def assistant(self, *contents):
        assistant = GrantAssistant()
        assistant.client = DictClient(*contents)
        return assistant

    # A section with an unsupported word is reworded once by Phi-4, and
    # the checked rewording is used
    def test_a_section_is_reworded_without_the_words(self):
        text = self.assistant(
            "Radios often lose contact, which delays backup.",
            "Radios lose contact, which delays backup.",
        ).generate_section(self.DATA, "Need", "the need")
        self.assertEqual(text, "Radios lose contact, which delays backup.")

    # When every sentence is left out, the stored values are used
    def test_the_stored_values_are_used_when_nothing_is_left(self):
        text = self.assistant(
            "This is critical because radios fail.",
            "This is critical because radios fail.",
        ).generate_section(self.DATA, "Need", "the need")
        self.assertEqual(
            text, "Problem: Radios lose contact, which delays backup."
        )


class ExtractionCheckTests(unittest.TestCase):
    GROUPS = ("intake", "goals", "budget", "partners")

    def test_an_object_with_template_groups_is_accepted(self):
        data = {"intake": {"project_name": "Night Watch"}, "unknown": 1}

        self.assertIs(output_checks.check_extraction(data, self.GROUPS), data)

    def test_an_empty_object_is_accepted_because_nothing_was_captured(self):
        self.assertEqual(output_checks.check_extraction({}, self.GROUPS), {})

    def test_an_object_with_none_of_the_groups_is_rejected(self):
        with self.assertRaises(UnusableOutput):
            output_checks.check_extraction(
                {"error": "could not read the message"}, self.GROUPS
            )

    def test_anything_that_is_not_an_object_is_rejected(self):
        for value in [[], "text", 5, None]:
            with self.assertRaises(UnusableOutput):
                output_checks.check_extraction(value, self.GROUPS)


# Phi-4's judgement of answers against their checklists
# (output_checks.check_judgement)
# Item names and contact details in the questions
class QuestionNameAndContactTests(unittest.TestCase):

    def test_plain_questions_pass(self):
        questions = [
            "1. What problem is your team trying to solve?",
            "2. How many thermal imaging drones do you need, and why?",
            "3. Who is the point of contact for this project?",
        ]

        self.assertEqual(
            output_checks.check_targeted_questions(
                questions, [None, "thermal imaging drones", None]
            ),
            questions,
        )

    # A long item name is matched apart from capitals and spacing
    def test_a_long_item_name_is_matched(self):
        name = "FLIR Boson thermal imaging unmanned aerial system payload kits"
        body = (
            'How many "flir boson  thermal imaging unmanned aerial system'
            ' payload kits" do you need, and why?'
        )
        self.assertEqual(
            output_checks.check_targeted_questions([f"1. {body}"], [name]),
            [f"1. {body}"],
        )

    # Each question is checked on its own: the ones that pass keep their
    # slot, the others are None
    def test_usable_questions_keep_the_ones_that_pass(self):
        questions = [
            "1. What is the project called?",
            "2. What is the phone number for the point of contact?",
            "3. How many drones do you need?",
        ]

        usable = output_checks.usable_questions(
            questions, [None, None, "drones"]
        )

        self.assertEqual(usable, [questions[0], None, questions[2]])
        self.assertEqual(
            output_checks.question_problem(questions[1], None),
            "a question asks for personal contact details",
        )

    # A missing question leaves its slot empty
    def test_a_missing_question_leaves_its_slot_empty(self):
        self.assertEqual(
            output_checks.usable_questions(["1. What is it?"], [None, None]),
            ["1. What is it?", None],
        )

    def test_a_question_asking_for_contact_details_is_refused(self):
        for question in [
            "1. What is the phone number for the point of contact?",
            "1. What is their email?",
            "1. What is your e-mail address?",
            "1. What is their mailing address?",
            "1. What contact information can you give for them?",
            "1. What is their cell phone?",
        ]:
            with self.subTest(question), self.assertRaises(UnusableOutput):
                output_checks.check_targeted_questions([question], [None])

    def test_other_uses_of_address_and_contact_are_allowed(self):
        questions = [
            "1. How will the drones address the problem?",
            "2. Who is the point of contact?",
        ]

        self.assertEqual(
            output_checks.check_targeted_questions(questions, [None, None]),
            questions,
        )


class JudgementCheckTests(unittest.TestCase):

    SENT = {
        "operational_problem": {
            "value": (
                "Night searches take three hours because our drones have no"
                " thermal cameras."
            ),
            "criteria": ["specific", "effect"],
        },
    }

    def result(
        self, check, met=True, evidence="", field="operational_problem"
    ):
        return {
            "field": field,
            "check": check,
            "met": met,
            "evidence": evidence,
        }

    def test_met_checks_with_evidence_from_the_answer_count(self):
        judgement = {
            "results": [
                self.result(
                    "specific", True, "our drones have no thermal cameras"
                ),
                self.result("effect", True, "Night searches take three hours"),
            ]
        }

        self.assertEqual(
            output_checks.check_judgement(judgement, self.SENT),
            {"operational_problem": {"specific": True, "effect": True}},
        )

    def test_evidence_is_compared_without_case_spacing_or_end_punctuation(
        self,
    ):
        judgement = {
            "results": [
                self.result(
                    "specific", True, '"Our  drones have NO thermal cameras."'
                ),
                self.result("effect", False),
            ]
        }

        results = output_checks.check_judgement(judgement, self.SENT)[
            "operational_problem"
        ]

        self.assertEqual(results, {"specific": True, "effect": False})

    def test_a_met_check_with_made_up_evidence_counts_as_not_met(self):
        judgement = {
            "results": [
                self.result(
                    "specific", True, "response times rose 40 percent"
                ),
                self.result("effect", True, ""),
            ]
        }

        results = output_checks.check_judgement(judgement, self.SENT)[
            "operational_problem"
        ]

        self.assertEqual(results, {"specific": False, "effect": False})

    def test_unusable_judgements_are_refused(self):
        unusable = {
            "not an object": [],
            "no results list": {"answers": []},
            "result not an object": {"results": ["yes"]},
            "unknown field": {
                "results": [self.result("specific", field="made_up")]
            },
            "unknown check": {"results": [self.result("made_up")]},
            "met not boolean": {
                "results": [
                    self.result("specific", "yes"),
                    self.result("effect"),
                ]
            },
            "judged twice": {
                "results": [
                    self.result("specific"),
                    self.result("specific"),
                    self.result("effect"),
                ]
            },
            "check missing": {"results": [self.result("specific")]},
        }
        for name, judgement in unusable.items():
            with self.subTest(name), self.assertRaises(UnusableOutput):
                output_checks.check_judgement(judgement, self.SENT)


class UnusableOutputKindTests(unittest.TestCase):

    def test_a_failed_check_is_an_unusable_answer_so_the_retry_rule_applies(
        self,
    ):
        self.assertIsInstance(UnusableOutput("x"), ValueError)
        self.assertEqual(
            ollama_status.classify(UnusableOutput("x")), "unusable"
        )
        self.assertEqual(
            ollama_status.classify(FollowupError("x")), "unusable"
        )
        self.assertFalse(ollama_status.is_unavailable(UnusableOutput("x")))


class AssistantChecksTests(unittest.TestCase):
    MISSING = [
        {
            "about": (
                "Operational problem or need: nothing has been provided yet"
            ),
            "name": None,
        },
        {
            "about": "Current state: nothing has been provided yet",
            "name": None,
        },
    ]
    GOOD = (
        "Thanks, I noted your division.\n\n1. What problem is your team trying"
        " to solve?\n2. What is the current situation?\n"
    )

    # An assistant whose reply is the given text. Input: the text.
    # Output: the assistant.
    def assistant(self, content, client=FakeClient, **settings):
        assistant = GrantAssistant(**settings)
        assistant.client = client(content)
        return assistant

    def test_a_good_reply_passes_the_checks(self):
        followup = self.assistant(self.GOOD).generate_followup(
            ["division: Aviation"], self.MISSING
        )

        self.assertEqual(followup["reply"], "Thanks, I noted your division.")
        self.assertEqual(len(followup["questions"]), 2)

    def test_a_reply_that_states_the_score_is_rejected(self):
        content = (
            "Your readiness score is 40 percent.\n\n1. What problem is your"
            " team trying to solve?\n"
        )

        with self.assertRaises(FollowupError):
            self.assistant(content).generate_followup(
                ["division: Aviation"], self.MISSING
            )

    def test_a_reply_with_a_range_label_is_rejected_when_the_labels_are_given(
        self,
    ):
        content = (
            "You are Not Ready yet.\n\n1. What problem is your team trying to"
            " solve?\n"
        )

        with self.assertRaises(FollowupError):
            self.assistant(content, blocked_phrases=LABELS).generate_followup(
                ["division: Aviation"], self.MISSING
            )

    def test_questions_are_dropped_when_nothing_is_still_needed(self):
        content = "Everything is captured.\n\n1. Anything else?\n"

        followup = self.assistant(content).generate_followup(
            ["division: Aviation"], []
        )

        self.assertEqual(
            followup, {"reply": "Everything is captured.", "questions": []}
        )

    def test_a_failed_check_is_a_followup_error_without_the_text_of_the_reply(
        self,
    ):
        content = 'Your request has been submitted. secret-marker {"a": 1}\n'

        with self.assertRaises(FollowupError) as caught:
            self.assistant(content).generate_followup(
                ["division: Aviation"], []
            )

        self.assertNotIn("secret-marker", str(caught.exception))

    def test_a_section_is_checked_before_it_is_returned(self):
        text = self.assistant(
            "Executive Project Summary\nFour drones are requested.", DictClient
        ).generate_section(
            {"a": 1}, "Executive Project Summary", "what the project is"
        )

        self.assertEqual(text, "Four drones are requested.")

    # A sentence with a number the section's data does not hold is left
    # out of the returned section
    def test_a_section_loses_sentences_with_unknown_numbers(self):
        text = self.assistant(
            "Four drones are requested. They cost $9,999.", DictClient
        ).generate_section({"a": 1}, "Executive Project Summary", "x")

        self.assertEqual(text, "Four drones are requested.")

    def test_an_empty_or_json_section_raises(self):
        for content in ["   ", '{"summary": "x"}']:
            with self.assertRaises(UnusableOutput):
                self.assistant(content, DictClient).generate_section(
                    {"a": 1}, "Executive Project Summary", "x"
                )

    def test_suggestions_that_are_json_raise(self):
        with self.assertRaises(ValueError):
            self.assistant(
                '["Obtain a quote"]', DictClient
            ).generate_suggestions({"a": 1}, ["budget"])

    def test_suggestions_are_still_cleaned(self):
        text = grant_assistant.clean_suggestions(
            "1. Obtain a vendor quote.\n- Document partner letters."
        )

        self.assertEqual(
            text, "Obtain a vendor quote.\n\nDocument partner letters."
        )


class ExtractionStepTests(unittest.TestCase):

    # Runs one extraction with NuExtract returning the given text.
    # Output: the extracted data.
    def extract(self, content):
        reply = SimpleNamespace(message=SimpleNamespace(content=content))
        with mock.patch.object(extraction, "chat", return_value=reply):
            return extraction.GrantExtractor().extract_information(
                "We are the Aviation Section."
            )

    def test_a_good_result_is_returned(self):
        self.assertEqual(
            self.extract(
                '{"intake": {"requesting_division": "Aviation Section"}}'
            ),
            {"intake": {"requesting_division": "Aviation Section"}},
        )

    def test_an_object_that_is_not_an_extraction_is_rejected(self):
        with self.assertRaises(UnusableOutput):
            self.extract('{"error": "no idea"}')

    def test_output_that_is_not_json_is_still_rejected(self):
        with self.assertRaises(ValueError):
            self.extract("here is your data")

    def test_a_rejected_result_changes_nothing(self):
        extractor = extraction.GrantExtractor()
        before = extractor.get_data(copy_data=True)
        with mock.patch.object(
            extraction,
            "chat",
            return_value=SimpleNamespace(
                message=SimpleNamespace(content='{"error": "x"}')
            ),
        ):
            with self.assertRaises(UnusableOutput):
                extractor.process_input("We are the Aviation Section.")

        self.assertEqual(extractor.get_data(), before)


@unittest.skipIf(
    app is None, "the backend packages are not installed (use backend/.venv)"
)
class AppChecksTests(unittest.TestCase):

    def test_assistant_blocks_the_readiness_range_labels_from_the_config(
        self,
    ):
        self.assertEqual(
            set(app.ASSISTANT.blocked_phrases),
            {
                "Ready for Grant Writer",
                "Needs Additional Information",
                "Not Ready",
            },
        )

    def test_a_section_that_fails_its_check_gives_the_data_only_package(self):
        class Bad:
            def generate_section(self, project_data, title, instruction):
                raise UnusableOutput("the section text is empty")

        original = app.ASSISTANT
        app.ASSISTANT = Bad()
        self.addCleanup(setattr, app, "ASSISTANT", original)
        request = {
            "intake": dict.fromkeys(app.LAYOUT["groups"]["intake"]),
            "goals": [],
            "budget": [],
            "partners": [],
            "readiness_score": 0.1,
            "submitted_at": datetime(2026, 11, 14),
        }
        request["intake"]["operational_problem"] = "Drones fall short"

        package, failure_kind = app.generate_package(request, "session-1")

        self.assertEqual(failure_kind, "unusable")
        self.assertEqual(package[:2], b"PK")


if __name__ == "__main__":
    unittest.main()
