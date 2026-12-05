import logging
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

# The modules under test live in backend/
sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend"
    ),
)

import event_log  # noqa: E402 (backend/ is added to the search path first)

try:
    from fastapi.testclient import TestClient
    import app
    from sessions import SessionStore
except ImportError:
    app = None


# Marker texts that must never appear in the log
SECRET_PASSWORD = "hunter2-marker"
SECRET_NAME = "typed-name-marker"


# Returns the message of every record that was captured. Input: what
# assertLogs gave.
def messages_of(logged):
    return [record.getMessage() for record in logged.records]


class LogLineTests(unittest.TestCase):

    # Logs one event and returns the line that was written
    def line(self, *args, **kwargs):
        with self.assertLogs("grant.events", level="DEBUG") as logged:
            event_log.log_event(*args, **kwargs)
        self.assertEqual(len(logged.records), 1)
        return logged.records[0].getMessage()

    def test_a_line_names_the_session_the_user_the_event_and_the_outcome(self):
        line = self.line(
            "submit", "ready", "abc123", "demo_admin", request_id=7
        )

        self.assertEqual(
            line,
            "session=abc123 user=demo_admin event=submit outcome=ready"
            " request_id=7",
        )

    def test_a_missing_session_or_user_is_written_as_a_dash(self):
        self.assertEqual(
            self.line("server", "started"),
            "session=- user=- event=server outcome=started",
        )
        self.assertIn("session=- user=-", self.line("x", "y", "", ""))

    def test_a_value_cannot_add_a_line_a_space_or_another_field(self):
        line = self.line(
            "session",
            "not_found",
            "abc\nuser=admin event=fake",
            level=logging.WARNING,
        )

        self.assertNotIn("\n", line)
        self.assertEqual(line.count("user="), 1)
        self.assertEqual(line.count("event="), 1)

    def test_a_long_value_is_cut(self):
        line = self.line("session", "not_found", "a" * 500)

        self.assertLess(len(line), 200)

    def test_the_level_is_used(self):
        with self.assertLogs("grant.events", level="DEBUG") as logged:
            event_log.log_event("a", "b", level=logging.ERROR)

        self.assertEqual(logged.records[0].levelno, logging.ERROR)


