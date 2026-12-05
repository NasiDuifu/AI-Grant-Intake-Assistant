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
    from fastapi.testclient import TestClient
except ImportError:
    app = None

GOOD_EXTRACTION = {"intake": {"project_name": "Night Watch"}}
GOOD_FOLLOWUP = {
    "reply": "Thanks, I noted that.",
    "questions": ["1. What problem are you solving?"],
}


# Stands in for NuExtract: returns one result and counts the calls
class FakeExtract:

    def __init__(self, result=GOOD_EXTRACTION):
        self.result = result
        self.calls = 0

    def __call__(self, text, timeout=None):
        self.calls += 1
        return self.result


# Stands in for Phi-4's reply step
class FakeFollowup:

    def generate_followup(
        self, captured, targets, stage=None, timeout=None, own_text=()
    ):
        return GOOD_FOLLOWUP


# A chat message is accepted at once and processed after the reply is
# sent, so it can take longer
# than a web proxy (Cloudflare, about 2 minutes) waits. The page asks
# for the result with the
# status endpoint. These tests call the endpoint functions directly, so
# the background work does
# not run until the test runs it.
@unittest.skipIf(
    app is None, "the backend packages are not installed (use backend/.venv)"
)
class ChatPollingTests(unittest.TestCase):

    def setUp(self):
        self.session = app.SESSIONS.create()
        self.extract = FakeExtract()
        self.session.extractor.extract_information = self.extract
        self.original_assistant = app.ASSISTANT
        app.ASSISTANT = FakeFollowup()
        self.addCleanup(setattr, app, "ASSISTANT", self.original_assistant)

    # Sends a message the way the page does. Input: the text.
    # Output: (the reply, the background tasks that were queued).
    def send(self, text="We are the Aviation Section."):
        tasks = BackgroundTasks()
        reply = app.chat_and_extract_pipeline(
            app.ChatPayload(message=text, session_id=self.session.id), tasks
        )
        return reply, tasks

    def run_tasks(self, tasks):
        for task in tasks.tasks:
            task.func(*task.args, **task.kwargs)

    def test_a_message_is_only_accepted_and_nothing_is_processed_yet(self):
        reply, tasks = self.send()

        self.assertEqual(
            reply, {"state": "pending", "session_id": self.session.id}
        )
        self.assertEqual(len(tasks.tasks), 1)
        self.assertEqual(self.extract.calls, 0)
        self.assertEqual(
            app.chat_status(self.session.id), {"state": "pending"}
        )

    def test_the_result_is_given_by_the_status_endpoint_once_it_is_processed(
        self,
    ):
        _, tasks = self.send()

        self.run_tasks(tasks)

        status = app.chat_status(self.session.id)
        self.assertEqual(status["state"], "done")
        self.assertEqual(status["reply"], GOOD_FOLLOWUP["reply"])
        self.assertEqual(status["questions"], GOOD_FOLLOWUP["questions"])
        self.assertFalse(status["failed"])
        self.assertEqual(status["session_id"], self.session.id)
        self.assertEqual(
            status["updated_dossier"]["intake"]["project_name"], "Night Watch"
        )
        self.assertIn("readiness_score", status)
        self.assertEqual(self.extract.calls, 1)

    def test_the_result_can_be_read_again(self):
        _, tasks = self.send()
        self.run_tasks(tasks)

        self.assertEqual(
            app.chat_status(self.session.id), app.chat_status(self.session.id)
        )

    def test_nothing_has_been_sent_yet(self):
        self.assertEqual(app.chat_status(self.session.id), {"state": "none"})

    def test_a_message_sent_while_the_last_one_is_processed_is_refused(self):
        self.send()

        with self.assertRaises(HTTPException) as caught:
            self.send("Another message")

        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(caught.exception.detail, app.CHAT_PENDING_MESSAGE)

    def test_a_new_message_is_accepted_after_the_last_one_finished(self):
        _, tasks = self.send()
        self.run_tasks(tasks)

        reply, more_tasks = self.send("A second message")
        self.run_tasks(more_tasks)

        self.assertEqual(reply["state"], "pending")
        self.assertEqual(self.extract.calls, 2)
        self.assertEqual(app.chat_status(self.session.id)["state"], "done")

    def test_an_empty_message_is_answered_at_once_and_nothing_is_queued(self):
        reply, tasks = self.send("   ")

        self.assertEqual(reply["state"], "done")
        self.assertEqual(reply["reply"], app.PROMPT_INSTRUCTIONS)
        self.assertEqual(tasks.tasks, [])
        self.assertEqual(self.extract.calls, 0)
        self.assertEqual(app.chat_status(self.session.id), {"state": "none"})

    def test_message_over_the_limit_is_answered_at_once_and_nothing_queued(
        self,
    ):
        reply, tasks = self.send("x" * (app.MAX_PROMPT_LENGTH + 1))

        self.assertEqual(reply["state"], "done")
        self.assertTrue(reply["failed"])
        self.assertIn(str(app.MAX_PROMPT_LENGTH), reply["reply"])
        self.assertEqual(tasks.tasks, [])
        self.assertEqual(self.extract.calls, 0)

    def test_work_that_goes_wrong_gives_the_failed_state_and_fixed_text(self):
        _, tasks = self.send()
        secret = "password=hunter2 host=db.internal"

        with mock.patch.object(
            app, "process_chat", side_effect=RuntimeError(secret)
        ):
            with self.assertLogs("grant.events", level="WARNING") as logged:
                self.run_tasks(tasks)

        status = app.chat_status(self.session.id)
        self.assertEqual(
            status, {"state": "failed", "message": app.CHAT_FAILED_MESSAGE}
        )
        self.assertNotIn("hunter2", str(status))
        lines = " ".join(record.getMessage() for record in logged.records)
        self.assertIn(
            f"session={self.session.id} user=- event=failure outcome=error"
            " step=chat attempt=1 error_type=RuntimeError",
            lines,
        )
        self.assertNotIn("hunter2", lines)

    def test_a_failed_message_does_not_block_the_next_one(self):
        _, tasks = self.send()
        with mock.patch.object(
            app, "process_chat", side_effect=RuntimeError("x")
        ):
            self.run_tasks(tasks)

        reply, _ = self.send("Try again")

        self.assertEqual(reply["state"], "pending")

    def test_the_session_lock_is_free_after_the_work(self):
        _, tasks = self.send()
        self.run_tasks(tasks)

        self.assertTrue(self.session.lock.acquire(blocking=False))
        self.session.lock.release()

    def test_asking_for_the_status_counts_as_use_of_the_session(self):
        earlier = app.SESSIONS.clock() - 5
        self.session.last_used = earlier

        app.chat_status(self.session.id)

        self.assertGreater(self.session.last_used, earlier)

    def test_a_blank_or_unknown_session_is_refused_with_410(self):
        for session_id in ["", "   ", "made-up-id"]:
            with self.assertRaises(HTTPException) as caught:
                app.chat_status(session_id)
            self.assertEqual(caught.exception.status_code, 410, session_id)
            self.assertEqual(
                caught.exception.detail, app.SESSION_EXPIRED_MESSAGE
            )


