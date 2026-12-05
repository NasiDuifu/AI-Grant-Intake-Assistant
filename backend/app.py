from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Request,
    Response,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from pathlib import Path
from dotenv import load_dotenv

import logging
import math
from contextlib import asynccontextmanager
from datetime import datetime
import app_config
import auth
import event_log
import messages
import ollama_status
import package_config
import packager
import retry
import scoring
import sections
import storage
import template
import grant_assistant
from grant_assistant import GrantAssistant
from sessions import SessionStore
from extraction import IDENTIFYING_FIELDS

# Database credentials live in backend/.env (see .env.example), never in
# code
load_dotenv(Path(__file__).parent / ".env")


# Starts the event log when the server starts and stops it when the
# server stops. Only this
# module's own logger is set up (see event_log.py), so the other
# libraries' log lines are left
# as they were. A test that only imports this file does not start the
# log, so it never writes
# to the real log files.
@asynccontextmanager
async def lifespan(_app):
    event_log.setup(
        APP_CONFIG["log_directory"], APP_CONFIG["log_retention_days"]
    )
    event_log.log_event("server", "started")
    yield
    event_log.log_event("server", "stopped")
    event_log.close()


app = FastAPI(lifespan=lifespan)

# No CORS settings are needed: the page and /api are served from the
# same address, through
# NGINX (or the Vite proxy while developing), so the browser never makes
# a cross-origin call.


# A request that is not in the expected shape (for example a missing
# session ID) gets fixed
# text, not the list of field errors that FastAPI would send by default.
@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, error: RequestValidationError):
    return JSONResponse(
        status_code=422, content={"detail": INVALID_REQUEST_MESSAGE}
    )


# Describes the grant request template for the modules that need it
# (scoring, storage,
# packager), so they do not import template.py themselves. "groups" maps
# each group
# name to its fields (name -> schema entry, in template order) and
# "list_groups" names
# the groups that hold a list of items.
def build_layout():
    groups = {"intake": template.get_field_specs("intake")}
    for group in template.LIST_GROUPS:
        groups[group] = template.get_field_specs(group)
    return {"groups": groups, "list_groups": list(template.LIST_GROUPS)}


LAYOUT = build_layout()


# Loaded and checked once at startup. A bad config stops the server
# here.
READINESS_CONFIG = scoring.load_config(LAYOUT)

# The package's names and labels are checked against the template at
# startup as well
package_config.validate_package_config(package_config.CONFIG, LAYOUT)

# Settings that can change without changing code (models, prompt limit,
# idle times, roles and
# demo accounts). Loaded and checked once at startup. A bad setting
# stops the server here.
APP_CONFIG = app_config.load_app_config()


# Writes the log entry for a session that was removed for being idle.
# Inputs: the session ID and how many seconds the session had been idle
# when the server noticed
# (sessions are only checked when the server is used, so this can be
# longer than the limit).
def log_session_expired(session_id, idle_seconds):
    event_log.log_event(
        "session", "expired", session_id, idle_seconds=int(idle_seconds)
    )


# One grant state per browser session, held in server memory
SESSIONS = SessionStore(
    idle_seconds=APP_CONFIG["session_idle_seconds"],
    extraction_model=APP_CONFIG["models"]["extraction"],
    extraction_context_tokens=APP_CONFIG["extraction_context_tokens"],
    on_idle_removed=log_session_expired,
)

# The readiness range labels. They are shown by the page only, so a
# reply written by Phi-4
# that contains one is rejected.
READINESS_LABELS = [
    entry["label"] for entry in READINESS_CONFIG["scoring"]["ranges"].values()
]

# Phi-4 writes the conversational reply and the follow-up questions
ASSISTANT = GrantAssistant(
    model=APP_CONFIG["models"]["assistant"], blocked_phrases=READINESS_LABELS
)

# The sign-in tokens that are valid right now, held in server memory
TOKENS = auth.TokenStore(APP_CONFIG["token_idle_seconds"])

# The accounts that may sign in; the sign-in endpoint asks this list and
# never reads the accounts itself
ACCOUNTS = auth.AccountList(APP_CONFIG["demo_accounts"])

# Fixed program text. These replies are never written by a model.
PROMPT_INSTRUCTIONS = (
    "Tell me about your request in full sentences, and say what each fact is"
    " about, like this: \"Our division is the Aviation Section, and we want"
    " $32,000 for four drones.\" Your readiness score is on this page. When"
    " you're ready, press the submit button."
)
NOTHING_CAPTURED_MESSAGE = (
    "I didn't find any new information in that message."
)

# The longest prompt (in characters) that is sent to a model. Longer
# ones are refused. The
# front end reads the same value from /api/config.
MAX_PROMPT_LENGTH = APP_CONFIG["max_prompt_length"]
PROMPT_TOO_LONG_MESSAGE = (
    f"Your message is longer than {MAX_PROMPT_LENGTH} characters, so nothing"
    " was changed. Please shorten it or send it in parts."
)

# Fixed text for the errors a user can be shown (Specification 7.2). The
# real reason is only
# written to the log, never sent to the page.
DATABASE_UNREACHABLE_MESSAGE = (
    "The database could not be reached. Please try again later."
)
SUBMIT_FAILED_MESSAGE = (
    "It could not be saved, so nothing was stored. Please try again."
)
LOAD_REQUESTS_FAILED_MESSAGE = (
    "The submitted requests could not be loaded. Please try again."
)
DOWNLOAD_FAILED_MESSAGE = (
    "The readiness package could not be downloaded. Please try again."
)
INVALID_REQUEST_MESSAGE = "The request was not valid."
MISSING_SESSION_MESSAGE = (
    "Your request could not be submitted because it has no session. Please"
    " reload the page and try again."
)
CHAT_PENDING_MESSAGE = (
    "Your last message is still being processed. Please wait for the reply."
)
CHAT_FAILED_MESSAGE = "Your message could not be processed. Please try again."

# What the page is told when the server no longer has the session it
# sent
SESSION_EXPIRED_MESSAGE = (
    "Your session has expired because it was idle for too long or the server"
    " restarted."
)
# Used when reading the message failed for a reason that does not fit a
# more specific message
EXTRACTION_ERROR_MESSAGE = messages.extraction_failed("other")

