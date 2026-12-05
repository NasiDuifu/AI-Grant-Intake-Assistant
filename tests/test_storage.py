import os
import sys
import unittest
from datetime import datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The modules under test live in backend/
sys.path.insert(0, str(ROOT / "backend"))

try:
    import psycopg2
    from dotenv import load_dotenv
except ImportError:
    psycopg2 = None

from template import (  # noqa: E402
    INTAKE_FIELDS,
    LIST_GROUPS,
    get_fields,
    new_grant_data,
)
from template_layout import LAYOUT  # noqa: E402

# These tests never touch the real database. They create a separate
# database
# with this name on the same server, build it from database/schema.sql,
# and
# drop it again when they finish.
TEST_DB_NAME = "grant_db_test"

SCHEMA_SQL = ROOT / "database" / "schema.sql"

# The tables as they were before schema.sql (the Oct 10 file), so the
# upgrade path stays tested
OLD_SCHEMA = """
CREATE TABLE intake_requests (
    id SERIAL PRIMARY KEY,
    requesting_division TEXT, project_point_of_contact TEXT, project_name TEXT,
    request_type TEXT CHECK (request_type IN ('equipment', 'technology',
        'training', 'program', 'personnel', 'other')),
    operational_problem TEXT, current_state TEXT, proposed_solution TEXT,
    project_description TEXT, population_impacted TEXT,
    public_safety_impact TEXT, supporting_data TEXT,
    implementation_timeline TEXT, sustainability_plan TEXT,
    recurring_costs_description TEXT,
    procurement_dependencies TEXT, existing_funding_context TEXT,
    total_funding_requested NUMERIC(12,2),
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now()
);
CREATE TABLE goals (
    id SERIAL PRIMARY KEY,
    intake_id INTEGER NOT NULL
        REFERENCES intake_requests(id) ON DELETE CASCADE,
    parent_id INTEGER REFERENCES goals(id) ON DELETE CASCADE,
    level TEXT NOT NULL
        CHECK (level IN ('goal', 'objective', 'task', 'action_step')),
    description TEXT NOT NULL,
    is_measurable BOOLEAN DEFAULT FALSE, target_metric TEXT,
    target_date TEXT, responsible_party TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT now()
);
CREATE TABLE budget (
    id SERIAL PRIMARY KEY,
    intake_id INTEGER NOT NULL
        REFERENCES intake_requests(id) ON DELETE CASCADE,
    category TEXT NOT NULL, item_description TEXT NOT NULL,
    quantity NUMERIC(10,2), unit_cost NUMERIC(12,2), total_cost NUMERIC(12,2),
    calculation_method TEXT, justification TEXT,
    is_nonexpendable_equipment BOOLEAN, useful_life_years NUMERIC(4,1),
    procurement_method TEXT, daily_rate NUMERIC(10,2),
    created_at TIMESTAMP NOT NULL DEFAULT now()
);
CREATE TABLE partners (
    id SERIAL PRIMARY KEY,
    intake_id INTEGER NOT NULL
        REFERENCES intake_requests(id) ON DELETE CASCADE,
    name TEXT NOT NULL, role TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT now()
);
"""


# The login these tests use to create and drop their throwaway database:
# DB_ADMIN_USER and
# DB_ADMIN_PASSWORD when set (so backend/.env can hold the program's
# limited account), else
# DB_USER and DB_PASSWORD. Output: (user, password).
def admin_login():
    if os.getenv("DB_ADMIN_USER"):
        return os.environ["DB_ADMIN_USER"], os.getenv("DB_ADMIN_PASSWORD", "")
    return os.getenv("DB_USER", "postgres"), os.getenv("DB_PASSWORD", "")


def connect(database):
    user, password = admin_login()
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5432"),
        user=user,
        password=password,
        database=database,
        connect_timeout=5,
    )


def run_sql(sql_text, database=TEST_DB_NAME):
    conn = connect(database)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute(sql_text)
    finally:
        conn.close()


def recreate_test_database():
    run_sql(
        f"DROP DATABASE IF EXISTS {TEST_DB_NAME} WITH (FORCE)",
        database="postgres",
    )
    run_sql(f"CREATE DATABASE {TEST_DB_NAME}", database="postgres")


