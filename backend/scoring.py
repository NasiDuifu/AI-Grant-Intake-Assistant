import json
from pathlib import Path

CONFIG_PATH = (
    Path(__file__).resolve().parent.parent / "config" / "readiness_config.json"
)

# The only status that earns points. Anything else (incomplete, empty,
# missing) earns nothing.
COMPLETE = "complete"

# The score is a number from 0 to 1, stored and compared at this
# precision so
# sums such as 0.1 + 0.2 do not produce 0.30000000000000004
SCORE_DECIMALS = 2

# Weights are decimals, so their total is compared to max_score within
# this
# tolerance instead of exactly
WEIGHT_TOLERANCE = 1e-9

# Ranges from highest to lowest
RANGE_ORDER = ["ready", "needs_work", "not_ready"]

# Config key names differ per list group
GROUP_KEYS = {
    "goals": {"min": "min_required", "weight": "weight_per_goal"},
    "budget": {"min": "min_required_items", "weight": "weight_per_item"},
    "partners": {"min": "min_required", "weight": "weight_per_partner"},
}


# The list groups this module knows how to score
LIST_GROUPS = list(GROUP_KEYS)


class ConfigError(ValueError):
    pass


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


# True when value is a whole number (not a boolean) of at least minimum
def _is_whole_number(value, minimum):
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and value >= minimum
    )


# The settings in the "questions" section, all whole numbers of at least
# 1
QUESTION_LIMITS = ["max_per_turn"]


# True when value is text with something in it
def _is_text(value):
    return isinstance(value, str) and bool(value.strip())


# Checks one intake field's optional "criteria" list: the yes/no checks
# that decide whether the
# field's answer is complete. Each check needs an id that is unique
# within the field, a text
# for Phi-4 to judge, "must" (true when the field is incomplete until
# the check is met), and an
# "ask": a short, plain question used when the check is not met (the
# text is written for
# judging and is never shown to the requester).
# A field without criteria is complete as soon as it has a value.
# Inputs: the field name and its rule from the config. Output: a list of
# problems found.
def _criteria_errors(field, rule):
    if "criteria" not in rule:
        return []

    criteria = rule["criteria"]
    if not isinstance(criteria, list) or not criteria:
        return [
            f"intake.{field}.criteria must be a list with at least one check"
        ]

    errors = []
    seen_ids = set()
    for position, check in enumerate(criteria):
        where = f"intake.{field}.criteria[{position}]"
        if not isinstance(check, dict):
            errors.append(f"{where} must be an object")
            continue

        check_id = check.get("id")
        if not isinstance(check_id, str) or not check_id.strip():
            errors.append(f"{where}.id must be text")
        elif check_id in seen_ids:
            errors.append(f"{where}.id '{check_id}' is used twice")
        else:
            seen_ids.add(check_id)

        if not isinstance(check.get("text"), str) or not check["text"].strip():
            errors.append(f"{where}.text must be text")
        if not isinstance(check.get("must"), bool):
            errors.append(f"{where}.must must be true or false")
        if not _is_text(check.get("ask")):
            errors.append(f"{where}.ask must be text")

    return errors


# Checks a list group's plain questions: "ask_new" (asked when the group
# has no items) and
# "ask_fields" (one question for each field its item_requires names,
# asked about an item that
# lacks it). Inputs: the group name and its rule from the config.
# Output: a list of problems.
def _group_ask_errors(group, rule):
    errors = []
    if not _is_text(rule.get("ask_new")):
        errors.append(f"{group}.ask_new must be text")

    asks = rule.get("ask_fields")
    if not isinstance(asks, dict):
        return errors + [
            f"{group}.ask_fields must give a question for each field in"
            " item_requires"
        ]
    for entry in rule.get("item_requires") or []:
        for name in entry if isinstance(entry, list) else [entry]:
            if isinstance(name, str) and not _is_text(asks.get(name)):
                errors.append(f"{group}.ask_fields.{name} must be text")
    return errors


