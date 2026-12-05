import io
import re
from datetime import date, datetime

from docx import Document
from docx.shared import Pt

import injection_checks
import package_config

NOT_PROVIDED = "Not provided"

MONEY_FIELDS = {
    "total_funding_requested",
    "unit_cost",
    "total_cost",
    "daily_rate",
}

# Characters that are not allowed in a .docx file
_ILLEGAL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


# A web address with its scheme (http://, https://, ftp://), and one
# that starts with "www."
_LINK_WITH_SCHEME = re.compile(
    r"\b(https?|ftp)://([^\s/?#]+)(\S*)", re.IGNORECASE
)
_LINK_WITHOUT_SCHEME = re.compile(r"\bwww\.([^\s/?#]+)(\S*)", re.IGNORECASE)

# Punctuation at the end of a web address that belongs to the sentence,
# not the address
_SENTENCE_END = ".,;:!?)\"'"

# Shown after every web address in the package
LINK_NOTE = "(link not verified)"


# A web address made safe to show ("defanged"): "http" becomes "hxxp"
# and each dot of the site
# name becomes "[.]", so no program turns it back into a clickable link,
# and LINK_NOTE follows it.
# Inputs: the scheme ("" for a "www." address), the site name and the
# rest of the address.
# Output: the defanged address with its note, and any sentence
# punctuation after it.
def _defang(scheme, site, rest):
    trailing = ""
    while rest and rest[-1] in _SENTENCE_END:
        trailing = rest[-1] + trailing
        rest = rest[:-1]
    if not rest:
        while site and site[-1] in _SENTENCE_END:
            trailing = site[-1] + trailing
            site = site[:-1]
    site = site.replace(".", "[.]")
    prefix = (
        scheme.lower().replace("tt", "xx").replace("ftp", "fxp") + "://"
        if scheme
        else ""
    )
    return f"{prefix}{site}{rest} {LINK_NOTE}{trailing}"


# Text with every web address defanged (see _defang). A requester could
# put a phishing link in
# an answer ("log in at http://evil.example/verify"), and the grant
# writer trusts the package, so
# no address in it may be one click away. The address stays readable, so
# a real one can be
# restored by hand.
# Input: the text. Output: the text with its web addresses defanged.
def defang_links(text):
    text = _LINK_WITH_SCHEME.sub(
        lambda m: _defang(m.group(1), m.group(2), m.group(3)), text
    )
    return _LINK_WITHOUT_SCHEME.sub(
        lambda m: _defang("", "www." + m.group(1), m.group(2)), text
    )


# Turn one stored value into the text shown in the document
def format_value(field, spec, value):
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return NOT_PROVIDED
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, str):
        if "enum" in spec:
            return value.replace("_", " ").capitalize()
        return defang_links(_ILLEGAL_CHARACTERS.sub("", value))

    if isinstance(value, datetime):
        return f"{value:%B %d, %Y at %I:%M %p}"
    if isinstance(value, date):
        return f"{value:%B %d, %Y}"

    # Numbers: money with two decimals, everything else without trailing
    # zeros
    if field in MONEY_FIELDS:
        return f"${value:,.2f}"
    return f"{value:,.2f}".rstrip("0").rstrip(".")


# One two-column table (label, value) for one group or list item. specs
# is the
# group's field specs from the layout, in template order.
def _add_table(document, specs, values):
    fields = [field for field in specs if field in values]

    table = document.add_table(rows=len(fields), cols=2)
    table.style = "Table Grid"

    for row, field in zip(table.rows, fields):
        row.cells[0].text = package_config.field_label(field)
        row.cells[0].paragraphs[0].runs[0].bold = True
        row.cells[1].text = format_value(field, specs[field], values[field])


# Turn a stored request into the dictionary the model reads: the
# configured names (else
# the key with spaces) and the same formatting as the document
# ($128,000.00, Yes/No,
# dates), blank fields left out. Pass the result to
# ASSISTANT.generate_section().
# layout describes the template (see build_layout() in app.py).
def project_data_from_request(layout, request):
    # One group's values, formatted, with any sentence that gives
    # instructions taken out (see strip_instructions) and values left
    # empty by that dropped
    def clean(group, values):
        specs = layout["groups"][group]
        cleaned = {}
        for field in specs:
            if (
                field not in values
                or values[field] is None
                or str(values[field]).strip() == ""
            ):
                continue
            text = format_value(field, specs[field], values[field])
            if isinstance(values[field], str):
                text = injection_checks.strip_instructions(text)
            if text:
                cleaned[package_config.plain_field_name(field)] = text
        return cleaned

    intake = request.get("intake") or {}
    project_data = {
        package_config.plain_group_name("intake"): clean("intake", intake)
    }

    for group in layout["list_groups"]:
        rows = [clean(group, item) for item in request.get(group) or []]
        if rows:
            project_data[package_config.plain_group_name(group)] = rows
    return project_data