GROUP_LABELS = {
    "goals": "Goal",
    "budget": "Budget item",
    "partners": "Partner",
}

# Fields about a person, where a question may ask only for a name or job
# title, never for a
# phone number, email or address
NAME_ONLY_FIELDS = {"project_point_of_contact"}

# How the missing list groups are described to Phi-4
MISSING_GROUP_LABELS = {
    "goals": "project goals or objectives",
    "budget": (
        "budget items (what will be purchased or funded and what it costs)"
    ),
    "partners": "partner agencies or organizations",
}

DOCX_MEDIA_TYPE = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)


class ChatPayload(BaseModel):
    message: str
    session_id: str | None = None


class SessionPayload(BaseModel):
    session_id: str


class LoginPayload(BaseModel):
    username: str
    password: str


# Finds the session that a request belongs to (Specification 11.5).
# Input: the session ID the page sent (None or empty on a first visit).
# Output: the session. No ID starts a new session. An ID the server does
# not know (the
# session was removed for being idle too long, or the server restarted)
# is refused with
# 410, so the page can tell the user; it is never given a new session
# without being told.
def session_for_request(session_id):
    if not session_id:
        session = SESSIONS.create()
        event_log.log_event("session", "started", session.id)
        return session

    session = SESSIONS.get(session_id)
    if session is None:
        refuse_unknown_session(session_id)
    return session


# Refuses a request that names a session the server does not have: logs
# it and sends 410.
# Input: the session ID the page sent. It is only written to the log in
# a safe form.
def refuse_unknown_session(session_id):
    event_log.log_event(
        "session", "not_found", session_id, level=logging.WARNING
    )
    raise HTTPException(status_code=410, detail=SESSION_EXPIRED_MESSAGE)


# Writes one failure to the log: the step, the attempt number, the
# session ID (or "-" when
# there is none), the signed-in user (only for the dashboard), and the
# kind of error. Only the
# type of the error is written, never its text or its traceback, because
# those can hold what
# the user typed, passwords or addresses.
# Inputs: the step's name, the session ID, the attempt number, the
# error, and the user's name
# (None when nobody is signed in).
def record_failure(step, session_id, attempt, error, user=None):
    event_log.log_event(
        "failure",
        "error",
        session_id,
        user,
        level=logging.WARNING,
        step=step,
        attempt=attempt,
        error_type=type(error).__name__,
    )


# Runs one AI step with the retry rules from the configuration
# (Specification 7.1): a failed
# call or unusable answer is tried again with the same input until the
# window ends, and an
# unreachable Ollama (or a missing model) is never tried again. Every
# failed attempt is logged.
# Inputs: the step's name, the session ID for the log, and a function
# that makes one attempt
# (it is given the seconds the attempt may take).
# Output: what the first valid attempt returned. Raises retry.StepFailed
# when the step failed.
def run_ai_step(step, session_id, attempt):
    settings = APP_CONFIG["ai_retry"]
    try:
        return retry.run_step(
            step,
            attempt,
            window_seconds=settings["window_seconds"],
            delay_seconds=settings["delay_seconds"],
            call_timeout_seconds=settings["call_timeout_seconds"],
            on_failure=lambda name, number, error: record_failure(
                name, session_id, number, error
            ),
            never_retry=ollama_status.is_unavailable,
            min_attempt_seconds=settings["min_attempt_seconds"],
        )
    except retry.StepFailed as failed:
        event_log.log_event(
            "ai_step",
            "gave_up",
            session_id,
            level=logging.ERROR,
            step=step,
            kind=ollama_status.classify(failed.reason),
            attempts=failed.attempts,
            retried="no" if failed.not_retried else "yes",
        )
        raise


# Plain-language text for one changed field, with the old value if it
# was overwritten
def describe_change(change):
    label = change["field"].replace("_", " ")
    if change["group"] in GROUP_LABELS:
        label = (
            f"{GROUP_LABELS[change['group']]} {change['index'] + 1}, {label}"
        )

    line = f"{label}: {change['new_value']}"
    if "previous_value" in change:
        line += f" (was: {change['previous_value']})"
    return line


# The program-written sentences that tell the user which stored answers
# their message did not
# change because of the overwrite guard
# (GrantExtractor._allowed_intake_updates), and how to
# replace them if that was what they meant. Without it a blocked
# correction would be silent.
# Input: the intake fields whose stored answer was kept. Output: the
# text ("" when there are none).
def kept_answers_notice(fields):
    if not fields:
        return ""
    labels = [
        f'"{package_config.plain_field_name(field)}"' for field in fields
    ]
    if len(labels) == 1:
        return (
            f"Your answer for {labels[0]} was already saved, so I did not"
            " change it. If you wanted to replace it, send the new answer in"
            " a message of its own."
        )
    joined = ", ".join(labels[:-1]) + " and " + labels[-1]
    return (
        f"Your answers for {joined} were already saved, so I did not change"
        " them. If you wanted to replace them, send each new answer in a"
        " message of its own."
    )


# What the user is told when part of their message was addressed to the
# program (prompt
# injection, see injection_checks)
INSTRUCTION_NOTICE = (
    "Part of your message looked like an order to the program, not facts"
    " about your request. That part was not saved."
)


# The program-written notices about one message: answers the overwrite
# guard kept, and text
# addressed to the program that was removed.
# Input: the session's extractor after the message was applied. Output:
# a list of notices.
def message_notices(extractor):
    notices = [kept_answers_notice(extractor.last_kept)]
    if extractor.last_instruction_found:
        notices.append(INSTRUCTION_NOTICE)
    return [notice for notice in notices if notice]


# A reply with the notices about the message added after it, each in its
# own paragraph.
# Inputs: the reply text and the notices (see message_notices). Output:
# the reply text.
def with_notices(reply, notices):
    return "\n\n".join([reply] + list(notices))


