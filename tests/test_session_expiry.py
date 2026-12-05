import os
import sys
import unittest

# The modules under test live in backend/
sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend"
    ),
)

try:
    from fastapi.testclient import TestClient
    import app
    from sessions import SessionStore
except ImportError:
    app = None


# A clock the test can move forward
class FakeClock:

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@unittest.skipIf(
    app is None, "the backend packages are not installed (use backend/.venv)"
)
class SessionExpiryTests(unittest.TestCase):

    def setUp(self):
        self.clock = FakeClock()
        self.original = app.SESSIONS
        app.SESSIONS = SessionStore(idle_seconds=100, clock=self.clock)
        self.addCleanup(setattr, app, "SESSIONS", self.original)
        self.client = TestClient(app.app)

    # Calls each endpoint that carries a session ID, with that ID.
    # Input: the session ID. Output: {name: response}.
    def call_all(self, session_id):
        return {
            "chat": self.client.post(
                "/api/chat-and-extract",
                json={"message": "hello", "session_id": session_id},
            ),
            "chat_status": self.client.get(
                "/api/chat/status", params={"session_id": session_id}
            ),
            "dossier": self.client.get(
                "/api/dossier/current", params={"session_id": session_id}
            ),
            "submit": self.client.post(
                "/api/submit", json={"session_id": session_id}
            ),
            "status": self.client.get(
                "/api/submit/status", params={"session_id": session_id}
            ),
        }

    def test_a_first_visit_with_no_id_starts_a_session(self):
        for session_id in [None, ""]:
            response = self.client.get(
                "/api/dossier/current",
                params=(
                    {"session_id": session_id}
                    if session_id is not None
                    else {}
                ),
            )

            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.json()["session_id"])

    def test_a_valid_session_is_used(self):
        session_id = self.client.get("/api/dossier/current").json()[
            "session_id"
        ]

        response = self.client.get(
            "/api/dossier/current", params={"session_id": session_id}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["session_id"], session_id)
        self.assertEqual(
            self.client.get(
                "/api/submit/status", params={"session_id": session_id}
            ).status_code,
            200,
        )

    def test_an_unknown_id_is_refused_on_every_session_endpoint(self):
        for name, response in self.call_all("made-up-id").items():
            self.assertEqual(response.status_code, 410, name)
            self.assertEqual(
                response.json()["detail"], app.SESSION_EXPIRED_MESSAGE, name
            )

    def test_a_session_that_was_idle_too_long_is_refused(self):
        session_id = self.client.get("/api/dossier/current").json()[
            "session_id"
        ]

        self.clock.now += 101

        for name, response in self.call_all(session_id).items():
            self.assertEqual(response.status_code, 410, name)

    def test_an_expired_id_does_not_come_back_as_a_new_session(self):
        session_id = self.client.get("/api/dossier/current").json()[
            "session_id"
        ]
        self.clock.now += 101
        self.assertEqual(
            self.client.get(
                "/api/dossier/current", params={"session_id": session_id}
            ).status_code,
            410,
        )

        # Still refused the next time, and no session was created in its
        # place
        self.assertEqual(
            self.client.get(
                "/api/dossier/current", params={"session_id": session_id}
            ).status_code,
            410,
        )
        self.assertEqual(len(app.SESSIONS), 0)

    def test_use_keeps_a_session_from_expiring(self):
        session_id = self.client.get("/api/dossier/current").json()[
            "session_id"
        ]

        for _ in range(5):
            self.clock.now += 60
            self.assertEqual(
                self.client.get(
                    "/api/dossier/current", params={"session_id": session_id}
                ).status_code,
                200,
            )

    def test_status_reports_the_time_left_without_counting_as_use(self):
        session_id = self.client.get("/api/dossier/current").json()[
            "session_id"
        ]

        self.clock.now += 40
        first = self.client.get(
            "/api/session/status", params={"session_id": session_id}
        )
        self.clock.now += 40
        second = self.client.get(
            "/api/session/status", params={"session_id": session_id}
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json(), {"seconds_left": 60})
        self.assertEqual(second.json(), {"seconds_left": 20})

        # Asking did not keep the session alive: it still ends 100
        # seconds after its last real use
        self.clock.now += 21
        self.assertEqual(
            self.client.get(
                "/api/session/status", params={"session_id": session_id}
            ).status_code,
            410,
        )
        self.assertEqual(
            self.client.get(
                "/api/dossier/current", params={"session_id": session_id}
            ).status_code,
            410,
        )

    def test_status_refuses_a_blank_or_unknown_id(self):
        for params in [{}, {"session_id": ""}, {"session_id": "made-up-id"}]:
            response = self.client.get("/api/session/status", params=params)

            self.assertEqual(response.status_code, 410, params)
            self.assertEqual(
                response.json()["detail"], app.SESSION_EXPIRED_MESSAGE
            )

    def test_status_does_not_start_a_session(self):
        self.client.get("/api/session/status")

        self.assertEqual(len(app.SESSIONS), 0)

    def test_the_page_is_told_the_idle_and_check_times(self):
        body = self.client.get("/api/config").json()

        self.assertEqual(
            body["session_idle_seconds"],
            app.APP_CONFIG["session_idle_seconds"],
        )
        self.assertEqual(
            body["session_check_seconds"],
            app.APP_CONFIG["session_check_seconds"],
        )

    def test_the_message_says_why_the_session_ended(self):
        self.assertIn("idle for too long", app.SESSION_EXPIRED_MESSAGE)


if __name__ == "__main__":
    unittest.main()