# Header for a generated section: bold and underlined, kept on the same
# page as its text
def _add_header(document, text):
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(14)
    paragraph.paragraph_format.space_after = Pt(4)
    paragraph.paragraph_format.keep_with_next = True
    run = paragraph.add_run(text)
    run.bold = True
    run.underline = True
    run.font.size = Pt(13)


# sections is {section title: generated text}
def _add_generated_sections(document, sections):
    for header, text in sections.items():
        _add_header(document, header)

        # One Word paragraph for each blank-line-separated block of
        # text. Web addresses are
        # defanged here too, in case Phi-4 wrote one out in full.
        blocks = [
            b.strip()
            for b in defang_links(
                _ILLEGAL_CHARACTERS.sub("", text or "")
            ).split("\n\n")
            if b.strip()
        ]
        for block in blocks or [NOT_PROVIDED]:
            _add_block(document, block)


# One block of section text: its lines that start with "- " become Word
# bullet points (the Missing Information list), and the other lines are
# joined into ordinary paragraphs.
# Inputs: the document and the block of text.
def _add_block(document, block):
    lines = []

    # Adds the ordinary lines collected so far as one paragraph
    def flush():
        if lines:
            paragraph = document.add_paragraph(" ".join(lines))
            paragraph.paragraph_format.space_after = Pt(6)
            lines.clear()

    for line in block.split("\n"):
        line = line.strip()
        if line.startswith("- "):
            flush()
            document.add_paragraph(line[2:], style="List Bullet")
        elif line:
            lines.append(line)
    flush()


# The Grant Writer Readiness Package is built in steps, so that it can
# still be
# created from the collected data alone when Phi-4 cannot write its
# text:
#
#   document = start_package(request)
#   add_generated_text(document, sections)   # only when Phi-4 succeeded
#   add_collected_data(document, layout, request)   # the "Submitted
#   Information" appendix
#   package_bytes(document)
#
# request is the data as it will be saved (storage.as_stored()) plus
# readiness_score
# and submitted_at. It is only read, never changed.


# The line under the package title that says its contents are not
# verified
UNVERIFIED_NOTICE = (
    "Everything in this package is as stated by the requester and has not been"
    " verified. Confirm approvals, funding and figures before using them in a"
    " grant application."
)


# New document with the package title, the submission date and score,
# and UNVERIFIED_NOTICE.
# The request number is not shown: the package is built before the
# request is saved.
def start_package(request):
    document = Document()

    document.add_heading("Grant Writer Readiness Package", level=0)

    summary = document.add_paragraph()
    summary.add_run("Submitted: ").bold = True
    summary.add_run(f"{request['submitted_at']:%B %d, %Y at %I:%M %p}\n")
    summary.add_run("Readiness score: ").bold = True
    summary.add_run(f"{round(float(request['readiness_score']) * 100)}%")

    # Every fact in the package is the requester's own claim: a false
    # one (such as "the Sheriff
    # has approved this project") cannot be told apart from a true one
    # by the program
    notice = document.add_paragraph()
    notice.add_run(UNVERIFIED_NOTICE).italic = True
    return document


# Add the Phi-4 text: sections is the {section title: generated text}
# dictionary
# from ASSISTANT.generate_section(). The appendix added after it starts
# on a new page.
def add_generated_text(document, sections):
    _add_generated_sections(document, sections)
    document.add_page_break()


# Add the appendix with the information collected from the user, one
# table per template
# group. The appendix title, group headings, item titles and field
# labels come from
# config/package_config.json (see package_config.py); the appendix is
# always added, with
# or without the generated text. layout describes the template (see
# build_layout() in app.py).
def add_collected_data(document, layout, request):
    intake = request.get("intake") or {}
    intake_specs = layout["groups"]["intake"]

    document.add_heading(package_config.CONFIG["appendix_title"], level=0)
    document.add_heading(package_config.group_heading("intake"), level=1)
    _add_table(
        document,
        intake_specs,
        {field: intake.get(field) for field in intake_specs},
    )

    for group in layout["list_groups"]:
        document.add_heading(package_config.group_heading(group), level=1)
        items = request.get(group) or []

        if not items:
            document.add_paragraph(NOT_PROVIDED)

        for number, item in enumerate(items, start=1):
            document.add_heading(
                f"{package_config.item_title(group)} {number}", level=2
            )
            _add_table(document, layout["groups"][group], item)


# The finished document as the bytes of a .docx file
def package_bytes(document):
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


# The whole package in one call. sections is optional: when given, the
# generated
# text comes first and the appendix follows on a new page; without it,
# the document
# contains only the appendix. layout describes the template
# (see build_layout() in app.py).
def build_package(layout, request, sections=None):
    document = start_package(request)
    if sections:
        add_generated_text(document, sections)
    add_collected_data(document, layout, request)
    return package_bytes(document)


# File name that identifies the request, for example
# Aviation_Section_2026-10-11_request-7.docx
def package_filename(request_id, requesting_division, submitted_at):
    division = (
        re.sub(r"[^A-Za-z0-9]+", "_", requesting_division or "").strip("_")
        or "Grant_request"
    )
    return f"{division}_{submitted_at:%Y-%m-%d}_request-{request_id}.docx"
