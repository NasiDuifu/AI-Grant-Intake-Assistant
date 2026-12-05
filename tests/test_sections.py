import os
import sys
import unittest
from datetime import datetime

from template_layout import LAYOUT

# The modules under test live in backend/
sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend"
    ),
)

import sections  # noqa: E402 (backend/ is added to the search path first)

try:
    import app
    import grant_assistant
except ImportError:
    app = None

INTAKE_FIELDS = list(LAYOUT["groups"]["intake"])
LIST_GROUPS = LAYOUT["list_groups"]


# An empty request in the shape the submit step builds
def empty_request(**intake):
    request = {
        "intake": dict.fromkeys(INTAKE_FIELDS),
        "goals": [],
        "budget": [],
        "partners": [],
    }
    request["intake"].update(intake)
    request.update(readiness_score=0, submitted_at=datetime(2026, 11, 6, 9, 0))
    return request


class HasInformationTests(unittest.TestCase):

    def test_blank_values_have_no_information(self):
        for value in [
            None,
            "",
            "   \n",
            [],
            {},
            [None, ""],
            {"a": None, "b": " "},
        ]:
            self.assertFalse(sections.has_information(value), repr(value))

    def test_real_values_have_information(self):
        for value in [
            "text",
            0,
            12.5,
            False,
            ["x"],
            {"a": 1},
            [{"name": "Tampa Fire Rescue", "role": None}],
        ]:
            self.assertTrue(sections.has_information(value), repr(value))


class SectionRequestTests(unittest.TestCase):

    def test_only_the_named_fields_and_groups_are_copied(self):
        request = empty_request(
            project_name="Night Watch", operational_problem="Drones fall short"
        )
        request["goals"] = [{"description": "Cut search time"}]
        request["partners"] = [{"name": "Tampa Fire Rescue"}]

        sliced = sections.section_request(
            request, ["project_name", "goals"], LIST_GROUPS
        )

        self.assertEqual(
            sliced,
            {
                "intake": {"project_name": "Night Watch"},
                "goals": [{"description": "Cut search time"}],
            },
        )

    def test_the_request_is_not_changed(self):
        request = empty_request(project_name="Night Watch")
        request["goals"] = [{"description": "Cut search time"}]
        before = repr(request)

        sliced = sections.section_request(request, ["goals"], LIST_GROUPS)
        sliced["goals"].append({"description": "extra"})

        self.assertEqual(repr(request), before)

    def test_slice_with_no_information_is_detected(self):
        request = empty_request(project_name="Night Watch")

        nothing = sections.section_request(
            request, ["operational_problem", "goals"], LIST_GROUPS
        )
        something = sections.section_request(
            request, ["project_name"], LIST_GROUPS
        )

        self.assertFalse(sections.request_has_information(nothing))
        self.assertTrue(sections.request_has_information(something))

    def test_a_list_item_with_only_blank_values_is_not_information(self):
        request = empty_request()
        request["partners"] = [{"name": " ", "role": None}]

        sliced = sections.section_request(request, ["partners"], LIST_GROUPS)

        self.assertFalse(sections.request_has_information(sliced))


class MissingItemsTests(unittest.TestCase):

    def test_everything_is_missing_from_an_empty_request(self):
        self.assertEqual(
            sections.missing_items(
                empty_request(), INTAKE_FIELDS, LIST_GROUPS
            ),
            INTAKE_FIELDS + LIST_GROUPS,
        )

    def test_filled_fields_and_groups_are_not_listed(self):
        request = empty_request(project_name="Night Watch", current_state="  ")
        request["goals"] = [{"description": "Cut search time"}]

        missing = sections.missing_items(request, INTAKE_FIELDS, LIST_GROUPS)

        self.assertNotIn("project_name", missing)
        self.assertIn("current_state", missing)
        self.assertNotIn("goals", missing)
        self.assertEqual(missing[-2:], ["budget", "partners"])


