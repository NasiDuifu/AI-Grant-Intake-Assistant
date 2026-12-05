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

import scoring  # noqa: E402 (backend/ is added to the search path first)
from template import INTAKE_FIELDS  # noqa: E402

from template_layout import LAYOUT  # noqa: E402

CONFIG = scoring.load_config(LAYOUT)

REQUIRED = [
    field for field, rule in CONFIG["intake"].items() if rule["required"]
]


def make_statuses(complete_fields=(), goals=0, budget=0, partners=0):
    return {
        "intake": {
            field: "complete" if field in complete_fields else "incomplete"
            for field in INTAKE_FIELDS
        },
        "goals": ["complete"] * goals,
        "budget": ["complete"] * budget,
        "partners": ["complete"] * partners,
    }


class ConfigValidationTests(unittest.TestCase):

    def bad(self, change):
        config = copy.deepcopy(CONFIG)
        change(config)
        with self.assertRaises(scoring.ConfigError) as caught:
            scoring.validate_config(config, LAYOUT)
        return str(caught.exception)

    def test_layout_with_other_list_groups_is_refused(self):
        layout = dict(LAYOUT, list_groups=["goals", "budget"])

        with self.assertRaises(scoring.ConfigError) as caught:
            scoring.validate_config(copy.deepcopy(CONFIG), layout)

        self.assertIn("list groups", str(caught.exception))

    def test_shipped_config_is_valid(self):
        self.assertEqual(CONFIG["scoring"]["max_score"], 1)

    def test_weights_must_sum_to_max_score(self):
        message = self.bad(
            lambda c: c["intake"]["project_name"].update(weight=0.04)
        )
        self.assertIn("add up to 1.01", message)

    def test_cap_change_breaks_the_sum(self):
        message = self.bad(lambda c: c["goals"].update(max_scored=2))
        self.assertIn("add up to 1.05", message)

    def test_missing_cap(self):
        self.assertIn(
            "goals.max_scored",
            self.bad(lambda c: c["goals"].pop("max_scored")),
        )

    def test_missing_intake_field(self):
        self.assertIn(
            "current_state",
            self.bad(lambda c: c["intake"].pop("current_state")),
        )

    def test_unknown_intake_field(self):
        message = self.bad(
            lambda c: c["intake"].update(
                made_up={"required": False, "weight": 0}
            )
        )
        self.assertIn("made_up", message)

    def test_negative_weight(self):
        self.bad(lambda c: c["intake"]["project_name"].update(weight=-1))

    def test_required_must_be_boolean(self):
        self.bad(lambda c: c["intake"]["project_name"].update(required="yes"))

    def test_ranges_must_descend(self):
        self.bad(lambda c: c["scoring"]["ranges"]["needs_work"].update(min=90))

    def test_lowest_range_must_start_at_zero(self):
        self.bad(lambda c: c["scoring"]["ranges"]["not_ready"].update(min=10))

    # Checklists (criteria) on intake fields

    def test_field_without_criteria_is_allowed(self):
        self.assertNotIn("criteria", CONFIG["intake"]["project_name"])

    def test_every_long_answer_field_has_a_must_check(self):
        for field, rule in CONFIG["intake"].items():
            if "criteria" in rule:
                self.assertTrue(
                    any(check["must"] for check in rule["criteria"]), field
                )

    def test_empty_criteria_list(self):
        message = self.bad(
            lambda c: c["intake"]["current_state"].update(criteria=[])
        )
        self.assertIn("intake.current_state.criteria", message)

    def test_criteria_must_be_a_list(self):
        self.bad(
            lambda c: c["intake"]["current_state"].update(criteria="today")
        )

    def test_check_without_text(self):
        message = self.bad(
            lambda c: c["intake"]["current_state"]["criteria"][0].pop("text")
        )
        self.assertIn("criteria[0].text", message)

    def test_check_must_needs_boolean(self):
        message = self.bad(
            lambda c: c["intake"]["current_state"]["criteria"][0].update(
                must="yes"
            )
        )
        self.assertIn("criteria[0].must", message)

    # Plain questions ("ask") for the requester

    def test_every_field_needs_a_plain_question(self):
        message = self.bad(lambda c: c["intake"]["project_name"].pop("ask"))
        self.assertIn("intake.project_name.ask", message)

    def test_every_check_needs_a_plain_question(self):
        message = self.bad(
            lambda c: c["intake"]["current_state"]["criteria"][0].update(
                ask=" "
            )
        )
        self.assertIn("criteria[0].ask", message)

    def test_every_list_group_needs_its_plain_questions(self):
        self.assertIn(
            "budget.ask_new", self.bad(lambda c: c["budget"].pop("ask_new"))
        )
        message = self.bad(
            lambda c: c["goals"]["ask_fields"].pop("target_date")
        )
        self.assertIn("goals.ask_fields.target_date", message)

    # A target carries the plain question of the empty field or of the
    # failed check
    def test_targets_carry_the_plain_question(self):
        from template import new_grant_data

        data = new_grant_data()
        data["intake"]["current_state"] = "things are not good"
        statuses = {
            "intake": {f: None for f in data["intake"]},
            "goals": [],
            "budget": [],
            "partners": [],
        }
        statuses["intake"]["current_state"] = scoring.INCOMPLETE
        checks = {"current_state": {"today": False, "limits": False}}

        targets = scoring.pick_targets(data, statuses, checks, CONFIG)

        self.assertEqual(
            targets[0]["ask"], CONFIG["intake"]["requesting_division"]["ask"]
        )
        state = [
            t
            for t in scoring.pick_targets(
                dict(
                    data,
                    intake=dict(
                        data["intake"],
                        requesting_division="x",
                        project_point_of_contact="x",
                        project_name="x",
                        request_type="equipment",
                        operational_problem="x",
                    ),
                ),
                dict(
                    statuses,
                    intake=dict(
                        statuses["intake"], operational_problem="complete"
                    ),
                ),
                checks,
                CONFIG,
            )
            if t["key"] == "current_state"
        ]
        self.assertEqual(
            state[0]["ask"],
            CONFIG["intake"]["current_state"]["criteria"][0]["ask"],
        )

    def test_check_ids_must_be_unique(self):
        def duplicate(config):
            checks = config["intake"]["operational_problem"]["criteria"]
            checks[1]["id"] = checks[0]["id"]

        self.assertIn("used twice", self.bad(duplicate))

    # Fields a list item needs (item_requires)

    def test_missing_item_requires(self):
        self.assertIn(
            "budget.item_requires",
            self.bad(lambda c: c["budget"].pop("item_requires")),
        )

    def test_item_requires_unknown_field(self):
        message = self.bad(
            lambda c: c["partners"].update(item_requires=["name", "phone"])
        )
        self.assertIn("phone", message)

    def test_item_requires_unknown_field_inside_any_of(self):
        message = self.bad(
            lambda c: c["goals"].update(
                item_requires=["description", ["target_date", "made_up"]]
            )
        )
        self.assertIn("made_up", message)

    def test_item_requires_empty_any_of(self):
        self.bad(
            lambda c: c["goals"].update(item_requires=["description", []])
        )

    # Question limits

    def test_missing_questions_section(self):
        self.assertIn("'questions'", self.bad(lambda c: c.pop("questions")))

    def test_question_limit_must_be_at_least_one(self):
        self.assertIn(
            "questions.max_per_turn",
            self.bad(lambda c: c["questions"].update(max_per_turn=0)),
        )

    def test_question_limit_must_be_whole_number(self):
        self.assertIn(
            "questions.max_per_turn",
            self.bad(lambda c: c["questions"].update(max_per_turn=2.5)),
        )

    def test_missing_range(self):
        self.bad(lambda c: c["scoring"]["ranges"].pop("needs_work"))

    def test_all_errors_are_reported_together(self):
        def change(config):
            config["goals"].pop("max_scored")
            config["scoring"]["ranges"]["not_ready"]["min"] = 10

        message = self.bad(change)
        self.assertIn("goals.max_scored", message)
        self.assertIn("not_ready.min", message)


