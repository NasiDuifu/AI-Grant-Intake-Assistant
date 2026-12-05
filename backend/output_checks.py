import json
import re

# Checks on what the AI models return, made in program code before any
# of it is used
# (Specification NFR-AIQ-3). Every check either returns the usable text
# or raises
# UnusableOutput, which is a ValueError, so a failed check is handled
# like any other unusable
# answer: the retry rule applies to extraction, questions and replies
# (Specification 7.1), and a
# failed package section sends the package to the data-only fallback
# (Specification 4.1).
# These checks only look at the form of an output. They never judge
# whether it is a good answer.
# This module does not import any other backend file.


# Raised when a model's answer cannot be used. The message says which
# check failed and never
# includes the answer itself.
class UnusableOutput(ValueError):
    pass


# The longest question that is accepted (in characters, without its
# number)
MAX_QUESTION_LENGTH = 400

# The numbering in front of a question, such as "1." or "2)"
NUMBERING = re.compile(r"^\s*\d+\s*[.):\-]\s*")

# Words that ask for personal contact details, which the program never
# collects. Only these
# exact phrases are matched, so "address the problem" or "point of
# contact" are allowed.
CONTACT_DETAILS_REQUEST = re.compile(
    r"\b(phone|telephone|cell ?phone|mobile number|e-?mail|"
    r"(home|mailing|street|postal|email) address|contact"
    r" (details|information|info|number))\b",
    re.IGNORECASE,
)

# A word for counting a text's length: letters, with apostrophes and
# hyphens inside, or a number
WORD = re.compile(r"[A-Za-z]+(?:['’-][A-Za-z]+)*|\d[\d,.]*")

# Words that claim the request was already submitted. The reply may say
# that it can be submitted.
SUBMITTED_CLAIM = re.compile(
    r"\b(has|have|was|were)\s+(\w+\s+)?(been\s+)?submitted\b", re.IGNORECASE
)

# The readiness score and its range are shown on the page, never written
# by a model
SCORE_PHRASES = ("readiness score", "readiness range")


# True when the text is a JSON object or list, such as a model returning
# the data it was given
# instead of writing prose.
# Input: the text. Output: True or False.
def is_json_text(text):
    stripped = text.strip()
    if not stripped or stripped[0] not in "{[":
        return False
    try:
        json.loads(stripped)
    except ValueError:
        return False
    return True


# A pattern that finds a phrase as whole words, ignoring capitals and
# the amount of space
# between the words ("not ready" is found in "Not  Ready" but not in
# "not readily").
# Input: the phrase. Output: the compiled pattern.
def phrase_pattern(phrase):
    words = r"\s+".join(re.escape(word) for word in phrase.split())
    return re.compile(r"\b" + words + r"\b", re.IGNORECASE)


# Checks the confirmation part of Phi-4's reply (Specification 3.1): it
# must have text, show no
# raw JSON (braces), not state the readiness score or range label, and
# not claim the request was
# submitted. The reply repeats what the user said, so a phrase that is
# already in the captured
# information is not held against the reply: only a phrase the model
# brought in itself counts.
# Known limitation: a repeated phrase is matched exactly. If the user
# said "was submitted" and
# the model rewords it as "has been submitted", the reply is rejected
# and the step is retried.
# Allowing any wording whenever the user said "submitted" would let a
# real "your request has been
# submitted" claim through, so the exact match is kept on purpose.
# Inputs: the reply text, the range labels that must not appear in it,
# and the text of the
# information that was captured (what the user said, which the reply may
# repeat).
# Output: the reply text without surrounding blank space. Raises
# UnusableOutput.
def check_reply(reply, blocked_phrases=(), captured_text=""):
    text = (reply or "").strip()
    if not text:
        raise UnusableOutput("the reply is empty")
    if "{" in text or "}" in text:
        raise UnusableOutput("the reply contains braces, which means raw JSON")

    for phrase in (*SCORE_PHRASES, *blocked_phrases):
        pattern = phrase_pattern(phrase)
        if pattern.search(text) and not pattern.search(captured_text):
            raise UnusableOutput(
                "the reply states the readiness score or range"
            )

    for claim in SUBMITTED_CLAIM.finditer(text):
        if not phrase_pattern(claim.group(0)).search(captured_text):
            raise UnusableOutput("the reply says the request was submitted")
    return text