class SectionDefinitionTests(unittest.TestCase):

    def test_the_sections_come_from_the_configuration(self):
        import package_config

        self.assertEqual(
            list(sections.SECTIONS),
            [s["title"] for s in package_config.CONFIG["sections"]],
        )
        self.assertEqual(
            sections.MISSING_INFORMATION_TITLE,
            "Missing Information or Areas Requiring Follow-Up",
        )

    def test_there_are_13_sections_in_the_srs_order(self):
        self.assertEqual(
            list(sections.SECTIONS),
            [
                "Executive Project Summary",
                "Statement of Need / Problem",
                "Proposed Project Description",
                "Goals and Measurable Objectives",
                "Target Population / Beneficiaries",
                "Public Safety / Community Impact",
                "Preliminary Budget and Budget Details",
                "Implementation Timeline",
                "Expected Outcomes / Performance Measures",
                "Sustainability / Recurring Cost Information",
                "Agency and Partner Roles",
                "Available Supporting Data / Documentation",
                "Missing Information or Areas Requiring Follow-Up",
            ],
        )

    def test_every_source_is_a_template_field_or_list_group(self):
        known = set(INTAKE_FIELDS) | set(LIST_GROUPS)
        for title, section in sections.SECTIONS.items():
            self.assertTrue(set(section["sources"]) <= known, title)

    def test_only_the_missing_information_section_has_no_sources(self):
        without = [
            title
            for title, section in sections.SECTIONS.items()
            if not section["sources"]
        ]
        self.assertEqual(without, [sections.MISSING_INFORMATION_TITLE])


# What the stand-in Phi-4 suggests
FAKE_SUGGESTIONS = "Obtain two vendor quotes.\n\nConfirm the matching funds."


# A stand-in for Phi-4 that records what it was asked to write
class FakeAssistant:

    def __init__(self, fail_on=None, fail_suggestions=False):
        self.calls = []
        self.suggestion_calls = []
        self.fail_on = fail_on
        self.fail_suggestions = fail_suggestions

    def generate_section(self, project_data, title, instruction):
        self.calls.append((title, project_data))
        if title == self.fail_on:
            raise RuntimeError("Phi-4 is down")
        return f"Written text for {title}."

    def generate_suggestions(self, project_data, missing_labels):
        self.suggestion_calls.append((project_data, missing_labels))
        if self.fail_suggestions:
            raise RuntimeError("Phi-4 is down")
        return FAKE_SUGGESTIONS