# The same flow through the real endpoints
@unittest.skipIf(
    app is None, "the backend packages are not installed (use backend/.venv)"
)
class ChatPollingEndpointTests(unittest.TestCase):

    def setUp(self):
        self.client = TestClient(app.app)
        self.original_assistant = app.ASSISTANT
        app.ASSISTANT = FakeFollowup()
        self.addCleanup(setattr, app, "ASSISTANT", self.original_assistant)

    def test_a_first_message_with_no_session_starts_one_and_the_result_follows(
        self,
    ):
        # A call with a time limit (as the retry rule makes) uses its
        # own client
        with mock.patch("extraction.Client") as client_class:
            client_class.return_value.chat.return_value.message.content = (
                '{"intake": {"project_name": "Night Watch"}}'
            )
            response = self.client.post(
                "/api/chat-and-extract",
                json={"message": "We are Night Watch."},
            )

        body = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["state"], "pending")
        self.assertTrue(body["session_id"])

        status = self.client.get(
            "/api/chat/status", params={"session_id": body["session_id"]}
        ).json()
        self.assertEqual(status["state"], "done")
        self.assertEqual(status["reply"], GOOD_FOLLOWUP["reply"])
        self.assertEqual(
            status["updated_dossier"]["intake"]["project_name"], "Night Watch"
        )

    def test_the_status_endpoint_needs_a_session_id(self):
        response = self.client.get("/api/chat/status")

        self.assertEqual(response.status_code, 422)
        self.assertEqual(
            response.json(), {"detail": app.INVALID_REQUEST_MESSAGE}
        )

    def test_the_status_endpoint_refuses_an_unknown_session(self):
        response = self.client.get(
            "/api/chat/status", params={"session_id": "made-up-id"}
        )

        self.assertEqual(response.status_code, 410)


if __name__ == "__main__":
    unittest.main()
