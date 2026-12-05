# The text shown to the user when an AI step fails, one message for each
# kind of failure
# (Specification 7.2). The messages are fixed program text: they never
# contain the text of an
# error, which only goes to the log. This module only holds text and
# picks the right one; it
# does not import any other backend file.
#
# The kinds of failure are the ones ollama_status.classify() returns:
# "unreachable" (Ollama
# cannot be reached), "model_missing" (Ollama does not have the model),
# "timeout" (the call took
# too long), "unusable" (the answer cannot be used) and "other". A kind
# that is not listed is
# treated as "other".

# Shown when NuExtract could not read the user's message. Nothing was
# changed.
EXTRACTION_FAILED = {
    "unreachable": (
        "Ollama couldn't be accessed, so your message was not read and nothing"
        " was changed. Please make sure Ollama is running, then send it again."
    ),
    "model_missing": (
        "The AI model that reads your message isn't installed in Ollama, so"
        " nothing was changed. Please contact your administrator."
    ),
    "timeout": (
        "The AI took too long to read your message, so nothing was changed."
        " Please send it again."
    ),
    "unusable": (
        "The AI gave an answer that couldn't be used, so nothing was changed."
        " Please send your message again."
    ),
    "other": (
        "Something went wrong while reading your message, so nothing was"
        " changed. Please send it again."
    ),
}

# Why Phi-4 could not write a reply, as a clause that follows "Your
# information was saved, but "
REPLY_FAILED = {
    "unreachable": (
        "Ollama couldn't be accessed, so the AI couldn't write a reply"
    ),
    "model_missing": (
        "the reply model isn't installed in Ollama, so the AI couldn't write a"
        " reply"
    ),
    "timeout": "the AI took too long to write a reply",
    "unusable": "the AI's reply couldn't be used",
    "other": "the AI couldn't write a reply",
}

# Why the package sections could not be written, as a clause that
# follows "because ". "other"
# has no cause to give, so the message for it names none.
PACKAGE_TEXT_FAILED = {
    "unreachable": "Ollama couldn't be accessed",
    "model_missing": "the AI model isn't installed in Ollama",
    "timeout": "the AI took too long",
    "unusable": "the AI's answer couldn't be used",
}


# The message for a failed extraction step.
# Input: the kind of failure. Output: the message.
def extraction_failed(kind):
    return EXTRACTION_FAILED.get(kind, EXTRACTION_FAILED["other"])


# The first line of a reply that tells the user their information was
# saved but the AI could
# not write the reply (the saved information is listed after it).
# Input: the kind of failure. Output: the line, ending with a colon.
def reply_failed_intro(kind):
    return (
        "Your information was saved, but"
        f" {REPLY_FAILED.get(kind, REPLY_FAILED['other'])}:"
    )


# The message for a submission whose package holds only the collected
# information because the
# AI could not write its sections.
# Inputs: the saved request's number and the kind of failure. Output:
# the message.
def package_text_failed(request_id, kind):
    cause = PACKAGE_TEXT_FAILED.get(kind)
    because = f" because {cause}" if cause else ""
    return (
        f"Your request was saved as request #{request_id}, but its package"
        f" is not complete{because}. The written sections could not be made,"
        " so the package only holds the facts you gave. Press submit again to"
        " try to make the full package."
    )
