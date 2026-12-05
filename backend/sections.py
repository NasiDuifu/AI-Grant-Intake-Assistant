# What each section of the Grant Writer Readiness Package is written
# from.
# The sections themselves (names, what they cover, and their sources)
# are configured in
# config/package_config.json. app.py uses this module to decide, section
# by section,
# whether there is anything to write about and which part of the request
# the model may see.

import package_config

# The section whose text the program writes itself, from the fields that
# have no information
MISSING_INFORMATION_TITLE = next(
    section["title"]
    for section in package_config.CONFIG["sections"]
    if section.get("kind") == package_config.MISSING_INFORMATION_KIND
)

# The sentence, written by the program, that comes before the model's
# suggestions in the
# Missing Information section, so they are not mistaken for facts the
# requester gave
SUGGESTIONS_HEADING = (
    "Ideas for more facts to collect. They come from the writing assistant,"
    " not the requester:"
)

# The package sections in order, from the configuration: {title:
# {"guidance", "sources"}}.
# "guidance" says what the section covers, and "sources" lists the
# template fields (intake)
# and groups (goals, budget, partners) it is written from. A section
# whose sources hold no
# information is written as "Not provided".
SECTIONS = {
    section["title"]: {
        "guidance": section["guidance"],
        "sources": list(section["sources"]),
    }
    for section in package_config.CONFIG["sections"]
}


# True when a stored value holds information: text that is not blank, a
# number or yes/no
# answer, or a list or dictionary with at least one such value inside
# it.
# Input: any stored value. Output: True or False.
def has_information(value):
    if value is None:
        return False
    if isinstance(value, str):
        return value.strip() != ""
    if isinstance(value, dict):
        return any(has_information(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return any(has_information(v) for v in value)
    return True


# The part of a request that one section is written from: only the
# intake fields named in
# sources, and only the list groups named in sources. Nothing else is
# copied over.
# Inputs: the request (intake plus list groups), the section's sources,
# and the names of
# the list groups. Output: a new request dictionary with just those
# parts.
def section_request(request, sources, list_groups):
    intake = request.get("intake") or {}
    sliced = {
        "intake": {
            field: intake[field] for field in sources if field in intake
        }
    }

    for group in list_groups:
        if group in sources:
            sliced[group] = list(request.get(group) or [])

    return sliced


# True when a request (or a slice of one) holds any information at all.
# Input: a request dictionary. Output: True or False.
def request_has_information(request):
    return any(has_information(value) for value in request.values())


# The intake fields and list groups that have no information, intake
# fields first, each in
# template order.
# Inputs: the request, the intake field names in template order, and the
# list group names.
# Output: a list of field and group names.
def missing_items(request, intake_fields, list_groups):
    intake = request.get("intake") or {}
    missing = [
        field
        for field in intake_fields
        if not has_information(intake.get(field))
    ]
    missing += [
        group
        for group in list_groups
        if not has_information(request.get(group))
    ]
    return missing