# Reply built by the program. Used when nothing was captured and when
# Phi-4 fails.
# Inputs: the list of changes, and the kind of failure when Phi-4 could
# not write a reply.
# Output: the reply text.
def build_reply(changes, failure_kind=None):
    if not changes:
        return f"{NOTHING_CAPTURED_MESSAGE} {PROMPT_INSTRUCTIONS}"

    # When Phi-4 could not write a reply, the first line says why (the
    # kind of failure)
    intro = (
        messages.reply_failed_intro(failure_kind)
        if failure_kind
        else "Your information was saved:"
    )
    return intro + "\n" + "\n".join(f"- {describe_change(c)}" for c in changes)


# Updates the session's stored statuses after its grant data changed
# (Specification 1.3). The
# program decides empty fields, short fields and list items itself
# (scoring.judge_without_model),
# then Phi-4 judges the long answers that changed against their
# checklists. Phi-4 is given only
# the answers and their checks, never the prompt or the field weights.
# Input: the session. Call with session.lock held.
# Raises retry.StepFailed when Phi-4's judgement failed: the fields it
# was judging keep no
# status (so they count as incomplete and are judged again after the
# next change).
def judge_statuses(session):
    extractor = session.extractor
    grant_data = extractor.get_data()
    needs_model = scoring.judge_without_model(
        grant_data, extractor.get_statuses(), READINESS_CONFIG
    )
    if not needs_model:
        return

    fields = [
        {
            "field": field,
            "label": package_config.plain_field_name(field),
            "value": str(grant_data["intake"][field]),
            "criteria": READINESS_CONFIG["intake"][field]["criteria"],
        }
        for field in needs_model
    ]
    judgement = run_ai_step(
        "judging",
        session.id,
        lambda timeout: ASSISTANT.judge_fields(fields, timeout=timeout),
    )
    for field, results in judgement.items():
        status = scoring.status_from_checks(
            READINESS_CONFIG["intake"][field], results
        )
        extractor.set_judgement(field, results, status)


# Readiness from stored statuses only; no model is involved
# (Specification 4.1).
# Input: the statuses (see GrantExtractor.get_statuses()). Output: see
# scoring.evaluate().
def evaluate_readiness(statuses):
    return scoring.evaluate(statuses, READINESS_CONFIG)


def get_readiness(session):
    return evaluate_readiness(session.extractor.get_statuses())


# Plain-language text for one item_requires entry: a field's name, or "a
# or b" for an entry
# where any one of the fields is enough
def describe_item_field(entry):
    names = entry if isinstance(entry, list) else [entry]
    return " or ".join(package_config.plain_field_name(name) for name in names)


# Turns one question target from scoring.pick_targets into what Phi-4 is
# told about it.
# Inputs: the target and the grant data. Output: {"about": a
# plain-language line saying what is
# still needed, "name": the stored name of the item the question is
# about, or None}.
def describe_target(target, grant_data):
    group, key, kind = target["group"], target["key"], target["kind"]

    if group == "intake":
        label = package_config.plain_field_name(key)
        if kind == "empty":
            # The program never collects contact details, so only a name
            # or job title is asked for
            if key in NAME_ONLY_FIELDS:
                return {
                    "about": (
                        f"{label}: nothing has been provided yet. Ask only for"
                        " the name or job title of the person responsible,"
                        " not for any contact details"
                    ),
                    "name": None,
                }
            return {
                "about": f"{label}: nothing has been provided yet",
                "name": None,
            }
        answer = grant_data["intake"][key]
        optional = (
            " (optional, to strengthen the request)"
            if target["optional"]
            else ""
        )
        return {
            "about": (
                f'{label}: the answer so far is "{answer}". Still'
                f' needed{optional}: {target["check"]}'
            ),
            "name": None,
        }

    if kind == "new_item":
        return {
            "about": (
                f"{MISSING_GROUP_LABELS[group]}: none have been provided yet"
            ),
            "name": None,
        }

    name = grant_data[group][key][IDENTIFYING_FIELDS[group]]
    needed = ", ".join(
        describe_item_field(entry) for entry in target["fields"]
    )
    return {
        "about": f'{GROUP_LABELS[group]} "{name}": still needed: {needed}',
        "name": name,
    }


# The program's own plain question for one target, from the "ask"
# wording in
# config/readiness_config.json: the field's question when it is empty,
# the failed check's
# question, the group's question for a first item, or, for an item that
# lacks fields, its name
# and one short question per missing field (an entry where any one field
# will do joins its
# questions with "Or"). Used when Phi-4's question cannot be used; Phi-4
# never sees it.
# Inputs: the target (see pick_question_targets) and the grant data.
# Output: the question text.
def program_question(target, grant_data):
    group, kind = target["group"], target["kind"]
    if group == "intake":
        return target["ask"]
    rule = READINESS_CONFIG[group]
    if kind == "new_item":
        return rule["ask_new"]

    name = grant_data[group][target["key"]][IDENTIFYING_FIELDS[group]]
    asks = []
    for entry in target["fields"]:
        names = entry if isinstance(entry, list) else [entry]
        options = [rule["ask_fields"][field] for field in names]
        asks.append(
            " Or ".join(
                [options[0]]
                + [option[0].lower() + option[1:] for option in options[1:]]
            )
        )
    return f'About "{name}": ' + " ".join(asks)


# The program's own questions for every target, numbered like Phi-4's
# ("1. ..."), for when Phi-4
# could not write usable ones. Inputs: the targets and the grant data.
# Output: a list of questions.
def program_questions(targets, grant_data):
    return [
        f"{number}. {program_question(target, grant_data)}"
        for number, target in enumerate(targets, 1)
    ]


# Where the request stands for the reply (see
# GrantAssistant.generate_followup): with questions
# to ask, they are optional once the request is in the top ("ready")
# range; with none, the
# request is complete only when it scores 1, otherwise something is left
# that cannot be asked
# about (an answer that could not be judged) and the reply must not call
# the request complete.
# Inputs: the targets (see pick_question_targets) and the readiness (see
# scoring.evaluate).
# Output: one of the grant_assistant.STAGE_ values.
def reply_stage(targets, readiness):
    if targets:
        return (
            grant_assistant.STAGE_OPTIONAL
            if readiness["range"] == "ready"
            else grant_assistant.STAGE_ASKING
        )
    return (
        grant_assistant.STAGE_COMPLETE
        if readiness["score"] >= 1
        else grant_assistant.STAGE_STOPPED
    )


