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

import scratch_db  # noqa: E402 (backend/ is added to the search path first)

if scratch_db.psycopg2 is not None:
    import psycopg2
    import storage
    from template_layout import LAYOUT
    from test_storage import full_request

# PostgreSQL's error code for "not allowed"
INSUFFICIENT_PRIVILEGE = "42501"


# The database account that the program uses (SRS NFR-SEC-3, test TN.1):
# it can do the program's
# work and nothing that changes the schema. These tests build a
# throwaway database and account on
# the server in backend/.env, and only run when GRANT_RUN_DB_TESTS=1
# (see tests/scratch_db.py).
@unittest.skipUnless(
    scratch_db.enabled(),
    "set GRANT_RUN_DB_TESTS=1 to run the tests that use PostgreSQL",
)
class AppAccountTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.scratch = scratch_db.ScratchDatabase()
        cls.addClassCleanup(cls.scratch.drop)
        cls.scratch.create()
        cls.scratch.apply_account_script()

    def setUp(self):
        self.conn = self.scratch.app_connect()
        self.addCleanup(self.conn.close)

    # Runs one statement as the limited account, outside a transaction
    # block (some statements,
    # such as CREATE DATABASE, cannot run inside one). Output: nothing;
    # raises the database's error.
    def run_as_app(self, statement):
        conn = self.scratch.app_connect()
        conn.autocommit = True
        try:
            conn.cursor().execute(statement)
        finally:
            conn.close()

    def test_account_is_not_superuser_and_cannot_create_databases_or_roles(
        self,
    ):
        with self.scratch.admin_connect().cursor() as cur:
            cur.execute(
                "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication,"
                " rolbypassrls, rolcanlogin FROM pg_roles WHERE rolname = %s",
                (self.scratch.role,),
            )
            self.assertEqual(
                cur.fetchone(), (False, False, False, False, False, True)
            )

    def test_the_program_can_save_and_read_a_request(self):
        request_id = storage.save_request(
            self.conn,
            LAYOUT,
            "session-a",
            full_request(),
            0.5,
            package=b"PKdocument",
        )

        self.assertEqual(
            storage.list_submitted(self.conn)[0]["id"], request_id
        )
        self.assertEqual(
            storage.get_package(self.conn, request_id)["package"],
            b"PKdocument",
        )
        self.assertEqual(
            storage.load_request(self.conn, LAYOUT, request_id)["intake"][
                "project_name"
            ],
            "Night Watch",
        )

    def test_a_repeated_submit_from_the_same_session_replaces_its_rows(self):
        first = storage.save_request(
            self.conn, LAYOUT, "session-b", full_request(), 0.5
        )
        changed = full_request()
        changed["partners"] = []
        second = storage.save_request(
            self.conn, LAYOUT, "session-b", changed, 0.6, package=b"PKnew"
        )

        self.assertEqual(first, second)
        self.assertEqual(
            storage.load_request(self.conn, LAYOUT, second)["partners"], []
        )
        self.assertEqual(
            storage.get_package(self.conn, second)["package"], b"PKnew"
        )

    def test_changes_to_the_schema_are_refused(self):
        statements = [
            "CREATE TABLE evil (id integer)",
            "CREATE SCHEMA evil",
            "ALTER TABLE budget ADD COLUMN evil integer",
            "ALTER TABLE intake_requests DROP COLUMN project_name",
            "DROP TABLE goals",
            "CREATE INDEX evil_index ON partners (name)",
            "DROP INDEX idx_goals_intake",
            "TRUNCATE intake_requests CASCADE",
        ]
        for statement in statements:
            with self.subTest(statement=statement):
                with self.assertRaises(psycopg2.Error) as caught:
                    self.run_as_app(statement)
                self.assertEqual(
                    caught.exception.pgcode, INSUFFICIENT_PRIVILEGE
                )

    def test_creating_databases_roles_or_superusers_is_refused(self):
        statements = [
            "CREATE DATABASE evil_db",
            "CREATE ROLE evil_role LOGIN",
            f'ALTER ROLE "{self.scratch.role}" SUPERUSER',
        ]
        for statement in statements:
            with self.subTest(statement=statement):
                with self.assertRaises(psycopg2.Error) as caught:
                    self.run_as_app(statement)
                self.assertEqual(
                    caught.exception.pgcode, INSUFFICIENT_PRIVILEGE
                )

    def test_the_account_has_only_the_table_rights_the_program_needs(self):
        wanted = {"SELECT", "INSERT", "UPDATE", "DELETE"}
        others = ["TRUNCATE", "REFERENCES", "TRIGGER"]
        with self.scratch.admin_connect().cursor() as cur:
            for table in ("intake_requests", "goals", "budget", "partners"):
                for privilege in wanted | set(others):
                    cur.execute(
                        "SELECT has_table_privilege(%s, %s, %s)",
                        (self.scratch.role, table, privilege),
                    )
                    self.assertEqual(
                        cur.fetchone()[0],
                        privilege in wanted,
                        f"{table} {privilege}",
                    )

    def test_the_account_cannot_create_objects_in_the_schema(self):
        with self.scratch.admin_connect().cursor() as cur:
            cur.execute(
                "SELECT has_schema_privilege(%s, 'public', 'CREATE'),"
                " has_schema_privilege(%s, 'public', 'USAGE')",
                (self.scratch.role, self.scratch.role),
            )
            self.assertEqual(cur.fetchone(), (False, True))

    def test_the_script_can_be_run_again_and_it_changes_the_password(self):
        self.scratch.apply_account_script()
        new_password = "another-Password-9"

        self.scratch.apply_account_script(new_password)

        with self.assertRaises(psycopg2.OperationalError):
            self.scratch.app_connect().close()
        self.scratch.role_password = new_password
        self.scratch.app_connect().close()

    def test_the_script_needs_a_password(self):
        import subprocess

        command = [
            scratch_db.db_backup.find_pg_tool("psql"),
            "--no-psqlrc",
            "--dbname",
            self.scratch.name,
            "-f",
            str(scratch_db.ACCOUNT_SQL),
        ]

        result = subprocess.run(
            command,
            env=self.scratch.admin_environment(),
            capture_output=True,
            text=True,
        )

        self.assertIn(
            "app_password is required", result.stdout + result.stderr
        )

    def test_everything_is_removed_when_the_tests_are_done(self):
        # Checked by the throwaway object itself: dropping it leaves
        # nothing behind
        with scratch_db.ScratchDatabase() as extra:
            extra.apply_account_script()
            self.assertIn(extra.name, self.scratch.leftovers()[0])
            self.assertIn(extra.role, self.scratch.leftovers()[1])

        self.assertNotIn(extra.name, self.scratch.leftovers()[0])
        self.assertNotIn(extra.role, self.scratch.leftovers()[1])


if __name__ == "__main__":
    unittest.main()