def setUpModule():
    if psycopg2 is None:
        raise unittest.SkipTest(
            "psycopg2 / python-dotenv are not installed (use backend/.venv)"
        )

    load_dotenv(ROOT / "backend" / ".env")
    try:
        recreate_test_database()
    except psycopg2.Error as error:
        raise unittest.SkipTest(f"PostgreSQL is not reachable: {error}")

    run_sql(SCHEMA_SQL.read_text(encoding="utf-8"))


def tearDownModule():
    if psycopg2 is not None:
        run_sql(
            f"DROP DATABASE IF EXISTS {TEST_DB_NAME} WITH (FORCE)",
            database="postgres",
        )


def full_request():
    grant_data = new_grant_data()
    grant_data["intake"].update(
        {
            "requesting_division": "Aviation Section",
            "project_point_of_contact": "John Smith",
            "project_name": "Night Watch",
            "request_type": "equipment",
            "operational_problem": "Drones cannot stay airborne long enough.",
            "total_funding_requested": 32000,
        }
    )
    grant_data["goals"] = [
        {
            "level": "objective",
            "description": "Cut search time by 20 percent",
            "is_measurable": True,
            "target_metric": "20 percent",
            "target_date": "next March",
            "responsible_party": None,
        },
        {
            "level": None,
            "description": "Train pilots",
            "is_measurable": None,
            "target_metric": None,
            "target_date": None,
            "responsible_party": None,
        },
    ]
    grant_data["budget"] = [
        {
            "category": "equipment",
            "item_description": "drones",
            "quantity": 4,
            "unit_cost": 8000,
            "total_cost": None,
            "calculation_method": None,
            "justification": None,
            "is_nonexpendable_equipment": None,
            "useful_life_years": None,
            "procurement_method": None,
            "daily_rate": None,
        },
    ]
    grant_data["partners"] = [
        {"name": "Tampa Fire Rescue", "role": "joint searches"}
    ]
    return grant_data


class StorageTestCase(unittest.TestCase):

    def setUp(self):
        import storage

        self.storage = storage
        self.conn = connect(TEST_DB_NAME)
        with self.conn, self.conn.cursor() as cur:
            cur.execute("TRUNCATE intake_requests RESTART IDENTITY CASCADE")

    def tearDown(self):
        self.conn.close()

    def query(self, sql_text, params=None):
        with self.conn, self.conn.cursor() as cur:
            cur.execute(sql_text, params)
            return cur.fetchall()

    def count(self, table):
        return self.query(f"SELECT count(*) FROM {table}")[0][0]


class SchemaTests(StorageTestCase):

    def columns(self, table):
        rows = self.query(
            "SELECT column_name FROM information_schema.columns WHERE"
            " table_name = %s",
            (table,),
        )
        return {row[0] for row in rows}

    def test_every_template_field_has_a_column(self):
        self.assertEqual(
            set(INTAKE_FIELDS) - self.columns("intake_requests"), set()
        )
        for group in LIST_GROUPS:
            self.assertEqual(
                set(get_fields(group)) - self.columns(group), set(), group
            )

    def test_submission_columns_exist(self):
        needed = {
            "session_id",
            "status",
            "readiness_score",
            "submitted_at",
            "package",
        }
        self.assertEqual(needed - self.columns("intake_requests"), set())

    def test_schema_can_be_run_again(self):
        self.storage.save_request(
            self.conn, LAYOUT, "session-a", full_request(), 0.5
        )
        run_sql(SCHEMA_SQL.read_text(encoding="utf-8"))

        self.assertEqual(self.count("intake_requests"), 1)
        self.assertEqual(self.count("budget"), 1)

    def test_score_outside_0_to_1_is_refused_by_the_database(self):
        with self.assertRaises(psycopg2.Error):
            self.query(
                "INSERT INTO intake_requests (readiness_score) VALUES (75)"
            )

    def test_status_can_only_be_submitted(self):
        with self.assertRaises(psycopg2.Error):
            self.query(
                "INSERT INTO intake_requests (readiness_score, status) VALUES"
                " (0.5, 'new')"
            )


