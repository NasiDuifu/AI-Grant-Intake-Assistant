import copy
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

import package_config  # noqa: E402
from template import INTAKE_FIELDS, get_fields  # noqa: E402

from template_layout import LAYOUT  # noqa: E402

CONFIG = package_config.CONFIG


class KeyToLabelTests(unittest.TestCase):

    # T4.4.1
    def test_keys_are_converted_to_labels(self):
        for key, label in [
            ("project_point_of_contact", "Project Point Of Contact"),
            ("request-type", "Request Type"),
            ("division", "Division"),
            ("__point__of_contact_", "Point Of Contact"),
            ("ROI_estimate", "ROI Estimate"),
            ("year_1_budget", "Year 1 Budget"),
        ]:
            self.assertEqual(package_config.key_to_label(key), label, key)

    # T4.4.2 and AC 4.4.5
    def test_an_empty_key_is_an_error_not_an_empty_label(self):
        for key in ["", "_", "--", " "]:
            with self.assertRaises(ValueError):
                package_config.key_to_label(key)

    # T4.4.3
    def test_the_same_key_gives_the_same_label(self):
        self.assertEqual(
            package_config.key_to_label("current_state"),
            package_config.key_to_label("current_state"),
        )

    # T4.4.4 and AC 4.4.2
    def test_every_template_key_gives_a_label_without_underscores_or_hyphens(
        self,
    ):
        keys = ["intake", "goals", "budget", "partners"] + INTAKE_FIELDS
        for group in ["goals", "budget", "partners"]:
            keys += get_fields(group)

        for key in keys:
            label = package_config.key_to_label(key)
            self.assertTrue(label.strip())
            self.assertNotIn("_", label)
            self.assertNotIn("-", label)

    # CN 4.4.5
    def test_the_conversion_changes_nothing(self):
        key = "current_state"
        data = {key: "x"}
        before = copy.deepcopy(data)

        package_config.key_to_label(key)

        self.assertEqual(key, "current_state")
        self.assertEqual(data, before)


class LookupTests(unittest.TestCase):

    def test_configured_names_win_and_the_rest_fall_back_to_the_conversion(
        self,
    ):
        self.assertEqual(
            package_config.field_label("project_point_of_contact"),
            "Point of contact",
        )
        self.assertEqual(
            package_config.field_label("current_state"), "Current state"
        )
        self.assertEqual(package_config.field_label("quantity"), "Quantity")
        self.assertEqual(
            package_config.group_heading("goals"), "Goals and Objectives"
        )
        self.assertEqual(package_config.item_title("budget"), "Budget item")

    def test_the_programs_own_text_never_uses_the_conversion(self):
        self.assertEqual(
            package_config.plain_field_name("current_state"), "Current state"
        )
        self.assertEqual(
            package_config.plain_field_name("quantity"), "quantity"
        )
        self.assertEqual(
            package_config.plain_field_name("project_point_of_contact"),
            "Point of contact",
        )
        self.assertEqual(
            package_config.plain_group_name("goals"), "Goals and Objectives"
        )


class ValidationTests(unittest.TestCase):

    def bad(self, change):
        config = copy.deepcopy(CONFIG)
        change(config)
        with self.assertRaises(package_config.PackageConfigError) as caught:
            package_config.validate_package_config(config, LAYOUT)
        return str(caught.exception)

    def test_the_shipped_configuration_is_valid(self):
        package_config.validate_package_config(CONFIG, LAYOUT)
        self.assertEqual(CONFIG["appendix_title"], "Submitted Information")
        self.assertEqual(len(CONFIG["sections"]), 13)

    def test_unknown_names_are_refused(self):
        self.assertIn(
            "made_up",
            self.bad(lambda c: c["field_labels"].update(made_up="X")),
        )
        self.assertIn(
            "made_up",
            self.bad(lambda c: c["group_headings"].update(made_up="X")),
        )
        self.assertIn(
            "made_up",
            self.bad(lambda c: c["sections"][1]["sources"].append("made_up")),
        )

    def test_exactly_one_missing_information_section(self):
        self.assertIn(
            "exactly one", self.bad(lambda c: c["sections"][-1].pop("kind"))
        )

    def test_section_titles_must_be_different(self):
        self.assertIn(
            "different",
            self.bad(
                lambda c: c["sections"][1].update(
                    title=c["sections"][0]["title"]
                )
            ),
        )


if __name__ == "__main__":
    unittest.main()