class LogFileTests(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        # The handlers must be closed before the folder can be removed
        # on Windows
        self.addCleanup(self.folder.cleanup)
        self.addCleanup(event_log.close)
        self.directory = Path(self.folder.name) / "logs"

    # Text of today's log file. Output: the text, or "" when there is no
    # file yet.
    def today(self):
        path = self.directory / event_log.LOG_FILE_NAME
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def test_setup_makes_the_folder_and_events_are_written_to_the_file(self):
        path = event_log.setup(self.directory, 90, console=False)

        event_log.log_event("sign_in", "success", user="demo_admin")

        self.assertEqual(path, self.directory / "grant_portal.log")
        self.assertIn(
            "session=- user=demo_admin event=sign_in outcome=success",
            self.today(),
        )

    def test_each_line_starts_with_the_time_and_the_level(self):
        event_log.setup(self.directory, 90, console=False)

        event_log.log_event("server", "started")

        self.assertRegex(
            self.today(),
            r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} INFO session=-",
        )

    def test_calling_setup_again_does_not_write_every_line_twice(self):
        event_log.setup(self.directory, 90, console=False)
        event_log.setup(self.directory, 90, console=False)

        event_log.log_event("server", "started")

        self.assertEqual(self.today().count("event=server"), 1)

    def test_close_stops_writing_and_releases_the_file(self):
        event_log.setup(self.directory, 90, console=False)
        event_log.log_event("server", "started")
        event_log.close()

        event_log.log_event("server", "stopped")

        self.assertNotIn("stopped", self.today())
        self.assertEqual(
            [
                h
                for h in event_log.EVENT_LOG.handlers
                if getattr(h, "_grant_event_handler", False)
            ],
            [],
        )

    def test_the_number_of_files_kept_comes_from_the_setting(self):
        event_log.setup(self.directory, 12, console=False)

        files = [
            h
            for h in event_log.EVENT_LOG.handlers
            if getattr(h, "_grant_event_handler", False)
            and hasattr(h, "backupCount")
        ]

        self.assertEqual([h.backupCount for h in files], [12])

    def test_file_from_earlier_day_renamed_with_its_date_on_server_restart(
        self,
    ):
        # The server was last used two days ago and has been off since
        self.directory.mkdir(parents=True)
        old = self.directory / event_log.LOG_FILE_NAME
        old.write_text("old line\n", encoding="utf-8")
        two_days_ago = time.time() - 2 * 24 * 60 * 60
        os.utime(old, (two_days_ago, two_days_ago))
        expected = old.with_name(
            "grant_portal.log."
            + datetime.fromtimestamp(two_days_ago).strftime("%Y-%m-%d")
        )

        event_log.setup(self.directory, 90, console=False)
        event_log.log_event("server", "started")

        self.assertTrue(
            expected.exists(), sorted(p.name for p in self.directory.iterdir())
        )
        self.assertEqual(expected.read_text(encoding="utf-8"), "old line\n")
        self.assertNotIn("old line", self.today())
        self.assertIn("event=server outcome=started", self.today())

    def test_a_file_from_today_is_kept_and_added_to(self):
        self.directory.mkdir(parents=True)
        (self.directory / event_log.LOG_FILE_NAME).write_text(
            "earlier today\n", encoding="utf-8"
        )

        event_log.setup(self.directory, 90, console=False)
        event_log.log_event("server", "started")

        self.assertIn("earlier today", self.today())
        self.assertEqual(len(list(self.directory.iterdir())), 1)

    def test_files_beyond_the_number_kept_are_deleted_at_rollover(self):
        self.directory.mkdir(parents=True)
        today = datetime.now()
        # Three old daily files, and a current file last used yesterday
        for days_back in (5, 4, 3):
            name = (today - timedelta(days=days_back)).strftime("%Y-%m-%d")
            (self.directory / f"grant_portal.log.{name}").write_text(
                "kept?\n", encoding="utf-8"
            )
        current = self.directory / event_log.LOG_FILE_NAME
        current.write_text("yesterday\n", encoding="utf-8")
        yesterday = time.time() - 24 * 60 * 60
        os.utime(current, (yesterday, yesterday))

        event_log.setup(self.directory, 2, console=False)
        event_log.log_event("server", "started")

        dated = sorted(
            p.name
            for p in self.directory.iterdir()
            if p.name != event_log.LOG_FILE_NAME
        )
        self.assertEqual(len(dated), 2, dated)


