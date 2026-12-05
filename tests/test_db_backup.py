import contextlib
import io
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

# The modules under test live in backend/ and deploy/
sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend"
    ),
)
sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "deploy"
    ),
)

import db_backup  # noqa: E402 (backend/ is added to the search path first)
import scratch_db  # noqa: E402 (backend/ is added to the search path first)

if scratch_db.psycopg2 is not None:
    import storage
    from template_layout import LAYOUT
    from test_storage import full_request

NOW = datetime(2026, 11, 16, 3, 0, 0)
SECRET = "pw-marker-12345"


# Stands in for subprocess.run: records every command, makes the file
# pg_dump was asked to write,
# and fails the commands that the test names.
class FakeRun:

    def __init__(self, fail=()):
        self.calls = []
        self.fail = fail

    def __call__(self, command, env=None, capture_output=None, text=None):
        self.calls.append({"command": command, "env": env})
        tool = Path(command[0]).stem
        if "--file" in command:
            Path(command[command.index("--file") + 1]).write_bytes(b"PGDMP")
        failed = tool in self.fail
        return SimpleNamespace(
            returncode=1 if failed else 0,
            stdout="",
            stderr=f"{tool} says no" if failed else "",
        )

    # The tools that were run, in order
    def tools(self):
        return [Path(call["command"][0]).stem for call in self.calls]


