import sys
import unittest
from pathlib import Path

# The modules under test live in backend/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

try:
    import psycopg2  # noqa: F401  (storage.py needs it)
except ImportError:
    psycopg2 = None

from template import new_grant_data  # noqa: E402
from template_layout import LAYOUT  # noqa: E402


# A stand-in for a database connection that records the statements it is
# given and answers the
# way a database would: the UPDATE finds a row only when existing_id is
# not None.
# Inputs: the id of the session's earlier row (None when the session has
# not submitted before).
class FakeConnection:

    def __init__(self, existing_id):
        self.existing_id = existing_id
        self.statements = []
        self.next_new_id = 99

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cursor(self):
        return FakeCursor(self)


class FakeCursor:

    def __init__(self, conn):
        self.conn = conn
        self.last = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    # Records the statement's kind and the values it was given. The kind
    # is UPSERT for the
    # INSERT ... ON CONFLICT statement, otherwise the first of UPDATE,
    # INSERT or DELETE in its text.
    def execute(self, statement, values=None):
        text = " ".join(repr(statement).split())
        if "ON CONFLICT" in text:
            kind = "UPSERT"
        else:
            kind = min(
                ("UPDATE", "INSERT", "DELETE"),
                key=lambda word: (
                    text.find(word) if word in text else len(text)
                ),
            )
        self.conn.statements.append((kind, values))
        self.last = kind

    def fetchone(self):
        if self.last == "UPDATE":
            return (
                None
                if self.conn.existing_id is None
                else (self.conn.existing_id,)
            )
        if self.last == "UPSERT":
            return (self.conn.next_new_id,)
        return None


@unittest.skipIf(
    psycopg2 is None, "psycopg2 is not installed (use backend/.venv)"
)
class SaveRequestUsesTheIdCounterOnlyForNewRequestsTests(unittest.TestCase):

    def save(self, existing_id):
        import storage

        conn = FakeConnection(existing_id)
        request_id = storage.save_request(
            conn, LAYOUT, "session-a", new_grant_data(), 0.5
        )
        return conn, request_id

    # A repeated submit is a plain UPDATE: the INSERT ... ON CONFLICT is
    # never run, because it
    # would use up an id from the counter even though it only updates
    def test_a_session_that_submitted_before_is_updated_and_not_upserted(self):
        conn, request_id = self.save(existing_id=4)

        self.assertEqual(request_id, 4)
        kinds = [kind for kind, _ in conn.statements]
        self.assertEqual(kinds[0], "UPDATE")
        self.assertNotIn("UPSERT", kinds)

    # A session with no row is inserted after the update finds nothing,
    # and gets the new id
    def test_a_new_session_is_inserted_after_the_update_finds_nothing(self):
        conn, request_id = self.save(existing_id=None)

        self.assertEqual(request_id, 99)
        self.assertEqual(
            [kind for kind, _ in conn.statements[:2]], ["UPDATE", "UPSERT"]
        )


if __name__ == "__main__":
    unittest.main()