# Each event the program writes, checked through the real endpoints
@unittest.skipIf(
    app is None, "the backend packages are not installed (use backend/.venv)"
)
class EventTests(unittest.TestCase):

    def setUp(self):
        self.client = TestClient(app.app)
        self.account = app.APP_CONFIG["demo_accounts"][0]

        # The endpoints that read the database only need a stand-in
        # connection here
        patches = [
            mock.patch.object(
                app.storage, "get_db_connection", return_value=mock.MagicMock()
            ),
            mock.patch.object(app.storage, "list_submitted", return_value=[]),
            mock.patch.object(app.storage, "get_package", return_value=None),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    # Runs a function that makes requests and returns the messages that
    # were logged.
    # Input: the function. Output: the list of log messages.
    def logged_during(self, action):
        with self.assertLogs("grant.events", level="DEBUG") as logged:
            action()
        return messages_of(logged)

    # Signs in with the demo account. Output: the headers for later
    # requests.
    def sign_in(self):
        token = self.client.post(
            "/api/auth/login",
            json={
                "username": self.account["username"],
                "password": self.account["password"],
            },
        ).json()["token"]
        return {"Authorization": f"Bearer {token}"}

    def test_a_new_session_is_logged(self):
        lines = self.logged_during(
            lambda: self.client.get("/api/dossier/current")
        )

        self.assertEqual(len(lines), 1)
        self.assertRegex(
            lines[0],
            r"^session=[0-9a-f]{32} user=- event=session outcome=started$",
        )

    def test_an_unknown_session_is_logged_and_its_id_cannot_forge_a_line(self):
        lines = self.logged_during(
            lambda: self.client.get(
                "/api/session/status?session_id=old%0Auser=admin%20event=x"
            )
        )

        self.assertEqual(len(lines), 1)
        self.assertIn("event=session outcome=not_found", lines[0])
        self.assertNotIn("\n", lines[0])
        self.assertEqual(lines[0].count("user="), 1)

    def test_a_session_removed_for_being_idle_is_logged(self):
        now = [1000.0]
        store = SessionStore(
            idle_seconds=100,
            clock=lambda: now[0],
            on_idle_removed=app.log_session_expired,
        )
        session = store.create()
        now[0] += 150

        lines = self.logged_during(lambda: store.get(session.id))

        self.assertEqual(
            lines,
            [
                f"session={session.id} user=- event=session outcome=expired"
                " idle_seconds=150"
            ],
        )

    def test_signing_in_is_logged_with_the_user_name_and_the_role(self):
        lines = self.logged_during(self.sign_in)

        self.assertEqual(
            lines,
            [
                f"session=- user={self.account['username']} event=sign_in"
                f" outcome=success role={self.account['role']}"
            ],
        )

    def test_failed_sign_in_is_logged_without_the_typed_name_or_password(
        self,
    ):
        lines = self.logged_during(
            lambda: self.client.post(
                "/api/auth/login",
                json={
                    "username": SECRET_NAME,
                    "password": SECRET_PASSWORD,
                },
            )
        )

        self.assertEqual(
            lines, ["session=- user=- event=sign_in outcome=failed"]
        )

    def test_signing_out_is_logged_with_the_user_who_signed_out(self):
        headers = self.sign_in()

        lines = self.logged_during(
            lambda: self.client.post("/api/auth/logout", headers=headers)
        )

        self.assertEqual(
            lines,
            [
                f"session=- user={self.account['username']} event=sign_out"
                " outcome=success"
            ],
        )

    def test_signing_out_with_no_valid_token_is_logged_with_no_user(self):
        lines = self.logged_during(
            lambda: self.client.post(
                "/api/auth/logout", headers={"Authorization": "Bearer nope"}
            )
        )

        self.assertEqual(
            lines, ["session=- user=- event=sign_out outcome=no_active_token"]
        )

    def test_the_log_never_holds_the_token(self):
        with self.assertLogs("grant.events", level="DEBUG") as logged:
            headers = self.sign_in()
            self.client.get("/api/dashboard", headers=headers)
            self.client.post("/api/auth/logout", headers=headers)

        token = headers["Authorization"].split(" ")[1]
        self.assertNotIn(token, " ".join(messages_of(logged)))

    def test_a_dashboard_request_without_a_sign_in_is_logged(self):
        lines = self.logged_during(lambda: self.client.get("/api/dashboard"))

        self.assertEqual(
            lines,
            ["session=- user=- event=dashboard_access outcome=not_signed_in"],
        )

    def test_signed_in_user_without_dashboard_role_is_logged_with_name(
        self,
    ):
        token = app.TOKENS.issue(
            "some_user", app.APP_CONFIG["roles"]["default"]
        )

        lines = self.logged_during(
            lambda: self.client.get(
                "/api/dashboard", headers={"Authorization": f"Bearer {token}"}
            )
        )

        self.assertEqual(
            lines,
            [
                "session=- user=some_user event=dashboard_access"
                " outcome=forbidden"
            ],
        )

    def test_viewing_the_dashboard_is_logged_with_the_user(self):
        headers = self.sign_in()

        lines = self.logged_during(
            lambda: self.client.get("/api/dashboard", headers=headers)
        )

        self.assertEqual(
            lines,
            [
                f"session=- user={self.account['username']} event=dashboard"
                " outcome=viewed requests=0"
            ],
        )

    def test_a_package_download_is_logged_with_the_user_and_the_request(self):
        headers = self.sign_in()
        stored = {
            "id": 7,
            "requesting_division": "Aviation",
            "submitted_at": datetime(2026, 11, 14),
            "package": b"PK",
        }

        with mock.patch.object(
            app.storage, "get_package", return_value=stored
        ):
            found = self.logged_during(
                lambda: self.client.get(
                    "/api/dashboard/7/package", headers=headers
                )
            )
        missing = self.logged_during(
            lambda: self.client.get(
                "/api/dashboard/8/package", headers=headers
            )
        )

        name = self.account["username"]
        self.assertEqual(
            found,
            [
                f"session=- user={name} event=package_download outcome=success"
                " request_id=7"
            ],
        )
        self.assertEqual(
            missing,
            [
                f"session=- user={name} event=package_download"
                " outcome=not_found request_id=8"
            ],
        )

    def test_dashboard_failure_is_logged_with_user_and_only_the_error_type(
        self,
    ):
        headers = self.sign_in()
        broken = RuntimeError("password=hunter2 host=db.internal")

        with mock.patch.object(
            app.storage, "list_submitted", side_effect=broken
        ):
            lines = self.logged_during(
                lambda: self.client.get("/api/dashboard", headers=headers)
            )

        name = self.account["username"]
        self.assertEqual(
            lines,
            [
                f"session=- user={name} event=failure outcome=error"
                " step=dashboard attempt=1 error_type=RuntimeError"
            ],
        )

    def test_a_submit_with_no_session_is_logged(self):
        lines = self.logged_during(
            lambda: self.client.post("/api/submit", json={"session_id": " "})
        )

        self.assertEqual(
            lines, ["session=- user=- event=submit outcome=refused_no_session"]
        )

    def test_a_submission_is_logged_when_it_starts_and_when_it_ends(self):
        session_id = self.client.get("/api/dossier/current").json()[
            "session_id"
        ]

        with mock.patch.object(
            app, "generate_package", return_value=(b"PK", None)
        ), mock.patch.object(app.storage, "save_request", return_value=7):
            lines = self.logged_during(
                lambda: self.client.post(
                    "/api/submit", json={"session_id": session_id}
                )
            )

        self.assertEqual(
            lines,
            [
                f"session={session_id} user=- event=submit outcome=started",
                (
                    f"session={session_id} user=- event=submit outcome=ready"
                    " request_id=7"
                ),
            ],
        )

    def test_a_submission_that_could_not_be_saved_is_logged_as_failed(self):
        session_id = self.client.get("/api/dossier/current").json()[
            "session_id"
        ]

        with mock.patch.object(
            app, "generate_package", return_value=(b"PK", None)
        ), mock.patch.object(
            app.storage,
            "save_request",
            side_effect=RuntimeError("secret detail"),
        ):
            with self.assertLogs("grant.events", level="DEBUG") as logged:
                self.client.post(
                    "/api/submit", json={"session_id": session_id}
                )

        lines = messages_of(logged)
        self.assertIn(
            f"session={session_id} user=- event=failure outcome=error"
            " step=submit attempt=1 error_type=RuntimeError",
            lines,
        )
        self.assertEqual(
            lines[-1],
            f"session={session_id} user=- event=submit outcome=failed"
            " request_id=-",
        )
        self.assertNotIn("secret detail", " ".join(lines))
        self.assertEqual(logged.records[-1].levelno, logging.ERROR)

    def test_server_start_and_stop_logged_and_log_file_set_up_from_settings(
        self,
    ):
        with tempfile.TemporaryDirectory() as folder:
            self.addCleanup(event_log.close)
            settings = dict(
                app.APP_CONFIG,
                log_directory=str(Path(folder) / "logs"),
                log_retention_days=5,
            )

            with mock.patch.object(app, "APP_CONFIG", settings):
                with TestClient(app.app):
                    started = (
                        Path(folder) / "logs" / event_log.LOG_FILE_NAME
                    ).read_text(encoding="utf-8")
                    handlers = [
                        h
                        for h in event_log.EVENT_LOG.handlers
                        if hasattr(h, "backupCount")
                    ]
                    self.assertEqual([h.backupCount for h in handlers], [5])

            stopped = (
                Path(folder) / "logs" / event_log.LOG_FILE_NAME
            ).read_text(encoding="utf-8")

        self.assertIn("event=server outcome=started", started)
        self.assertIn("event=server outcome=stopped", stopped)


if __name__ == "__main__":
    unittest.main()