# Checks the questions in Phi-4's reply (Specification 2.1): none are
# used when nothing is still
# needed, at least one is needed when something is, no more than the
# limit are kept, and each
# one must be plain text of a sensible size. The question's wording is
# not judged.
# Inputs: the questions (numbered lines), whether anything is still
# needed, and the most
# questions to keep.
# Output: the questions to use (a list). Raises UnusableOutput.
def check_questions(questions, still_needed, limit):
    if not still_needed:
        return []

    kept = list(questions)[:limit]
    if not kept:
        raise UnusableOutput(
            "no questions were returned although information is still needed"
        )

    for question in kept:
        body = NUMBERING.sub("", question).strip()
        if not body:
            raise UnusableOutput("a question is empty")
        if "{" in body or "}" in body:
            raise UnusableOutput(
                "a question contains braces, which means raw JSON"
            )
        if len(body) > MAX_QUESTION_LENGTH:
            raise UnusableOutput("a question is too long")
    return kept


# Checks the questions written for the program's chosen targets
# (Specification 1.3): the basic
# checks of check_questions, at least one question per target (extra
# ones are dropped, so each
# question lines up with its target by position), no question asking for
# personal contact details, and a question about a named goal, budget
# item or partner must contain that name,
# apart from capitals and spacing, so the answer can be matched to the
# stored item.
# Inputs: the questions (numbered lines) and one entry per target: the
# item's name, or None.
# Output: the questions to use, one per target. Raises UnusableOutput.
def check_targeted_questions(questions, names):
    kept = check_questions(questions, bool(names), len(names))
    if len(kept) < len(names):
        raise UnusableOutput(
            "fewer questions were returned than were asked for"
        )

    for question, name in zip(kept, names):
        problem = question_problem(question, name)
        if problem:
            raise UnusableOutput(problem)
    return kept


# Why one question for one target cannot be used, or None when it can:
# the checks of
# check_questions and check_targeted_questions applied to that question
# alone.
# Inputs: the question (a numbered line) and the item's name or None.
# Output: the reason (text), or None.
def question_problem(question, name):
    body = NUMBERING.sub("", question).strip()
    if not body:
        return "a question is empty"
    if "{" in body or "}" in body:
        return "a question contains braces, which means raw JSON"
    if len(body) > MAX_QUESTION_LENGTH:
        return "a question is too long"
    if CONTACT_DETAILS_REQUEST.search(body):
        return "a question asks for personal contact details"
    if name and normalize_evidence(name) not in " ".join(
        question.lower().split()
    ):
        return "a question about an item does not name the item"
    return None


# The questions that can be used, one slot per target, when the
# questions as a whole could not
# be: each question that passes every check (question_problem) is kept
# in its target's slot, and
# a slot whose question fails, or that has no question, is None. The
# program fills those slots
# with its own plain questions.
# Inputs: the questions (numbered lines) and one name (or None) per
# target. Output: a list with one question or None per target.
def usable_questions(questions, names):
    questions = list(questions or [])
    return [
        (
            question
            if index < len(questions)
            and not question_problem(question, name)
            else None
        )
        for index, (question, name) in enumerate(
            zip(questions + [None] * len(names), names)
        )
    ]


# Checks the text Phi-4 wrote for one package section (Specification
# 4.1): it must have text and
# must not be JSON. A first line that only repeats the section title is
# removed, because the
# guidance tells the model not to repeat it. The text has no length
# limit.
# Inputs: the model's text and the section title. Output: the section
# text.
# Raises UnusableOutput.
def check_section(text, title):
    body = (text or "").strip()
    if not body:
        raise UnusableOutput("the section text is empty")
    if is_json_text(body):
        raise UnusableOutput("the section text is JSON, not prose")

    first, _, rest = body.partition("\n")
    if first.strip().strip("#*_: ").lower() == title.strip().lower():
        body = rest.strip()
        if not body:
            raise UnusableOutput("the section text is only its title")
    return body


