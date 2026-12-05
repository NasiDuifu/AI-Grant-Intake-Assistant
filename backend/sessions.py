import secrets
import threading
import time

from extraction import GrantExtractor

# A session nobody has used for this long is removed from memory. This
# is only the default:
# the application passes the value from config/app_config.json
# (session_idle_seconds).
SESSION_IDLE_SECONDS = 2 * 60 * 60


# One user's visit to the website: its own grant state and its own lock.
# Inputs: the session ID, the name of the extraction model (None uses
# the default one), and the
# extraction model's context size in tokens (None leaves the model's own
# default).
class Session:
    def __init__(
        self, session_id, extraction_model=None, extraction_context_tokens=None
    ):
        self.id = session_id
        self.extractor = GrantExtractor(
            model=extraction_model, context_tokens=extraction_context_tokens
        )
        # Follow-up questions from the most recent reply
        self.questions = []
        # The most recent submission: None before the first submit, then
        # {"state", "request_id", "message"}. The state is "pending"
        # while the package is
        # being written and the request saved, then "ready",
        # "text_failed" (the package has
        # only the collected data), "no_package" (saved without a
        # package) or "failed" (nothing
        # was saved).
        self.submission = None
        # The most recent chat message that was processed in the
        # background: None before the
        # first one, then {"state": "pending" | "done" | "failed",
        # "response": the reply data
        # once it is done}. Only one message per session is processed at
        # a time.
        self.chat = None
        # Held briefly while a message is accepted, so two messages sent
        # at the same moment
        # cannot both be accepted
        self.chat_guard = threading.Lock()
        # Hold this while reading or changing the session, so two
        # prompts
        # from one session are processed one at a time, in the order
        # sent
        self.lock = threading.Lock()
        self.last_used = 0


# All sessions currently in server memory, by session ID.
# Sessions are lost when the server restarts; submission is what
# persists them.
class SessionStore:
    # Inputs: how many idle seconds remove a session, the clock to use
    # (a test can give its
    # own), the name of the extraction model that new sessions use (None
    # is the default), and
    # a function called as on_idle_removed(session_id, idle_seconds) for
    # each session that is
    # removed for being idle (None means nothing is called).
    def __init__(
        self,
        idle_seconds=SESSION_IDLE_SECONDS,
        clock=time.monotonic,
        extraction_model=None,
        on_idle_removed=None,
        extraction_context_tokens=None,
    ):
        self.idle_seconds = idle_seconds
        self.extraction_model = extraction_model
        # The context size each session's extraction model is run with
        # (see GrantExtractor)
        self.extraction_context_tokens = extraction_context_tokens
        self.clock = clock
        self.on_idle_removed = on_idle_removed
        self._sessions = {}
        self._lock = threading.Lock()

    # Removes the sessions that have been idle for too long, and reports
    # each one. Sessions are
    # only checked when the store is used, so a removal is noticed at
    # the next use, not at the
    # moment the idle time ended. Call with the lock held.
    def _remove_idle(self):
        now = self.clock()
        cutoff = now - self.idle_seconds
        for session_id in [
            sid for sid, s in self._sessions.items() if s.last_used < cutoff
        ]:
            idle_for = now - self._sessions[session_id].last_used
            del self._sessions[session_id]
            if self.on_idle_removed is not None:
                self.on_idle_removed(session_id, idle_for)

    # Start a new session with an empty grant state. Its id is 128
    # random bits from the
    # operating system's secure source, as 32 hex characters (a uuid4
    # has only 122 random bits).
    def create(self):
        with self._lock:
            self._remove_idle()
            session = Session(
                secrets.token_hex(16),
                self.extraction_model,
                self.extraction_context_tokens,
            )
            session.last_used = self.clock()
            self._sessions[session.id] = session
            return session

    # Return the session with this ID, or None if it does not exist (any
    # more)
    def get(self, session_id):
        with self._lock:
            self._remove_idle()
            session = self._sessions.get(session_id) if session_id else None
            if session is not None:
                session.last_used = self.clock()
            return session

    # How many seconds are left before a session is removed for being
    # idle. Looking does not
    # count as use, so asking never keeps a session alive.
    # Input: a session ID. Output: the seconds left (0 or more), or None
    # when there is no such
    # session (it never existed, or it was already removed).
    def seconds_left(self, session_id):
        with self._lock:
            self._remove_idle()
            session = self._sessions.get(session_id) if session_id else None
            if session is None:
                return None
            return max(
                0.0, session.last_used + self.idle_seconds - self.clock()
            )

    # Return the session with this ID. An unknown or missing ID gets a
    # new
    # session with a new server-made ID, never the ID the client sent.
    def get_or_create(self, session_id):
        return self.get(session_id) or self.create()

    def __len__(self):
        with self._lock:
            return len(self._sessions)
