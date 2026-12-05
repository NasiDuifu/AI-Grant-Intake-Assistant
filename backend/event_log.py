import logging
import re
import sys
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

# The event log (Specification 24). Every important event is written as
# one line that says
# which session and which signed-in user it belongs to, what happened
# and how it ended. A line
# never holds what a user typed, a password, a token, or the text of an
# error: only the kind of
# error. This module does not import any other backend file.

EVENT_LOG = logging.getLogger("grant.events")

# Until setup() runs (for example in a test that only imports the
# backend) events go nowhere
# instead of being printed by Python's fallback handler
EVENT_LOG.addHandler(logging.NullHandler())

# The log file for today. At midnight it is renamed to this name plus
# the date it covered
# (for example grant_portal.log.2026-11-15) and a new file is started.
LOG_FILE_NAME = "grant_portal.log"

# Relative log folders are placed in the project folder, next to config/
# and backend/
PROJECT_FOLDER = Path(__file__).resolve().parent.parent

LINE_FORMAT = "%(asctime)s %(levelname)s %(message)s"

# Marks the handlers that setup() added, so only those are removed when
# it is called again
_OWNED = "_grant_event_handler"

# Values longer than this are cut, so one odd value cannot flood the log
MAX_VALUE_LENGTH = 64


# Makes a value safe to write in a log line. Anything that is not a
# letter, a digit or one of
# . _ : @ / - is replaced with an underscore, so a value cannot add
# spaces, line breaks or
# extra "key=value" pairs to the line. Over-long values are cut.
# Input: any value (None or empty means there is none). Output: the safe
# text ("-" for none).
def clean(value):
    if value is None or str(value) == "":
        return "-"
    return re.sub(r"[^A-Za-z0-9._:@/-]", "_", str(value))[:MAX_VALUE_LENGTH]


# Writes one event to the log.
# Inputs: the event's name and how it ended (fixed words chosen by the
# program), the session ID
# and the signed-in user's name (None for none, which is written as
# "-"), the log level, and any
# more details as name=value (numbers, step names, kinds of error; never
# user text).
# The user's name must come from a sign-in token, never from what a
# request says.
def log_event(
    event, outcome, session_id=None, user=None, level=logging.INFO, **details
):
    line = (
        f"session={clean(session_id)} user={clean(user)} event={clean(event)}"
        f" outcome={clean(outcome)}"
    )
    for name, value in details.items():
        line += f" {clean(name)}={clean(value)}"
    EVENT_LOG.log(level, line)


# Starts writing the log to the console and to a file that changes every
# day.
# Inputs: the folder for the log files (a relative folder is placed in
# the project folder), how
# many past days' files to keep (older ones are deleted), and whether to
# also write to the console.
# console: False writes to the file only (a test uses this to keep the
# terminal quiet).
# Output: the path of the log file. Calling it again replaces the
# earlier handlers, so a line is
# never written twice.
# A file left from an earlier day is renamed with the date of its last
# line when the first new
# line is written, so a server that was off overnight still keeps one
# file per day.
def setup(directory, retention_days, console=True):
    folder = Path(directory)
    if not folder.is_absolute():
        folder = PROJECT_FOLDER / folder
    folder.mkdir(parents=True, exist_ok=True)

    close()
    formatter = logging.Formatter(LINE_FORMAT)

    handlers = []
    if console:
        handlers.append(logging.StreamHandler(sys.stderr))
    handlers.append(
        TimedRotatingFileHandler(
            folder / LOG_FILE_NAME,
            when="midnight",
            backupCount=retention_days,
            encoding="utf-8",
            delay=True,
        )
    )
    for handler in handlers:
        handler.setFormatter(formatter)
        setattr(handler, _OWNED, True)
        EVENT_LOG.addHandler(handler)

    EVENT_LOG.setLevel(logging.INFO)
    EVENT_LOG.propagate = False
    return folder / LOG_FILE_NAME


# Stops writing the log: removes and closes the handlers that setup()
# added (which also releases
# the log file). Nothing happens when there are none.
def close():
    for handler in [
        h for h in EVENT_LOG.handlers if getattr(h, _OWNED, False)
    ]:
        EVENT_LOG.removeHandler(handler)
        handler.close()