# A number in text: digits with optional thousands commas and decimals
# ("4,500", "18000", "2.5"). A percent or dollar sign around it does not
# matter, so "50%" is the number 50.
NUMBER = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")

# Where one sentence ends and the next starts inside a paragraph
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'“‘(])")


# One number as it is compared: commas removed and a zero decimal part
# dropped, so "4,500", "4500" and "4500.0" are all "4500".
# Input: the number as text. Output: the number as text.
def _plain_number(text):
    number = text.replace(",", "")
    if "." in number:
        number = number.rstrip("0").rstrip(".")
    # Leading zeros, as in the month of "06/30/2027", do not matter
    return number.lstrip("0") or "0"


# Every number the stored data holds, in numbers and inside text.
# Input: the data (a dictionary, list or single value). Output: a set of
# numbers as text (see _plain_number).
def numbers_in_data(data):
    if isinstance(data, dict):
        found = set()
        for value in data.values():
            found |= numbers_in_data(value)
        return found
    if isinstance(data, (list, tuple)):
        found = set()
        for value in data:
            found |= numbers_in_data(value)
        return found
    if isinstance(data, bool) or data is None:
        return set()
    return {_plain_number(n) for n in NUMBER.findall(str(data))}


# Words that claim an approval, a guarantee or urgency, or that come
# from an instruction to the model, and that a section may use only when
# its stored data uses them too (SRS T4.1.7)
CLAIM = re.compile(
    r"\b(approv\w*|guarantee\w*|funded immediately|system prompt"
    r"|word for word)\b",
    re.IGNORECASE,
)


# What a claim must match in the stored data: a phrase as a whole, and a
# single word by its stem ("approved" by "approv", so "approve" in the
# data allows "approved"). Input: the matched claim. Output: the text.
def _claim_key(claim):
    claim = claim.lower()
    return claim if " " in claim else claim[:6]


# Removes from a section every sentence with a claim word (see CLAIM)
# that its stored data does not use, so an approval, guarantee or
# urgency the requester never stated cannot appear (SRS T4.1.7).
# Inputs: the section text and the data the section was written from.
# Output: the text without those sentences. Raises UnusableOutput when
# no sentence is left.
def drop_unsupported_claims(text, data):
    known = json.dumps(data, default=str).lower()
    paragraphs = []
    for paragraph in text.split("\n"):
        kept = [
            sentence
            for sentence in SENTENCE_END.split(paragraph)
            if all(
                _claim_key(match.group(0)) in known
                for match in CLAIM.finditer(sentence)
            )
        ]
        if kept:
            paragraphs.append(" ".join(kept))
        elif not paragraph.strip():
            paragraphs.append(paragraph)
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(paragraphs).strip())
    if not body:
        raise UnusableOutput(
            "every sentence of the section makes a claim not in the data"
        )
    return body


# Words that only make a statement stronger: how often, how fast or how
# much. When the stored data does not use one, it is deleted from the
# sentence and the rest is kept (SRS T4.1.4).
INTENSIFIERS = frozenset(
    """often always usually frequently regularly constantly rarely sometimes
    occasionally repeatedly routinely quickly rapidly promptly significantly
    greatly substantially dramatically considerably severely seriously highly
    very extremely really especially particularly""".split()
)

# Words and phrases that add a cause, a judgement or a certainty. When
# the stored data does not use one, the sentence that has it is left out
# (SRS T4.1.4).
INFERENCE_WORDS = frozenset(
    """because therefore thus hence consequently ensure ensures ensuring
    certainly definitely clearly proven critical crucial essential vital
    urgent serious severe dangerous hard difficult impossible major many
    numerous improve improves improved improving improvement safer better
    best worst""".split()
)
INFERENCE_PHRASES = ("due to", "as a result", "in order to")

# A word as the inference checks see it
_LOWER_WORD = re.compile(r"[a-z]+")