# Every test that runs a PostgreSQL tool does so through FakeRun, which
# needs the tool's path only
@mock.patch.object(db_backup, "find_pg_tool", side_effect=lambda name: name)
class CommandTests(unittest.TestCase):
    SETTINGS = {
        "host": "db.local",
        "port": "5433",
        "database": "grant_db",
        "user": "grant_app",
        "password": SECRET,
    }

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.directory = Path(self.folder.name)

    def test_a_backup_is_a_custom_format_dump_made_with_the_given_account(
        self, _find
    ):
        run = FakeRun()

        path = db_backup.backup(self.SETTINGS, self.directory, 14, NOW, run)

        dump = run.calls[0]["command"]
        self.assertEqual(
            path, self.directory / "grant_db_20261116_030000.dump"
        )
        self.assertTrue(path.exists())
        self.assertIn("--format=custom", dump)
        self.assertEqual(dump[dump.index("--host") + 1], "db.local")
        self.assertEqual(dump[dump.index("--port") + 1], "5433")
        self.assertEqual(dump[dump.index("--username") + 1], "grant_app")
        self.assertEqual(dump[dump.index("--dbname") + 1], "grant_db")

    def test_password_is_given_in_environment_never_on_the_command_line(
        self, _find
    ):
        run = FakeRun()

        db_backup.backup(self.SETTINGS, self.directory, 14, NOW, run)

        for call in run.calls:
            self.assertNotIn(SECRET, " ".join(call["command"]))
        self.assertEqual(run.calls[0]["env"]["PGPASSWORD"], SECRET)

    def test_the_file_is_checked_by_reading_its_contents_before_it_is_kept(
        self, _find
    ):
        run = FakeRun()

        db_backup.backup(self.SETTINGS, self.directory, 14, NOW, run)

        self.assertEqual(run.tools(), ["pg_dump", "pg_restore"])
        self.assertIn("--list", run.calls[1]["command"])

    def test_a_failed_dump_leaves_no_file_and_gives_a_clear_error(self, _find):
        with self.assertRaises(db_backup.BackupError) as caught:
            db_backup.backup(
                self.SETTINGS,
                self.directory,
                14,
                NOW,
                FakeRun(fail=("pg_dump",)),
            )

        self.assertIn("The backup failed", str(caught.exception))
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_a_file_that_cannot_be_read_back_is_not_kept(self, _find):
        with self.assertRaises(db_backup.BackupError) as caught:
            db_backup.backup(
                self.SETTINGS,
                self.directory,
                14,
                NOW,
                FakeRun(fail=("pg_restore",)),
            )

        self.assertIn("Checking the backup failed", str(caught.exception))
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_backups_older_than_the_limit_are_deleted_and_newer_ones_kept(
        self, _find
    ):
        for days_old in (1, 13, 15, 40):
            name = db_backup.backup_filename(NOW - timedelta(days=days_old))
            (self.directory / name).write_bytes(b"x")
        (self.directory / "notes.txt").write_text("not a backup")

        db_backup.backup(self.SETTINGS, self.directory, 14, NOW, FakeRun())

        names = sorted(p.name for p in self.directory.iterdir())
        self.assertIn("notes.txt", names)
        self.assertEqual(len([n for n in names if n.endswith(".dump")]), 3)
        self.assertNotIn(
            db_backup.backup_filename(NOW - timedelta(days=15)), names
        )
        self.assertNotIn(
            db_backup.backup_filename(NOW - timedelta(days=40)), names
        )

    def test_zero_days_keeps_every_backup(self, _find):
        old = self.directory / db_backup.backup_filename(
            NOW - timedelta(days=900)
        )
        old.write_bytes(b"x")

        db_backup.backup(self.SETTINGS, self.directory, 0, NOW, FakeRun())

        self.assertTrue(old.exists())

    def test_a_restore_checks_the_file_creates_the_database_and_loads_it(
        self, _find
    ):
        backup = self.directory / "grant_db_20261115_030000.dump"
        backup.write_bytes(b"PGDMP")
        run = FakeRun()

        db_backup.restore(
            backup, "grant_db", environment={"PGUSER": "admin"}, run=run
        )

        self.assertEqual(run.tools(), ["pg_restore", "psql", "pg_restore"])
        self.assertIn("--list", run.calls[0]["command"])
        self.assertIn('CREATE DATABASE "grant_db"', run.calls[1]["command"])
        load = run.calls[2]["command"]
        self.assertEqual(load[load.index("--dbname") + 1], "grant_db")
        self.assertIn("--exit-on-error", load)
        self.assertNotIn(
            "DROP", " ".join(" ".join(call["command"]) for call in run.calls)
        )

    def test_replace_removes_the_old_database_first(self, _find):
        backup = self.directory / "b.dump"
        backup.write_bytes(b"PGDMP")
        run = FakeRun()

        db_backup.restore(
            backup, "grant_db", replace=True, environment={}, run=run
        )

        self.assertEqual(
            run.tools(), ["pg_restore", "psql", "psql", "pg_restore"]
        )
        self.assertIn(
            'DROP DATABASE IF EXISTS "grant_db" WITH (FORCE)',
            run.calls[1]["command"],
        )

    def test_an_existing_database_is_not_overwritten_without_replace(
        self, _find
    ):
        backup = self.directory / "b.dump"
        backup.write_bytes(b"PGDMP")
        run = FakeRun(fail=("psql",))

        with self.assertRaises(db_backup.BackupError) as caught:
            db_backup.restore(backup, "grant_db", environment={}, run=run)

        self.assertIn("use --replace", str(caught.exception))
        self.assertEqual(run.tools(), ["pg_restore", "psql"])

    def test_a_restore_that_fails_part_way_removes_the_unfinished_database(
        self, _find
    ):
        backup = self.directory / "b.dump"
        backup.write_bytes(b"PGDMP")

        class FailsOnLoad(FakeRun):
            def __call__(
                self, command, env=None, capture_output=None, text=None
            ):
                super().__call__(command, env, capture_output, text)
                loading = "--exit-on-error" in command
                return SimpleNamespace(
                    returncode=1 if loading else 0,
                    stdout="",
                    stderr="boom" if loading else "",
                )

        run = FailsOnLoad()
        with self.assertRaises(db_backup.BackupError):
            db_backup.restore(backup, "grant_db", environment={}, run=run)

        self.assertIn(
            'DROP DATABASE IF EXISTS "grant_db" WITH (FORCE)',
            run.calls[-1]["command"],
        )

    def test_a_missing_backup_file_is_reported_before_anything_runs(
        self, _find
    ):
        run = FakeRun()

        with self.assertRaises(db_backup.BackupError):
            db_backup.restore(
                self.directory / "missing.dump",
                "grant_db",
                environment={},
                run=run,
            )

        self.assertEqual(run.calls, [])

    def test_a_database_name_cannot_break_out_of_its_quotes(self, _find):
        backup = self.directory / "b.dump"
        backup.write_bytes(b"PGDMP")
        run = FakeRun()

        db_backup.restore(
            backup, 'x"; DROP DATABASE postgres; --', environment={}, run=run
        )

        self.assertIn(
            'CREATE DATABASE "x""; DROP DATABASE postgres; --"',
            run.calls[1]["command"],
        )