class SaveRequestTests(StorageTestCase):

    def test_valid_submit_creates_one_complete_row(self):
        request_id = self.storage.save_request(
            self.conn, LAYOUT, "session-a", full_request(), 0.59
        )

        rows = self.query(
            "SELECT id, session_id, status, readiness_score, submitted_at,"
            " package, project_name, total_funding_requested FROM"
            " intake_requests"
        )
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row[:3], (request_id, "session-a", "submitted"))
        self.assertEqual(row[3], Decimal("0.5900"))
        self.assertIsNotNone(row[4])
        self.assertIsNone(row[5])
        self.assertEqual(row[6:], ("Night Watch", Decimal("32000.00")))

    def test_every_intake_value_matches_the_dictionary(self):
        grant_data = new_grant_data()
        for field in INTAKE_FIELDS:
            grant_data["intake"][field] = f"value for {field}"
        grant_data["intake"]["request_type"] = "training"
        grant_data["intake"]["total_funding_requested"] = 1234.5

        self.storage.save_request(
            self.conn, LAYOUT, "session-a", grant_data, 1
        )

        columns = ", ".join(INTAKE_FIELDS)
        stored = dict(
            zip(
                INTAKE_FIELDS,
                self.query(f"SELECT {columns} FROM intake_requests")[0],
            )
        )
        stored["total_funding_requested"] = float(
            stored["total_funding_requested"]
        )
        self.assertEqual(stored, grant_data["intake"])

    def test_empty_values_are_stored_as_null(self):
        grant_data = new_grant_data()
        grant_data["intake"]["project_name"] = ""
        grant_data["intake"]["current_state"] = "   "

        self.storage.save_request(
            self.conn, LAYOUT, "session-a", grant_data, 0
        )

        columns = ", ".join(INTAKE_FIELDS)
        self.assertEqual(
            set(self.query(f"SELECT {columns} FROM intake_requests")[0]),
            {None},
        )

    def test_goals_budget_and_partners_are_saved(self):
        request_id = self.storage.save_request(
            self.conn, LAYOUT, "session-a", full_request(), 0.59
        )

        goals = self.query(
            "SELECT intake_id, level, description, is_measurable, target_date "
            "FROM goals ORDER BY id"
        )
        self.assertEqual(
            goals,
            [
                (
                    request_id,
                    "objective",
                    "Cut search time by 20 percent",
                    True,
                    "next March",
                ),
                (request_id, None, "Train pilots", None, None),
            ],
        )
        self.assertEqual(
            self.query(
                "SELECT category, item_description, quantity, unit_cost,"
                " total_cost FROM budget"
            ),
            [
                (
                    "equipment",
                    "drones",
                    Decimal("4.00"),
                    Decimal("8000.00"),
                    None,
                )
            ],
        )
        self.assertEqual(
            self.query("SELECT name, role FROM partners"),
            [("Tampa Fire Rescue", "joint searches")],
        )

    def test_repeated_submit_updates_the_same_row(self):
        first_id = self.storage.save_request(
            self.conn, LAYOUT, "session-a", full_request(), 0.59
        )
        self.query(
            "UPDATE intake_requests SET package = %s RETURNING id",
            (psycopg2.Binary(b"old docx"),),
        )

        changed = full_request()
        changed["intake"]["project_name"] = "Sky Watch"
        changed["partners"] = []
        changed["budget"].append(
            {"category": "supplies", "item_description": "batteries"}
        )
        second_id = self.storage.save_request(
            self.conn, LAYOUT, "session-a", changed, 0.8
        )

        self.assertEqual(second_id, first_id)
        self.assertEqual(
            self.query(
                "SELECT project_name, readiness_score, package FROM"
                " intake_requests"
            ),
            [("Sky Watch", Decimal("0.8000"), None)],
        )
        self.assertEqual(self.count("partners"), 0)
        self.assertEqual(self.count("budget"), 2)
        self.assertEqual(self.count("goals"), 2)

    # A repeated submit must not use up an id, so the next new request
    # gets the next number
    def test_a_repeated_submit_does_not_skip_an_id(self):
        first_id = self.storage.save_request(
            self.conn, LAYOUT, "session-a", full_request(), 0.5
        )
        self.storage.save_request(
            self.conn, LAYOUT, "session-a", full_request(), 0.6
        )
        self.storage.save_request(
            self.conn, LAYOUT, "session-a", full_request(), 0.7
        )
        next_id = self.storage.save_request(
            self.conn, LAYOUT, "session-b", full_request(), 0.5
        )

        self.assertEqual(next_id, first_id + 1)

    def test_package_is_saved_with_the_row_and_replaced_on_resubmit(self):
        when = datetime(2026, 10, 11, 14, 30)
        request_id = self.storage.save_request(
            self.conn,
            LAYOUT,
            "session-a",
            full_request(),
            0.59,
            when,
            b"first docx",
        )

        submitted_at, stored = self.query(
            "SELECT submitted_at, package FROM intake_requests"
        )[0]
        self.assertEqual((submitted_at, bytes(stored)), (when, b"first docx"))

        self.storage.save_request(
            self.conn,
            LAYOUT,
            "session-a",
            full_request(),
            0.8,
            when,
            b"second docx",
        )
        self.assertEqual(
            self.storage.get_package(self.conn, request_id)["package"],
            b"second docx",
        )

        # A later submit that has no package clears the old one
        self.storage.save_request(
            self.conn, LAYOUT, "session-a", full_request(), 0.8, when, None
        )
        self.assertIsNone(self.storage.get_package(self.conn, request_id))

    def test_two_sessions_get_their_own_rows(self):
        other = new_grant_data()
        other["intake"]["project_name"] = "K9 Kennels"
        other["partners"] = [{"name": "County Vet", "role": None}]

        first_id = self.storage.save_request(
            self.conn, LAYOUT, "session-a", full_request(), 0.59
        )
        second_id = self.storage.save_request(
            self.conn, LAYOUT, "session-b", other, 0.03
        )

        self.assertNotEqual(first_id, second_id)
        self.assertEqual(
            self.query(
                "SELECT session_id, project_name FROM intake_requests ORDER"
                " BY id"
            ),
            [("session-a", "Night Watch"), ("session-b", "K9 Kennels")],
        )
        self.assertEqual(
            self.query("SELECT intake_id, name FROM partners ORDER BY id"),
            [(first_id, "Tampa Fire Rescue"), (second_id, "County Vet")],
        )

    def test_failure_partway_through_leaves_no_row(self):
        bad = full_request()
        bad["partners"] = [{"name": "Tampa Fire Rescue", "role": "ok"}]
        bad["budget"].append(
            {"category": "not a real category", "item_description": "mystery"}
        )

        with self.assertRaises(psycopg2.Error):
            self.storage.save_request(
                self.conn,
                LAYOUT,
                "session-a",
                bad,
                0.59,
                package=b"never stored",
            )

        for table in ["intake_requests"] + LIST_GROUPS:
            self.assertEqual(self.count(table), 0, table)

    def test_failed_resubmit_keeps_the_earlier_submission(self):
        self.storage.save_request(
            self.conn,
            LAYOUT,
            "session-a",
            full_request(),
            0.59,
            package=b"earlier docx",
        )

        bad = full_request()
        bad["intake"]["project_name"] = "Should not be saved"
        bad["budget"] = [
            {"category": "not a real category", "item_description": "mystery"}
        ]
        with self.assertRaises(psycopg2.Error):
            self.storage.save_request(
                self.conn, LAYOUT, "session-a", bad, 0.9, package=b"new docx"
            )

        name, score, package = self.query(
            "SELECT project_name, readiness_score, package FROM"
            " intake_requests"
        )[0]
        self.assertEqual(
            (name, score, bytes(package)),
            ("Night Watch", Decimal("0.5900"), b"earlier docx"),
        )
        self.assertEqual(
            self.query("SELECT item_description FROM budget"), [("drones",)]
        )

    def test_sql_characters_are_stored_as_plain_text(self):
        nasty = "Robert'); DROP TABLE intake_requests; -- \"x\" %s {curly}"
        grant_data = new_grant_data()
        grant_data["intake"]["project_name"] = nasty
        grant_data["partners"] = [{"name": nasty, "role": None}]

        self.storage.save_request(
            self.conn, LAYOUT, "session-a", grant_data, 0
        )

        self.assertEqual(
            self.query("SELECT project_name FROM intake_requests"), [(nasty,)]
        )
        self.assertEqual(self.query("SELECT name FROM partners"), [(nasty,)])

    def test_value_too_large_for_its_column_is_rejected(self):
        grant_data = new_grant_data()
        grant_data["intake"]["total_funding_requested"] = 10**15

        with self.assertRaises(psycopg2.Error):
            self.storage.save_request(
                self.conn, LAYOUT, "session-a", grant_data, 0
            )

        self.assertEqual(self.count("intake_requests"), 0)

    def test_score_must_be_between_0_and_1(self):
        for score in [-0.1, 1.01, 75, "0.5", None, True]:
            with self.assertRaises(ValueError):
                self.storage.save_request(
                    self.conn, LAYOUT, "session-a", new_grant_data(), score
                )

        self.assertEqual(self.count("intake_requests"), 0)

    def test_session_id_is_required(self):
        for session_id in ["", "  ", None]:
            with self.assertRaises(ValueError):
                self.storage.save_request(
                    self.conn, LAYOUT, session_id, new_grant_data(), 0
                )

    def test_very_long_text_is_stored_whole(self):
        grant_data = new_grant_data()
        grant_data["intake"]["project_description"] = "line\n" * 50000

        self.storage.save_request(
            self.conn, LAYOUT, "session-a", grant_data, 0
        )

        self.assertEqual(
            self.query("SELECT project_description FROM intake_requests"),
            [(grant_data["intake"]["project_description"],)],
        )


