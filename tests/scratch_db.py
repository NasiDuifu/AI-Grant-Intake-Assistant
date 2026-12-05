import os
import secrets
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The deploy script and the backend modules live outside tests/
sys.path.insert(0, str(ROOT / "deploy"))
sys.path.insert(0, str(ROOT / "backend"))

try:
    import psycopg2
    from dotenv import load_dotenv
except ImportError:
    psycopg2 = None

import db_backup  # noqa: E402 (backend/ is added to the search path first)

SCHEMA_SQL = ROOT / "database" / "schema.sql"
ACCOUNT_SQL = ROOT / "database" / "create_app_account.sql"

# The tests that use a real PostgreSQL server only run when this is set
# to 1, so a normal test
# run never creates anything on a server
ENABLE_VARIABLE = "GRANT_RUN_DB_TESTS"

# Every throwaway database and role starts with this, and nothing else
# is ever dropped
SCRATCH_PREFIX = "grant_scratch_"


# True when the real-database tests have been asked for and the packages
# they need are installed
def enabled():
    return psycopg2 is not None and os.environ.get(ENABLE_VARIABLE) == "1"


# A throwaway database, and a throwaway account for it, on the server in
# backend/.env. They are
# made with the administrator login that file holds, are never the real
# grant_db or grant_app, and
# are removed by drop(). Use it as a context manager so the removal
# always happens.
class ScratchDatabase:

    def __init__(self):
        load_dotenv(ROOT / "backend" / ".env")
        suffix = secrets.token_hex(4)
        self.name = f"{SCRATCH_PREFIX}{suffix}"
        self.role = f"{SCRATCH_PREFIX}role_{suffix}"
        self.role_password = secrets.token_urlsafe(24)
        self.databases = []

    def __enter__(self):
        self.create()
        return self

    def __exit__(self, *exc_info):
        self.drop()

    # The administrator's connection settings (from backend/.env):
    # DB_ADMIN_USER and
    # DB_ADMIN_PASSWORD when set, else DB_USER and DB_PASSWORD. Output:
    # a dictionary.
    def admin_settings(self):
        if os.getenv("DB_ADMIN_USER"):
            user, password = os.environ["DB_ADMIN_USER"], os.getenv(
                "DB_ADMIN_PASSWORD", ""
            )
        else:
            user, password = (
                os.getenv("DB_USER", "postgres"),
                os.environ["DB_PASSWORD"],
            )
        return {
            "host": os.getenv("DB_HOST", "localhost"),
            "port": os.getenv("DB_PORT", "5432"),
            "user": user,
            "password": password,
        }

    # The environment that gives PostgreSQL's command-line tools the
    # administrator's login
    def admin_environment(self):
        settings = self.admin_settings()
        return dict(
            os.environ,
            PGHOST=settings["host"],
            PGPORT=str(settings["port"]),
            PGUSER=settings["user"],
            PGPASSWORD=settings["password"],
        )

    # Opens a connection as the administrator. Input: the database name
    # (default: the scratch
    # database). Output: an autocommit connection.
    def admin_connect(self, database=None):
        settings = self.admin_settings()
        conn = psycopg2.connect(
            host=settings["host"],
            port=settings["port"],
            user=settings["user"],
            password=settings["password"],
            database=database or self.name,
            connect_timeout=5,
        )
        conn.autocommit = True
        return conn

    # Opens a connection as the limited account. Output: a connection.
    def app_connect(self, database=None):
        settings = self.admin_settings()
        return psycopg2.connect(
            host=settings["host"],
            port=settings["port"],
            user=self.role,
            password=self.role_password,
            database=database or self.name,
            connect_timeout=5,
        )

    # Settings for db_backup.backup that use the limited account.
    # Output: a dictionary.
    def app_settings(self):
        settings = self.admin_settings()
        return {
            "host": settings["host"],
            "port": settings["port"],
            "database": self.name,
            "user": self.role,
            "password": self.role_password,
        }

    # Creates the database from database/schema.sql
    def create(self):
        conn = self.admin_connect("postgres")
        try:
            conn.cursor().execute(f'CREATE DATABASE "{self.name}"')
        finally:
            conn.close()

        conn = self.admin_connect()
        try:
            conn.cursor().execute(SCHEMA_SQL.read_text(encoding="utf-8"))
        finally:
            conn.close()

    # Runs database/create_app_account.sql in the scratch database, with
    # psql, as the
    # administrator. Input: the password to give the account (default:
    # this object's).
    # Output: the finished process. Raises an error when the script
    # fails.
    def apply_account_script(self, password=None):
        command = [
            db_backup.find_pg_tool("psql"),
            "--no-psqlrc",
            "--dbname",
            self.name,
            "-v",
            "ON_ERROR_STOP=1",
            "-v",
            f"app_role={self.role}",
            "-v",
            f"app_password={password or self.role_password}",
            "-f",
            str(ACCOUNT_SQL),
        ]
        return subprocess.run(
            command,
            env=self.admin_environment(),
            capture_output=True,
            text=True,
            check=True,
        )

    # Registers another throwaway database (for example one a restore
    # creates) so drop() removes it
    # too. Input: its name, which must start with the scratch prefix.
    def adopt(self, name):
        assert name.startswith(SCRATCH_PREFIX), name
        self.databases.append(name)

    # Removes every throwaway database and the throwaway account. Safe
    # to call more than once.
    def drop(self):
        conn = self.admin_connect("postgres")
        try:
            cur = conn.cursor()
            for name in [self.name] + self.databases:
                assert name.startswith(SCRATCH_PREFIX), name
                cur.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            assert self.role.startswith(SCRATCH_PREFIX), self.role
            cur.execute(f'DROP ROLE IF EXISTS "{self.role}"')
        finally:
            conn.close()

    # What throwaway things are still on the server. Output: (database
    # names, role names).
    def leftovers(self):
        conn = self.admin_connect("postgres")
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT datname FROM pg_database WHERE datname LIKE %s",
                (SCRATCH_PREFIX + "%",),
            )
            databases = [row[0] for row in cur.fetchall()]
            cur.execute(
                "SELECT rolname FROM pg_roles WHERE rolname LIKE %s",
                (SCRATCH_PREFIX + "%",),
            )
            return databases, [row[0] for row in cur.fetchall()]
        finally:
            conn.close()
