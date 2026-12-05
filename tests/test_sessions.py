import json
import os
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

# The modules under test live in backend/
sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend"
    ),
)

import extraction  # noqa: E402 (backend/ is added to the search path first)
from sessions import SessionStore  # noqa: E402
from template import new_grant_data  # noqa: E402


def reply(data):
    return SimpleNamespace(message=SimpleNamespace(content=json.dumps(data)))


class SessionStoreTests(unittest.TestCase):

    def test_new_session_is_empty(self):
        session = SessionStore().create()

        self.assertEqual(session.extractor.get_data(), new_grant_data())

    def test_same_id_returns_the_same_session(self):
        store = SessionStore()
        session = store.create()

        self.assertIs(store.get(session.id), session)
        self.assertIs(store.get_or_create(session.id), session)

    def test_unknown_or_missing_id_gets_a_new_server_made_id(self):
        store = SessionStore()

        for client_id in [None, "", "made-up-by-the-client"]:
            session = store.get_or_create(client_id)
            self.assertNotEqual(session.id, client_id)
            self.assertEqual(len(session.id), 32)

        self.assertIsNone(store.get("made-up-by-the-client"))
        self.assertEqual(len(store), 3)

    # ASVS V7.2.3: at least 128 random bits. token_hex(16) gives 32 hex
    # characters of them (a
    # uuid4 has a version and a variant, which leave only 122 random
    # bits).
    def test_a_session_id_is_32_hex_characters_from_128_random_bits(self):
        store = SessionStore()

        ids = {store.create().id for _ in range(50)}

        self.assertEqual(len(ids), 50)
        for session_id in ids:
            self.assertRegex(session_id, r"^[0-9a-f]{32}$")
        # A uuid4 always has the digit 4 at position 12; a random
        # 128-bit id does not always
        self.assertGreater(len({session_id[12] for session_id in ids}), 1)

    def test_sessions_never_share_data(self):
        store = SessionStore()
        first, second = store.create(), store.create()

        with mock.patch.object(
            extraction,
            "chat",
            lambda **kw: reply({"intake": {"project_name": "First"}}),
        ):
            first.extractor.process_input("a prompt")

        self.assertEqual(
            first.extractor.get_data()["intake"]["project_name"], "First"
        )
        self.assertEqual(second.extractor.get_data(), new_grant_data())
        self.assertIsNot(
            first.extractor.get_statuses(), second.extractor.get_statuses()
        )

    def test_new_sessions_use_the_configured_extraction_model(self):
        self.assertEqual(
            SessionStore(extraction_model="my-model").create().extractor.model,
            "my-model",
        )
        self.assertEqual(
            SessionStore().create().extractor.model,
            extraction.EXTRACTION_MODEL,
        )

        # Each session's extractor gets the configured context size
        self.assertEqual(
            SessionStore(extraction_context_tokens=16384)
            .create()
            .extractor.context_tokens,
            16384,
        )
        self.assertIsNone(SessionStore().create().extractor.context_tokens)

    def test_seconds_left_counts_down_and_asking_does_not_keep_session_alive(
        self,
    ):
        now = [1000.0]
        store = SessionStore(idle_seconds=100, clock=lambda: now[0])
        session = store.create()

        self.assertEqual(store.seconds_left(session.id), 100)
        now[0] += 30
        self.assertEqual(store.seconds_left(session.id), 70)

        # Asking more than once, even at the very end, never extends the
        # session
        now[0] += 69
        self.assertEqual(store.seconds_left(session.id), 1)
        self.assertEqual(store.seconds_left(session.id), 1)
        now[0] += 2
        self.assertIsNone(store.seconds_left(session.id))
        self.assertIsNone(store.get(session.id))

    def test_use_resets_the_seconds_left(self):
        now = [1000.0]
        store = SessionStore(idle_seconds=100, clock=lambda: now[0])
        session = store.create()

        now[0] += 60
        store.get(session.id)

        self.assertEqual(store.seconds_left(session.id), 100)

    def test_seconds_left_of_an_unknown_or_missing_id_is_none(self):
        store = SessionStore()

        for session_id in [None, "", "made-up"]:
            self.assertIsNone(store.seconds_left(session_id), repr(session_id))

    def test_idle_sessions_are_removed(self):
        now = [0]
        store = SessionStore(idle_seconds=100, clock=lambda: now[0])
        old = store.create()

        now[0] = 60
        active = store.create()
        now[0] = 120
        self.assertIs(store.get(active.id), active)

        self.assertIsNone(store.get(old.id))
        self.assertEqual(len(store), 1)

    def test_using_a_session_keeps_it_alive(self):
        now = [0]
        store = SessionStore(idle_seconds=100, clock=lambda: now[0])
        session = store.create()

        for moment in [90, 180, 270]:
            now[0] = moment
            self.assertIs(store.get(session.id), session)

    def test_quick_prompts_from_one_session_lose_no_update(self):
        session = SessionStore().create()

        def fake_chat(**kwargs):
            name = kwargs["messages"][-1]["content"]
            return reply({"partners": [{"name": name}]})

        def send(name):
            with session.lock:
                session.extractor.process_input(name)

        names = [f"Partner {number}" for number in range(25)]
        with mock.patch.object(extraction, "chat", fake_chat):
            threads = [
                threading.Thread(target=send, args=(name,)) for name in names
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()

        stored = [
            partner["name"]
            for partner in session.extractor.get_data()["partners"]
        ]
        self.assertEqual(sorted(stored), sorted(names))
        self.assertEqual(len(session.extractor.get_statuses()["partners"]), 25)


if __name__ == "__main__":
    unittest.main()