# Checks a list group's "item_requires": the fields an item needs before
# it counts as complete.
# Each entry is a field name, or a list of field names of which any one
# is enough (a goal
# needs a target or a date). Every name must be a field of that group in
# the template.
# Inputs: the group name, its rule from the config, and the group's
# field names in the template.
# Output: a list of problems found.
def _item_requires_errors(group, rule, group_fields):
    requires = rule.get("item_requires")
    if not isinstance(requires, list) or not requires:
        return [
            f"{group}.item_requires must be a list with at least one field"
        ]

    errors = []
    for entry in requires:
        names = entry if isinstance(entry, list) else [entry]
        if not names or not all(isinstance(name, str) for name in names):
            errors.append(
                f"{group}.item_requires entries must be field names or lists"
                " of them"
            )
            continue
        unknown = [name for name in names if name not in group_fields]
        if unknown:
            errors.append(
                f"{group}.item_requires names fields not in the schema:"
                f" {unknown}"
            )

    return errors


# Checks the "questions" section: the most questions in one reply
# (max_per_turn).
# Input: the config. Output: a list of problems found.
def _question_limit_errors(config):
    limits = config.get("questions")
    if not isinstance(limits, dict):
        return ["config is missing the 'questions' section"]

    return [
        f"questions.{name} must be a whole number >= 1"
        for name in QUESTION_LIMITS
        if not _is_whole_number(limits.get(name), 1)
    ]


# Check that the config is a usable scoring model. Raises ConfigError
# listing
# every problem found, so a bad config stops the program at startup
# instead of
# producing wrong scores later.
# layout describes the template (see build_layout() in app.py): the
# config must match it.
def validate_config(config, layout):
    errors = []
    intake_fields = list(layout["groups"]["intake"])

    if list(layout["list_groups"]) != LIST_GROUPS:
        errors.append(
            f"the schema's list groups {list(layout['list_groups'])} are not"
            f" the ones scoring supports {LIST_GROUPS}"
        )

    intake = config.get("intake")
    if not isinstance(intake, dict):
        raise ConfigError("config is missing the 'intake' section")

    missing = [field for field in intake_fields if field not in intake]
    unknown = [field for field in intake if field not in intake_fields]
    if missing:
        errors.append(f"intake fields missing from config: {missing}")
    if unknown:
        errors.append(f"intake fields not in the schema: {unknown}")

    total = 0
    for field, rule in intake.items():
        if not isinstance(rule, dict) or not isinstance(
            rule.get("required"), bool
        ):
            errors.append(f"intake.{field}.required must be true or false")
            continue
        if not _is_number(rule.get("weight")) or rule["weight"] < 0:
            errors.append(f"intake.{field}.weight must be a number >= 0")
            continue
        total += rule["weight"]
        # The plain question asked when the field is empty
        if not _is_text(rule.get("ask")):
            errors.append(f"intake.{field}.ask must be text")
        errors += _criteria_errors(field, rule)

    for group in LIST_GROUPS:
        keys = GROUP_KEYS[group]
        rule = config.get(group)
        if not isinstance(rule, dict):
            errors.append(f"config is missing the '{group}' section")
            continue

        weight = rule.get(keys["weight"])
        max_scored = rule.get("max_scored")
        min_required = rule.get(keys["min"])

        if not _is_number(weight) or weight < 0:
            errors.append(f"{group}.{keys['weight']} must be a number >= 0")
            continue
        if (
            not isinstance(max_scored, int)
            or isinstance(max_scored, bool)
            or max_scored < 0
        ):
            errors.append(f"{group}.max_scored must be a whole number >= 0")
            continue
        if (
            not isinstance(min_required, int)
            or isinstance(min_required, bool)
            or min_required < 0
        ):
            errors.append(f"{group}.{keys['min']} must be a whole number >= 0")
            continue

        total += weight * max_scored
        errors += _item_requires_errors(
            group, rule, layout["groups"].get(group, {})
        )
        errors += _group_ask_errors(group, rule)

    errors += _question_limit_errors(config)

    scoring = config.get("scoring")
    if not isinstance(scoring, dict):
        errors.append("config is missing the 'scoring' section")
        raise ConfigError("; ".join(errors))

    max_score = scoring.get("max_score")
    if not _is_number(max_score) or max_score <= 0:
        errors.append("scoring.max_score must be a number > 0")
    elif abs(total - max_score) > WEIGHT_TOLERANCE:
        errors.append(
            f"weights add up to {round(total, 6)}, but scoring.max_score is"
            f" {max_score}"
        )

    ranges = scoring.get("ranges")
    if not isinstance(ranges, dict) or sorted(ranges) != sorted(RANGE_ORDER):
        errors.append(
            f"scoring.ranges must have exactly these keys: {RANGE_ORDER}"
        )
    else:
        mins = []
        for name in RANGE_ORDER:
            rule = ranges[name]
            if not isinstance(rule, dict) or not _is_number(rule.get("min")):
                errors.append(f"scoring.ranges.{name}.min must be a number")
            elif (
                not isinstance(rule.get("label"), str)
                or not rule["label"].strip()
            ):
                errors.append(f"scoring.ranges.{name}.label must be text")
            else:
                mins.append(rule["min"])

        if len(mins) == len(RANGE_ORDER):
            if mins[-1] != 0:
                errors.append("scoring.ranges.not_ready.min must be 0")
            if not (100 >= mins[0] > mins[1] > mins[2]):
                errors.append(
                    "scoring.ranges mins must go down from ready to not_ready"
                )

    if errors:
        raise ConfigError("; ".join(errors))

    return config