class AsStoredTests(StorageTestCase):

    def test_empty_values_become_none_and_empty_items_are_dropped(self):
        grant_data = full_request()
        grant_data["intake"]["current_state"] = "   "
        grant_data["partners"].append({"name": "", "role": None})

        stored = self.storage.as_stored(LAYOUT, grant_data)

        self.assertEqual(list(stored["intake"]), INTAKE_FIELDS)
        self.assertIsNone(stored["intake"]["current_state"])
        self.assertEqual(
            stored["partners"],
            [{"name": "Tampa Fire Rescue", "role": "joint searches"}],
        )

    def test_matches_what_is_read_back_from_the_database(self):
        grant_data = full_request()
        request_id = self.storage.save_request(
            self.conn, LAYOUT, "session-a", grant_data, 0.59
        )

        loaded = self.storage.load_request(self.conn, LAYOUT, request_id)
        stored = self.storage.as_stored(LAYOUT, grant_data)

        self.assertEqual(
            loaded["intake"]["project_name"], stored["intake"]["project_name"]
        )
        self.assertEqual(
            [g["description"] for g in loaded["goals"]],
            [g["description"] for g in stored["goals"]],
        )
        self.assertEqual(loaded["partners"], stored["partners"])

    def test_the_dictionary_is_not_changed(self):
        grant_data = full_request()
        before = repr(grant_data)

        self.storage.as_stored(LAYOUT, grant_data)

        self.assertEqual(repr(grant_data), before)


