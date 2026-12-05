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

import template  # noqa: E402 (backend/ is added to the search path first)


class TemplateTests(unittest.TestCase):

    def test_intake_has_17_fields_in_schema_order(self):
        self.assertEqual(len(template.INTAKE_FIELDS), 17)
        self.assertEqual(template.INTAKE_FIELDS[0], "requesting_division")
        self.assertEqual(template.INTAKE_FIELDS[-1], "total_funding_requested")

    def test_nuextract_types(self):
        nuextract = template.build_nuextract_template()
        intake = nuextract["intake"]

        self.assertEqual(intake["project_name"], "verbatim-string")
        self.assertEqual(intake["operational_problem"], "string")
        self.assertEqual(intake["total_funding_requested"], "number")
        self.assertEqual(
            intake["request_type"],
            [
                "equipment",
                "technology",
                "training",
                "program",
                "personnel",
                "other",
            ],
        )

        goal = nuextract["goals"][0]
        self.assertEqual(goal["is_measurable"], "boolean")
        self.assertEqual(goal["target_date"], "verbatim-string")
        self.assertNotIn("parent_id", goal)

        self.assertEqual(len(nuextract["budget"][0]), 11)
        self.assertEqual(
            nuextract["partners"],
            [{"name": "verbatim-string", "role": "string"}],
        )

    def test_new_grant_data_has_only_the_template_sections(self):
        self.assertEqual(
            list(template.new_grant_data()),
            ["intake", "goals", "budget", "partners"],
        )

    def test_new_grant_data_is_empty(self):
        grant_data = template.new_grant_data()

        self.assertEqual(list(grant_data["intake"]), template.INTAKE_FIELDS)
        self.assertTrue(
            all(value is None for value in grant_data["intake"].values())
        )
        for section in ["goals", "budget", "partners"]:
            self.assertEqual(grant_data[section], [])

    def test_callers_get_independent_copies(self):
        first = template.get_nuextract_template()
        first["intake"]["project_name"] = "changed"
        self.assertEqual(
            template.get_nuextract_template()["intake"]["project_name"],
            "verbatim-string",
        )

        state = template.new_grant_data()
        state["goals"].append({"description": "x"})
        self.assertEqual(template.new_grant_data()["goals"], [])

    def test_verbatim_fields_exist_in_schema(self):
        for section, field in template.VERBATIM_FIELDS:
            self.assertIn(field, template.get_fields(section))


if __name__ == "__main__":
    unittest.main()