# Load and validate the config against the template layout. Call once at
# startup.
def load_config(layout, path=CONFIG_PATH):
    with open(path, encoding="utf-8") as config_file:
        config = json.load(config_file)
    return validate_config(config, layout)


def _complete_count(statuses, group):
    items = statuses.get(group) or []
    return sum(1 for status in items if status == COMPLETE)


# Required things that are not complete yet: required intake fields,
# plus a
# list group name when it has fewer complete items than its minimum.
def get_missing_required(statuses, config):
    intake_statuses = statuses.get("intake") or {}

    missing = [
        field
        for field, rule in config["intake"].items()
        if rule["required"] and intake_statuses.get(field) != COMPLETE
    ]

    for group in LIST_GROUPS:
        minimum = config[group][GROUP_KEYS[group]["min"]]
        if _complete_count(statuses, group) < minimum:
            missing.append(group)

    return missing


# Thresholds in the config are percentages (80 means 0.8)
def _percent(score):
    return round(score * 100, SCORE_DECIMALS - 2)


# Readiness score from 0 to 1. Uses stored statuses only, never a model.
# Points in the config add up to scoring.max_score, so the score is the
# share
# of those points earned by complete fields.
#
# statuses = {
#     "intake":   {"project_name": "complete", "current_state":
#     "incomplete", ...},
#     "goals":    ["complete", "incomplete"],     one status per item
#     "budget":   ["complete"],
#     "partners": [],
# }
def calculate_score(statuses, config):
    intake_statuses = statuses.get("intake") or {}
    earned = 0

    for field, rule in config["intake"].items():
        if intake_statuses.get(field) == COMPLETE:
            earned += rule["weight"]

    for group in LIST_GROUPS:
        rule = config[group]
        counted = min(_complete_count(statuses, group), rule["max_scored"])
        earned += counted * rule[GROUP_KEYS[group]["weight"]]

    return round(earned / config["scoring"]["max_score"], SCORE_DECIMALS)


# Range name for a score. Lower bounds are inclusive, so there are no
# gaps
# between ranges. The top range also needs every required item complete.
def classify(score, all_required_complete, config):
    ranges = config["scoring"]["ranges"]
    percent = _percent(score)

    if percent >= ranges["ready"]["min"] and all_required_complete:
        return "ready"
    if percent >= ranges["needs_work"]["min"]:
        return "needs_work"
    return "not_ready"


# Everything the rest of the program needs to know about readiness.
# Submission is never blocked; submit_warning tells the UI to warn first
# whenever the request is not in the top ("ready") range.
def evaluate(statuses, config):
    score = calculate_score(statuses, config)
    missing_required = get_missing_required(statuses, config)
    range_name = classify(score, not missing_required, config)

    return {
        "score": score,
        "range": range_name,
        "label": config["scoring"]["ranges"][range_name]["label"],
        "all_required_complete": not missing_required,
        "missing_required": missing_required,
        "submit_warning": range_name != "ready",
    }


