import os
import sys
import unittest
from unittest import mock

# The modules under test live in backend/
sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend"
    ),
)

try:
    import app
    from fastapi import BackgroundTasks, HTTPException
except ImportError:
    app = None


class FakeConnection:
    def close(self):
        pass


# Submitting is accepted at once; the package is written and then the
# request, score and
# package are saved together. This keeps the reply short enough for a
# web proxy that gives up
# on slow replies (Cloudflare, about 2 minutes) while a request is still
# stored only with
# its package.
@unittest.skipIf(
    app is None, "the backend packages are not installed (use backend/.venv)"
)
class SubmitTests(unittest.TestCase):

    def setUp(self):
        self.session = app.SESSIONS.create()
        self.payload = app.SessionPayload(session_id=self.session.id)
        self.order = []

        def generate(request, session_id=None, needs_detail=()):
            self.order.append("generate")
            return b"PKdoc", None

        def save(
            conn, layout, session_id, snapshot, score, submitted_at, package
        ):
            self.order.append("save")
            self.saved_package = package
            return 7

        patches = {
            "connect": mock.patch.object(
                app.storage, "get_db_connection", return_value=FakeConnection()
            ),
            "save_request": mock.patch.object(
                app.storage, "save_request", side_effect=save
            ),
            "generate": mock.patch.object(
                app, "generate_package", side_effect=generate
            ),
        }
        self.mocks = {name: patch.start() for name, patch in patches.items()}
        for patch in patches.values():
            self.addCleanup(patch.stop)

    # Submit and return (the reply, the background tasks that were
    # queued)
    def submit(self):
        tasks = BackgroundTasks()
        reply = app.submit_request(self.payload, tasks)
        return reply, tasks

    def run_tasks(self, tasks):
        for task in tasks.tasks:
            task.func(*task.args, **task.kwargs)

    def test_a_blank_session_id_is_refused_and_nothing_is_created_or_saved(
        self,
    ):
        sessions_before = len(app.SESSIONS._sessions)

        for blank in ["", "   "]:
            with self.assertRaises(HTTPException) as caught:
                app.submit_request(
                    app.SessionPayload(session_id=blank), BackgroundTasks()
                )
            self.assertEqual(caught.exception.status_code, 400)
            self.assertEqual(
                caught.exception.detail, app.MISSING_SESSION_MESSAGE
            )

        self.assertEqual(len(app.SESSIONS._sessions), sessions_before)
        self.mocks["connect"].assert_not_called()
        self.mocks["save_request"].assert_not_called()

    def test_the_reply_only_accepts_the_submission_and_nothing_is_saved_yet(
        self,
    ):
        reply, tasks = self.submit()

        self.assertEqual(reply["status"], "accepted")
        self.assertEqual(reply["state"], "pending")
        self.assertNotIn("request_id", reply)
        self.assertNotIn("submitted as request", reply["message"])
        self.mocks["generate"].assert_not_called()
        self.mocks["save_request"].assert_not_called()
        self.assertEqual(len(tasks.tasks), 1)

    def test_the_package_is_written_before_the_request_is_saved_with_it(self):
        _, tasks = self.submit()
        self.assertEqual(
            app.submit_status(self.session.id)["state"], "pending"
        )

        self.run_tasks(tasks)

        self.assertEqual(self.order, ["generate", "save"])
        self.assertEqual(self.saved_package, b"PKdoc")
        status = app.submit_status(self.session.id)
        self.assertEqual(status["state"], "ready")
        self.assertEqual(status["request_id"], 7)
        self.assertIn(
            "submitted as request #7, and its readiness package was created",
            status["message"],
        )

    def test_a_package_without_the_written_text_is_still_saved_and_reported(
        self,
    ):
        self.mocks[
            "generate"
        ].side_effect = lambda request, session_id=None, needs_detail=(): (
            b"PKdoc",
            "other",
        )
        _, tasks = self.submit()

        self.run_tasks(tasks)

        self.assertEqual(
            app.submit_status(self.session.id)["state"], "text_failed"
        )

    def test_the_message_says_why_the_written_text_failed(self):
        expectations = {
            "unreachable": "Ollama couldn't be accessed",
            "model_missing": "isn't installed in Ollama",
            "timeout": "took too long",
            "unusable": "couldn't be used",
        }
        for kind, phrase in expectations.items():
            with self.subTest(kind=kind):
                self.mocks["generate"].side_effect = (
                    lambda *args, kind=kind, **kwargs: (b"PKdoc", kind)
                )
                _, tasks = self.submit()

                self.run_tasks(tasks)

                status = app.submit_status(self.session.id)
                self.assertEqual(status["state"], "text_failed")
                self.assertIn(phrase, status["message"])
                self.assertIn("saved as request #7", status["message"])

    def test_when_no_package_can_be_built_the_request_is_saved_without_one(
        self,
    ):
        self.mocks["generate"].side_effect = RuntimeError("model down")
        _, tasks = self.submit()

        self.run_tasks(tasks)

        self.assertIsNone(self.saved_package)
        status = app.submit_status(self.session.id)
        self.assertEqual(status["state"], "no_package")
        self.assertEqual(status["request_id"], 7)
        self.assertIn("could not be created", status["message"])

    def test_a_failed_save_stores_nothing_and_says_not_submitted(self):
        self.mocks["save_request"].side_effect = RuntimeError("database down")
        _, tasks = self.submit()

        self.run_tasks(tasks)

        status = app.submit_status(self.session.id)
        self.assertEqual(status["state"], "failed")
        self.assertIsNone(status["request_id"])
        self.assertTrue(
            status["message"].startswith("Your request was not submitted.")
        )
        # The user is told with fixed text; the real reason is only in
        # the log (Specification 7.2)
        self.assertEqual(
            status["message"],
            "Your request was not submitted. " + app.SUBMIT_FAILED_MESSAGE,
        )
        self.assertNotIn("database down", status["message"])

    def test_a_database_that_cannot_be_reached_is_reported_at_once(self):
        self.mocks["connect"].side_effect = RuntimeError("no connection")

        with self.assertRaises(HTTPException) as caught:
            self.submit()

        self.assertEqual(caught.exception.status_code, 500)
        self.assertEqual(app.submit_status(self.session.id)["state"], "none")

    def test_a_second_submit_while_the_first_is_running_is_refused(self):
        self.submit()

        with self.assertRaises(HTTPException) as caught:
            self.submit()

        self.assertEqual(caught.exception.status_code, 409)

    def test_a_submit_is_allowed_again_once_the_first_is_done(self):
        _, tasks = self.submit()
        self.run_tasks(tasks)

        reply, _ = self.submit()

        self.assertEqual(reply["state"], "pending")

    def test_status_before_any_submit_is_none(self):
        self.assertEqual(app.submit_status(self.session.id)["state"], "none")

    def test_status_of_an_unknown_session_says_the_session_expired(self):
        with self.assertRaises(HTTPException) as caught:
            app.submit_status("no-such-session")

        self.assertEqual(caught.exception.status_code, 410)


if __name__ == "__main__":
    unittest.main()