class ScoreTests(unittest.TestCase):

    def test_empty_is_zero(self):
        self.assertEqual(scoring.calculate_score(make_statuses(), CONFIG), 0)
        self.assertEqual(scoring.calculate_score({}, CONFIG), 0)

    def test_everything_complete_is_1(self):
        statuses = make_statuses(INTAKE_FIELDS, goals=1, budget=1, partners=4)
        self.assertEqual(scoring.calculate_score(statuses, CONFIG), 1)

    def test_all_intake_only_is_0_86(self):
        self.assertEqual(
            scoring.calculate_score(make_statuses(INTAKE_FIELDS), CONFIG), 0.86
        )

    def test_single_field_earns_its_weight(self):
        statuses = make_statuses(["operational_problem"])
        self.assertEqual(scoring.calculate_score(statuses, CONFIG), 0.15)

    def test_scores_are_rounded_to_2_decimals(self):
        config = copy.deepcopy(CONFIG)
        config["intake"]["project_name"]["weight"] = 0.123
        score = scoring.calculate_score(
            make_statuses(["project_name"]), config
        )
        self.assertEqual(score, 0.12)

    def test_extra_list_items_do_not_pass_the_cap(self):
        statuses = make_statuses(INTAKE_FIELDS, goals=9, budget=9, partners=9)
        self.assertEqual(scoring.calculate_score(statuses, CONFIG), 1)

    def test_partners_earn_0_04_and_only_one_partner_counts(self):
        self.assertEqual(
            scoring.calculate_score(make_statuses(partners=1), CONFIG), 0.04
        )
        self.assertEqual(
            scoring.calculate_score(make_statuses(partners=5), CONFIG), 0.04
        )

    def test_only_complete_items_count(self):
        statuses = make_statuses()
        statuses["intake"]["project_name"] = "empty"
        statuses["goals"] = ["incomplete", "incomplete"]
        statuses["budget"] = ["incomplete", "complete"]
        self.assertEqual(scoring.calculate_score(statuses, CONFIG), 0.05)