def _has_data(value):
    if value is None:
        return False
    if isinstance(value, str):
        return value.strip() != ""
    if isinstance(value, dict):
        return any(_has_data(v) for v in value.values())
    return True


INCOMPLETE = "incomplete"


# True when a goal, budget item or partner has every field its group's
# "item_requires" names.
# An entry that is a list of names is met when any one of them has a
# value.
# Inputs: the item (field name -> value) and the group's item_requires
# list.
# Output: True or False.
def item_is_complete(item, requires):
    for entry in requires:
        names = entry if isinstance(entry, list) else [entry]
        if not any(_has_data(item.get(name)) for name in names):
            return False
    return True


# The status Phi-4's judgement gives a long answer: complete when every
# check marked "must" in
# the config is met. Checks with must false never make a field
# incomplete.
# Inputs: the field's rule from the config and {check id: True or
# False}.
# Output: "complete" or "incomplete".
def status_from_checks(rule, results):
    musts = [
        check["id"] for check in rule.get("criteria", []) if check["must"]
    ]
    return (
        COMPLETE
        if all(results.get(check_id) is True for check_id in musts)
        else INCOMPLETE
    )


# Sets every status the program can decide without a model, in place,
# and says which ones
# still need Phi-4 (Specification 1.3):
#   - an intake field with no value is incomplete, whatever its stored
#     status was;
#   - an intake field without criteria is complete once it has a value;
#   - a goal, budget item or partner is complete when it has every field
#     in item_requires;
#   - an intake field with criteria and a value keeps its stored status.
#     When that status is
#     None (it changed and has not been judged), the field is returned
#     so Phi-4 can judge it.
# Inputs: the grant data, the stored statuses (see
# GrantExtractor.get_statuses(); changed in
# place, with each list the same length as its group in the grant data),
# and the config.
# Output: the names of the intake fields that need Phi-4, in config
# order.
def judge_without_model(grant_data, statuses, config):
    intake_data = grant_data.get("intake") or {}
    intake_statuses = statuses.setdefault("intake", {})
    needs_model = []

    # Intake fields: empty ones and short ones are decided here; long
    # answers wait for Phi-4
    for field, rule in config["intake"].items():
        if not _has_data(intake_data.get(field)):
            intake_statuses[field] = INCOMPLETE
        elif "criteria" not in rule:
            intake_statuses[field] = COMPLETE
        elif intake_statuses.get(field) is None:
            needs_model.append(field)

    # List items are always decided here, from the fields they have
    for group in LIST_GROUPS:
        requires = config[group]["item_requires"]
        statuses[group] = [
            COMPLETE if item_is_complete(item, requires) else INCOMPLETE
            for item in grant_data.get(group) or []
        ]

    return needs_model


# Names of everything that still needs information, in the order to ask
# about it: required intake fields, required list groups with too few
# items,
# then the remaining intake fields, then list groups that have no items.
def get_incomplete(statuses, config):
    intake_statuses = statuses.get("intake") or {}
    required = get_missing_required(statuses, config)

    optional = [
        field
        for field, rule in config["intake"].items()
        if not rule["required"] and intake_statuses.get(field) != COMPLETE
    ]
    optional += [
        group
        for group in LIST_GROUPS
        if group not in required and _complete_count(statuses, group) == 0
    ]

    return required + optional


# The item_requires entries a goal, budget item or partner does not meet
# yet, in config order.
# Inputs: the item and the group's item_requires list. Output: the
# entries (each a field name,
# or a list of field names of which any one would do).
def missing_item_fields(item, requires):
    missing = []
    for entry in requires:
        names = entry if isinstance(entry, list) else [entry]
        if not any(_has_data(item.get(name)) for name in names):
            missing.append(entry)
    return missing