# Chooses what the next reply asks about: what is still incomplete, most
# important first
# (see scoring.pick_targets).
# Input: the session. Output: the targets (see scoring.pick_targets).
def pick_question_targets(session):
    extractor = session.extractor
    return scoring.pick_targets(
        extractor.get_data(),
        extractor.get_statuses(),
        extractor.get_checks(),
        READINESS_CONFIG,
    )


# Where one stored answer or list item stands, for the stored
# information panel: "empty" (no
# value), "filled" (complete), "needs_detail" (judged incomplete) or
# "unchecked" (a long answer
# that has a value but has not been judged, for example because judging
# failed).
# Inputs: the value (or item) and its stored status. Output: one of
# those four words.
def display_status(value, status):
    if not sections.has_information(value):
        return "empty"
    if status == scoring.COMPLETE:
        return "filled"
    if status == scoring.INCOMPLETE:
        return "needs_detail"
    return "unchecked"


# Each intake field's and list item's status and checklist, so the page
# can show when an answer
# counts as filled and what is needed for that (the same rules the score
# uses, from
# config/readiness_config.json). A check's "met" is true or false once
# the answer was judged,
# and null while it has not been.
# Input: the session. Output: {"intake": {field: {"required", "status",
# "checks": [{"text",
# "must", "met"}]}}, and for each list group: {"required", "item": the
# name of one item,
# "requires": [{"label", "fields"}], "items": [{"status", "requires":
# [{"label", "met",
# "value"}]}]}}. Call with session.lock held.
def field_status(session):
    extractor = session.extractor
    grant_data = extractor.get_data()
    statuses = extractor.get_statuses()
    checks = extractor.get_checks()

    # Intake: whether the field is required, its status, and each check
    # with its result
    intake = {}
    for field, rule in READINESS_CONFIG["intake"].items():
        status = display_status(
            grant_data["intake"].get(field), statuses["intake"].get(field)
        )
        results = checks.get(field) or {}
        intake[field] = {
            "required": rule["required"],
            "status": status,
            "checks": [
                {
                    "text": check["text"],
                    "must": check["must"],
                    "met": (
                        results.get(check["id"])
                        if status in ("filled", "needs_detail")
                        else None
                    ),
                }
                for check in rule.get("criteria", [])
            ],
        }

    # List groups: whether one item is required, and for each item which
    # needed fields it has
    result = {"intake": intake}
    for group in LAYOUT["list_groups"]:
        rule = READINESS_CONFIG[group]
        minimum = rule.get("min_required", rule.get("min_required_items", 0))
        requires = rule["item_requires"]
        items = []
        for item, status in zip(grant_data[group], statuses[group]):
            needed = []
            for entry in requires:
                names = entry if isinstance(entry, list) else [entry]
                present = [
                    item.get(name)
                    for name in names
                    if sections.has_information(item.get(name))
                ]
                needed.append(
                    {
                        "label": describe_item_field(entry),
                        "met": bool(present),
                        "value": present[0] if present else None,
                    }
                )
            items.append(
                {"status": display_status(item, status), "requires": needed}
            )
        result[group] = {
            "required": minimum > 0,
            "item": GROUP_LABELS[group],
            "requires": [describe_item_field(entry) for entry in requires],
            "items": items,
        }
    return result


# Everything the frontend needs to redraw one session. Call with
# session.lock held.
def session_response(session, reply=None, changes=None, failed=False):
    readiness = get_readiness(session)
    return {
        "session_id": session.id,
        "reply": reply,
        # True when the prompt could not be read, so the page gives the
        # typed text back
        "failed": failed,
        "questions": session.questions,
        "changed_fields": changes or [],
        "updated_dossier": session.extractor.get_data(copy_data=True),
        # Each field's status and checklist, for the stored information
        # panel
        "field_status": field_status(session),
        "readiness_score": readiness["score"],
        "readiness": readiness,
    }


# Answers a message that never reaches a model: an empty one, and one
# over the length limit.
# Inputs: the session and the message.
# Output: the reply data for the page (see session_response), or None
# when the message has to
# be processed with the models.
def reply_without_model(session, message):
    with session.lock:
        # Empty input never reaches a model
        if not message.strip():
            return session_response(session, reply=PROMPT_INSTRUCTIONS)

        # A prompt over the length limit never reaches a model, and
        # nothing is changed.
        # failed=True tells the page to give the typed text back so it
        # can be shortened.
        if len(message) > MAX_PROMPT_LENGTH:
            return session_response(
                session, reply=PROMPT_TOO_LONG_MESSAGE, failed=True
            )

    return None