class ClassifyTests(unittest.TestCase):

    def test_boundaries_are_inclusive(self):
        self.assertEqual(scoring.classify(0.8, True, CONFIG), "ready")
        self.assertEqual(scoring.classify(0.79, True, CONFIG), "needs_work")
        self.assertEqual(scoring.classify(0.5, True, CONFIG), "needs_work")
        self.assertEqual(scoring.classify(0.49, True, CONFIG), "not_ready")
        self.assertEqual(scoring.classify(0, False, CONFIG), "not_ready")

    def test_rounding_noise_is_categorized_correctly(self):
        self.assertEqual(scoring.classify(0.7999999, True, CONFIG), "ready")
        self.assertEqual(
            scoring.classify(0.1 + 0.2 + 0.5, True, CONFIG), "ready"
        )

    def test_ready_needs_all_required_complete(self):
        self.assertEqual(scoring.classify(0.95, False, CONFIG), "needs_work")


class EvaluateTests(unittest.TestCase):

    def test_everything_complete(self):
        result = scoring.evaluate(
            make_statuses(INTAKE_FIELDS, goals=1, budget=1, partners=4), CONFIG
        )

        self.assertEqual(result["score"], 1)
        self.assertEqual(result["range"], "ready")
        self.assertEqual(result["label"], "Ready for Grant Writer")
        self.assertTrue(result["all_required_complete"])
        self.assertEqual(result["missing_required"], [])
        self.assertFalse(result["submit_warning"])

    def test_empty_request(self):
        result = scoring.evaluate(make_statuses(), CONFIG)

        self.assertEqual(result["range"], "not_ready")
        self.assertEqual(
            result["missing_required"], REQUIRED + ["goals", "budget"]
        )
        self.assertTrue(result["submit_warning"])

    def test_high_score_with_a_required_field_missing_is_not_ready(self):
        fields = [field for field in INTAKE_FIELDS if field != "request_type"]
        result = scoring.evaluate(
            make_statuses(fields, goals=1, budget=1, partners=4), CONFIG
        )

        self.assertEqual(result["score"], 0.99)
        self.assertEqual(result["range"], "needs_work")
        self.assertEqual(result["missing_required"], ["request_type"])
        self.assertTrue(result["submit_warning"])

    def test_missing_goal_blocks_ready(self):
        result = scoring.evaluate(
            make_statuses(INTAKE_FIELDS, goals=0, budget=1, partners=4), CONFIG
        )

        self.assertEqual(result["score"], 0.95)
        self.assertEqual(result["range"], "needs_work")
        self.assertEqual(result["missing_required"], ["goals"])

    def test_warning_whenever_the_range_is_not_ready(self):
        # everything except supporting_data (0.06) = 0.94, in the ready
        # range
        ready_fields = [f for f in INTAKE_FIELDS if f != "supporting_data"]
        result = scoring.evaluate(
            make_statuses(ready_fields, goals=1, budget=1, partners=4), CONFIG
        )
        self.assertEqual(result["range"], "ready")
        self.assertFalse(result["submit_warning"])

        # a score above 0.8 with a required field missing is not ready,
        # so it warns
        missing_one = [f for f in ready_fields if f != "request_type"]
        result = scoring.evaluate(
            make_statuses(missing_one, goals=1, budget=1, partners=4), CONFIG
        )
        self.assertGreaterEqual(result["score"], 0.8)
        self.assertEqual(result["range"], "needs_work")
        self.assertTrue(result["submit_warning"])

    def test_required_fields_only(self):
        result = scoring.evaluate(
            make_statuses(REQUIRED, goals=1, budget=1), CONFIG
        )

        self.assertEqual(result["score"], 0.64)
        self.assertEqual(result["range"], "needs_work")
        self.assertTrue(result["all_required_complete"])
        self.assertTrue(result["submit_warning"])