@unittest.skipIf(
    app is None, "the backend packages are not installed (use backend/.venv)"
)
class WritePackageSectionsTests(unittest.TestCase):

    def setUp(self):
        self.original = app.ASSISTANT
        self.assistant = FakeAssistant()
        app.ASSISTANT = self.assistant

    def tearDown(self):
        app.ASSISTANT = self.original

    def test_empty_request_writes_no_section_with_model_and_says_not_provided(
        self,
    ):
        texts = app.write_package_sections(empty_request())

        self.assertEqual(self.assistant.calls, [])
        self.assertEqual(len(self.assistant.suggestion_calls), 1)
        self.assertEqual(list(texts), list(sections.SECTIONS))
        for title, text in texts.items():
            if title != sections.MISSING_INFORMATION_TITLE:
                self.assertEqual(text, "Not provided", title)

    def test_only_sections_with_information_are_written_by_the_model(self):
        request = empty_request(
            operational_problem="Drones cannot stay airborne long enough."
        )

        texts = app.write_package_sections(request)

        self.assertEqual(
            [title for title, _ in self.assistant.calls],
            ["Statement of Need / Problem"],
        )
        self.assertEqual(
            texts["Statement of Need / Problem"],
            "Written text for Statement of Need / Problem.",
        )
        self.assertEqual(texts["Implementation Timeline"], "Not provided")

    def test_the_model_sees_only_the_information_its_section_uses(self):
        request = empty_request(
            operational_problem="Drones fall short",
            project_name="Night Watch",
            sustainability_plan="Annual maintenance contract",
        )

        app.write_package_sections(request)
        seen = dict(self.assistant.calls)

        need = seen["Statement of Need / Problem"]
        self.assertEqual(
            need["Request Information"],
            {"Operational problem or need": "Drones fall short"},
        )
        self.assertNotIn("Night Watch", str(need))
        self.assertNotIn("Annual maintenance", str(need))

    def test_missing_information_list_is_written_by_the_program(self):
        request = empty_request(project_name="Night Watch")

        text = app.write_package_sections(request)[
            sections.MISSING_INFORMATION_TITLE
        ]

        self.assertNotIn(
            sections.MISSING_INFORMATION_TITLE,
            [title for title, _ in self.assistant.calls],
        )
        self.assertIn("Operational problem or need", text)
        self.assertIn("Goals and Objectives", text)
        self.assertNotIn(
            "Project name", text.split(sections.SUGGESTIONS_HEADING)[0]
        )

    def test_suggestions_follow_the_list_under_a_heading(self):
        text = app.write_package_sections(
            empty_request(project_name="Night Watch")
        )[sections.MISSING_INFORMATION_TITLE]

        list_part, suggestion_part = text.split(
            f"\n\n{sections.SUGGESTIONS_HEADING}\n\n"
        )
        self.assertTrue(
            list_part.startswith("These items were not given")
        )
        self.assertEqual(suggestion_part, FAKE_SUGGESTIONS)

    def test_suggestions_see_everything_provided_and_the_missing_labels(self):
        request = empty_request(
            project_name="Night Watch", operational_problem="Drones fall short"
        )
        request["goals"] = [{"description": "Cut search time"}]

        app.write_package_sections(request)

        ((project_data, missing),) = self.assistant.suggestion_calls
        self.assertEqual(
            project_data["Request Information"],
            {
                "Project name": "Night Watch",
                "Operational problem or need": "Drones fall short",
            },
        )
        self.assertEqual(
            project_data["Goals and Objectives"],
            [{"description": "Cut search time"}],
        )
        self.assertNotIn("Project name", missing)
        self.assertIn("Current state", missing)
        self.assertNotIn("Goals and Objectives", missing)

    # The suggestions are part of the Missing Information section, so a
    # failure there fails the
    # package text like a failure in any other section (SRS CN 4.1.9)
    def test_a_suggestions_failure_fails_the_whole_package_text(self):
        app.ASSISTANT = FakeAssistant(fail_suggestions=True)
        request = empty_request(operational_problem="Drones fall short")

        with self.assertRaises(RuntimeError):
            app.write_package_sections(request)

    def test_suggestions_failure_fails_text_even_if_no_section_needs_model(
        self,
    ):
        app.ASSISTANT = FakeAssistant(fail_suggestions=True)

        with self.assertRaises(RuntimeError):
            app.write_package_sections(empty_request())

    def test_a_request_with_everything_filled_says_nothing_is_missing(self):
        request = empty_request(
            **{
                field: "value"
                for field in INTAKE_FIELDS
                if field != "total_funding_requested"
            },
            total_funding_requested=1000,
        )
        for group in LIST_GROUPS:
            request[group] = [
                {"name": "x", "description": "x", "item_description": "x"}
            ]

        text = app.write_package_sections(request)[
            sections.MISSING_INFORMATION_TITLE
        ]

        self.assertTrue(
            text.startswith("Nothing that was asked for is missing.")
        )

    def test_model_failure_is_raised_so_package_falls_back_to_collected_data(
        self,
    ):
        app.ASSISTANT = FakeAssistant(fail_on="Statement of Need / Problem")
        request = empty_request(operational_problem="Drones fall short")

        with self.assertRaises(RuntimeError):
            app.write_package_sections(request)

        package, failure_kind = app.generate_package(request)
        self.assertEqual(failure_kind, "other")
        self.assertEqual(package[:2], b"PK")


