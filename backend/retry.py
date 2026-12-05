import time

# Runs one AI step (Specification 7.1): the same call is repeated until
# it gives valid output or
# the retry window has passed. This module only works on what it is
# given: it does not call a
# model, read the configuration, or import any other backend file.


# Raised when a step could not be completed. The step is over: no more
# attempts are made.
# Attributes: step (the step's name), attempts (how many attempts were
# made), reason (the error
# of the last attempt, or None when no attempt could be made), and
# not_retried (True when the
# step was stopped at once because retrying could not help, such as an
# unreachable Ollama).
class StepFailed(Exception):

    def __init__(self, step, attempts, reason, not_retried=False):
        super().__init__(f"{step} failed after {attempts} attempt(s)")
        self.step = step
        self.attempts = attempts
        self.reason = reason
        self.not_retried = not_retried


# The time sources that run_step uses unless it is given others. A test
# can replace these two
# functions to control time without changing the clock that the rest of
# the program uses.
def _now():
    return time.monotonic()


def _pause(seconds):
    time.sleep(seconds)


# Short, single-line text for a log entry that says what an error was:
# its type and the start
# of its message. It is cut short so a log line stays small.
# Inputs: the error and the most characters of the message to keep.
# Output: the text.
def describe_error(error, limit=200):
    message = " ".join(str(error).split())
    if len(message) > limit:
        message = message[:limit] + "..."
    return (
        f"{type(error).__name__}: {message}"
        if message
        else type(error).__name__
    )


# Runs one step with retries.
# Inputs:
#   step: the step's name, used in logs and in StepFailed.
#   attempt: a function that makes one attempt. It is called with the
#   seconds that attempt may
#     take (at most call_timeout_seconds, and never more than the window
#     has left). It returns
#     the valid output, and raises an error for a failed call or invalid
#     output.
#   window_seconds: how long the step keeps trying, counted from its
#   first call.
#   delay_seconds: how long to wait between attempts.
#   call_timeout_seconds: the most that one attempt may take.
#   on_failure: called as on_failure(step, attempt_number, error) for
#   every failed attempt.
#   never_retry: called with an error; when it returns True the step
#   stops at once.
#   clock and sleep: time sources a test can give instead of the real
#   ones.
#   min_attempt_seconds: a retry is not started unless at least this
#   long would be left for it.
#     A model keeps working on a call the program has given up on, so an
#     attempt with only a
#     few seconds left would time out and leave the model busy when the
#     next step calls it.
# Output: what the first valid attempt returned. Raises StepFailed when
# the window ends without
# valid output, or when never_retry says an error cannot be fixed by
# trying again.
def run_step(
    step,
    attempt,
    window_seconds,
    delay_seconds,
    call_timeout_seconds,
    on_failure,
    never_retry=lambda error: False,
    clock=None,
    sleep=None,
    min_attempt_seconds=0,
):
    clock = clock or _now
    sleep = sleep or _pause
    started = clock()
    attempts = 0
    last_error = None

    while True:
        remaining = window_seconds - (clock() - started)
        if remaining <= 0:
            raise StepFailed(step, attempts, last_error)

        attempts += 1
        try:
            return attempt(min(call_timeout_seconds, remaining))
        except Exception as error:
            on_failure(step, attempts, error)
            last_error = error

            # Trying again cannot help (for example Ollama is not
            # running): end the step now
            if never_retry(error):
                raise StepFailed(
                    step, attempts, error, not_retried=True
                ) from error

        # The next attempt would start after the window has ended, or
        # with less than
        # min_attempt_seconds left for it, so the step is over
        if (
            window_seconds - (clock() - started)
            <= delay_seconds + min_attempt_seconds
        ):
            raise StepFailed(step, attempts, last_error)
        sleep(delay_seconds)