# Statuses the program decides itself (scoring.judge_without_model)
class JudgeWithoutModelTests(unittest.TestCase):

    def data(self):
        from template import new_grant_data

        return new_grant_data()

    # Statuses as GrantExtractor keeps them: one per intake field and
    # one per list item, None
    # meaning "not judged yet"
    def blank_statuses(self, data):
        statuses = {"intake": {field: None for field in data["intake"]}}
        for group in ["goals", "budget", "partners"]:
            statuses[group] = [None] * len(data[group])
        return statuses

    def judge(self, data, statuses=None):
        statuses = (
            statuses if statuses is not None else self.blank_statuses(data)
        )
        needs_model = scoring.judge_without_model(data, statuses, CONFIG)
        return statuses, needs_model

    def test_empty_request_is_all_incomplete_and_scores_zero(self):
        statuses, needs_model = self.judge(self.data())

        self.assertEqual(set(statuses["intake"].values()), {"incomplete"})
        self.assertEqual(needs_model, [])
        self.assertEqual(scoring.evaluate(statuses, CONFIG)["score"], 0)

    def test_a_short_field_with_a_value_is_complete(self):
        data = self.data()
        data["intake"]["project_name"] = "Night Watch"
        data["intake"]["total_funding_requested"] = 0
        data["intake"]["requesting_division"] = "   "

        statuses, needs_model = self.judge(data)

        self.assertEqual(statuses["intake"]["project_name"], "complete")
        self.assertEqual(
            statuses["intake"]["total_funding_requested"], "complete"
        )
        self.assertEqual(
            statuses["intake"]["requesting_division"], "incomplete"
        )
        self.assertEqual(needs_model, [])

    def test_an_unjudged_long_answer_is_left_for_phi4(self):
        data = self.data()
        data["intake"]["operational_problem"] = "Drones cannot stay up"
        data["intake"]["supporting_data"] = "47 searches"

        statuses, needs_model = self.judge(data)

        self.assertEqual(
            needs_model, ["operational_problem", "supporting_data"]
        )
        self.assertIsNone(statuses["intake"]["operational_problem"])

    def test_a_judged_long_answer_keeps_its_status(self):
        data = self.data()
        data["intake"]["operational_problem"] = "we need better equipment"
        data["intake"]["current_state"] = "Two deputies search on foot"
        statuses = self.blank_statuses(data)
        statuses["intake"]["operational_problem"] = "incomplete"
        statuses["intake"]["current_state"] = "complete"

        statuses, needs_model = self.judge(data, statuses)

        self.assertEqual(needs_model, [])
        self.assertEqual(
            statuses["intake"]["operational_problem"], "incomplete"
        )
        self.assertEqual(statuses["intake"]["current_state"], "complete")

    def test_an_empty_field_is_incomplete_whatever_was_stored(self):
        data = self.data()
        statuses = self.blank_statuses(data)
        statuses["intake"]["operational_problem"] = "complete"
        statuses["intake"]["project_name"] = "complete"

        statuses, _ = self.judge(data, statuses)

        self.assertEqual(
            statuses["intake"]["operational_problem"], "incomplete"
        )
        self.assertEqual(statuses["intake"]["project_name"], "incomplete")

    def test_a_budget_item_needs_quantity_unit_cost_and_justification(self):
        data = self.data()
        data["budget"] = [
            {"item_description": "thermal drones"},
            {"item_description": "batteries", "quantity": 8, "unit_cost": 200},
            {
                "item_description": "body cameras",
                "quantity": 12,
                "unit_cost": 400,
                "justification": "officers need to record traffic stops",
            },
        ]

        statuses, _ = self.judge(data)

        self.assertEqual(
            statuses["budget"], ["incomplete", "incomplete", "complete"]
        )

    def test_a_goal_needs_a_target_or_a_date(self):
        data = self.data()
        data["goals"] = [
            {"description": "Train pilots"},
            {
                "description": "Cut search times",
                "target_metric": "under 30 minutes",
            },
            {"description": "Buy drones", "target_date": "2027-03-01"},
        ]

        statuses, _ = self.judge(data)

        self.assertEqual(
            statuses["goals"], ["incomplete", "complete", "complete"]
        )

    def test_a_partner_needs_a_role(self):
        data = self.data()
        data["partners"] = [
            {"name": "Tampa Fire Rescue"},
            {"name": "USF", "role": "trains pilots"},
        ]

        statuses, _ = self.judge(data)

        self.assertEqual(statuses["partners"], ["incomplete", "complete"])

    def test_a_vague_budget_item_no_longer_earns_points(self):
        data = self.data()
        data["intake"]["total_funding_requested"] = 32000
        data["budget"] = [{"item_description": "drones"}]

        statuses, _ = self.judge(data)

        self.assertEqual(scoring.evaluate(statuses, CONFIG)["score"], 0.05)
        self.assertIn(
            "budget", scoring.evaluate(statuses, CONFIG)["missing_required"]
        )

    def test_status_from_checks_needs_every_must_check(self):
        rule = CONFIG["intake"]["operational_problem"]

        self.assertEqual(
            scoring.status_from_checks(
                rule, {"specific": True, "effect": True, "evidence": False}
            ),
            "complete",
        )
        self.assertEqual(
            scoring.status_from_checks(
                rule, {"specific": True, "effect": False, "evidence": True}
            ),
            "incomplete",
        )
        self.assertEqual(
            scoring.status_from_checks(rule, {"specific": True}), "incomplete"
        )

    def test_incomplete_order_is_required_first(self):
        data = self.data()
        data["intake"]["requesting_division"] = "Aviation Section"
        data["intake"]["supporting_data"] = "47 searches"
        data["goals"] = [
            {"description": "Train pilots", "target_date": "2027-01-01"}
        ]
        statuses, needs_model = self.judge(data)
        for field in needs_model:
            statuses["intake"][field] = "complete"

        names = scoring.get_incomplete(statuses, CONFIG)

        self.assertEqual(
            names[:3],
            ["project_point_of_contact", "project_name", "request_type"],
        )
        self.assertEqual(names[8], "budget")
        self.assertEqual(names[9], "project_description")
        self.assertEqual(names[-1], "partners")
        self.assertNotIn("requesting_division", names)
        self.assertNotIn("supporting_data", names)
        self.assertNotIn("goals", names)

    def test_nothing_incomplete_when_everything_is_complete(self):
        data = self.data()
        for field in INTAKE_FIELDS:
            data["intake"][field] = "x"
        data["goals"] = [{"description": "x", "target_metric": "x"}]
        data["budget"] = [
            {
                "item_description": "x",
                "quantity": 1,
                "unit_cost": 1,
                "justification": "x",
            }
        ]
        data["partners"] = [{"name": "x", "role": "x"}]
        statuses, needs_model = self.judge(data)
        for field in needs_model:
            statuses["intake"][field] = "complete"

        self.assertEqual(scoring.get_incomplete(statuses, CONFIG), [])
        self.assertEqual(scoring.evaluate(statuses, CONFIG)["score"], 1)