class PackageStorageTests(StorageTestCase):

    def test_load_request_returns_what_was_saved(self):
        request_id = self.storage.save_request(
            self.conn, LAYOUT, "session-a", full_request(), 0.59
        )
        request = self.storage.load_request(self.conn, LAYOUT, request_id)

        self.assertEqual(request["id"], request_id)
        self.assertEqual(request["readiness_score"], Decimal("0.5900"))
        self.assertIsNotNone(request["submitted_at"])
        self.assertEqual(list(request["intake"]), INTAKE_FIELDS)
        self.assertEqual(request["intake"]["project_name"], "Night Watch")
        self.assertEqual(
            [g["description"] for g in request["goals"]],
            ["Cut search time by 20 percent", "Train pilots"],
        )
        self.assertEqual(request["budget"][0]["unit_cost"], Decimal("8000.00"))
        self.assertEqual(
            request["partners"],
            [{"name": "Tampa Fire Rescue", "role": "joint searches"}],
        )

    def test_unknown_request_loads_as_none(self):
        self.assertIsNone(self.storage.load_request(self.conn, LAYOUT, 999))
        self.assertIsNone(self.storage.get_package(self.conn, 999))

    def test_package_is_empty_until_saved_then_identical(self):
        request_id = self.storage.save_request(
            self.conn, LAYOUT, "session-a", full_request(), 0.59
        )
        self.assertIsNone(self.storage.get_package(self.conn, request_id))

        package = bytes(range(256)) * 400
        self.storage.save_request(
            self.conn,
            LAYOUT,
            "session-a",
            full_request(),
            0.59,
            package=package,
        )
        stored = self.storage.get_package(self.conn, request_id)

        self.assertEqual(stored["package"], package)
        self.assertEqual(stored["requesting_division"], "Aviation Section")
        self.assertEqual(stored["id"], request_id)

    def test_package_must_be_bytes(self):
        with self.assertRaises(ValueError):
            self.storage.save_request(
                self.conn,
                LAYOUT,
                "session-a",
                full_request(),
                0.59,
                package="not bytes",
            )
        self.assertEqual(self.count("intake_requests"), 0)

    def test_each_request_keeps_its_own_package(self):
        first = self.storage.save_request(
            self.conn,
            LAYOUT,
            "session-a",
            full_request(),
            0.59,
            package=b"first package",
        )
        second = self.storage.save_request(
            self.conn,
            LAYOUT,
            "session-b",
            full_request(),
            0.59,
            package=b"second package",
        )

        self.assertEqual(
            self.storage.get_package(self.conn, first)["package"],
            b"first package",
        )
        self.assertEqual(
            self.storage.get_package(self.conn, second)["package"],
            b"second package",
        )

    def test_dashboard_list_is_newest_first_with_package_flag(self):
        self.assertEqual(self.storage.list_submitted(self.conn), [])

        first = self.storage.save_request(
            self.conn,
            LAYOUT,
            "session-a",
            full_request(),
            0.59,
            package=b"package",
        )
        second = self.storage.save_request(
            self.conn, LAYOUT, "session-b", new_grant_data(), 0
        )
        self.query(
            "UPDATE intake_requests SET submitted_at = now() - interval '1"
            " day' WHERE id = %s RETURNING id",
            (first,),
        )

        rows = self.storage.list_submitted(self.conn)

        self.assertEqual(
            [(r["id"], r["has_package"]) for r in rows],
            [(second, False), (first, True)],
        )
        self.assertEqual(rows[1]["requesting_division"], "Aviation Section")
        self.assertIsNone(rows[0]["project_name"])
        self.assertNotIn("package", rows[0])


