import hmac
import secrets
import threading
import time

# The mock sign-in. This is the only module that knows how users are
# identified: the rest of
# the program asks it who the current user is and what role they have,
# so a real sign-in
# method can replace it later without changing the endpoints or the
# front end. It is not real
# security (see Specification 10.8). It does not import any other
# backend file.


# Checks a user name and password against the demo accounts.
# Inputs: the list of demo accounts ({"username", "password", "role"}),
# the user name, and
# the password that were entered. Output: the matching account, or None
# when they do not match.
def check_credentials(accounts, username, password):
    found = None

    # Every account is compared, and compared in constant time, so the
    # time taken does not
    # reveal which part was wrong
    for account in accounts:
        name_matches = hmac.compare_digest(
            account["username"].encode("utf-8"), username.encode("utf-8")
        )
        password_matches = hmac.compare_digest(
            account["password"].encode("utf-8"), password.encode("utf-8")
        )
        if name_matches and password_matches:
            found = account

    return found


# The accounts that may sign in, given once when the server starts, so
# the sign-in endpoint only passes on the user name and password and
# never reads the accounts itself.
class AccountList:
    # Input: the list of accounts ({"username", "password", "role"}).
    def __init__(self, accounts):
        self._accounts = list(accounts)

    # Checks a user name and password (see check_credentials).
    # Inputs: the user name and password that were entered. Output: the
    # matching account, or None when they do not match.
    def check(self, username, password):
        return check_credentials(self._accounts, username, password)


# Gets the token out of an Authorization header that looks like "Bearer
# <token>".
# Input: the header text (or None). Output: the token, or None when
# there is none.
def token_from_header(header):
    if not header:
        return None
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


# The session tokens that are valid right now, held in server memory. A
# token ends when the
# user signs out, after it has been idle for idle_seconds, or when the
# server restarts.
class TokenStore:

    # Inputs: how many idle seconds end a token, and the clock to use (a
    # test can give its own).
    def __init__(self, idle_seconds, clock=time.monotonic):
        self.idle_seconds = idle_seconds
        self.clock = clock
        self._tokens = {}
        self._lock = threading.Lock()

    # Removes the tokens that have been idle for too long. Call with the
    # lock held.
    def _remove_idle(self):
        cutoff = self.clock() - self.idle_seconds
        for token in [
            t
            for t, entry in self._tokens.items()
            if entry["last_used"] < cutoff
        ]:
            del self._tokens[token]

    # Makes a new, hard-to-guess token that records the user and the
    # role.
    # Inputs: the user name and the role. Output: the token.
    def issue(self, username, role):
        with self._lock:
            self._remove_idle()
            token = secrets.token_urlsafe(32)
            self._tokens[token] = {
                "username": username,
                "role": role,
                "last_used": self.clock(),
            }
            return token

    # Looks a token up and counts the lookup as use, so a busy session
    # does not run out.
    # Input: a token (or None). Output: {"username", "role"}, or None
    # when the token is
    # unknown, signed out, or idle for too long.
    def identify(self, token):
        with self._lock:
            self._remove_idle()
            entry = self._tokens.get(token) if token else None
            if entry is None:
                return None
            entry["last_used"] = self.clock()
            return {"username": entry["username"], "role": entry["role"]}

    # Ends a token. Input: a token (or None). An unknown token is
    # ignored.
    def revoke(self, token):
        with self._lock:
            self._tokens.pop(token, None)


# The one function that says who is making a request.
# Inputs: the token store, the request's Authorization header (or None),
# and the role of
# someone who is not signed in. Output: {"username", "role"}. A visitor
# who has not signed in,
# or whose token is not valid, is {"username": None, "role":
# default_role}.
def current_user(store, authorization, default_role):
    user = store.identify(token_from_header(authorization))
    return (
        user if user is not None else {"username": None, "role": default_role}
    )
