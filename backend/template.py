import copy
import json
from pathlib import Path

# intake_template.schema.json is the single source of truth for field
# names,
# types and enums. Everything else (NuExtract template, empty grant
# state,
# field lists) is derived from it here.
SCHEMA_PATH = (
    Path(__file__).resolve().parent.parent
    / "config"
    / "intake_template.schema.json"
)

# Sections NuExtract fills from the conversation, besides "intake"
LIST_GROUPS = ["goals", "budget", "partners"]

# The schema only says "string". NuExtract also needs to know which
# strings
# must be copied exactly as the user said them (names, dates) instead of
# being paraphrased.
VERBATIM_FIELDS = {
    ("intake", "requesting_division"),
    ("intake", "project_point_of_contact"),
    ("intake", "project_name"),
    ("goals", "target_date"),
    ("goals", "responsible_party"),
    ("partners", "name"),
}


def load_schema(path=SCHEMA_PATH):
    with open(path, encoding="utf-8") as schema_file:
        return json.load(schema_file)


# Convert one schema property into the type NuExtract expects
def _nuextract_type(section, field, spec):
    if "enum" in spec:
        return list(spec["enum"])

    schema_type = spec.get("type")

    if schema_type == "string":
        if (section, field) in VERBATIM_FIELDS:
            return "verbatim-string"
        return "string"
    if schema_type in ("number", "integer"):
        return "number"
    if schema_type == "boolean":
        return "boolean"

    raise ValueError(
        f"Unsupported schema type for {section}.{field}: {schema_type}"
    )


def _section_properties(schema, section):
    spec = schema["properties"][section]
    if spec["type"] == "array":
        return spec["items"]["properties"]
    return spec["properties"]


# Field names of one section, in schema order ("intake", "goals",
# "budget", "partners")
def get_fields(section, schema=None):
    schema = schema or SCHEMA
    return list(_section_properties(schema, section).keys())


# Field name -> schema rule (type, enum, minimum) for one section
def get_field_specs(section, schema=None):
    schema = schema or SCHEMA
    return dict(_section_properties(schema, section))


# True when a value matches the type the schema defines for its field
def is_valid_value(spec, value):
    if "enum" in spec:
        return value in spec["enum"]

    schema_type = spec.get("type")
    is_number = isinstance(value, (int, float)) and not isinstance(value, bool)

    if schema_type == "string":
        return isinstance(value, str)
    if schema_type == "boolean":
        return isinstance(value, bool)
    if schema_type == "number":
        return is_number and value >= spec.get("minimum", value)
    if schema_type == "integer":
        return is_number and float(value).is_integer()

    return False


# Build the template sent to NuExtract
def build_nuextract_template(schema=None):
    schema = schema or SCHEMA
    template = {}

    for section in ["intake"] + LIST_GROUPS:
        fields = {
            field: _nuextract_type(section, field, spec)
            for field, spec in _section_properties(schema, section).items()
        }
        template[section] = fields if section == "intake" else [fields]

    return template


# Build an empty grant state: every intake field None, every list empty
def new_grant_data(schema=None):
    schema = schema or SCHEMA
    grant_data = {
        "intake": {field: None for field in get_fields("intake", schema)}
    }

    for section in LIST_GROUPS:
        grant_data[section] = []

    return grant_data


SCHEMA = load_schema()
INTAKE_FIELDS = get_fields("intake")
NUEXTRACT_TEMPLATE = build_nuextract_template()


def get_nuextract_template():
    return copy.deepcopy(NUEXTRACT_TEMPLATE)