# Processes one message with the models: extracts the information
# (NuExtract), then writes the
# reply and the follow-up questions (Phi-4). Call with the session's
# lock held.
# Inputs: the session and the message. Output: the reply data for the
# page (see session_response).
def process_chat(session, message):
    # NuExtract is given the original, unmodified prompt. If it fails,
    # the fixed message is
    # shown and nothing is changed.
    try:
        extracted = run_ai_step(
            "extraction",
            session.id,
            lambda timeout: session.extractor.extract_information(
                message, timeout
            ),
        )
    except retry.StepFailed as failed:
        reply = messages.extraction_failed(
            ollama_status.classify(failed.reason)
        )
        return session_response(session, reply=reply, failed=True)

    # A prompt that nearly filled NuExtract's context may have lost the
    # start of its
    # instructions, so it is logged for whoever maintains
    # extraction_context_tokens
    if session.extractor.prompt_near_context_limit():
        event_log.log_event(
            "extraction",
            "near_context_limit",
            session.id,
            level=logging.WARNING,
            prompt_tokens=session.extractor.last_prompt_tokens,
            context_tokens=session.extractor.context_tokens,
        )
    # Values NuExtract copied from its instructions' examples were
    # removed; the log names their fields
    for group, field in session.extractor.last_copied_examples:
        event_log.log_event(
            "extraction",
            "copied_example_removed",
            session.id,
            level=logging.WARNING,
            group=group,
            field=field,
        )
    # Text addressed to the program was removed; the log names the
    # fields, never the text
    if session.extractor.last_instruction_found:
        event_log.log_event(
            "extraction",
            "instruction_text_removed",
            session.id,
            level=logging.WARNING,
            fields=",".join(
                f"{g}.{f}"
                for g, f in session.extractor.last_instruction_fields
            )
            or "-",
        )
    # Goals and partners made from ordinary sentences were removed; the
    # log names their group only
    for group, _name in session.extractor.last_unsupported_items:
        event_log.log_event(
            "extraction", "unsupported_item_removed", session.id, group=group
        )

    # The intake fields the last questions asked about (the state has
    # not changed since they were
    # written), whose stored answers this message may replace
    open_fields = {
        t["key"]
        for t in pick_question_targets(session)
        if t["group"] == "intake"
    }
    changes = session.extractor.apply_extraction(extracted, open_fields)
    notices = message_notices(session.extractor)

    # Nothing changed: the earlier questions still stand. When the
    # message did contain answers
    # that the overwrite guard kept, the reply says so instead of
    # "nothing captured".
    if not changes:
        reply = "\n\n".join(notices) or build_reply(changes)
        return session_response(session, reply=reply)

    # Phi-4 judges the changed long answers. If it fails, the
    # information is already saved, the
    # changed answers count as incomplete, and no new questions are
    # written for this prompt
    # (Specification 1.3), so the reply says so with fixed text and the
    # earlier questions stay.
    try:
        judge_statuses(session)
    except retry.StepFailed as failed:
        reply = build_reply(changes, ollama_status.classify(failed.reason))
        return session_response(
            session, reply=with_notices(reply, notices), changes=changes
        )

    # Phi-4 writes the reply and one question per chosen target. If it
    # fails, the information is
    # already saved, so the reply says so with fixed text, and the
    # questions are the program's own
    # for what is missing now (the earlier ones may ask for what this
    # message just gave).
    captured = [describe_change(c) for c in changes]
    targets = pick_question_targets(session)
    grant_data = session.extractor.get_data()
    described = [describe_target(target, grant_data) for target in targets]
    stage = reply_stage(targets, get_readiness(session))
    unusable_tries = [0]

    # One attempt at the reply. After reply_tries unusable answers,
    # Phi-4 is not asked again: the
    # parts of its last answer that passed the checks are used, and the
    # program writes the
    # confirmation or the questions that did not pass.
    def reply_attempt(timeout):
        try:
            return ASSISTANT.generate_followup(
                captured,
                described,
                stage=stage,
                timeout=timeout,
            )
        except grant_assistant.FollowupError as unusable:
            unusable_tries[0] += 1
            partial = unusable.partial
            if (
                partial is None
                or unusable_tries[0] < APP_CONFIG["ai_retry"]["reply_tries"]
            ):
                raise
            record_failure("reply", session.id, unusable_tries[0], unusable)
            event_log.log_event(
                "ai_step", "program_questions", session.id, step="reply"
            )
            fallback = program_questions(targets, grant_data)
            questions = [
                question or fallback[index]
                for index, question in enumerate(partial["questions"])
            ]
            return {
                "reply": partial["reply"] or build_reply(changes),
                "questions": questions,
            }

    try:
        followup = run_ai_step("reply", session.id, reply_attempt)
    except retry.StepFailed as failed:
        session.questions = program_questions(targets, grant_data)
        reply = build_reply(changes, ollama_status.classify(failed.reason))
        return session_response(
            session, reply=with_notices(reply, notices), changes=changes
        )

    session.questions = followup["questions"]

    reply = followup["reply"]
    return session_response(
        session,
        reply=with_notices(reply, notices),
        changes=changes,
    )


# Runs after the "accepted" reply was sent, because the models can take
# longer than a web proxy
# (such as Cloudflare, about 2 minutes) waits for a reply. The result is
# recorded in the session's
# chat for the status endpoint. Nothing is raised: if something goes
# wrong the state is "failed".
# Inputs: the session and the message.
def run_chat(session, message):
    try:
        with session.lock:
            response = process_chat(session, message)
        session.chat = {"state": "done", "response": response}
    except Exception as e:
        record_failure("chat", session.id, 1, e)
        session.chat = {"state": "failed", "response": None}


# 1. Endpoint: Take one prompt for this session. A prompt that never
#    reaches a model (empty or
# too long) is answered at once with state "done". Any other prompt is
# accepted and processed
# after the reply is sent (see run_chat), and the page asks for the
# result with the status
# endpoint below. A prompt sent while the last one is still being
# processed is refused with 409.
@app.post("/api/chat-and-extract")
def chat_and_extract_pipeline(
    payload: ChatPayload, background_tasks: BackgroundTasks
):
    session = session_for_request(payload.session_id)

    # Checked and marked together, so two prompts sent at the same
    # moment cannot both be accepted
    with session.chat_guard:
        if session.chat and session.chat["state"] == "pending":
            event_log.log_event(
                "chat", "refused_pending", session.id, level=logging.WARNING
            )
            raise HTTPException(status_code=409, detail=CHAT_PENDING_MESSAGE)

        quick_reply = reply_without_model(session, payload.message)
        if quick_reply is not None:
            return dict(quick_reply, state="done")

        session.chat = {"state": "pending", "response": None}

    background_tasks.add_task(run_chat, session, payload.message)
    return {"state": "pending", "session_id": session.id}


# 1a. Endpoint: State of this session's latest prompt: "none" (nothing
# sent in this session),
# "pending", "done" (with the same reply data a prompt answered at once
# has) or "failed" (with a
# fixed message). A blank, unknown or ended session ID gets 410, like
# the other session
# endpoints. Asking counts as use of the session, so it does not expire
# while a reply is awaited.
@app.get("/api/chat/status")
def chat_status(session_id: str):
    if not session_id.strip():
        refuse_unknown_session(session_id)
    session = session_for_request(session_id)

    job = session.chat
    if job is None:
        return {"state": "none"}
    if job["state"] == "failed":
        return {"state": "failed", "message": CHAT_FAILED_MESSAGE}
    if job["state"] == "done":
        return dict(job["response"], state="done")
    return {"state": "pending"}