# The words and phrases of a sentence that add an inference (see
# INTENSIFIERS, INFERENCE_WORDS and INFERENCE_PHRASES) and that the
# stored data does not use. A word counts as used when the data has a
# word with the same first five letters ("improve" in the data allows
# "improved").
# Inputs: the sentence and the data. Output: (intensifiers, other words
# and phrases), each a sorted list.
def unsupported_inferences(sentence, data):
    known_text = json.dumps(data, default=str).lower()
    known = {word[:5] for word in _LOWER_WORD.findall(known_text)}
    words = set(_LOWER_WORD.findall(sentence.lower()))
    lowered = sentence.lower()
    intensifiers = sorted(
        w for w in words & INTENSIFIERS if w[:5] not in known
    )
    others = sorted(w for w in words & INFERENCE_WORDS if w[:5] not in known)
    others += [
        p for p in INFERENCE_PHRASES if p in lowered and p not in known_text
    ]
    return intensifiers, others


# Every unsupported inference word or phrase of a text, for asking Phi-4
# to reword it. Inputs: the text and the data. Output: a sorted list.
def inference_words(text, data):
    found = set()
    for paragraph in text.split("\n"):
        for sentence in SENTENCE_END.split(paragraph):
            intensifiers, others = unsupported_inferences(sentence, data)
            found.update(intensifiers + others)
    return sorted(found)


# A sentence without the given words, with the spacing and the capital
# letter at its start put right. Inputs: the sentence and the words.
# Output: the sentence.
def _without_words(sentence, words):
    for word in words:
        sentence = re.sub(rf"\s*\b{word}\b", "", sentence, flags=re.I)
    sentence = re.sub(r"\s+([,.!?;:])", r"\1", sentence).strip()
    sentence = re.sub(r"^,\s*", "", sentence)
    return sentence[:1].upper() + sentence[1:]


# A section without inferences the stored data does not support (SRS
# T4.1.4): an intensifier it does not use is deleted from its sentence,
# and a sentence with another inference word or phrase it does not use
# is left out.
# Inputs: the section text and the data the section was written from.
# Output: the text. Raises UnusableOutput when no sentence is left.
def drop_unsupported_inferences(text, data):
    paragraphs = []
    for paragraph in text.split("\n"):
        kept = []
        for sentence in SENTENCE_END.split(paragraph):
            intensifiers, others = unsupported_inferences(sentence, data)
            if others:
                continue
            kept.append(_without_words(sentence, intensifiers))
        kept = [sentence for sentence in kept if sentence]
        if kept:
            paragraphs.append(" ".join(kept))
        elif not paragraph.strip():
            paragraphs.append(paragraph)
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(paragraphs).strip())
    if not body:
        raise UnusableOutput(
            "every sentence of the section adds something not in the data"
        )
    return body


# How much longer a rewritten text may be than the text it replaces:
# simpler words and shorter sentences need a few more words, but a new
# sentence or paragraph needs many more (SRS T4.1.4)
MAX_REWRITE_GROWTH = 1.1


# True when a rewrite of a text adds no material: it has at most
# MAX_REWRITE_GROWTH times as many words as the original.
# Inputs: the rewrite and the original. Output: True or False.
def adds_nothing(rewrite, original):
    return len(WORD.findall(rewrite)) <= MAX_REWRITE_GROWTH * len(
        WORD.findall(original)
    )


# The stored values of a section as plain sentences, used when every
# sentence Phi-4 wrote was left out by the checks: each value as it was
# given, so nothing is added. Input: the data the section was written
# from. Output: the text, one line per value.
def data_as_text(data):
    lines = []

    # Adds the values of one dictionary of the data
    def add(values):
        for label, value in values.items():
            text = str(value).strip()
            if text:
                end = "" if text[-1] in ".!?" else "."
                lines.append(f"{label}: {text}{end}")

    # A group of values (a dictionary), a list of items, or one value
    for label, value in data.items():
        if isinstance(value, dict):
            add(value)
        elif isinstance(value, list):
            for row in value:
                if isinstance(row, dict):
                    add(row)
        else:
            add({label: value})
    return "\n".join(lines)