class NameTests(unittest.TestCase):

    def test_a_backup_name_holds_the_time_and_can_be_read_back(self):
        name = db_backup.backup_filename(NOW)

        self.assertEqual(name, "grant_db_20261116_030000.dump")
        self.assertEqual(db_backup.backup_time(name), NOW)

    def test_a_name_that_is_not_a_backup_is_not_read(self):
        for name in [
            "notes.txt",
            "grant_db_notadate.dump",
            "other_20261116_030000.dump",
            "grant_db_20261116_030000.dump.partial",
        ]:
            self.assertIsNone(db_backup.backup_time(name), name)

    def test_the_tool_on_the_path_is_used_first(self):
        with mock.patch.object(
            db_backup.shutil, "which", return_value="/usr/bin/pg_dump"
        ):
            self.assertEqual(
                db_backup.find_pg_tool("pg_dump"), "/usr/bin/pg_dump"
            )

    def test_a_missing_tool_gives_a_clear_error(self):
        with mock.patch.object(
            db_backup.shutil, "which", return_value=None
        ), mock.patch.object(db_backup.glob, "glob", return_value=[]):
            with self.assertRaises(db_backup.BackupError) as caught:
                db_backup.find_pg_tool("pg_dump")
        self.assertIn("pg_dump was not found", str(caught.exception))

    def test_settings_need_a_password(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.dict(
            sys.modules, {"dotenv": None}
        ):
            with self.assertRaises(db_backup.BackupError):
                db_backup.load_settings()

    def test_the_command_line_reports_an_error_with_exit_code_1(self):
        errors = io.StringIO()
        with mock.patch.object(
            db_backup,
            "load_settings",
            side_effect=db_backup.BackupError("no password"),
        ), contextlib.redirect_stderr(errors):
            self.assertEqual(db_backup.main(["backup"]), 1)

        self.assertEqual(errors.getvalue(), "ERROR: no password\n")


# A real round trip (SRS NFR-REL-3, test TN.5): back up a database,
# delete it, restore it, and
# find every row and every package again. It uses a throwaway database
# on the server in
# backend/.env and only runs when GRANT_RUN_DB_TESTS=1 (see
# tests/scratch_db.py).
@unittest.skipUnless(
    scratch_db.enabled(),
    "set GRANT_RUN_DB_TESTS=1 to run the tests that use PostgreSQL",
)
class RoundTripTests(unittest.TestCase):

    def setUp(self):
        self.scratch = scratch_db.ScratchDatabase()
        self.addCleanup(self.scratch.drop)
        self.scratch.create()
        self.scratch.apply_account_script()
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

        # Several requests, each with its own package of random bytes
        # (not text), through the
        # program's own save function
        self.packages = {}
        conn = self.scratch.app_connect()
        try:
            for number in range(3):
                data = full_request()
                data["intake"]["project_name"] = f"Project {number}"
                package = os.urandom(150_000)
                request_id = storage.save_request(
                    conn,
                    LAYOUT,
                    f"session-{number}",
                    data,
                    0.5,
                    package=package,
                )
                self.packages[request_id] = package
        finally:
            conn.close()

    # Everything stored, as sorted rows. Input: the database name.
    # Output: {table: [rows]}.
    def contents(self, database):
        conn = self.scratch.admin_connect(database)
        try:
            cur = conn.cursor()
            result = {}
            for table in ("intake_requests", "goals", "budget", "partners"):
                cur.execute(f"SELECT * FROM {table} ORDER BY id")
                result[table] = [
                    tuple(
                        bytes(v) if isinstance(v, memoryview) else v
                        for v in row
                    )
                    for row in cur.fetchall()
                ]
            return result
        finally:
            conn.close()

    def test_every_row_and_package_comes_back_after_the_database_is_deleted(
        self,
    ):
        before = self.contents(self.scratch.name)
        path = db_backup.backup(
            self.scratch.app_settings(), self.folder.name, 14
        )
        self.assertGreater(path.stat().st_size, 3 * 150_000 * 0.9)

        admin = self.scratch.admin_connect("postgres")
        admin.cursor().execute(
            f'DROP DATABASE "{self.scratch.name}" WITH (FORCE)'
        )
        admin.close()

        started = time.time()
        db_backup.restore(
            path,
            self.scratch.name,
            environment=self.scratch.admin_environment(),
        )
        elapsed = time.time() - started

        self.assertEqual(self.contents(self.scratch.name), before)
        self.assertEqual(
            {row[0] for row in before["intake_requests"]}, set(self.packages)
        )
        conn = self.scratch.admin_connect()
        for request_id, package in self.packages.items():
            self.assertEqual(
                storage.get_package(conn, request_id)["package"], package
            )
        conn.close()
        print(
            f"\nRestored {len(self.packages)} requests with their packages in"
            f" {elapsed:.1f} seconds."
        )

    def test_restored_database_works_for_program_once_account_script_runs(
        self,
    ):
        path = db_backup.backup(
            self.scratch.app_settings(), self.folder.name, 14
        )
        restored = (
            scratch_db.SCRATCH_PREFIX + "restored_" + self.scratch.name[-8:]
        )
        self.scratch.adopt(restored)

        db_backup.restore(
            path, restored, environment=self.scratch.admin_environment()
        )

        # A backup holds data, not accounts or rights: the program's
        # account cannot read it yet
        conn = self.scratch.app_connect(restored)
        with self.assertRaises(Exception):
            storage.list_submitted(conn)
        conn.close()

        self.scratch.name, original = restored, self.scratch.name
        try:
            self.scratch.apply_account_script()
        finally:
            self.scratch.name = original
        conn = self.scratch.app_connect(restored)
        self.assertEqual(len(storage.list_submitted(conn)), 3)
        conn.close()

    def test_an_existing_database_is_not_overwritten_unless_replace_is_given(
        self,
    ):
        path = db_backup.backup(
            self.scratch.app_settings(), self.folder.name, 14
        )

        with self.assertRaises(db_backup.BackupError):
            db_backup.restore(
                path,
                self.scratch.name,
                environment=self.scratch.admin_environment(),
            )

        self.assertEqual(
            len(self.contents(self.scratch.name)["intake_requests"]), 3
        )
        db_backup.restore(
            path,
            self.scratch.name,
            replace=True,
            environment=self.scratch.admin_environment(),
        )
        self.assertEqual(
            len(self.contents(self.scratch.name)["intake_requests"]), 3
        )

    def test_a_damaged_backup_is_refused_before_the_server_is_touched(self):
        broken = Path(self.folder.name) / "grant_db_20260101_000000.dump"
        broken.write_bytes(b"this is not a backup")

        with self.assertRaises(db_backup.BackupError):
            db_backup.restore(
                broken,
                self.scratch.name,
                replace=True,
                environment=self.scratch.admin_environment(),
            )

        self.assertEqual(
            len(self.contents(self.scratch.name)["intake_requests"]), 3
        )

    def test_the_throwaway_database_and_account_are_gone_afterwards(self):
        scratch = scratch_db.ScratchDatabase()
        scratch.create()
        scratch.apply_account_script()

        scratch.drop()

        self.assertNotIn(scratch.name, self.scratch.leftovers()[0])
        self.assertNotIn(scratch.role, self.scratch.leftovers()[1])


if __name__ == "__main__":
    unittest.main()