# 1b. Endpoint: Settings the page needs before it can work (the prompt
# length limit and the
# session idle and check times). Only values that are safe for anyone to
# see are returned
# (never the demo accounts or model names).
@app.get("/api/config")
def get_public_config():
    return {
        "max_prompt_length": MAX_PROMPT_LENGTH,
        "session_idle_seconds": APP_CONFIG["session_idle_seconds"],
        "session_check_seconds": APP_CONFIG["session_check_seconds"],
    }


# 1c. Endpoint: How long this session has left before it is removed for
# being idle. Asking does
# not count as use, so it cannot keep a session alive. The page uses it
# to find out, when its
# own clock says the idle time is up, whether the session really has
# ended. An unknown, blank
# or ended session ID gets 410, like the other session endpoints.
@app.get("/api/session/status")
def session_status(session_id: str | None = None):
    seconds_left = SESSIONS.seconds_left(session_id)
    if seconds_left is None:
        refuse_unknown_session(session_id)
    return {"seconds_left": math.ceil(seconds_left)}


# 2. Endpoint: Fetch this session's grant state anytime (starts a
#    session if there is none)
@app.get("/api/dossier/current")
def get_current_dossier(session_id: str | None = None):
    session = session_for_request(session_id)
    with session.lock:
        return session_response(session)


# The names of the fields and groups that have no information: the
# configured names, else the
# key with spaces.
# Input: the request. Output: a list of labels (empty when nothing is
# missing).
def missing_labels(request):
    names = sections.missing_items(
        request, list(LAYOUT["groups"]["intake"]), LAYOUT["list_groups"]
    )
    return [
        (
            package_config.plain_group_name(name)
            if name in LAYOUT["list_groups"]
            else package_config.plain_field_name(name)
        )
        for name in names
    ]


# The answers that were given but are still incomplete, for the grant
# writer: long answers that
# missed a required check (or could not be judged) and list items that
# lack required fields.
# Empty fields are not listed here; missing_labels lists them.
# Inputs: the grant data, its stored statuses and Phi-4's stored check
# results.
# Output: a list of plain-language lines (empty when every given answer
# is complete).
def needs_detail_labels(grant_data, statuses, checks):
    lines = []
    for field, rule in READINESS_CONFIG["intake"].items():
        if not sections.has_information(grant_data["intake"].get(field)):
            continue
        status = statuses["intake"].get(field)
        if status == scoring.COMPLETE:
            continue
        label = package_config.plain_field_name(field)
        if status is None:
            lines.append(f"{label} (its detail could not be checked)")
            continue
        failed = [
            check["text"][0].lower() + check["text"][1:]
            for check in rule.get("criteria", [])
            if check["must"]
            and (checks.get(field) or {}).get(check["id"]) is not True
        ]
        lines.append(f"{label} (needs more detail: {'; '.join(failed)})")

    for group in LAYOUT["list_groups"]:
        requires = READINESS_CONFIG[group]["item_requires"]
        for item, status in zip(grant_data[group], statuses[group]):
            if status != scoring.COMPLETE:
                needed = ", ".join(
                    describe_item_field(entry)
                    for entry in scoring.missing_item_fields(item, requires)
                )
                lines.append(
                    f'{GROUP_LABELS[group]}'
                    f' "{item[IDENTIFYING_FIELDS[group]]}" (missing: {needed})'
                )
    return lines


# The list part of the "Missing Information" package section, written by
# the program (not
# by a model) from the fields and groups that have no information, and
# the answers that were
# given but are still incomplete.
# Inputs: the request and the lines from needs_detail_labels (none by
# default).
# Output: the text.
def missing_information_text(request, needs_detail=()):
    labels = missing_labels(request)
    parts = []
    # Each item is its own bullet point and sentence, so the package
    # shows it as bullets
    if labels:
        parts.append(
            "These items were not given and may need follow-up:\n"
            + "\n".join(f"- {label}." for label in labels)
        )
    if needs_detail:
        parts.append(
            "These items were given but are not complete yet:\n"
            + "\n".join(f"- {label}." for label in needs_detail)
        )
    if not parts:
        return "Nothing that was asked for is missing."
    return "\n\n".join(parts)


# The whole "Missing Information" package section: the program's list of
# what was not
# provided or is incomplete, followed by a labeled set of suggestions
# from Phi-4 for extra
# information that would help with the grant application. Phi-4 sees
# everything the requester
# provided. The suggestions are part of the section, so if they cannot
# be written this raises an
# error like any other failed section (Specification 4.1, CN 4.1.9): the
# package text is then
# not used and the package holds only the submitted information.
# Inputs: the request and the lines from needs_detail_labels. Output:
# the section text. Raises
# an error when Phi-4 fails.
def missing_information_section(request, needs_detail=()):
    text = missing_information_text(request, needs_detail)

    project_data = packager.project_data_from_request(LAYOUT, request)
    suggestions = ASSISTANT.generate_suggestions(
        project_data, missing_labels(request) + list(needs_detail)
    )

    return f"{text}\n\n{sections.SUGGESTIONS_HEADING}\n\n{suggestions}"


# Write the text of every package section. A section whose source
# information is empty is
# "Not provided" and no model is called for it; the Missing Information
# section is the
# program's list plus Phi-4's suggestions; every other section is
# written by Phi-4 from
# only the part of the request that section uses. Raises an error if
# Phi-4 fails on any
# section, the suggestions included, so the caller can fall back to the
# data-only package.
# Inputs: the request, and the incomplete answers (see
# needs_detail_labels; none by default).
# Output: {section title: text}, in package order.
def write_package_sections(request, needs_detail=()):
    texts = {}

    for title, section in sections.SECTIONS.items():
        # The program lists what is missing itself, so the model cannot
        # invent gaps
        if title == sections.MISSING_INFORMATION_TITLE:
            texts[title] = missing_information_section(request, needs_detail)
            continue

        # Nothing to write about: no model call, so nothing can be made
        # up
        source = sections.section_request(
            request, section["sources"], LAYOUT["list_groups"]
        )
        if not sections.request_has_information(source):
            texts[title] = packager.NOT_PROVIDED
            continue

        # Phi-4 sees only the information this section is written from
        project_data = packager.project_data_from_request(LAYOUT, source)
        texts[title] = ASSISTANT.generate_section(
            project_data, title, section["guidance"]
        )

    return texts


