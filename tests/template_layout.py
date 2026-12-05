import os
import sys

# The modules under test live in backend/
sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend"
    ),
)

import template  # noqa: E402 (backend/ is added to the search path first)


# Same layout that app.py builds at startup, for tests that call
# scoring, storage or
# packager directly (those modules do not import template.py themselves)
def build_layout():
    groups = {"intake": template.get_field_specs("intake")}
    for group in template.LIST_GROUPS:
        groups[group] = template.get_field_specs(group)
    return {"groups": groups, "list_groups": list(template.LIST_GROUPS)}


LAYOUT = build_layout()