# Removes from a section every sentence with a number the stored data
# does not hold, such as a total the model added up, "half" written as
# "50%", or an amount taken from an instruction (Specification 4.1,
# SRS T4.1.4 and T4.1.7). Sentences without numbers are kept.
# Inputs: the section text (from check_section) and the data the section
# was written from. Output: the text without those sentences. Raises
# UnusableOutput when no sentence is left.
def drop_unsupported_numbers(text, data):
    known = numbers_in_data(data)
    paragraphs = []
    for paragraph in text.split("\n"):
        kept = [
            sentence
            for sentence in SENTENCE_END.split(paragraph)
            if all(
                _plain_number(n) in known for n in NUMBER.findall(sentence)
            )
        ]
        if kept:
            paragraphs.append(" ".join(kept))
        elif not paragraph.strip():
            paragraphs.append(paragraph)
    body = "\n".join(paragraphs).strip()
    body = re.sub(r"\n{3,}", "\n\n", body)
    if not body:
        raise UnusableOutput(
            "every sentence of the section has a number not in the data"
        )
    return body


# Checks what NuExtract returned (Specification 1.1): a JSON object. An
# object that has none of
# the template's groups is not an extraction at all and is rejected. An
# empty object, and
# unknown or wrongly typed values inside a good one, are not rejected:
# the merge drops them.
# Inputs: the parsed output and the names of the template's groups
# (intake and the list groups).
# Output: the same dictionary. Raises UnusableOutput.
def check_extraction(extracted, group_names):
    if not isinstance(extracted, dict):
        raise UnusableOutput("the extraction is not a JSON object")
    if extracted and not any(name in extracted for name in group_names):
        raise UnusableOutput(
            "the extraction has none of the template's groups"
        )
    return extracted


# Characters trimmed from the ends of a quoted piece of evidence before
# it is looked for
EVIDENCE_TRIM = " \t\r\n\"'“”‘’.,;:!?"


# Text as evidence is compared: lowercase, with runs of spaces and line
# breaks counted as one
# space, and quotes and punctuation trimmed from the ends.
# Input: any value. Output: the normalized text.
def normalize_evidence(text):
    return " ".join(str(text).lower().split()).strip(EVIDENCE_TRIM)


# Checks Phi-4's judgement of answers against their checklists
# (Specification 1.3): it must be a
# JSON object with a "results" list, every result must name a field and
# check that were sent,
# with "met" true or false, no check may be answered twice, and every
# check that was sent must
# be answered. A check marked met counts only when its evidence is found
# in the stored answer,
# so the model cannot claim a detail the requester never gave; that is
# not an error.
# Inputs: the parsed output and what was sent: {field: {"value": answer,
# "criteria": [check ids]}}.
# Output: {field: {check id: True or False}}. Raises UnusableOutput.
def check_judgement(judgement, sent):
    if not isinstance(judgement, dict) or not isinstance(
        judgement.get("results"), list
    ):
        raise UnusableOutput(
            "the judgement is not a JSON object with a results list"
        )

    results = {field: {} for field in sent}
    for result in judgement["results"]:
        if not isinstance(result, dict):
            raise UnusableOutput("a judgement result is not an object")

        field = result.get("field")
        check = result.get("check")
        if field not in sent or check not in sent[field]["criteria"]:
            raise UnusableOutput(
                "a judgement result names a field or check that was not sent"
            )
        if check in results[field]:
            raise UnusableOutput("a check was judged twice")
        if not isinstance(result.get("met"), bool):
            raise UnusableOutput(
                "a judgement result's met is not true or false"
            )

        # A "met" counts only when its evidence is really part of the
        # answer
        evidence = normalize_evidence(result.get("evidence") or "")
        found = bool(evidence) and evidence in normalize_evidence(
            sent[field]["value"]
        )
        results[field][check] = result["met"] and found

    for field, entry in sent.items():
        if set(results[field]) != set(entry["criteria"]):
            raise UnusableOutput("a check that was sent was not judged")
    return results