class UpgradeTests(unittest.TestCase):

    # schema.sql must also work on a database built from the Oct 10 file
    def test_upgrades_the_oct_10_database(self):
        try:
            recreate_test_database()
            run_sql(OLD_SCHEMA)
            run_sql(
                "INSERT INTO intake_requests (project_name) VALUES ('Existing"
                " row');INSERT INTO goals (intake_id, level, description)"
                " VALUES (1, 'goal', 'Existing goal');"
            )
            run_sql(SCHEMA_SQL.read_text(encoding="utf-8"))

            import storage

            conn = connect(TEST_DB_NAME)
            try:
                storage.save_request(
                    conn, LAYOUT, "session-a", full_request(), 0.59
                )
                with conn, conn.cursor() as cur:
                    cur.execute(
                        "SELECT project_name, status, readiness_score,"
                        " session_id FROM intake_requests ORDER BY id"
                    )
                    rows = cur.fetchall()
                    cur.execute(
                        "SELECT count(*) FROM information_schema.columns WHERE"
                        " table_name = 'goals' AND column_name = 'parent_id'"
                    )
                    parent_id_columns = cur.fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(
                rows,
                [
                    ("Existing row", "submitted", Decimal("0.0000"), None),
                    (
                        "Night Watch",
                        "submitted",
                        Decimal("0.5900"),
                        "session-a",
                    ),
                ],
            )
            # The goals.parent_id column of the old file is dropped
            self.assertEqual(parent_id_columns, 0)
        finally:
            recreate_test_database()
            run_sql(SCHEMA_SQL.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