# What the next reply asks about (scoring.pick_targets)
class PickTargetsTests(unittest.TestCase):

    def setUp(self):
        from template import new_grant_data

        self.data = new_grant_data()
        self.checks = {}

    # Judges the data the way the app does (every long answer complete
    # unless self.checks says
    # otherwise), then picks the targets. Output: (group, key, kind) for
    # each target.
    def pick(self, config=CONFIG):
        statuses = {"intake": {field: None for field in self.data["intake"]}}
        needs_model = scoring.judge_without_model(self.data, statuses, config)
        for field in needs_model:
            results = self.checks.get(field) or {
                c["id"]: True for c in config["intake"][field]["criteria"]
            }
            self.checks[field] = results
            statuses["intake"][field] = scoring.status_from_checks(
                config["intake"][field], results
            )
        self.targets = scoring.pick_targets(
            self.data, statuses, self.checks, config
        )
        return [(t["group"], t["key"], t["kind"]) for t in self.targets]

    def fill_required(self):
        for field in REQUIRED:
            self.data["intake"][field] = "x"
        self.data["goals"] = [
            {"description": "Cut search times", "target_date": "2027-01-01"}
        ]
        self.data["budget"] = [
            {
                "item_description": "drones",
                "quantity": 4,
                "unit_cost": 8000,
                "justification": "x",
            }
        ]

    def test_an_empty_request_asks_for_required_fields_first(self):
        self.assertEqual(
            self.pick(),
            [
                ("intake", "requesting_division", "empty"),
                ("intake", "project_point_of_contact", "empty"),
                ("intake", "project_name", "empty"),
            ],
        )

    def test_at_most_max_per_turn_targets(self):
        config = copy.deepcopy(CONFIG)
        config["questions"]["max_per_turn"] = 10

        self.assertEqual(len(self.pick(config)), 10)

    def test_a_vague_answer_asks_for_its_first_failed_must_check(self):
        self.fill_required()
        self.data["intake"]["operational_problem"] = "we need better equipment"
        self.checks["operational_problem"] = {
            "specific": True,
            "effect": False,
            "evidence": False,
        }

        targets = self.pick()

        self.assertEqual(
            targets[0], ("intake", "operational_problem", "check")
        )
        self.assertIn("what goes wrong", self.targets[0]["check"])
        self.assertFalse(self.targets[0]["optional"])

    def test_an_incomplete_required_item_asks_for_the_fields_it_lacks(self):
        self.fill_required()
        self.data["budget"] = [
            {"item_description": "thermal drones", "unit_cost": 18500}
        ]

        targets = self.pick()

        self.assertEqual(targets[0], ("budget", 0, "item_fields"))
        self.assertEqual(
            self.targets[0]["fields"], ["quantity", "justification"]
        )

    def test_a_goal_lacking_a_target_or_date_names_both(self):
        self.fill_required()
        self.data["goals"] = [{"description": "Train pilots"}]

        self.pick()

        self.assertEqual(
            self.targets[0]["fields"], [["target_metric", "target_date"]]
        )

    def test_a_group_with_no_items_asks_for_a_new_item(self):
        self.fill_required()
        self.data["budget"] = []

        self.assertEqual(self.pick()[0], ("budget", None, "new_item"))

    def test_optional_checks_come_only_after_everything_required(self):
        self.fill_required()
        for field in INTAKE_FIELDS:
            self.data["intake"][field] = "x"
        self.data["partners"] = [{"name": "USF", "role": "trains pilots"}]
        self.checks["operational_problem"] = {
            "specific": True,
            "effect": True,
            "evidence": False,
        }

        self.assertEqual(
            self.pick(), [("intake", "operational_problem", "check")]
        )
        self.assertTrue(self.targets[0]["optional"])

        # With a required field missing, the optional check is not asked
        # about
        self.data["intake"]["project_name"] = None
        self.assertNotIn(
            ("intake", "operational_problem", "check"), self.pick()
        )

    def test_an_unjudged_answer_is_not_asked_about(self):
        self.fill_required()
        self.data["intake"]["supporting_data"] = "47 searches"
        statuses = {"intake": {field: None for field in self.data["intake"]}}
        scoring.judge_without_model(self.data, statuses, CONFIG)
        for field in REQUIRED:
            if "criteria" in CONFIG["intake"][field]:
                statuses["intake"][field] = "complete"

        targets = scoring.pick_targets(self.data, statuses, {}, CONFIG)

        self.assertNotIn("supporting_data", [t["key"] for t in targets])

    def test_nothing_to_ask_when_everything_is_complete(self):
        self.fill_required()
        for field in INTAKE_FIELDS:
            self.data["intake"][field] = "x"
        self.data["partners"] = [{"name": "USF", "role": "trains pilots"}]

        self.assertEqual(self.pick(), [])


if __name__ == "__main__":
    unittest.main()