# Build the .docx package for one submission, before anything is saved.
# request is the
# data as it will be saved plus the score and submission date. If Phi-4
# cannot write the
# package text, the package is still created with only the information
# collected from
# the user. Inputs: the request, the session ID for the log, and the
# incomplete answers (see
# needs_detail_labels; none by default).
# Returns (package bytes, the kind of failure that kept Phi-4's text out
# of the package, or None
# when the text is included).
def generate_package(request, session_id=None, needs_detail=()):
    # Package generation is not retried: a failure is logged and the
    # package is built from the
    # collected data alone
    failure_kind = None
    try:
        pkgtxt = write_package_sections(request, needs_detail)
    except Exception as e:
        record_failure("package", session_id, 1, e)
        pkgtxt = None
        failure_kind = ollama_status.classify(e)

    return packager.build_package(LAYOUT, request, pkgtxt), failure_kind


# Message for the user about one submission.
# Inputs: the state ("pending", "ready", "text_failed", "no_package" or
# "failed"), the saved
# request's id (None unless it was saved), the reason a submission
# failed, and (for
# "text_failed") the kind of AI failure that kept the written sections
# out of the package.
# Output: the message.
def submission_message(
    state, request_id=None, error=None, ai_failure_kind=None
):
    if state == "pending":
        return (
            "Your request is being submitted and its readiness package is"
            " being created, which can take a few minutes. Please keep this"
            " page open."
        )
    if state == "ready":
        return (
            f"Your request was submitted as request #{request_id}, and its"
            " readiness package was created."
        )
    if state == "text_failed":
        # Phi-4 failed: the package holds only the information collected
        # from the user
        return messages.package_text_failed(request_id, ai_failure_kind)
    if state == "no_package":
        return (
            f"Your request was submitted as request #{request_id}, but its"
            " readiness package could not be created. Click submit again to"
            " try creating it again."
        )
    return f"Your request was not submitted. {error or 'Please try again.'}"


# Writes the package and then saves the request, its score and the
# package together in one
# database transaction, so a request is only stored once its package
# exists. This runs after
# the submit reply was sent, because writing the package takes longer
# than a web proxy (such
# as Cloudflare, about 2 minutes) waits for a reply. The result is
# recorded in the session's
# submission for the status endpoint. Nothing is raised: if the request
# could not be saved,
# the state is "failed" and nothing was stored.
# Inputs: the session, the copy of the grant state taken at submit time,
# the readiness score,
# the submission date, and the incomplete answers at submit time (see
# needs_detail_labels).
def run_submission(session, snapshot, score, submitted_at, needs_detail=()):
    state, request_id, error, ai_failure_kind = "failed", None, None, None
    try:
        request = dict(
            storage.as_stored(LAYOUT, snapshot),
            readiness_score=score,
            submitted_at=submitted_at,
        )

        # If the package cannot be built the request is still saved,
        # without one
        package, ai_failure_kind = None, None
        try:
            package, ai_failure_kind = generate_package(
                request, session.id, needs_detail
            )
        except Exception as e:
            record_failure("package", session.id, 1, e)

        conn = storage.get_db_connection()
        try:
            request_id = storage.save_request(
                conn,
                LAYOUT,
                session.id,
                snapshot,
                score,
                submitted_at,
                package,
            )
        finally:
            conn.close()

        if package is None:
            state = "no_package"
        else:
            state = "ready" if ai_failure_kind is None else "text_failed"
    except Exception as e:
        record_failure("submit", session.id, 1, e)
        error = SUBMIT_FAILED_MESSAGE

    session.submission = {
        "state": state,
        "request_id": request_id,
        "message": submission_message(
            state, request_id, error, ai_failure_kind
        ),
    }

    # How the submission ended: "ready" is the normal result; the other
    # states are problems
    event_log.log_event(
        "submit",
        state,
        session.id,
        level=(
            logging.INFO
            if state == "ready"
            else logging.ERROR if state == "failed" else logging.WARNING
        ),
        request_id=request_id,
    )


# 3. Endpoint: Submit this session's request. The reply is sent at once
#    and only means the
# submission was accepted: the package is written and the request, score
# and package are saved
# afterwards (see run_submission), and the page asks for the result with
# the status endpoint
# below. Order of steps: copy the grant state once, recalculate the
# score, check the database
# is reachable, then start the submission. A submit with a missing or
# blank session ID is
# refused with 400 before anything is created or saved (Specifications
# 6.1 and 6.2): unlike the
# other endpoints, it must never start a new, empty session.
@app.post("/api/submit")
def submit_request(payload: SessionPayload, background_tasks: BackgroundTasks):
    if not payload.session_id.strip():
        event_log.log_event(
            "submit", "refused_no_session", level=logging.WARNING
        )
        raise HTTPException(status_code=400, detail=MISSING_SESSION_MESSAGE)

    session = session_for_request(payload.session_id)

    # The lock makes a double-click wait
    with session.lock:
        # A new submit while the last one is still running would race
        # with it
        if session.submission and session.submission["state"] == "pending":
            event_log.log_event(
                "submit", "refused_pending", session.id, level=logging.WARNING
            )
            raise HTTPException(
                status_code=409,
                detail=(
                    "Your request is still being submitted. Please wait for it"
                    " to finish."
                ),
            )

        # One copy of the grant state is used for the score, the package
        # and the saved values
        snapshot = session.extractor.get_data(copy_data=True)

        # The score is recalculated at click time from the stored
        # statuses, not taken from the page
        statuses = session.extractor.get_statuses(copy_data=True)
        readiness = evaluate_readiness(statuses)
        # The answers that are given but incomplete, for the package's
        # Missing Information section
        needs_detail = needs_detail_labels(
            snapshot, statuses, session.extractor.get_checks(copy_data=True)
        )
        submitted_at = datetime.now()

        # Checked now, so a stopped database is reported at once instead
        # of after the slow work
        try:
            storage.get_db_connection().close()
        except Exception as e:
            record_failure("database", session.id, 1, e)
            raise HTTPException(
                status_code=500, detail=DATABASE_UNREACHABLE_MESSAGE
            )

        session.submission = {
            "state": "pending",
            "request_id": None,
            "message": submission_message("pending"),
        }
        event_log.log_event("submit", "started", session.id)

    background_tasks.add_task(
        run_submission,
        session,
        snapshot,
        readiness["score"],
        submitted_at,
        needs_detail,
    )

    return {
        "status": "accepted",
        "state": "pending",
        "readiness": readiness,
        "message": submission_message("pending"),
    }


