import json
import re
from pathlib import Path

# package_config.json holds the names and labels used in the Grant
# Writer Readiness
# Package: the appendix title, group headings, item titles, field
# labels, and the
# package sections. Anything not configured there falls back to
# key_to_label().
CONFIG_PATH = (
    Path(__file__).resolve().parent.parent / "config" / "package_config.json"
)

# The "kind" of the package section the program writes itself
MISSING_INFORMATION_KIND = "missing_information"


class PackageConfigError(ValueError):
    pass


# Converts one JSON key (a group key or a field key) into a plain-text
# label.
# Underscores and hyphens become single spaces, leading and trailing
# ones are dropped, and
# the first letter of each word is made uppercase; the other letters are
# not changed, so
# "ROI_estimate" becomes "ROI Estimate". It only returns text and
# changes nothing.
# Used only for the appendix (when a heading or label is not configured)
# and the stored
# information box. Input: a key. Output: the label.
# Raises ValueError when the key is empty (or has only separators),
# never an empty label.
def key_to_label(key):
    if not isinstance(key, str):
        raise TypeError("key must be a string")

    words = [word for word in re.split(r"[_\-\s]+", key) if word]
    if not words:
        raise ValueError("key cannot be empty")

    return " ".join(word[0].upper() + word[1:] for word in words)


# Load the package configuration file and check that it has the expected
# sections.
# Input: the file path. Output: the configuration dictionary.
# Raises PackageConfigError listing every structural problem found.
def load_package_config(path=CONFIG_PATH):
    with open(path, encoding="utf-8") as config_file:
        config = json.load(config_file)

    errors = []
    if (
        not isinstance(config.get("appendix_title"), str)
        or not config["appendix_title"].strip()
    ):
        errors.append("appendix_title must be text")

    for name in ("group_headings", "item_titles", "field_labels"):
        table = config.get(name)
        if not isinstance(table, dict) or not all(
            isinstance(key, str) and isinstance(value, str) and value.strip()
            for key, value in table.items()
        ):
            errors.append(f"{name} must map keys to text")

    package_sections = config.get("sections")
    if not isinstance(package_sections, list) or not package_sections:
        errors.append("sections must be a list of package sections")
    else:
        for number, section in enumerate(package_sections, start=1):
            if (
                not isinstance(section, dict)
                or not isinstance(section.get("title"), str)
                or not section["title"].strip()
                or not isinstance(section.get("guidance"), str)
                or not isinstance(section.get("sources"), list)
            ):
                errors.append(
                    f"section {number} needs a title, guidance and a list of"
                    " sources"
                )

    if errors:
        raise PackageConfigError("; ".join(errors))
    return config


# Check the configuration against the template layout (see
# build_layout() in app.py), so a
# misspelled field name stops the program at startup instead of
# producing a wrong package.
# Input: the configuration and the layout. Output: the configuration.
# Raises PackageConfigError listing every problem found.
def validate_package_config(config, layout):
    errors = []
    groups = ["intake"] + list(layout["list_groups"])
    all_fields = {
        field for group in groups for field in layout["groups"][group]
    }
    known_sources = set(layout["groups"]["intake"]) | set(
        layout["list_groups"]
    )

    for key in config["group_headings"]:
        if key not in groups:
            errors.append(f"group_headings has unknown group '{key}'")
    for key in config["item_titles"]:
        if key not in layout["list_groups"]:
            errors.append(f"item_titles has unknown list group '{key}'")
    for key in config["field_labels"]:
        if key not in all_fields:
            errors.append(f"field_labels has unknown field '{key}'")

    titles = [section["title"] for section in config["sections"]]
    if len(set(titles)) != len(titles):
        errors.append("section titles must be different from each other")

    missing_sections = [
        s
        for s in config["sections"]
        if s.get("kind") == MISSING_INFORMATION_KIND
    ]
    if len(missing_sections) != 1:
        errors.append(
            f"exactly one section must have kind '{MISSING_INFORMATION_KIND}'"
        )

    for section in config["sections"]:
        is_missing = section.get("kind") == MISSING_INFORMATION_KIND
        if is_missing and section["sources"]:
            errors.append(
                f"section '{section['title']}' is written by the program and"
                " has no sources"
            )
        if not is_missing and not section["sources"]:
            errors.append(
                f"section '{section['title']}' needs at least one source"
            )
        for source in section["sources"]:
            if source not in known_sources:
                errors.append(
                    f"section '{section['title']}' has unknown source"
                    f" '{source}'"
                )

    if errors:
        raise PackageConfigError("; ".join(errors))
    return config


CONFIG = load_package_config()


# Appendix heading for a group: the configured one, else the converted
# group key.
# Input: a group key ("intake", "goals", ...). Output: the heading.
def group_heading(group):
    return CONFIG["group_headings"].get(group) or key_to_label(group)


# Appendix title for one item of a list group: the configured one, else
# the converted key.
# Input: a list group key. Output: the title (without the item number).
def item_title(group):
    return CONFIG["item_titles"].get(group) or key_to_label(group)


# Appendix label for a field: the configured one, else the converted
# field key.
# Input: a field key. Output: the label.
def field_label(field):
    return CONFIG["field_labels"].get(field) or key_to_label(field)


# Name of a group for the program's own text (the missing-information
# list and the model's
# input), which does not use key_to_label(): the configured heading,
# else the key with
# spaces. Input: a group key. Output: the name.
def plain_group_name(group):
    return CONFIG["group_headings"].get(group) or group.replace("_", " ")


# Name of a field for the program's own text, like plain_group_name().
# Input: a field key. Output: the name.
def plain_field_name(field):
    return CONFIG["field_labels"].get(field) or field.replace("_", " ")