# The first check of a long answer that Phi-4 found not met, among the
# must checks or the
# optional ones. Inputs: the field's rule, Phi-4's results for it, and
# which checks to look at
# (True for must checks). Output: the check (its id, text, must and
# ask), or None when every
# one of them is met.
def _first_failed_check(rule, results, must):
    for check in rule.get("criteria", []):
        if check["must"] == must and results.get(check["id"]) is not True:
            return check
    return None


# What to ask about one intake field, or None when there is nothing to
# ask: an empty field asks
# for a value, and a judged long answer that is incomplete asks for its
# first failed must
# check. A long answer that has not been judged (its judgement failed)
# is not asked about,
# because nothing says what it lacks.
def _intake_target(field, rule, grant_data, statuses, checks):
    status = (statuses.get("intake") or {}).get(field)
    if not _has_data((grant_data.get("intake") or {}).get(field)):
        return {
            "group": "intake",
            "key": field,
            "kind": "empty",
            "optional": False,
            "ask": rule.get("ask"),
        }
    if status != INCOMPLETE or "criteria" not in rule:
        return None
    check = _first_failed_check(rule, checks.get(field) or {}, must=True)
    if check is None:
        return None
    return {
        "group": "intake",
        "key": field,
        "kind": "check",
        "check": check["text"],
        "optional": False,
        "ask": check.get("ask"),
    }


# What to ask about one list group: each incomplete item asks for the
# fields it lacks, and a
# group with no items at all asks for a new item.
def _group_targets(group, grant_data, statuses, config):
    items = grant_data.get(group) or []
    if not items:
        return [
            {
                "group": group,
                "key": None,
                "kind": "new_item",
                "optional": False,
            }
        ]

    requires = config[group]["item_requires"]
    return [
        {
            "group": group,
            "key": index,
            "kind": "item_fields",
            "fields": missing_item_fields(item, requires),
            "optional": False,
        }
        for index, item in enumerate(items)
        if (statuses.get(group) or [None] * len(items))[index] != COMPLETE
    ]


# Picks what the next reply asks about (Specification 1.3), most
# important first:
#   1. required intake fields that are empty or incomplete,
#   2. required list groups that have too few complete items (their
#      incomplete items, or a new
#      item when there are none),
#   3. the other intake fields that are empty or incomplete,
#   4. the other list groups' incomplete items, or a new item when a
#      group has none,
#   5. once everything required is complete: optional checks that
#      complete answers missed.
# At most questions.max_per_turn targets are returned.
# Inputs: the grant data, the stored statuses, Phi-4's stored check
# results
# (GrantExtractor.get_checks()), and the config.
# Output: a list of targets, each {"group", "key" (field name, item
# index, or None for a new
# item), "kind" ("empty", "check", "item_fields" or "new_item"),
# "optional"} plus "check" (the
# failed check's text) or "fields" (the item_requires entries the item
# lacks). An intake target
# also has "ask": the plain question from the config for the empty field
# or the failed check.
def pick_targets(grant_data, statuses, checks, config):
    required_missing = get_missing_required(statuses, config)
    intake_rules = config["intake"]
    targets = []

    # 1 and 3: required intake fields first, then the others
    for required in (True, False):
        for field, rule in intake_rules.items():
            if rule["required"] == required:
                target = _intake_target(
                    field, rule, grant_data, statuses, checks
                )
                if target:
                    targets.append(target)
        # 2 and 4: after each set of intake fields, the matching list
        # groups
        for group in LIST_GROUPS:
            if (group in required_missing) == required:
                targets += _group_targets(group, grant_data, statuses, config)

    # 5: optional checks, only once nothing required is missing
    if not required_missing:
        for field, rule in intake_rules.items():
            if (statuses.get("intake") or {}).get(field) == COMPLETE:
                check = _first_failed_check(
                    rule, checks.get(field) or {}, must=False
                )
                if check is not None:
                    targets.append(
                        {
                            "group": "intake",
                            "key": field,
                            "kind": "check",
                            "check": check["text"],
                            "optional": True,
                            "ask": check.get("ask"),
                        }
                    )

    return targets[: config["questions"]["max_per_turn"]]