# 3b. Endpoint: State of this session's latest submission: "none"
# (nothing submitted in this
# session), "pending", "ready", "text_failed", "no_package" or "failed",
# with a message for the
# user and the request id once the request was saved.
@app.get("/api/submit/status")
def submit_status(session_id: str):
    session = session_for_request(session_id)

    job = session.submission
    if job is None:
        return {"state": "none", "request_id": None, "message": ""}
    return {
        "state": job["state"],
        "request_id": job["request_id"],
        "message": job["message"],
    }


# Access check for the dashboard endpoints (Specification 9.1). It runs
# on every dashboard
# request, not only when the page loads. A request with no token or an
# invalid token is refused
# with 401, and a signed-in user without the dashboard role is refused
# with 403.
# Input: the request's Authorization header. Output: the signed-in user.
def require_admin(authorization: str | None = Header(default=None)):
    user = auth.current_user(
        TOKENS, authorization, APP_CONFIG["roles"]["default"]
    )
    if user["username"] is None:
        event_log.log_event(
            "dashboard_access", "not_signed_in", level=logging.WARNING
        )
        raise HTTPException(
            status_code=401, detail="Please sign in to use the dashboard."
        )
    if user["role"] != APP_CONFIG["roles"]["dashboard"]:
        event_log.log_event(
            "dashboard_access",
            "forbidden",
            user=user["username"],
            level=logging.WARNING,
        )
        raise HTTPException(
            status_code=403,
            detail="Your account is not allowed to use the dashboard.",
        )
    return user


# 3c. Endpoint: Sign in with a demo account. Returns a session token
# that records the role,
# or 401 (and no token) when the user name or password is wrong. A
# failed sign-in is logged
# without the name that was entered (it could be a password typed in the
# wrong box).
@app.post("/api/auth/login")
def login(payload: LoginPayload):
    account = ACCOUNTS.check(payload.username, payload.password)
    if account is None:
        event_log.log_event("sign_in", "failed", level=logging.WARNING)
        raise HTTPException(
            status_code=401, detail="Wrong user name or password."
        )

    token = TOKENS.issue(account["username"], account["role"])
    event_log.log_event(
        "sign_in", "success", user=account["username"], role=account["role"]
    )
    return {
        "token": token,
        "username": account["username"],
        "role": account["role"],
    }


# 3d. Endpoint: Sign out. Ends the token in the Authorization header; an
# unknown token is ignored.
@app.post("/api/auth/logout")
def logout(authorization: str | None = Header(default=None)):
    # The user is read from the token before it is ended, so the log can
    # say who signed out
    user = auth.current_user(
        TOKENS, authorization, APP_CONFIG["roles"]["default"]
    )
    TOKENS.revoke(auth.token_from_header(authorization))
    event_log.log_event(
        "sign_out",
        "success" if user["username"] else "no_active_token",
        user=user["username"],
    )
    return {"status": "signed_out"}


# 4. Endpoint: Submitted requests for the admin dashboard, newest first.
#    Admin role only.
@app.get("/api/dashboard")
def dashboard(user=Depends(require_admin)):
    try:
        conn = storage.get_db_connection()
        try:
            requests = storage.list_submitted(conn)
        finally:
            conn.close()
    except Exception as e:
        record_failure("dashboard", None, 1, e, user["username"])
        raise HTTPException(
            status_code=500, detail=LOAD_REQUESTS_FAILED_MESSAGE
        )

    event_log.log_event(
        "dashboard", "viewed", user=user["username"], requests=len(requests)
    )

    # "id" and "package_filename" are used by the page for the download
    # button
    # and are not shown as columns. package_filename is null until a
    # package exists.
    return [
        {
            "id": r["id"],
            "package_filename": (
                packager.package_filename(
                    r["id"], r["requesting_division"], r["submitted_at"]
                )
                if r["has_package"]
                else None
            ),
            "Record ID": r["id"],
            "Project Name": r["project_name"],
            "Division": r["requesting_division"],
            "Point of Contact": r["project_point_of_contact"],
            "Request Type": r["request_type"],
            "Funding Requested": r["total_funding_requested"],
            "Readiness %": round(float(r["readiness_score"]) * 100),
            "Submitted At": r["submitted_at"].strftime("%Y-%m-%d %H:%M"),
        }
        for r in requests
    ]


# 5. Endpoint: Download one submitted request's readiness package
#    (.docx). Admin role only.
@app.get("/api/dashboard/{request_id}/package")
def download_package(request_id: int, user=Depends(require_admin)):
    try:
        conn = storage.get_db_connection()
        try:
            stored = storage.get_package(conn, request_id)
        finally:
            conn.close()
    except Exception as e:
        record_failure("download", None, 1, e, user["username"])
        raise HTTPException(status_code=500, detail=DOWNLOAD_FAILED_MESSAGE)

    if stored is None:
        event_log.log_event(
            "package_download",
            "not_found",
            user=user["username"],
            request_id=request_id,
        )
        raise HTTPException(
            status_code=404,
            detail="No readiness package exists for this request.",
        )

    event_log.log_event(
        "package_download",
        "success",
        user=user["username"],
        request_id=request_id,
    )

    filename = packager.package_filename(
        stored["id"], stored["requesting_division"], stored["submitted_at"]
    )
    return Response(
        content=stored["package"],
        media_type=DOCX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
