import httpx
import ollama

# Sorts errors from Ollama into kinds, so the user can be told what went
# wrong and a step is not
# retried when trying again cannot help. This is the only place that
# knows how the ollama and
# httpx libraries report them.

# The kinds of failure classify() can return
KINDS = ("unreachable", "model_missing", "timeout", "unusable", "other")


# Says what kind of failure an error from an AI step was:
#   "unreachable": Ollama cannot be reached (the library raises
#   ConnectionError when the
#       connection is refused);
#   "model_missing": Ollama is running but does not have the model (an
#   HTTP 404 reply);
#   "timeout": the call took longer than it was allowed to;
#   "unusable": the call worked but the answer could not be used (not
#   valid JSON, or a reply
#       missing what was asked for; both are ValueError);
#   "other": anything else.
# Input: the error that a step raised. Output: one of KINDS.
def classify(error):
    if isinstance(error, ConnectionError):
        return "unreachable"
    if isinstance(error, ollama.ResponseError) and error.status_code == 404:
        return "model_missing"
    if isinstance(error, (TimeoutError, httpx.TimeoutException)):
        return "timeout"
    if isinstance(error, ValueError):
        return "unusable"
    return "other"


# True when an error shows that Ollama cannot be used at all right now:
# it cannot be reached, or
# it is running but does not have the model. Retrying such a call only
# wastes the whole retry
# window.
# Input: the error that a call raised. Output: True or False.
def is_unavailable(error):
    return classify(error) in ("unreachable", "model_missing")