@unittest.skipIf(
    app is None, "the backend packages are not installed (use backend/.venv)"
)
# The answers that were given but are still incomplete
# (app.needs_detail_labels), listed in the
# package's Missing Information section for the grant writer
@unittest.skipIf(
    app is None, "the backend packages are not installed (use backend/.venv)"
)
class NeedsDetailTests(unittest.TestCase):

    def setUp(self):
        self.data = {
            "intake": dict.fromkeys(INTAKE_FIELDS),
            "goals": [],
            "budget": [],
            "partners": [],
        }
        self.statuses = {
            "intake": dict.fromkeys(INTAKE_FIELDS),
            "goals": [],
            "budget": [],
            "partners": [],
        }

    def test_a_vague_answer_lists_its_failed_must_checks(self):
        self.data["intake"]["operational_problem"] = "we need better equipment"
        self.statuses["intake"]["operational_problem"] = "incomplete"
        checks = {
            "operational_problem": {
                "specific": False,
                "effect": True,
                "evidence": False,
            }
        }

        lines = app.needs_detail_labels(self.data, self.statuses, checks)

        self.assertEqual(
            lines,
            [
                "Operational problem or need (needs more detail: names a"
                " specific operational problem, not only a general need such"
                " as better equipment)"
            ],
        )

    def test_an_unjudged_answer_says_it_could_not_be_checked(self):
        self.data["intake"]["supporting_data"] = "47 searches"

        lines = app.needs_detail_labels(self.data, self.statuses, {})

        self.assertEqual(
            lines,
            [
                "Supporting statistics and data (its detail could not be"
                " checked)"
            ],
        )

    def test_an_incomplete_item_lists_what_it_lacks(self):
        self.data["budget"] = [
            {"item_description": "thermal drones", "unit_cost": 18500}
        ]
        self.data["goals"] = [{"description": "Train pilots"}]
        self.statuses["budget"] = ["incomplete"]
        self.statuses["goals"] = ["incomplete"]

        lines = [
            line.lower()
            for line in app.needs_detail_labels(self.data, self.statuses, {})
        ]

        self.assertIn(
            'goal "train pilots" (missing: target or target date)', lines
        )
        self.assertIn(
            'budget item "thermal drones" (missing: quantity, justification)',
            lines,
        )

    def test_complete_and_empty_answers_are_not_listed(self):
        self.data["intake"]["project_name"] = "Night Watch"
        self.statuses["intake"]["project_name"] = "complete"

        self.assertEqual(
            app.needs_detail_labels(self.data, self.statuses, {}), []
        )

    def test_the_missing_information_text_lists_both_kinds(self):
        text = app.missing_information_text(
            empty_request(), ['Budget item "drones" (missing: quantity)']
        )

        self.assertIn("were not given", text)
        # Each item is a bullet line of its own, ending in a full stop
        self.assertIn(
            'given but are not complete yet:\n- Budget'
            ' item "drones" (missing: quantity).',
            text,
        )
        self.assertIn("\n- Project name.\n", text)

    def test_only_incomplete_answers(self):
        request = empty_request(**{field: "x" for field in INTAKE_FIELDS})
        request["goals"] = [{"description": "x"}]
        request["budget"] = [{"item_description": "x"}]
        request["partners"] = [{"name": "x"}]

        text = app.missing_information_text(
            request, ['Goal "x" (missing: target)']
        )

        self.assertTrue(
            text.startswith("These items were given but are not complete")
        )


class CleanSuggestionsTests(unittest.TestCase):

    def test_bullets_numbers_and_markdown_are_removed(self):
        text = (
            "- Obtain two quotes.\n2) **Confirm** the match.\n\n• Collect call"
            " data.\n3. Document the plan."
        )

        self.assertEqual(
            grant_assistant.clean_suggestions(text),
            "Obtain two quotes.\n\nConfirm the match.\n\nCollect call"
            " data.\n\nDocument the plan.",
        )

    def test_only_the_first_few_suggestions_are_kept(self):
        text = "\n".join(f"Obtain item {n}." for n in range(10))

        kept = grant_assistant.clean_suggestions(text).split("\n\n")

        self.assertEqual(len(kept), grant_assistant.MAX_SUGGESTIONS)
        self.assertEqual(kept[0], "Obtain item 0.")

    def test_empty_output_is_an_error(self):
        for text in ["", "   \n\n", "- \n* "]:
            with self.assertRaises(ValueError):
                grant_assistant.clean_suggestions(text)


if __name__ == "__main__":
    unittest.main()
